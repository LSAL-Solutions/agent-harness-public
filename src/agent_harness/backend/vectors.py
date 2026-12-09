"""VectorBackend: files in the LangGraph store that agents can also find by meaning.

A custom backend on LangChain's contract (failures come back in the result, never as exceptions). Files are
stock `StoreBackend` items under `(*namespace, "files")`. Beside them, each text file is split into passages
under `(*namespace, "passages")`, one item per passage with a `text` field. The store indexes `text` (in
production `PostgresStore` with pgvector, `index={"fields": ["text"], ...}`), so files are embedded passage
by passage, never whole, and the file items themselves are never embedded. The two namespaces are siblings
because a store search covers everything under a namespace prefix.

Passages are written before the file, so a file that can't be indexed (the embedding model is down) is not
written either, and the model is told. Embedding models are trained with a prompt on each side: Nemotron-3-Embed
embeds `query: <text>` and `passage: <text>`, Qwen3-Embedding an instruction before the query and nothing before a
passage (`prefixes(model)`). The stores embed queries and passages through the same call, so `query_prefix` and
`passage_prefix` are put on the text here: the passage prefix is stored with the passage's `text` (that is the
field the store embeds) and taken off again in search results. Search goes through `HarnessBackend.search`, which
fences it like any read, and reaches the model through the `knowledge` skill (`retrieval/`, `BackendRetriever`).

Like `StoreBackend`, it takes the store and the namespace at each call: a store of None is the graph's own, and a
namespace factory reads the run's tenant from the runtime, so a served agent's one graph serves every tenant
(`agents.capabilities.Memory`). A store without a vector index refuses to keep a file, rather than keep one that
search can't find.
"""

from deepagents.backends import StoreBackend
from deepagents.backends.protocol import BackendProtocol, DeleteResult, EditResult, FileUploadResponse, WriteResult
from deepagents.backends.utils import perform_string_replacement
from langgraph.config import get_store
from langgraph.runtime import get_runtime

PASSAGE_CHARS = 1200
QWEN3_QUERY = "Instruct: Given a question, retrieve passages from the team's files that answer it\nQuery:"
NEMOTRON_QUERY, NEMOTRON_PASSAGE = "query: ", "passage: "


def prefixes(model):
    """The (query, passage) prompts an embedding model was trained with, by its served name."""
    name = model.lower()
    if name.startswith("nemotron-3-embed") or "nemotron-embed" in name:
        return NEMOTRON_QUERY, NEMOTRON_PASSAGE
    if name.startswith("qwen3-embedding"):
        return QWEN3_QUERY, ""
    return "", ""


def _pieces(line, size):
    """A line cut to pieces of at most `size` characters, at a space when one lies in the back half of the window. A
    minified file or one pasted line would otherwise be one passage of any length, past what the embedding model reads."""
    if len(line) <= size:
        return [line]
    out = []
    while len(line) > size:
        cut = line.rfind(" ", size // 2, size)       # a space at index size - 1 at most: the piece, space included, is `size`
        cut = cut + 1 if cut > 0 else size
        out.append(line[:cut])
        line = line[cut:]
    return [*out, line] if line else out


def passages(text, size=PASSAGE_CHARS):
    """Paragraphs (runs of non-blank lines) packed into passages of about `size` characters, as
    (first line, last line, text). A paragraph longer than `size` is cut between its lines, and a line longer than
    `size` is cut within itself (its pieces share its line number)."""
    blocks, block = [], []
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip():
            block.extend((number, piece) for piece in _pieces(line, size))
        elif block:
            blocks.append(block)
            block = []
    if block:
        blocks.append(block)
    pieces = []
    for block in blocks:
        run, count = [], 0
        for number, line in block:
            if run and count + len(line) + 1 > size:
                pieces.append(run)
                run, count = [], 0
            run.append((number, line))
            count += len(line) + 1
        pieces.append(run)
    groups, group, count = [], [], 0
    for piece in pieces:
        length = sum(len(line) + 1 for _, line in piece)
        if group and count + length > size:
            groups.append(group)
            group, count = [], 0
        group.append(piece)
        count += length
    if group:
        groups.append(group)
    return [(g[0][0][0], g[-1][-1][0], "\n\n".join("\n".join(line for _, line in piece) for piece in g))
            for g in groups]


def _runtime():
    try:
        return get_runtime()
    except (RuntimeError, KeyError):
        return None


class VectorBackend(BackendProtocol):
    def __init__(self, store, namespace, *, passage_chars=PASSAGE_CHARS, query_prefix="", passage_prefix="", meta=None):
        """`store`: a store with a vector index; None is the graph's own, at call time, as for `StoreBackend`.
        `namespace`: a tuple, or a factory called with the LangGraph runtime (`backend.namespaces`), so one backend
        serves every tenant a served agent runs for. `meta`: a function from a file's path to the small dict of facts
        kept on each of its passages (the library loader's project, title and date); search hands it back."""
        self._store, self.passage_chars, self.query_prefix = store, passage_chars, query_prefix
        self.passage_prefix, self._meta = passage_prefix, meta
        self._namespace = namespace if callable(namespace) else (lambda _runtime, fixed=tuple(namespace): fixed)
        self.files = StoreBackend(store=store, namespace=lambda runtime: (*self._namespace(runtime), "files"))

    @property
    def store(self):
        return self._store if self._store is not None else get_store()

    @property
    def files_namespace(self):
        """Where this run's files are."""
        return (*self._namespace(_runtime()), "files")

    @property
    def passages_namespace(self):
        """Where this run's passages are, beside its files."""
        return (*self._namespace(_runtime()), "passages")

    def _indexed_store(self):
        store = self.store
        if getattr(store, "index_config", None) is None:
            raise LookupError("the store has no vector index (the embedding model: HARNESS_EMBED_URL, and "
                              "agent-protocol's APS_STORE_INDEX)")
        return store

    def _current(self, file_path):
        item = self.store.get(self.files_namespace, file_path)
        return item.value if item else None

    def _held(self, file_path):
        return [i.key for i in self.store.search(self.passages_namespace, filter={"path": file_path}, limit=10_000)]

    def _index(self, file_path, text):
        """Put the file's passages, then drop any left from a longer version. Raises if the store can't embed."""
        store, where = self._indexed_store(), self.passages_namespace
        fresh = passages(text, self.passage_chars) if text is not None else []
        keys = [f"{file_path}#{n}" for n in range(len(fresh))]
        meta = dict(self._meta(file_path) or {}) if self._meta else {}
        for key, (first, last, body) in zip(keys, fresh, strict=True):
            store.put(where, key, {"path": file_path, "lines": [first, last], "text": self.passage_prefix + body,
                                   **({"meta": meta} if meta else {})})
        for key in set(self._held(file_path)) - set(keys):
            store.delete(where, key)

    def _indexed(self, file_path, text, result_type):
        try:
            self._index(file_path, text)
        except Exception as exc:  # the embedding model or the index: say so, write nothing
            return result_type(error=f"{file_path} was not saved: it could not be indexed for search ({exc})")

    # reads: the stock store backend
    def ls(self, path):
        return self.files.ls(path)

    def read(self, file_path, offset=0, limit=2000):
        return self.files.read(file_path, offset, limit)

    def grep(self, pattern, path=None, glob=None, *, max_count=None):
        return self.files.grep(pattern, path, glob, max_count=max_count)

    def glob(self, pattern, path=None):
        return self.files.glob(pattern, path)

    def download_files(self, paths):
        return self.files.download_files(paths)

    # changes: the passages first, then the file
    def write(self, file_path, content):
        if self._current(file_path) is not None:
            return self.files.write(file_path, content)   # the stock refusal for an existing file
        return self._indexed(file_path, content, WriteResult) or self.files.write(file_path, content)

    def edit(self, file_path, old_string, new_string, replace_all=False):
        current = self._current(file_path)
        if current is None or current.get("encoding", "utf-8") != "utf-8":
            return self.files.edit(file_path, old_string, new_string, replace_all)
        replaced = perform_string_replacement(current["content"], old_string, new_string, replace_all)
        if isinstance(replaced, str):
            return EditResult(error=replaced)
        return (self._indexed(file_path, replaced[0], EditResult)
                or self.files.edit(file_path, old_string, new_string, replace_all))

    def upload_files(self, files):
        out = []
        for path, body in files:
            try:
                text = body.decode()
            except UnicodeDecodeError:
                text = None   # binary: kept, not searchable
            refused = self._indexed(path, text, WriteResult)
            out.append(FileUploadResponse(path=path, error=refused.error) if refused
                       else self.files.upload_files([(path, body)])[0])
        return out

    def delete(self, file_path):
        refused = self._indexed(file_path, None, DeleteResult)
        return refused or self.files.delete(file_path)

    def search(self, query, path="/", limit=8):
        """Passages nearest the query, under `path`: {"results": [{path, lines, text, score, meta}], "error": …}."""
        try:
            prefix = path if path.endswith("/") else path + "/"
            found = self._indexed_store().search(self.passages_namespace, query=self.query_prefix + query,
                                      limit=limit if path == "/" else limit * 4)
        except Exception as exc:
            return {"results": [], "error": f"search is unavailable ({exc})"}
        hits = [i for i in found if path == "/" or i.value["path"] == path or i.value["path"].startswith(prefix)]
        return {"error": None, "results": [{"path": i.value["path"], "lines": i.value["lines"],
                                            "text": self._unprefixed(i.value["text"]), "score": i.score,
                                            "meta": i.value.get("meta") or {}}
                                           for i in hits[:limit]]}

    def _unprefixed(self, text):
        return text[len(self.passage_prefix):] if self.passage_prefix and text.startswith(self.passage_prefix) else text

