"""HarnessBackend: one CompositeBackend, checked once in front of the routing.

Each operation checks every path it names against the mount it routes to, checks a write's size, then calls
`CompositeBackend`, which routes to the stock backend for that prefix. Refusals
come back as the operation's result with `error` set. Exceptions from the backends themselves (a store
that is down) propagate, so LangGraph's retry policy and error handlers see them.

The tensor operations (`tensor_*`) go to a mount whose backend is a tensor store (`TensorBackend`), checked like a
read, or like a write for `tensor_create`, `tensor_write` and `tensor_set_attributes`, with paths as the model sees them.

Deep Agents' `execute` tool calls the default sandbox directly (`_resolve_capture` and `execute_with_offload` in its
filesystem middleware), so what a command may do is the sandbox's own (`AgentSandbox`).
"""

from deepagents.backends import CompositeBackend, StateBackend
from deepagents.backends.composite import _route_for_path
from deepagents.backends.protocol import (
    DeleteResult, EditResult, FileDownloadResponse, FileInfo, FileUploadResponse,
    GlobResult, GrepResult, LsResult, ReadResult, WriteResult,
)

_CHANGES = {"write", "edit", "upload", "delete"}
# The tensor store's operations (`TensorBackend.tensor_<name>`): reads, and the changes a writable store takes.
TENSOR_READS = ("catalog", "info", "keys", "view", "calculate", "read", "stats", "slate", "histogram", "joint", "query", "thresholds",
                "compare", "check")
TENSOR_CHANGES = ("create", "write", "set_attributes")
# Deep Agents' own offloads under `artifacts_root`: they exist because something was too big to keep in context.
_OFFLOADS = ("large_tool_results", "conversation_history", "blobs")


class Refused(Exception):
    pass


def _size(text):
    return len(text.encode()) if isinstance(text, str) else None


class _StateBackend(StateBackend):
    """Deep Agents' state backend, where a graph without the `files` channel (a rubric grader's) lists and searches
    nothing rather than failing. It is still a `StateBackend`: Deep Agents gives an agent's graph its `files` channel
    only when the backend is one (`deepagents.middleware.filesystem._uses_state_backend`)."""

    @staticmethod
    def _tolerant(call, empty, *args, **kwargs):
        try:
            return call(*args, **kwargs)
        except KeyError as exc:
            if exc.args != ("files",):
                raise
            return empty()

    @staticmethod
    async def _atolerant(call, empty, *args, **kwargs):
        try:
            return await call(*args, **kwargs)
        except KeyError as exc:
            if exc.args != ("files",):
                raise
            return empty()

    def ls(self, *args, **kwargs):
        return self._tolerant(super().ls, LsResult, *args, **kwargs)

    async def als(self, *args, **kwargs):
        return await self._atolerant(super().als, LsResult, *args, **kwargs)

    def grep(self, *args, **kwargs):
        return self._tolerant(super().grep, GrepResult, *args, **kwargs)

    async def agrep(self, *args, **kwargs):
        return await self._atolerant(super().agrep, GrepResult, *args, **kwargs)

    def glob(self, *args, **kwargs):
        return self._tolerant(super().glob, GlobResult, *args, **kwargs)

    async def aglob(self, *args, **kwargs):
        return await self._atolerant(super().aglob, GlobResult, *args, **kwargs)


class HarnessBackend(CompositeBackend):
    def __init__(self, mounts, *, max_file_bytes=128 * 1024, artifacts_root="/"):
        self.mounts, self.max_file_bytes = mounts, max_file_bytes
        default = mounts.default.backend
        if type(default) is StateBackend:   # Deep Agents' own, which keeps nothing of its own to carry over
            default = _StateBackend()
        super().__init__(default=default, routes=mounts.routes(), artifacts_root=artifacts_root)

    def _policy(self, op, path, size=None):
        if not isinstance(path, str) or not path.startswith("/") or len(path) > 512 or "\x00" in path or "\\" in path:
            raise Refused(f"{path!r} is not an absolute path of at most 512 characters")
        if any(part in {".", ".."} for part in path.split("/")):
            raise Refused(f"{path!r} has a . or .. segment")
        _, _, prefix = _route_for_path(default=self.default, sorted_routes=self.sorted_routes, path=path)
        mount, where = self.mounts.mount(prefix), prefix or "the default mount"
        if op in _CHANGES and not mount.writable:
            raise Refused(f"{where} is read-only")
        if op == "delete" and not mount.deletable:
            raise Refused(f"files under {where} can't be deleted")
        if size is not None and size > self.max_file_bytes and not self._offload(path):
            raise Refused(f"{path} would be {size} bytes; files are limited to {self.max_file_bytes}")

    def _offload(self, path):
        """A path Deep Agents offloads to itself: a tool result too large for context, the conversation history
        summarization moves out, or a binary block. The size limit is for what the model writes; refusing these
        would keep the large result in context, or lose the history."""
        root = self.artifacts_root.rstrip("/")
        return path.startswith(tuple(f"{root}/{name}/" for name in _OFFLOADS))

    def _refusal(self, op, paths=(), size=None):
        try:
            for path in paths:
                self._policy(op, path, size)
        except Refused as exc:
            return str(exc)

    def _split(self, op, items, sized):
        """Per-file policy for batch calls: (refusals by index, the items allowed through)."""
        refused, allowed = {}, []
        for index, item in enumerate(items):
            path = item[0] if sized else item
            try:
                self._policy(op, path, len(item[1]) if sized else None)
                allowed.append(item)
            except Refused as exc:
                refused[index] = (path, str(exc))
        return refused, allowed

    @staticmethod
    def _merge(count, refused, done, response):
        done, out = iter(done), []
        for index in range(count):
            out.append(response(path=refused[index][0], error=refused[index][1]) if index in refused else next(done))
        return out

    def ls(self, path):
        refused = self._refusal("ls", [path])
        return LsResult(error=refused) if refused else self._with_mounts(path, super().ls(path))

    async def als(self, path):
        refused = self._refusal("ls", [path])
        return LsResult(error=refused) if refused else self._with_mounts(path, await super().als(path))

    def _with_mounts(self, path, result):
        """A directory with mounts beneath it lists them, as `/` lists every mount: `/library/` shows each library."""
        base = path if path.endswith("/") else path + "/"
        if base == "/":
            return result
        below = sorted({base + prefix[len(base):].split("/", 1)[0] + "/" for prefix in self.mounts.mounts
                        if prefix.startswith(base) and prefix != base})
        if not below:
            return result
        entries = [] if result.error else list(result.entries or [])
        listed = {entry.get("path") for entry in entries}
        entries += [FileInfo(path=p, is_dir=True, size=0, modified_at="") for p in below if p not in listed]
        return LsResult(entries=sorted(entries, key=lambda entry: entry.get("path", "")))

    def read(self, file_path, offset=0, limit=2000):
        refused = self._refusal("read", [file_path])
        return ReadResult(error=refused) if refused else super().read(file_path, offset, limit)

    async def aread(self, file_path, offset=0, limit=2000):
        refused = self._refusal("read", [file_path])
        return ReadResult(error=refused) if refused else await super().aread(file_path, offset, limit)

    def write(self, file_path, content):
        refused = self._refusal("write", [file_path], _size(content))
        return WriteResult(error=refused) if refused else super().write(file_path, content)

    async def awrite(self, file_path, content):
        refused = self._refusal("write", [file_path], _size(content))
        return WriteResult(error=refused) if refused else await super().awrite(file_path, content)

    def edit(self, file_path, old_string, new_string, replace_all=False):
        refused = self._refusal("edit", [file_path], _size(new_string))
        return EditResult(error=refused) if refused else super().edit(file_path, old_string, new_string, replace_all)

    async def aedit(self, file_path, old_string, new_string, replace_all=False):
        refused = self._refusal("edit", [file_path], _size(new_string))
        return EditResult(error=refused) if refused else await super().aedit(file_path, old_string, new_string,
                                                                            replace_all)

    def delete(self, file_path):
        refused = self._refusal("delete", [file_path])
        return DeleteResult(error=refused) if refused else super().delete(file_path)

    async def adelete(self, file_path):
        refused = self._refusal("delete", [file_path])
        return DeleteResult(error=refused) if refused else await super().adelete(file_path)

    def grep(self, pattern, path=None, glob=None, *, max_count=None):
        refused = self._refusal("grep", [path] if path is not None else [])
        return GrepResult(error=refused) if refused else super().grep(pattern, path, glob, max_count=max_count)

    async def agrep(self, pattern, path=None, glob=None, *, max_count=None):
        refused = self._refusal("grep", [path] if path is not None else [])
        return GrepResult(error=refused) if refused else await super().agrep(pattern, path, glob, max_count=max_count)

    def glob(self, pattern, path=None):
        refused = self._refusal("glob", [path] if path is not None else [])
        return GlobResult(error=refused) if refused else super().glob(pattern, path)

    async def aglob(self, pattern, path=None):
        refused = self._refusal("glob", [path] if path is not None else [])
        return GlobResult(error=refused) if refused else await super().aglob(pattern, path)

    def upload_files(self, files):
        refused, allowed = self._split("upload", files, sized=True)
        return self._merge(len(files), refused, super().upload_files(allowed) if allowed else [], FileUploadResponse)

    async def aupload_files(self, files):
        refused, allowed = self._split("upload", files, sized=True)
        done = await super().aupload_files(allowed) if allowed else []
        return self._merge(len(files), refused, done, FileUploadResponse)

    def download_files(self, paths):
        refused, allowed = self._split("download", paths, sized=False)
        return self._merge(len(paths), refused, super().download_files(allowed) if allowed else [],
                           FileDownloadResponse)

    async def adownload_files(self, paths):
        refused, allowed = self._split("download", paths, sized=False)
        done = await super().adownload_files(allowed) if allowed else []
        return self._merge(len(paths), refused, done, FileDownloadResponse)

    def search(self, query, path=None, limit=8):
        """Passages nearest `query` on the mounts that can search by meaning (`VectorBackend`), checked like a
        read: {"results": [{path, lines, text, score}], "error": …}, best first, paths as the model sees them."""
        refused = self._refusal("search", [path] if path is not None else [])
        if refused:
            return {"results": [], "error": refused}
        if path is None:
            targets = [(prefix, m.backend, "/") for prefix, m in [(None, self.mounts.default), *self.mounts.mounts.items()]]
        else:
            backend, inner, prefix = _route_for_path(default=self.default, sorted_routes=self.sorted_routes, path=path)
            targets = [(prefix, backend, inner)]
        targets = [t for t in targets if callable(getattr(t[1], "search", None))]
        if not targets:
            return {"results": [], "error": f"{path or 'nothing here'} can't be searched by meaning"}
        results, errors = [], []
        for prefix, backend, inner in targets:
            found = backend.search(query, inner, limit)
            errors += [found["error"]] if found["error"] else []
            results += [dict(r, path=(prefix or "/").rstrip("/") + r["path"]) for r in found["results"]]
        results.sort(key=lambda r: -(r["score"] if r["score"] is not None else float("-inf")))
        return {"results": results[:limit], "error": "; ".join(errors) if errors and not results else None}

    # ---- tensors ----

    def tensor_mounts(self):
        """The prefixes whose backend is a tensor store, and whether each takes changes."""
        return {prefix: mount.writable for prefix, mount in self.mounts.mounts.items()
                if callable(getattr(mount.backend, "tensor_info", None))}

    def _tensor(self, op, path, *others, **arguments):
        """`op` on the tensor store `path` routes to, checked like a read (or a write, for a change): the backend's
        own result, {"error": …} on a refusal, with its paths as the model sees them. `others` are more arrays in the
        same store (`tensor_compare`). Without a path, the first tensor mount."""
        if path is None:
            mounts = self.tensor_mounts()
            if not mounts:
                return {"error": "no tensor store is mounted"}
            path = next(iter(mounts))
        refused = self._refusal("write" if op in TENSOR_CHANGES else "read", [path, *others])
        if refused:
            return {"error": refused}
        backend, inner, prefix = _route_for_path(default=self.default, sorted_routes=self.sorted_routes, path=path)
        method = getattr(backend, f"tensor_{op}", None)
        if not callable(method):
            return {"error": f"{prefix or path} is not a tensor store"}
        moved = []
        for other in others:
            same, within, _ = _route_for_path(default=self.default, sorted_routes=self.sorted_routes, path=other)
            if same is not backend:
                return {"error": f"{path} and {other} are not in the same tensor store"}
            moved.append(within)
        result = dict(method(inner, *moved, **arguments))
        seen = (prefix or "/").rstrip("/")
        for name in ("path", "other"):
            if isinstance(result.get(name), str) and result[name].startswith("/"):
                result[name] = seen + result[name]
        for source in result.get("sources", []):
            if isinstance(source.get("path"), str) and source["path"].startswith("/"):
                source["path"] = seen + source["path"]
        return result

    def tensor_catalog(self, path=None):
        """What the tensor store holds: its games and their current runs, its families, its populations."""
        return self._tensor("catalog", path)

    def tensor_info(self, path):
        """An array's shape, type, dimension names, domain, chunks, fill and attributes; a group's children."""
        return self._tensor("info", path)

    def tensor_keys(self, path, match=None, limit=100):
        """The labels along a keyed axis (a population's columns, with each measure's label and player), filtered."""
        return self._tensor("keys", path, match=match, limit=limit)

    def tensor_view(self, path, index=None, select=None):
        """Describe a metadata-only tensor view, preserving the source and allocating no tensor data buffer."""
        return self._tensor("view", path, index=index, select=select)

    def tensor_calculate(self, request, mode="plan"):
        """Plan or execute a typed calculation. Both source paths are checked like reads; runtime reserve is mandatory."""
        request = dict(request)
        path, other = request.pop("path", None), request.pop("other", None)
        if path is None:
            return {"error": "A calculation requires its source path"}
        others = (other,) if other is not None else ()
        return self._tensor("calculate", path, *others, request=request, mode=mode)

    def tensor_read(self, path, index=None, select=None, max_cells=None):
        """Values, through an index transform in TensorStore's syntax (`t[d['path'][0:8]]`) and a selection by key."""
        return self._tensor("read", path, index=index, select=select, max_cells=max_cells)

    def tensor_stats(self, path, index=None, select=None, over=None, quantiles=(0.05, 0.25, 0.5, 0.75, 0.95)):
        """Count, missing, mean, sd, min, max and quantiles of a view, over all of it or along named dimensions."""
        return self._tensor("stats", path, index=index, select=select, over=over, quantiles=quantiles)

    def tensor_slate(self, store=None, game_ids=None, week_prefix=None):
        """Final-checkpoint totals summaries for games in one tensor store, sorted by mean."""
        return self._tensor("slate", store, game_ids=game_ids, week_prefix=week_prefix)

    def tensor_histogram(self, path, key=None, index=None, bins=20, where=None, value_range=None):
        """A population column's distribution (`key`, filtered by `where`), or a view's (`index`)."""
        return self._tensor("histogram", path, key=key, index=index, bins=bins, where=where, value_range=value_range)

    def tensor_joint(self, path, x, y, bins=10, where=None):
        """Two population columns' joint distribution, and their correlation."""
        return self._tensor("joint", path, x=x, y=y, bins=bins, where=where)

    def tensor_query(self, path, where, given=None):
        """Count paths meeting `where`; with `given`, report the intersection and P(where | given)."""
        return self._tensor("query", path, where=where, given=given)

    def tensor_thresholds(self, path, key, lines, where=None):
        """Over, under and push at each line of a population column."""
        return self._tensor("thresholds", path, key=key, lines=lines, where=where)

    def tensor_compare(self, path, other, index=None):
        """Two arrays of one shape in the same store: how many cells agree, the mean and largest differences."""
        return self._tensor("compare", path, other, index=index)

    def tensor_check(self, path):
        """A group's or an array's integrity: every array opens, the path axes agree with the header."""
        return self._tensor("check", path)

    def tensor_create(self, path, shape, dtype, labels=None, chunk=None, fill=None, attributes=None):
        """A new array in a writable store."""
        return self._tensor("create", path, shape=shape, dtype=dtype, labels=labels, chunk=chunk, fill=fill,
                            attributes=attributes)

    def tensor_write(self, path, values, index=None):
        """Values into an array of a writable store, at an index transform."""
        return self._tensor("write", path, values=values, index=index)

    def tensor_set_attributes(self, path, attributes, replace=False):
        """An array's or a group's attributes in a writable store, merged (or replaced)."""
        return self._tensor("set_attributes", path, attributes=attributes, replace=replace)
