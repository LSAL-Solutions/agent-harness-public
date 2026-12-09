"""Rankers for retrieve-first: how one mount's candidates are ordered before the budget admits from the top.

`RetrieveFirst` searches a mount (`find`: the best `per_mount` passages by cosine, best first), applies the agent's ranker,
and then `admit`s passages within the mount's budget. A ranker takes `(question, candidates)` and returns the candidates
reordered, best first; the budget, the block's format and everything after are the same whichever ranker ran, so an A/B
between rankers differs only in the order. The served agent (`metadata.retrieve_first_ranker`) and the in-process eval
(`scripts/run_evals.py --ranker`) call the same `rank`.

| Ranker | What it does | Needs |
|---|---|---|
| `cosine` | the order the search gave: today's behavior, and the default | nothing |
| `rerank` | a cross-encoder (`llama-nemotron-rerank-1b-v2` on vLLM) scores each passage against the question | `HARNESS_RERANK_URL` |
| `euler_frenet` | the evidence graph of the candidates ranked by Euler steps toward the question (`euler_frenet.py`) | `HARNESS_EMBED_URL` |

A ranker never fails a run: when `rerank` or `euler_frenet` cannot run (the model is down, a URL is unset, an answer is
malformed) `rank` logs a warning and keeps the cosine order. The in-process eval passes `strict=True` so an arm that fell back is
an error in that example and not a silent copy of the cosine arm.

# Euler-Frenet: the graph

The kernel (`rank_evidence`) scores each node by walking it toward the query in Euler steps, pulled by the edges around it, as
reward minus cost. This module builds the nodes and the edges from what the corpus has, and from nothing else: the passage's text
and place (`path`, `lines`), the search's order, and the facts the library loader keeps on each passage (`meta`: `title`, `project`,
`as_of`, and `superseded_by` on a passage in a `-archive` library). Every rule is deterministic and every weight below is a module
constant, to be tuned on a dev split and never on a held-out one. `SUPPORT_WEIGHT`, `LINEAGE_WEIGHT`, `NAMED_MAX`, `TITLE_MIN` and
`STALE_DAYS` were tuned on ask-trajectory@1's dev split (2026-12-08, retrieval metrics only; the held-out split was not read); the
others are unfitted defaults. On the dev questions' candidates a title match is no better than chance at naming a needed document
(a short title is a project's name, said in every passage), a link, a path or a file name is about three times better, and a
passage's `as_of` is its file's last commit, which says nothing about whether the file is out of date.

Coordinates. The passages' texts (with the embedding model's `passage_prefix`) and the question (with its `query_prefix`) are
embedded by the harness's embedding model, cut to the kernel's 4,096 dimensions, scaled to unit length and then by `SCALE`.
The scale is the declared space's: the kernel walks six steps of 0.25, so a candidate nearer the query than 1.5 overshoots it and
pays a curvature penalty that has nothing to do with relevance. At unit length that is every candidate with a cosine over about
-0.1, and the kernel's order is then not the cosine order even with no edges; at `SCALE` 16 only a cosine over 0.995 overshoots.
With no edges and no node weights the ranker therefore orders as cosine does. The price is that the edges' pull on the walk is
small (the field is relative to a scale the steps no longer cross); what the graph changes is its reward and cost terms below.

Nodes (one per candidate):

| Weight | From | Value, and what the loader gives today |
|---|---|---|
| `staleness` | the passage's `as_of` date against the newest `as_of` among the candidates (deterministic: no clock); a document whose `meta.superseded_by` is set is 1 | days behind the newest over `STALE_DAYS` (about twenty years: a file's last commit is not evidence it is out of date), at most 1; 0 when the date is unknown |
| `authority` | the mount: `HarnessSettings.ranker_authority[mount]` | default 1. Every candidate here is from one mount, so it moves all scores alike and never the order; it matters only to a caller that compares mounts |
| `duplicate` | the passage's text embeds within `DUPLICATE_ABOVE` (cosine 0.97) of a better-ranked candidate | true |
| `contradicted` | `meta["contradicted"] is True`, explicit metadata only | the loader writes none today, so no passage is |
| `correction` | the best passage of a document whose `meta["supersedes"]` names another candidate's document (or that another candidate's `meta["superseded_by"]` names) | the loader does not keep `supersedes` on a live passage (the superseded file moves to the archive, which retrieve-first never searches), so none today |
| `salience`, `cost` | not used: the corpus has no per-passage importance or cost beyond the budget `admit` applies | 0 |

Edges, each between candidate passages (a document-level relation is drawn between the documents' best-ranked candidate passages):

| Kind | Rule | Weight |
|---|---|---|
| `lineage` | two candidates of one document whose line ranges touch or are `LINEAGE_GAP` (2) lines apart (the passages' own spacing: a blank line between paragraphs), both directions | `LINEAGE_WEIGHT` |
| `supports` | a passage names another candidate's document: a markdown link to it (resolved from the passage's own folder), its library path, its file name (only when no other candidate document has it), or its title (20 or more characters, only when no other candidate document has it). From the naming passage to the named document's best passage; at most `NAMED_MAX` (2) documents per passage | `SUPPORT_WEIGHT` |
| `corrects` | explicit: a candidate's `meta["supersedes"]` or `meta["superseded_by"]` names another candidate's document (never in a live mount today: see `correction`). Implicit: two candidate documents of one project with the same title (case and spacing ignored) and different `as_of` dates; the newer corrects the older | `CORRECTS_WEIGHT` |
| `proximity` | each candidate to its two nearest other candidates by cosine, when the cosine is `PROXIMITY_MIN` (0.55) or more; the weight is the cosine | the cosine |

What the corpus does not have: a typed relation between documents beyond the links their authors wrote, a per-passage date (a
passage's `as_of` is its file's last commit, or modification time), any record that one passage contradicts another, and any
supersession in a live mount. So `supports` and `lineage` are the rules that fire on today's corpora; `corrects` fires only for
two live documents of one title, and `contradicted` and `correction` wait for metadata the loader does not yet write.

The order the kernel gives is kept whole, negative scores included: `admit` takes from the top.
"""

import ast
import hashlib
import inspect
import json
import logging
import math
import posixpath
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from agent_harness.errors import InvalidRequest
from agent_harness.retrieval.euler_frenet import EvidenceEdge, EvidenceNode, rank_evidence

log = logging.getLogger(__name__)

COSINE, RERANK, EULER_FRENET = "cosine", "rerank", "euler_frenet"
KEY = "retrieve_first_ranker"      # the agent record's metadata key that picks one

SCALE = 16.0                 # the declared space's scale: see the module docstring
MAX_DIMS = 4096              # the kernel's bound on a coordinate
MAX_NODES, MAX_EDGES = 128, 1024     # the kernel's bounds on a ranking
LINEAGE_WEIGHT = 0.02
LINEAGE_GAP = 2
SUPPORT_WEIGHT = 0.1
NAMED_MAX = 2
TITLE_MIN = 20
CORRECTS_WEIGHT = 0.3
PROXIMITY_NEIGHBOURS = 2
PROXIMITY_MIN = 0.55
DUPLICATE_ABOVE = 0.97
STALE_DAYS = 7300


# ---- the rerank client ----

def rerank_scores(url, model, question, texts, *, timeout=10, transport=None):
    """The cross-encoder's score for each of `texts` against `question`, by position (None where the server gave none).
    vLLM's rerank API (also Jina's and Cohere's): `POST {url}/rerank` with `{model, query, documents}` answers
    `{"results": [{"index": i, "relevance_score": s, ...}]}`, sorted best first; the order is not relied on here, each
    result's `index` is. Raises for a server that is down, a refusal, or an answer with no usable result."""
    import httpx

    if not url:
        raise LookupError("HARNESS_RERANK_URL is not set: the cross-encoder to rank with")
    with httpx.Client(timeout=timeout, transport=transport) as client:
        reply = client.post(f"{url.rstrip('/')}/rerank", json={"model": model, "query": question, "documents": list(texts)})
        reply.raise_for_status()
        results = reply.json().get("results")
    scores = [None] * len(texts)
    for result in results if isinstance(results, list) else ():
        if not isinstance(result, dict):
            continue
        index, score = result.get("index"), result.get("relevance_score", result.get("score"))
        if (type(index) is int and 0 <= index < len(texts) and scores[index] is None
                and isinstance(score, int | float) and not isinstance(score, bool) and math.isfinite(score)):
            scores[index] = float(score)
    if all(score is None for score in scores):
        raise ValueError("the rerank answer has no usable results")
    return scores


def cosine(question, candidates, **_):
    """The order the search gave."""
    return list(candidates)


def rerank(question, candidates, *, settings, transport=None, **_):
    """The candidates by the cross-encoder's score, best first; a candidate the server did not score follows the scored
    ones in the order the search gave."""
    scores = rerank_scores(settings.rerank_url, settings.rerank_model, question, [c["text"] for c in candidates],
                           timeout=settings.rerank_timeout_seconds, transport=transport)
    scored = sorted((i for i, s in enumerate(scores) if s is not None), key=lambda i: (-scores[i], i))
    return [candidates[i] for i in [*scored, *(i for i, s in enumerate(scores) if s is None)]]


# ---- coordinates ----

def embed_texts(embed, settings, question, texts):
    """`(question's vector, passages' vectors)` from the embedding model, each text with the model's own prompt: the query
    prefix before the question, the passage prefix before each passage. `embed` is a LangChain `Embeddings` or a function
    from a list of texts to their vectors."""
    asked = (settings.query_prefix or "") + question
    passages = [(settings.passage_prefix or "") + text for text in texts]
    if hasattr(embed, "embed_documents"):
        return embed.embed_query(asked), embed.embed_documents(passages)
    found = embed([asked, *passages])
    return found[0], found[1:]


def unit(vector):
    """`vector` cut to the kernel's dimensions and scaled to unit length, as Python floats; refuses what the kernel would
    (empty, not finite, no length)."""
    values = [float(v) for v in list(vector)[:MAX_DIMS]]
    length = math.sqrt(math.sumprod(values, values)) if values else 0.0
    if not values or not math.isfinite(length) or length < 1e-12:
        raise InvalidRequest("an embedding is empty, not finite or has no length")
    return [v / length for v in values]


def similarity(a, b):
    return max(-1.0, min(1.0, math.sumprod(a, b)))


# ---- the evidence graph ----

def _relative(path, mount):
    """A passage's document path inside its library: `/library/resume/harness/case.md` in `/library/resume/` is
    `/harness/case.md`."""
    if mount and path.startswith(mount):
        path = "/" + path[len(mount):]
    return path if path.startswith("/") else "/" + path


def _day(text):
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _titled(title):
    return " ".join(str(title).casefold().split()) if title else ""


def _paths(value):
    """A library path or a list of them (as the manifest's `supersedes` is), as absolute paths; anything else is none."""
    values = [value] if isinstance(value, str) else value if isinstance(value, list | tuple) else []
    return {"/" + v.strip("/") for v in values if isinstance(v, str) and v.strip("/")}


def _mentions(text, doc, unique_name, unique_title):
    """Whether `text` names the document: its library path (with or without the mount), its file name or its title."""
    patterns = [rf"(?<![\w.-]){re.escape(doc['path'])}(?![\w-])", rf"(?<![\w.-]){re.escape(doc['rel'])}(?![\w-])",
                rf"(?<![\w./-]){re.escape(doc['rel'].lstrip('/'))}(?![\w-])"]
    if unique_name and "." in doc["name"]:
        patterns.append(rf"(?<![\w./-]){re.escape(doc['name'])}(?![\w-])")
    if any(re.search(p, text) for p in patterns):
        return True
    folded = " ".join(text.casefold().split())
    return bool(unique_title and len(doc["title"]) >= TITLE_MIN and re.search(rf"(?<!\w){re.escape(doc['title'])}(?!\w)", folded))


LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def _linked(text, rel):
    """The library paths of the files the markdown links in `text` point to, resolved from the folder of `rel`, the
    passage's own document. External links and bare anchors point to none."""
    found = set()
    for target in LINK.findall(text):
        target = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
        if target and not SCHEME.match(target):
            found.add(posixpath.normpath(target if target.startswith("/") else posixpath.join(posixpath.dirname(rel), target)))
    return found


def evidence_graph(candidates, vectors, *, mount, space, authority=1.0, scale=SCALE):
    """`(nodes, edges)` for the kernel from one mount's candidates (best cosine first) and their unit vectors (`unit`). The
    nodes are keyed `c0000`, `c0001`, ... in the candidates' order, so the kernel's tie-break on the key is the cosine order.
    The rules and weights are in the module docstring."""
    n = len(candidates)
    ids = [f"c{i:04d}" for i in range(n)]
    metas = [c.get("meta") or {} for c in candidates]
    docs = {}
    for i, candidate in enumerate(candidates):
        path = candidate["path"]
        rel = _relative(path, mount)
        doc = docs.setdefault(path, {"path": path, "rel": rel, "name": posixpath.basename(rel), "indexes": [], "title": "",
                                     "as_of": None, "project": metas[i].get("project"), "supersedes": set(), "superseded_by": set()})
        doc["indexes"].append(i)
        doc["title"] = doc["title"] or _titled(metas[i].get("title"))
        doc["as_of"] = doc["as_of"] or _day(metas[i].get("as_of"))
        doc["supersedes"] |= _paths(metas[i].get("supersedes"))
        doc["superseded_by"] |= _paths(metas[i].get("superseded_by"))
    by_rel = {doc["rel"]: doc for doc in docs.values()}
    names = [doc["name"] for doc in docs.values()]
    titles = [doc["title"] for doc in docs.values() if doc["title"]]
    edges, seen = {"corrects": [], "supports": [], "lineage": [], "proximity": []}, set()

    def connect(kind, a, b, weight):
        if a != b and (kind, a, b) not in seen and 0 < weight <= 1:
            seen.add((kind, a, b))
            edges[kind].append(EvidenceEdge(ids[a], ids[b], kind, weight))

    # corrects: explicit supersession, then the same project's same title at another date
    correcting = set()
    for doc in docs.values():
        for rel in doc["supersedes"]:
            if rel in by_rel and by_rel[rel] is not doc:
                connect("corrects", doc["indexes"][0], by_rel[rel]["indexes"][0], CORRECTS_WEIGHT)
                correcting.add(doc["indexes"][0])
        for rel in doc["superseded_by"]:
            if rel in by_rel and by_rel[rel] is not doc:
                connect("corrects", by_rel[rel]["indexes"][0], doc["indexes"][0], CORRECTS_WEIGHT)
                correcting.add(by_rel[rel]["indexes"][0])
    for older in docs.values():
        for newer in docs.values():
            if (older["title"] and older["title"] == newer["title"] and older["project"] == newer["project"]
                    and older["as_of"] and newer["as_of"] and newer["as_of"] > older["as_of"]):
                connect("corrects", newer["indexes"][0], older["indexes"][0], CORRECTS_WEIGHT)

    # supports: a passage that names another candidate document
    for i, candidate in enumerate(candidates):
        own = docs[candidate["path"]]
        links = _linked(candidate["text"], own["rel"])
        named = [doc for doc in docs.values() if doc is not own and (
            doc["rel"] in links or _mentions(candidate["text"], doc, names.count(doc["name"]) == 1,
                                             titles.count(doc["title"]) == 1))]
        for doc in sorted(named, key=lambda d: d["indexes"][0])[:NAMED_MAX]:
            connect("supports", i, doc["indexes"][0], SUPPORT_WEIGHT)

    # lineage: passages of one document that follow each other
    for doc in docs.values():
        ordered = sorted(doc["indexes"], key=lambda i: tuple(candidates[i]["lines"]))
        for a, b in zip(ordered, ordered[1:], strict=False):
            if candidates[b]["lines"][0] - candidates[a]["lines"][1] <= LINEAGE_GAP:
                connect("lineage", a, b, LINEAGE_WEIGHT)
                connect("lineage", b, a, LINEAGE_WEIGHT)

    # proximity: each candidate to its nearest others
    closeness = [[similarity(vectors[i], vectors[j]) if i != j else -1.0 for j in range(n)] for i in range(n)]
    for i in range(n):
        for j in sorted(range(n), key=lambda j: (-closeness[i][j], j))[:PROXIMITY_NEIGHBOURS]:
            if closeness[i][j] >= PROXIMITY_MIN:
                connect("proximity", i, j, closeness[i][j])

    newest = max((d["as_of"] for d in docs.values() if d["as_of"]), default=None)
    nodes = {}
    for i, candidate in enumerate(candidates):
        doc = docs[candidate["path"]]
        stale = 1.0 if doc["superseded_by"] else (min(1.0, (newest - doc["as_of"]).days / STALE_DAYS) if newest and doc["as_of"] else 0.0)
        nodes[ids[i]] = EvidenceNode(
            tuple(scale * v for v in vectors[i]), space, authority=authority, staleness=stale,
            correction=i in correcting, duplicate=any(closeness[j][i] > DUPLICATE_ABOVE for j in range(i)),
            contradicted=metas[i].get("contradicted") is True)
    chosen = [edge for kind in ("corrects", "supports", "lineage", "proximity") for edge in edges[kind]][:MAX_EDGES]
    return nodes, chosen


def euler_frenet(question, candidates, *, settings, mount, embed=None, **_):
    """The candidates in the order the Euler-Frenet kernel gives their evidence graph, best first. The candidates beyond the
    kernel's 128 nodes, if there are any, follow in the order the search gave."""
    if len(candidates) < 2:
        return list(candidates)
    embed = embed if embed is not None else settings.embeddings()
    if embed is None:
        raise LookupError("HARNESS_EMBED_URL is not set: the embedding model that gives the candidates their coordinates")
    head, tail = list(candidates[:MAX_NODES]), list(candidates[MAX_NODES:])
    asked, found = embed_texts(embed, settings, question, [c["text"] for c in head])
    if len(found) != len(head):
        raise ValueError(f"the embedding model gave {len(found)} vectors for {len(head)} passages")
    vectors, query = [unit(v) for v in found], unit(asked)
    if any(len(v) != len(query) for v in vectors):
        raise ValueError("the embedding model gave vectors of different dimensions")
    space = f"{settings.embed_model}-{len(query)}d-x{SCALE:g}"
    nodes, edges = evidence_graph(head, vectors, mount=mount, space=space,
                                  authority=settings.ranker_authority.get(mount, 1.0))
    ranking = rank_evidence(nodes, edges, tuple(SCALE * v for v in query), space=space)
    order = {r["artifact_id"]: int(r["artifact_id"][1:]) for r in ranking}
    return [head[order[r["artifact_id"]]] for r in ranking] + tail


RANKERS = {COSINE: cosine, RERANK: rerank, EULER_FRENET: euler_frenet}
NAMES = tuple(RANKERS)


def check(name):
    """`name`, if it is a ranker; a ValueError that lists them otherwise."""
    if name not in RANKERS:
        raise ValueError(f"{name!r} is not a ranker: they are {', '.join(NAMES)}")
    return name


def rank(name, question, candidates, *, settings, mount, embed=None, transport=None, strict=False):
    """`candidates` (one mount's passages as `find` returns them, best cosine first) in the order ranker `name` gives, best
    first. `settings`: `settings.HarnessSettings` (the rerank server, the embedding prompts, the mounts' authority); `mount`:
    the library the candidates are from (`/library/resume/`); `embed`: the embedding model, when not `settings`'s;
    `transport`: httpx's, for the rerank client's tests. A ranker that fails (a server down, a URL unset) logs a warning and
    gives the cosine order, unless `strict`, which raises it: an eval would otherwise score a fallback as the ranker."""
    ranker = RANKERS[check(name)]
    if name == COSINE or len(candidates) < 2:
        return list(candidates)
    try:
        return ranker(question, candidates, settings=settings, mount=mount, embed=embed, transport=transport)
    except Exception as exc:
        if strict:
            raise
        log.warning("retrieve_first: the %s ranker failed for %s, keeping the cosine order (%s: %s)", name, mount,
                    type(exc).__name__, exc)
        return list(candidates)


# ---- the settings a study freezes ----

def candidate_pool():
    """How many passages one mount's search gives a ranker: `RetrieveFirst`'s `per_mount` default (24 when this was written),
    read from the middleware's source so the number is the code's and not a copy of it, and so it needs no LangChain."""
    source = Path(__file__).resolve().parents[1] / "middleware" / "retrieve_first.py"
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ClassDef) and node.name == "RetrieveFirst":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    args = item.args
                    names = [a.arg for a in [*args.posonlyargs, *args.args]]
                    defaults = dict(zip(names[len(names) - len(args.defaults):], args.defaults, strict=True))
                    default = defaults.get("per_mount")
                    if isinstance(default, ast.Constant) and type(default.value) is int:
                        return default.value
    raise LookupError("RetrieveFirst.__init__ has no integer `per_mount` default to read the candidate pool from")


def _numbers(module):
    """The module's tunables, found and not listed: every upper-case name that holds a number."""
    return {name: value for name, value in sorted(vars(module).items())
            if name.isupper() and isinstance(value, int | float) and not isinstance(value, bool)}


def settings_of(name, settings=None, *, pool=None, served=None):
    """What a ranker's result depends on, as a JSON-ready dict, for a study to freeze and check:

    - `cosine`: the candidate pool.
    - `rerank`: the cross-encoder's served name (`settings.rerank_model`; the default settings' when `settings` is None), what
      its endpoint reports for that model (`served`: vLLM's `/v1/models` entry, `{id, root, max_model_len}`, read by the caller:
      this module makes no request) and the pool.
    - `euler_frenet`: every number this module holds as an upper-case constant (the graph's weights and bounds: found by
      scanning the module, so a constant added later is in it), the kernel's own step count and size
      (`rank_evidence`'s defaults), a SHA-256 of the kernel's source file (its other numbers are in its body), and the pool.

    `pool` is the candidate pool (`candidate_pool()` when None). Nothing here changes a ranker: it reads the constants as
    they are when it is called. `served` goes into the settings of `rerank` as it is given (None when not read)."""
    check(name)
    found = {"ranker": name, "candidate_pool": candidate_pool() if pool is None else pool}
    if name == RERANK:
        if settings is None:
            from agent_harness.settings import HarnessSettings
            settings = HarnessSettings()
        found["rerank_model"] = settings.rerank_model
        found["served"] = served
    if name == EULER_FRENET:
        from agent_harness.retrieval import euler_frenet as kernel
        steps = {k: v.default for k, v in inspect.signature(kernel.rank_evidence).parameters.items()
                 if k in ("steps", "step_size")}
        found["constants"] = _numbers(sys.modules[__name__])
        found["kernel"] = {**steps, "source_sha256": hashlib.sha256(Path(kernel.__file__).read_bytes()).hexdigest()}
    return found


def settings_sha256(name, settings=None, *, pool=None, served=None):
    """The SHA-256 of `settings_of(...)` as canonical JSON (sorted keys, no spaces): the number a freeze records."""
    canonical = json.dumps(settings_of(name, settings, pool=pool, served=served), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                           allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
