"""TensorBackend: a TensorStore as files and as tensors, for agents. The `/tensors/` mount.

A custom backend on LangChain's contract (failures come back in the result, never as exceptions), over a store of
zarr v3 arrays on any key-value store TensorStore opens (https://google.github.io/tensorstore/): a directory
(`file:///…/`), an HTTP server (`http://…/zarr/`, read-only), S3, or memory. In the ML workspace it is the tensor store
quantmodel's `src/tensors` writes and serves (`tensorstore-<env>.ml`): every game's retained population as the site
publishes it (`population/<gameId>/`), every run of its full population and the live engine's inputs
(`games/<gameId>/…`), the engine's other tensors (`families/<FAMILY>/<name>/`), and the profiles (`profiles/`).

**As files**, an agent browses it with `ls`, `read_file`, `glob` and `grep`: groups and arrays are directories, their
`zarr.json` says what they are (shape, type, dimension names, attributes), and `catalog.json` and the profiles are JSON.
Chunks are binary and stay out of listings; tensors are read with the methods below. A store the key-value store can't
list (HTTP) is listed from its `index.json`, every key but the chunks (quantmodel's migration writes it).

**As tensors**, through `HarnessBackend.tensor_*` (fenced and checked like a read; the writes like a write):

| Method | What |
|---|---|
| `tensor_catalog()` | what the store holds: the games and their current runs, the families, the populations |
| `tensor_info(path)` | an array's shape, type, dimension names, domain, chunks, fill and attributes; a group's attributes and children |
| `tensor_keys(path, match)` | the labels along an array's keyed axis (a population's column keys, with each measure's label and each player's name), filtered |
| `tensor_view(path, index, select)` | describe a logical permutation/slice/overlay without reading chunks, materializing values or changing the source |
| `tensor_calculate(request, mode)` | metadata-only allocation plan or a freshly admitted read-only CPU calculation with an enforced reserve/cap |
| `tensor_read(path, index, select)` | values, through an index transform in TensorStore's own syntax and a selection by key |
| `tensor_stats(path, index, select, over)` | count, missing, mean, sd, min, max and quantiles, over everything or along named dimensions |
| `tensor_slate(game_ids, week_prefix)` | final-checkpoint totals summaries by game, ranked by mean |
| `tensor_histogram(path, key or index, bins, where)` | a distribution |
| `tensor_joint(path, x, y, bins, where)` | two columns' joint distribution |
| `tensor_query(path, where, given)` | where-only count and share; conditional joint count (`count` remains the joint count) and share given `given` |
| `tensor_thresholds(path, key, lines, where)` | over, under and push at each line |
| `tensor_compare(path, other, index)` | two arrays of one shape side by side: equal cells, mean and largest differences |
| `tensor_check(path)` | a group's or an array's integrity: every array opens, its path axis has the group's length |
| `tensor_create`, `tensor_write`, `tensor_set_attributes` | a new array, values into one, its attributes (writable stores only) |

**Index transforms** are written as TensorStore writes them, over `t` (the array) and `d` (`tensorstore.d`): `t[0:8, 3]`,
`t[d['path'][0:100]]`, `t[d['team'][0]][d['slot'][0:3]]`, `t.oindex[[0, 2], :]`, `t[d['path'].stride[2]]`,
`t[d['column'].translate_to[0]]`, `t.T`. They are parsed, never evaluated: only those names, subscripts with numbers,
labels, slices, lists, `...` and `newaxis`, and the index-transform operations TensorStore has (`label`, `translate_to`,
`translate_by`, `translate_backward_by`, `transpose`, `stride`, `diagonal`, `mark_bounds_implicit`, `oindex`, `vindex`,
`T`). `select` picks along a keyed axis by name (`{"column": ["MONEYLINE:H", "TOTAL:G"]}`) before the index applies.

Reads are bounded: a read returns at most `max_cells` values (the model's context), and a statistic reads at most
`max_scan_cells`. A missing value (the array's `missing` attribute: the population's type minimum) is reported as null
and never counted.

Numeric operations also use live memory admission: physical chunks, working/output buffers and a conservative
margin must fit current host/cgroup headroom above the operator reserve. A plan is advisory; execution rechecks
under a container-wide reservation. Unknown estimates/resources fail closed. Models cannot change the floor/cap.
"""

import ast
import hashlib
import inspect
import json
import math
import re
import time

import numpy as np
from deepagents.backends.protocol import (
    BackendProtocol, DeleteResult, EditResult, FileDownloadResponse, FileUploadResponse, GlobResult, GrepResult,
    LsResult, ReadResult, WriteResult,
)
from deepagents.backends.utils import (
    _glob_search_files, grep_matches_from_files, perform_string_replacement, slice_read_response,
)
from .tensor_memory import AllocationDenied, MemoryGuard, MIB

INDEX_KEY, CATALOG_KEY = "index.json", "catalog.json"
OPERATIONS = {"label", "translate_to", "translate_by", "translate_backward_by", "transpose", "stride", "diagonal",
              "mark_bounds_implicit", "oindex", "vindex", "T"}
CLAUSE = re.compile(r"^\s*(?P<key>\S.*?)\s*(?P<op>>=|<=|==|!=|>|<)\s*(?P<value>-?\d+(?:\.\d+)?)\s*$")
COMPARE = {">": np.greater, ">=": np.greater_equal, "<": np.less, "<=": np.less_equal, "==": np.equal,
           "!=": np.not_equal}
MAX_EXPRESSION, MAX_LIST, MAX_GREP_FILES, MAX_SLATE_GAMES, LISTING_SECONDS = 600, 4096, 2000, 256, 30.0
README = """# The tensor store

zarr v3 arrays, read with TensorStore. Browse it as files; read the tensors with the tensor tools.

- `catalog.json`: what the store holds. The tensor tools' `tensor_catalog` reads it.
- `population/<gameId>/`: a game's population as the site publishes it: `columns16` and `columns32` [column, path]
  (their `keys` attribute names each row), `margins` and `totals` [path, checkpoint]; the group's `population`
  attribute is the header (each measure's label, each player's name).
- `games/<gameId>/`: every run of the game's full population (`populations/<sha>/`: `q` [path, team, checkpoint],
  `box` [path, team, slot, stat], `long`, `dbox` [path, team, dslot, stat], the slots' ids), the live engine's
  inputs (`live_inputs/<tag>/`), and which of each is current (the group's `currentPopulation`, `currentLiveInputs`).
- `families/<FAMILY>/<name>/`: the engine's other tensors (niches, the game stack, the game-script hypervolume, …).
- `profiles/`: the profiles, JSON.

A directory with a `zarr.json` is a group or an array; read the `zarr.json` for its shape, type and attributes.
Chunks are binary: read values with `tensor_read`, summaries with `tensor_stats` or `tensor_slate`, a population's
paths with `tensor_query` and `tensor_thresholds`.

Use `tensor_view` to plan shape/rank/axis changes from the actual domain without allocating a tensor payload.
Views allocate small metadata/index descriptors, and opening a store reads metadata. Numeric read/summary/query
tools materialize bounded buffers; they are not allocation-free alternatives to views.
Use `tensor_calculate` to plan and safely execute supported numeric work. Legacy numeric tools apply the same
resource gate. Routine safe requests need no extra model call; Super reviews complex plans without waiving it.
"""


class Refusal(ValueError):
    """What the model is told when an operation can't be done; it never escapes the backend."""


def _ts():
    import tensorstore
    return tensorstore


# ---- index transforms ----

def apply_index(array, expression):
    """`array` through an index transform written in TensorStore's syntax over `t` and `d` (see the module's doc). The
    expression is parsed and checked node by node, never evaluated."""
    text = (expression or "").strip()
    if not text:
        return array
    if len(text) > MAX_EXPRESSION:
        raise Refusal(f"an index is at most {MAX_EXPRESSION} characters")
    if text[0] in "[.":
        text = "t" + text
    elif not text.startswith("t"):
        text = f"t[{text}]"
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise Refusal(f"{expression!r} is not an index transform ({exc.msg})") from None
    result = _node(tree.body, array)
    if not hasattr(result, "domain"):
        raise Refusal(f"{expression!r} is a dimension expression; apply it to the array: t[{expression}]")
    return result


def _node(node, array):
    ts = _ts()
    if isinstance(node, ast.Name):
        if node.id == "t":
            return array
        if node.id == "d":
            return ts.d
        raise Refusal(f"an index names only t (the array) and d (dimensions), not {node.id!r}")
    if isinstance(node, ast.Attribute):
        if node.attr not in OPERATIONS:
            raise Refusal(f"{node.attr!r} is not an index-transform operation ({', '.join(sorted(OPERATIONS))})")
        return getattr(_node(node.value, array), node.attr)
    if isinstance(node, ast.Subscript):
        base = _node(node.value, array)
        try:
            return base[_key(node.slice, array)]
        except (IndexError, ValueError, TypeError) as exc:
            raise Refusal(f"the index doesn't apply: {exc}") from None
    raise Refusal(f"{type(node).__name__} is not allowed in an index")


def _key(node, array):
    if isinstance(node, ast.Constant):
        if node.value is Ellipsis or node.value is None or isinstance(node.value, (bool, int, float, str)):
            return node.value
        raise Refusal(f"{node.value!r} is not an index")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) \
            and isinstance(node.operand.value, (int, float)):
        return -node.operand.value
    if isinstance(node, ast.Name) and node.id in {"newaxis", "None"}:
        return None
    if isinstance(node, ast.Slice):
        return slice(*(None if part is None else _key(part, array) for part in (node.lower, node.upper, node.step)))
    if isinstance(node, (ast.Tuple, ast.List)):
        if len(node.elts) > MAX_LIST:
            raise Refusal(f"a list in an index has at most {MAX_LIST} items")
        items = [_key(e, array) for e in node.elts]
        return tuple(items) if isinstance(node, ast.Tuple) else items
    if isinstance(node, (ast.Subscript, ast.Attribute, ast.Name)):
        return _node(node, array)          # a dimension expression inside the brackets: t[d['path'][0:8]]
    raise Refusal(f"{type(node).__name__} is not allowed in an index")


# ---- values ----

def _plain(values, missing=None):
    """Numbers as JSON: floats rounded to 6 significant digits, NaN and the missing value as null."""
    array = np.asarray(values)
    if array.dtype.kind == "b":
        return array.tolist()
    out = array.astype(np.float64) if array.dtype.kind == "f" else array.astype(np.int64)
    flat = out.ravel().tolist()
    for i, v in enumerate(flat):
        if (missing is not None and v == missing) or (isinstance(v, float) and not math.isfinite(v)):
            flat[i] = None
        elif isinstance(v, float):
            flat[i] = float(f"{v:.6g}")
    return np.asarray(flat, dtype=object).reshape(array.shape).tolist() if array.ndim else flat[0]


def _number(value):
    return None if value is None or not math.isfinite(value) else float(f"{value:.6g}")


def _summary(values, quantiles):
    if values.size == 0:
        return {"count": 0}
    v = values.astype(np.float64)
    return {"count": int(v.size), "mean": _number(v.mean()), "sd": _number(v.std()), "min": _number(v.min()),
            "max": _number(v.max()),
            "quantiles": {str(q): _number(float(np.quantile(v, q))) for q in quantiles}}


def _domain(array):
    d = array.domain
    return {"labels": list(d.labels), "inclusive_min": list(d.inclusive_min), "shape": list(d.shape)}


class TensorBackend(BackendProtocol):
    def __init__(self, kvstore, *, writable=False, max_cells=4096, max_scan_cells=1 << 25, context=None, memory_guard=None):
        """`kvstore`: where the store is, as TensorStore opens it: a URL (`file:///home/…/tensorstore/`,
        `http://tensorstore-lab.ml.svc.cluster.local:8080/zarr/`, `memory://`) or a kvstore spec. `writable`: whether
        agents may change it (an HTTP store never is). `max_cells`: the most values a read returns; `max_scan_cells`:
        the most a statistic reads."""
        if isinstance(kvstore, str):
            kvstore = kvstore if kvstore.endswith("/") else kvstore + "/"
        elif isinstance(kvstore, dict):
            kvstore = {**kvstore, "path": (kvstore.get("path") or "").rstrip("/") + "/" if kvstore.get("path") else ""}
        self.kvstore, self.writable = kvstore, writable
        self.max_cells, self.max_scan_cells, self._context = max_cells, max_scan_cells, context
        self._listing, self._listed_at = None, 0.0
        self.memory_guard = memory_guard or MemoryGuard()

    # ---- the key-value store ----

    def _spec(self, key=""):
        key = key.strip("/")
        if isinstance(self.kvstore, str):
            return self.kvstore + key + ("/" if key else "")
        return {**self.kvstore, "path": self.kvstore.get("path", "") + key + ("/" if key else "")}

    def _kv(self):
        return _ts().KvStore.open(self.kvstore, context=self._ctx()).result()

    def _ctx(self):
        if self._context is None:
            self._context = _ts().Context({"cache_pool": {"total_bytes_limit": 0}, "data_copy_concurrency": {"limit": 1}})
        return self._context

    def _get(self, key):
        found = self._kv().read(key.strip("/")).result()
        return found.value if found.state == "value" else None

    def _json(self, key):
        raw = self._get(key)
        return None if raw is None else json.loads(raw)

    def _keys(self):
        """Every key but the chunks, from the store's own listing, or from its index.json where it can't list."""
        if self._listing is not None and time.monotonic() - self._listed_at < LISTING_SECONDS:
            return self._listing
        try:
            keys = [k.decode() if isinstance(k, bytes) else k for k in self._kv().list().result()]
            keys = [k for k in keys if not _chunk(k)]
        except Exception:
            index = self._json(INDEX_KEY) or {}
            keys = list(index.get("keys") or [])
        self._listing, self._listed_at = sorted(set(keys)), time.monotonic()
        return self._listing

    def _changed(self):
        self._listing = None

    # ---- arrays and groups ----

    def _open(self, path):
        key = path.strip("/")
        node = self._json(f"{key}/zarr.json")
        if node is None:
            raise Refusal(f"{path} is not an array or a group in the store")
        if node.get("node_type") != "array":
            raise Refusal(f"{path} is a group; name one of its arrays (tensor_info lists them)")
        try:
            return _ts().open({"driver": "zarr3", "kvstore": self._spec(key)}, context=self._ctx(), open=True,
                              read=True, write=self.writable).result(), node
        except Exception as exc:
            raise Refusal(f"{path} doesn't open: {exc}") from None

    def _children(self, path):
        prefix = path.strip("/") + "/" if path.strip("/") else ""
        names = set()
        for key in self._keys():
            if key.startswith(prefix):
                rest = key[len(prefix):]
                if "/" in rest:
                    names.add(rest.split("/", 1)[0])
        return sorted(names)

    @staticmethod
    def _missing(node):
        return (node.get("attributes") or {}).get("missing")

    def _keyed(self, node):
        """The labels along an array's first axis, when it carries them (a population's column keys)."""
        keys = (node.get("attributes") or {}).get("keys")
        return keys if isinstance(keys, list) else None

    def _selected(self, array, node, select):
        if select is None:
            return array
        if isinstance(select, list):
            if not select:
                return array
            if "column" not in array.domain.labels or not self._keyed(node):
                raise Refusal('a list select requires a keyed "column" axis; use {"<dimension>": ["<key>", …]}')
            select = {"column": select}
        if not isinstance(select, dict):
            raise Refusal('select must be {"<dimension>": ["<key>", …]} or a list of keys for a keyed "column" axis')
        if not select:
            return array
        keys, labels = self._keyed(node), list(array.domain.labels)
        for label, wanted in select.items():
            if label not in labels:
                raise Refusal(f"{label!r} is not one of the array's dimensions ({labels})")
            if labels.index(label) != 0 or keys is None:
                raise Refusal(f"{label!r} carries no keys to select by; index it by position")
            wanted = [wanted] if isinstance(wanted, str) else list(wanted)
            unknown = [w for w in wanted if w not in keys]
            if unknown:
                raise Refusal(f"not in {label!r}: {unknown[:5]} (tensor_keys lists them)")
            position = labels.index(label)
            array = array[_ts().d[label][[keys.index(w) for w in wanted]]]
            array = array[_ts().d[position].label[label]]     # an index array leaves its dimension unnamed
        return array

    def _population(self, path):
        """A population group's columns: (N, {key: (array name, row)}, header), from its column arrays' keys."""
        group = self._json(f"{path.strip('/')}/zarr.json")
        if group is None or group.get("node_type") != "group":
            raise Refusal(f"{path} is not a population group (population/<gameId>)")
        rows, n = {}, None
        for name in ("columns16", "columns32"):
            node = self._json(f"{path.strip('/')}/{name}/zarr.json")
            if node is None:
                continue
            for i, key in enumerate(self._keyed(node) or []):
                rows[key] = (name, i)
            n = node["shape"][1]
        if not rows:
            raise Refusal(f"{path} has no keyed columns (columns16, columns32)")
        return n, rows, (group.get("attributes") or {}).get("population") or {}

    def _column(self, path, rows, key, cache):
        if key not in rows:
            raise Refusal(f"{key!r} is not a column of {path} (tensor_keys finds keys)")
        if key not in cache:
            name, row = rows[key]
            array, node = self._open(f"{path.strip('/')}/{name}")
            values = np.asarray(self._payload(array[row, :], node))
            missing = self._missing(node)
            cache[key] = (values, values != missing if missing is not None else np.ones(values.shape, bool))
        return cache[key]

    def _mask(self, path, rows, clauses, cache, n):
        keep = np.ones(n, bool)
        for clause in clauses or ():
            key, op, value = _clause(clause)
            values, present = self._column(path, rows, key, cache)
            keep &= present & COMPARE[op](values, value)
        return keep

    def _guarded(self, method, *args, **kwargs):
        try:
            if method.__name__ in {"_read", "_stats", "_histogram", "_joint", "_query", "_thresholds", "_compare"}:
                parameters = inspect.signature(method).bind(*args, **kwargs).arguments
                plan = self._allocation_plan(method.__name__[1:], dict(parameters))
                with self.memory_guard.reserve(plan["estimated_peak_bytes"]) as decision:
                    result = method(*args, **kwargs)
                return {**result, "allocation": {**decision, "plan_id": plan["plan_id"], "rubric": plan["rubric"]}}
            return method(*args, **kwargs)
        except AllocationDenied as exc:
            return {"error": str(exc), "allocation": exc.decision}
        except Refusal as exc:
            return {"error": str(exc)}
        except (ValueError, IndexError) as exc:
            path = args[0] if args else kwargs.get("path")
            error = next((line.strip() for line in str(exc).splitlines() if line.strip()), type(exc).__name__)
            result = {"error": error}
            if path:
                try:
                    node = self._json(f"{str(path).strip('/')}/zarr.json")
                except Exception:
                    node = None
                if node and node.get("node_type") == "array":
                    shape, labels = node.get("shape"), node.get("dimension_names")
                    details = []
                    if shape is not None:
                        result["shape"] = shape
                        details.append(f"shape {shape}")
                    if labels is not None:
                        result["labels"] = labels
                        details.append(f"dimensions {labels}")
                    if details:
                        result["error"] += f" (array {'; '.join(details)})"
            return result

    def _projection(self, path, view, node):
        dtype = view.dtype.numpy_dtype
        if dtype.kind not in "biuf" or not dtype.itemsize:
            raise Refusal("Allocation estimate requires a fixed-size numeric dtype")
        cells = math.prod(map(int, view.shape))
        if cells < 0 or cells > self.max_scan_cells:
            raise Refusal(f"that is {cells} values; a statistic reads at most {self.max_scan_cells}")
        shape = node.get("shape", [])
        chunk = ((node.get("chunk_grid") or {}).get("configuration") or {}).get("chunk_shape")
        if not isinstance(chunk, list) or len(chunk) != len(shape) or any(not isinstance(c, int) or c <= 0 for c in chunk):
            raise Refusal("Physical chunk layout is unknown; allocation cannot be admitted")
        if any(c.get("name") not in {"bytes", "transpose", "zstd", "gzip", "blosc", "crc32c"} for c in node.get("codecs", [])):
            raise Refusal("Codec allocation is not covered by the estimator; use existing summaries")
        stored_chunks = math.prod(math.ceil(int(s) / c) for s, c in zip(shape, chunk))
        # An arbitrary sparse index may touch one full chunk per selected cell.
        # Include padded chunks and encoded/decoded scratch, not just the slice.
        chunk_bytes = min(stored_chunks, cells) * math.prod(chunk) * dtype.itemsize
        return {"path": path, "metadata_sha256": hashlib.sha256(json.dumps(node, sort_keys=True).encode()).hexdigest(),
                "shape": list(view.shape), "labels": list(view.domain.labels), "dtype": str(dtype), "cells": cells,
                "raw_bytes": cells * dtype.itemsize, "chunk_scratch_bytes": 2 * chunk_bytes,
                "workspace_bytes": cells * 128}

    def _peak(self, sources):
        # Masks, float64 casts, retained column caches, quantile/correlation work,
        # Python/JSON values and codec overhead are included conservatively.
        return (16 * MIB + sum(s["raw_bytes"] + s["chunk_scratch_bytes"] + s["workspace_bytes"] for s in sources)) * self.memory_guard.policy.safety_factor

    def _payload(self, view, node):
        source = self._projection("", view, node)
        self.memory_guard.require(self._peak([source]))
        values = view.read().result()
        self.memory_guard.checkpoint(remaining=0)
        return values

    def _allocation_plan(self, operation, parameters):
        p, sources = dict(parameters), []
        path = p["path"]
        if operation in {"read", "stats", "compare"} or operation == "histogram" and not p.get("key"):
            if operation == "histogram" and p.get("where"):
                raise Refusal("where filters a population's paths; give key= with it")
            for source_path in ([path, p["other"]] if operation == "compare" else [path]):
                array, node = self._open(source_path)
                view = apply_index(self._selected(array, node, p.get("select")), p.get("index"))
                source = self._projection(source_path, view, node)
                if operation == "read" and source["cells"] > min(int(p.get("max_cells") or self.max_cells), 50_000):
                    raise Refusal(f"that is {source['cells']} values; a read returns at most {min(int(p.get('max_cells') or self.max_cells), 50_000)}. Index a smaller view")
                if operation == "stats" and p.get("over"):
                    over = [p["over"]] if isinstance(p["over"], str) else p["over"]
                    if any(axis not in source["labels"] for axis in over):
                        raise Refusal("over names dimensions not present in the view")
                    if math.prod(s for s, label in zip(source["shape"], source["labels"]) if label not in over) > 512:
                        raise Refusal("Keep at most 512 summaries; reduce over more dimensions")
                sources.append(source)
            if operation == "compare" and sources[0]["shape"] != sources[1]["shape"]:
                raise Refusal(f"the shapes differ: {sources[0]['shape']} and {sources[1]['shape']}")
        else:
            n, rows, _ = self._population(path)
            if n > self.max_scan_cells:
                raise Refusal(f"that is {n} paths; a calculation reads at most {self.max_scan_cells}")
            clauses = [*(p.get("where") or []), *(p.get("given") or [])]
            if len(clauses) > 128:
                raise Refusal("A calculation accepts at most 128 condition/outcome clauses")
            keys = {_clause(clause)[0] for clause in clauses}
            keys.update(p[k] for k in ("key", "x", "y") if p.get(k))
            for key in sorted(keys):
                if key not in rows:
                    raise Refusal(f"{key!r} is not a column of {path} (tensor_keys finds keys)")
                name, row = rows[key]
                source_path = f"{path.rstrip('/')}/{name}"
                array, node = self._open(source_path)
                if list(array.domain.labels) != ["column", "path"] or int(array.shape[1]) != n:
                    raise Refusal("Population columns have inconsistent path alignment")
                sources.append(self._projection(source_path, array[row, :], node))
            # Even an empty clause set allocates masks; never give it a zero estimate.
            if not sources:
                sources.append({"path": path, "cells": n, "raw_bytes": 0, "chunk_scratch_bytes": 0, "workspace_bytes": n * 128})
        identity = json.dumps({"operation": operation, "parameters": p, "sources": sources}, sort_keys=True, default=str)
        estimate = self._peak(sources)
        return {"object": "TensorAllocationPlanV1", "path": path, "operation": operation,
                "plan_id": hashlib.sha256(identity.encode()).hexdigest(), "sources": sources,
                "estimated_peak_bytes": estimate, "assumptions": ["CPU only; no GPU kernel is executed", "Physical chunk scratch, masks, copies, reductions and output included", "Estimate has 2x margin; unknown layouts/codecs are refused"],
                "decision": self.memory_guard.assess(estimate), "rubric": {
                    "known_operation": True, "bounded_projection": True, "source_preserved": True,
                    "read_only_mount": not self.writable,
                    "known_layout_and_dtype": True, "fresh_resources_required_at_run": True}}

    def tensor_calculate(self, path, other=None, *, request, mode="plan"):
        return self._guarded(self._calculate, path, other, request, mode)

    def _calculate(self, path, other, request, mode):
        operation = request.get("operation")
        if operation not in {"read", "stats", "histogram", "joint", "query", "thresholds", "compare"} or mode not in {"plan", "run"}:
            raise Refusal("Unknown typed calculation operation or mode")
        if self.writable:
            raise Refusal("Typed report calculations require a read-only tensor mount")
        method = getattr(self, f"_{operation}")
        parameters = {k: v for k, v in request.items() if k != "operation"}
        parameters["path"] = path
        if operation == "compare":
            parameters["other"] = other
        signature = inspect.signature(method)
        if set(parameters) - set(signature.parameters):
            raise Refusal("Calculation has arguments not supported by this operation")
        # Internal method signatures deliberately have no defaults. Use the
        # public operation's defaults, then verify the exact bound arguments.
        public = inspect.signature(getattr(self, f"tensor_{operation}"))
        bound = public.bind(**parameters)
        bound.apply_defaults()
        parameters = dict(bound.arguments)
        plan = self._allocation_plan(operation, parameters)
        if mode == "plan":
            return {"error": None, **plan}
        return self._guarded(method, **parameters)  # Always replan/reserve; no reusable approval token.

    # ---- the tensor methods (HarnessBackend.tensor_*) ----

    def tensor_catalog(self, path="/"):
        return self._guarded(self._catalog)

    def _catalog(self):
        catalog = self._json(CATALOG_KEY)
        if catalog is None:
            return {"error": None, "catalog": None, "children": self._children("/"), "currentWeek": None,
                    "currentSlate": []}
        population_games = [population["gameId"] for population in catalog.get("populations", [])]
        explicit_week = catalog.get("currentWeek")
        if isinstance(explicit_week, str) and re.fullmatch(r"\d{4}_\d{2}", explicit_week):
            current_week = explicit_week
        elif "currentWeek" in catalog:
            current_week = None
        else:
            current_week = max((match.group(1) for game in population_games if isinstance(game, str)
                                if (match := re.match(r"^(\d{4}_\d{2})_", game))), default=None)
        current_slate = [game for game in population_games
                         if current_week is not None and isinstance(game, str) and game.startswith(f"{current_week}_")]
        games = {g: {k: v for k, v in e.items() if k in ("currentPopulation", "currentLiveInputs")}
                 | {"populations": len(e.get("populations", [])), "live_inputs": len(e.get("live_inputs", []))}
                 for g, e in (catalog.get("games") or {}).items()}
        families = {f: [t["name"] for t in tensors] for f, tensors in (catalog.get("families") or {}).items()}
        return {"error": None, "writtenAt": catalog.get("writtenAt"),
                "populations": population_games, "currentWeek": current_week, "currentSlate": current_slate,
                "games": games, "families": families, "profiles": catalog.get("profiles"),
                "layout": catalog.get("layout")}

    def tensor_slate(self, path="/", game_ids=None, week_prefix=None):
        """Final-checkpoint totals summaries for explicit games or a week prefix, ranked by mean."""
        return self._guarded(self._slate, game_ids, week_prefix)

    def _slate(self, game_ids, week_prefix):
        if (game_ids is None) == (week_prefix is None):
            raise Refusal("give either game_ids or week_prefix")
        errors = []
        if game_ids is not None:
            if not isinstance(game_ids, list) or not game_ids or len(game_ids) > MAX_SLATE_GAMES:
                raise Refusal(f"game_ids is a non-empty list of at most {MAX_SLATE_GAMES} IDs")
            valid_ids = []
            seen = set()
            for game_id in game_ids:
                if (not isinstance(game_id, str) or not game_id or len(game_id) > 128
                        or game_id in {".", ".."} or "/" in game_id or "\\" in game_id or "\x00" in game_id):
                    errors.append({"gameId": str(game_id)[:128], "error": "invalid game ID"})
                elif game_id not in seen:
                    valid_ids.append(game_id)
                    seen.add(game_id)
            game_ids = valid_ids
        else:
            if (not isinstance(week_prefix, str) or not week_prefix or len(week_prefix) > 128
                    or "/" in week_prefix or "\\" in week_prefix or "\x00" in week_prefix):
                raise Refusal("week_prefix is a non-empty game ID prefix of at most 128 characters")
            try:
                catalog = self._json(CATALOG_KEY)
            except json.JSONDecodeError:
                raise Refusal("catalog.json is invalid") from None
            if not isinstance(catalog, dict) or not isinstance(catalog.get("populations"), list):
                raise Refusal("catalog.json has no population game list")
            game_ids = sorted({population.get("gameId") for population in catalog["populations"]
                               if isinstance(population, dict) and isinstance(population.get("gameId"), str)
                               and population["gameId"].startswith(week_prefix)})
            if len(game_ids) > MAX_SLATE_GAMES:
                raise Refusal(f"week_prefix matches more than {MAX_SLATE_GAMES} games")
        games, scanned = [], 0
        for game_id in game_ids:
            path = f"population/{game_id}/totals"
            try:
                population = self._json(f"population/{game_id}/zarr.json")
                if not isinstance(population, dict) or population.get("node_type") != "group":
                    raise Refusal(f"population/{game_id} is not a population group")
                array, node = self._open(path)
                labels = list(array.domain.labels or ())
                if labels != ["path", "checkpoint"] or array.domain.shape[1] == 0:
                    raise Refusal(f"{path} must have [path, checkpoint] dimensions")
                count = int(array.domain.shape[0])
                if scanned + count > self.max_scan_cells:
                    raise Refusal(f"slate summary reads at most {self.max_scan_cells} values")
                final = array[_ts().d["checkpoint"][array.domain["checkpoint"].inclusive_max]]
                projection = self._projection(path, final, node)
                with self.memory_guard.reserve(self._peak([projection])):
                    values = np.asarray(self._payload(final, node)).reshape(-1)
                    scanned += count
                    if values.dtype.kind not in "iuf":
                        raise Refusal(f"{path} must contain numeric totals")
                    missing = self._missing(node)
                    present = values != missing if missing is not None else np.ones(values.shape, bool)
                    if values.dtype.kind == "f":
                        present &= np.isfinite(values)
                    values = values[present].astype(np.float64)
                    games.append({"gameId": game_id, "count": int(values.size),
                                  "mean": _number(float(values.mean())) if values.size else None,
                                  "median": _number(float(np.median(values))) if values.size else None,
                                  "p05": _number(float(np.quantile(values, 0.05))) if values.size else None,
                                  "p95": _number(float(np.quantile(values, 0.95))) if values.size else None})
            except (Refusal, AllocationDenied, json.JSONDecodeError) as exc:
                errors.append({"gameId": game_id, "error": str(exc) or "invalid population data"})
        games.sort(key=lambda row: (row["mean"] is None, -(row["mean"] or 0)))
        return {"error": None if games else (errors[0]["error"] if errors else "no games match"),
                "games": games, "errors": errors}

    def tensor_info(self, path):
        return self._guarded(self._info, path)

    def _info(self, path):
        key = path.strip("/")
        node = self._json(f"{key}/zarr.json")
        if node is None:
            raise Refusal(f"{path} is not an array or a group in the store")
        attributes = dict(node.get("attributes") or {})
        if isinstance(attributes.get("keys"), list):
            keys = attributes.pop("keys")
            attributes["keys"] = {"count": len(keys), "first": keys[:20]}
        if isinstance(attributes.get("population"), dict):
            header = attributes.pop("population")
            attributes["population"] = {k: v for k, v in header.items() if k not in ("measures", "identities")}
            attributes["population"]["measures"] = len(header.get("measures") or [])
            attributes["population"]["identities"] = len(header.get("identities") or {})
        if node.get("node_type") == "group":
            return {"error": None, "path": path, "kind": "group", "attributes": attributes,
                    "children": self._children(path)}
        array, _ = self._open(path)
        layout = array.chunk_layout
        return {"error": None, "path": path, "kind": "array", "dtype": str(array.dtype.numpy_dtype),
                **_domain(array), "chunk": list(layout.read_chunk.shape or ()),
                "fill_value": _plain(array.fill_value) if array.fill_value is not None else None,
                "codecs": [c.get("name") for c in node.get("codecs", [])], "attributes": attributes}

    def tensor_keys(self, path, match=None, limit=100):
        return self._guarded(self._keys_of, path, match, limit)

    def _keys_of(self, path, match, limit):
        key = path.strip("/")
        node = self._json(f"{key}/zarr.json")
        if node is None:
            raise Refusal(f"{path} is not an array or a group in the store")
        header, keys = {}, []
        if node.get("node_type") == "group":
            _, rows, header = self._population(path)
            keys = list(rows)
        else:
            keys = self._keyed(node) or []
            if not keys:
                raise Refusal(f"{path} has no keyed axis")
        labels = {m.get("key"): m.get("label") for m in header.get("measures") or [] if isinstance(m, dict)}
        names = header.get("identities") or {}
        rows = []
        for k in keys:
            species, _, entity = k.partition(":")
            who = names.get(entity) or {}
            row = {"key": k, "label": labels.get(k), "player": who.get("name"), "team": who.get("team")}
            rows.append({f: v for f, v in row.items() if v is not None})
        if match:
            words = [w.lower() for w in str(match).split()]
            rows = [r for r in rows if all(w in " ".join(map(str, r.values())).lower() for w in words)]
        return {"error": None, "path": path, "count": len(rows), "keys": rows[:max(1, min(int(limit), 500))]}

    def tensor_view(self, path, index=None, select=None):
        """Describe a lazy index transform. Never read or write tensor payloads."""
        return self._guarded(self._view, path, index, select)

    def _view(self, path, index, select):
        selections = select.values() if isinstance(select, dict) else [select or []]
        if sum(1 if isinstance(s, str) else len(s) for s in selections) > MAX_LIST:
            raise Refusal(f"a view selects at most {MAX_LIST} keys; use slices for large domains")
        array, node = self._open(path)
        view = apply_index(self._selected(array, node, select), index)
        # Return only the coordinate transform, never a driver/KV spec that may
        # contain private endpoints or credentials. No .read(), NumPy or writes.
        transform = view.spec().to_json().get("transform")
        return {"error": None, "path": path, "kind": "view", "dtype": str(view.dtype.numpy_dtype),
                "source_domain": _domain(array), **_domain(view), "transform": transform,
                "index": index or "", "select": select, "materialized": False, "source_unchanged": True,
                "memory": {"tensor_payload_buffers": 0, "metadata_only": True,
                           "note": "Opening reads metadata; view/index descriptors use small memory. Numeric reads and reductions allocate buffers."}}

    def tensor_read(self, path, index=None, select=None, max_cells=None):
        return self._guarded(self._read, path, index, select, max_cells)

    def _read(self, path, index, select, max_cells):
        array, node = self._open(path)
        view = apply_index(self._selected(array, node, select), index)
        cells = math.prod(map(int, view.shape))
        bound = min(int(max_cells or self.max_cells), 50_000)
        if cells > bound:
            raise Refusal(f"that is {cells} values; a read returns at most {bound}. Index a smaller part "
                          f"(t[d['path'][0:100]]), or summarise it with tensor_stats")
        return {"error": None, "path": path, "index": index, "dtype": str(view.dtype.numpy_dtype), **_domain(view),
                "values": _plain(self._payload(view, node), self._missing(node))}

    def _scan(self, view, node):
        cells = math.prod(map(int, view.shape))
        if cells > self.max_scan_cells:
            raise Refusal(f"that is {cells} values; a statistic reads at most {self.max_scan_cells}")
        values = np.asarray(self._payload(view, node))
        missing = self._missing(node)
        present = values != missing if missing is not None else np.ones(values.shape, bool)
        if values.dtype.kind == "f":
            present &= np.isfinite(values)
        return values, present

    def tensor_stats(self, path, index=None, select=None, over=None, quantiles=(0.05, 0.25, 0.5, 0.75, 0.95)):
        return self._guarded(self._stats, path, index, select, over, quantiles)

    def _stats(self, path, index, select, over, quantiles):
        array, node = self._open(path)
        view = apply_index(self._selected(array, node, select), index)
        values, present = self._scan(view, node)
        labels = list(view.domain.labels)
        quantiles = [float(q) for q in quantiles][:9]
        if not over:
            out = _summary(values[present], quantiles)
            return {"error": None, "path": path, "index": index, **_domain(view),
                    "missing": int(values.size - present.sum()), **out}
        over = [over] if isinstance(over, str) else list(over)
        unknown = [o for o in over if o not in labels]
        if unknown:
            raise Refusal(f"not dimensions of the view: {unknown} (it has {labels})")
        kept = [i for i, label in enumerate(labels) if label not in over]
        moved = np.moveaxis(values, kept, list(range(len(kept))))
        mask = np.moveaxis(present, kept, list(range(len(kept))))
        groups = int(np.prod([values.shape[i] for i in kept], dtype=np.int64)) if kept else 1
        if groups > 512:
            raise Refusal(f"that is {groups} summaries; keep at most 512 (reduce over more dimensions)")
        flat_v = moved.reshape(groups, -1)
        flat_m = mask.reshape(groups, -1)
        origins = [view.domain.inclusive_min[i] for i in kept]
        shape = [values.shape[i] for i in kept]
        rows = []
        for g in range(groups):
            at = np.unravel_index(g, shape) if shape else ()
            rows.append({"at": {labels[k]: int(origins[j] + at[j]) for j, k in enumerate(kept)},
                         **_summary(flat_v[g][flat_m[g]], quantiles)})
        return {"error": None, "path": path, "index": index, "over": over, "summaries": rows}

    def tensor_histogram(self, path, key=None, index=None, bins=20, where=None, value_range=None):
        return self._guarded(self._histogram, path, key, index, bins, where, value_range)

    def _histogram(self, path, key, index, bins, where, value_range):
        bins = max(1, min(int(bins), 200))
        if key is not None:
            n, rows, _ = self._population(path)
            cache = {}
            values, present = self._column(path, rows, key, cache)
            keep = present & self._mask(path, rows, where, cache, n)
            values = values[keep]
        else:
            if where:
                raise Refusal("where filters a population's paths; give key= with it")
            array, node = self._open(path)
            values, present = self._scan(apply_index(array, index), node)
            values = values[present]
        if values.size == 0:
            return {"error": None, "path": path, "count": 0, "counts": [], "edges": []}
        counts, edges = np.histogram(values.astype(np.float64), bins=bins, range=value_range)
        return {"error": None, "path": path, "key": key, "count": int(values.size), "counts": counts.tolist(),
                "edges": [_number(e) for e in edges], **_summary(values, (0.5,))}

    def tensor_joint(self, path, x, y, bins=10, where=None):
        return self._guarded(self._joint, path, x, y, bins, where)

    def _joint(self, path, x, y, bins, where):
        bins = max(1, min(int(bins), 50))
        n, rows, _ = self._population(path)
        cache = {}
        xv, xp = self._column(path, rows, x, cache)
        yv, yp = self._column(path, rows, y, cache)
        keep = xp & yp & self._mask(path, rows, where, cache, n)
        counts, xe, ye = np.histogram2d(xv[keep].astype(np.float64), yv[keep].astype(np.float64), bins=bins)
        return {"error": None, "path": path, "x": x, "y": y, "count": int(keep.sum()),
                "counts": counts.astype(int).tolist(), "x_edges": [_number(e) for e in xe],
                "y_edges": [_number(e) for e in ye],
                "correlation": _number(float(np.corrcoef(xv[keep], yv[keep])[0, 1])) if keep.sum() > 2 else None}

    def tensor_query(self, path, where, given=None):
        return self._guarded(self._query, path, where, given)

    def _query(self, path, where, given):
        if not where:
            raise Refusal("where is a list of clauses, such as \"MONEYLINE:H > 0\"")
        n, rows, _ = self._population(path)
        cache = {}
        base = self._mask(path, rows, given, cache, n)
        where_mask = self._mask(path, rows, where, cache, n)
        hit = base & where_mask
        joint_count = int(hit.sum())
        out = {"error": None, "path": path, "paths": int(n), "where": list(where),
               "where_count": int(where_mask.sum()), "count": joint_count, "share": _number(joint_count / n)}
        if given:
            given_count = int(base.sum())
            share_given = _number(joint_count / given_count) if given_count else None
            reading = (f"Of the {given_count} paths meeting given, {joint_count} also meet where "
                       f"({share_given:.1%})." if share_given is not None else
                       "No paths meet given, so the conditional share is unavailable.")
            out |= {"given": list(given), "given_count": given_count, "joint_count": joint_count,
                    "share_given": share_given, "reading": reading}
        return out

    def tensor_thresholds(self, path, key, lines, where=None):
        return self._guarded(self._thresholds, path, key, lines, where)

    def _thresholds(self, path, key, lines, where):
        n, rows, _ = self._population(path)
        cache = {}
        values, present = self._column(path, rows, key, cache)
        keep = present & self._mask(path, rows, where, cache, n)
        v, total = values[keep], int(keep.sum())
        out = []
        for line in list(lines)[:50]:
            line = float(line)
            over, under = int((v > line).sum()), int((v < line).sum())
            out.append({"line": line, "over": over, "under": under, "push": total - over - under,
                        "over_share": _number(over / total) if total else None})
        return {"error": None, "path": path, "key": key, "count": total, "missing": int((~present).sum()),
                "lines": out}

    def tensor_compare(self, path, other, index=None):
        return self._guarded(self._compare, path, other, index)

    def _compare(self, path, other, index):
        a, node = self._open(path)
        b, bnode = self._open(other)
        va, pa = self._scan(apply_index(a, index), node)
        vb, pb = self._scan(apply_index(b, index), bnode)
        if va.shape != vb.shape:
            raise Refusal(f"the shapes differ: {list(va.shape)} and {list(vb.shape)}")
        both = pa & pb
        diff = vb[both].astype(np.float64) - va[both].astype(np.float64)
        return {"error": None, "path": path, "other": other, "index": index, "cells": int(va.size),
                "compared": int(both.sum()), "equal": int((diff == 0).sum()),
                "mean_difference": _number(diff.mean()) if diff.size else None,
                "largest_difference": _number(np.abs(diff).max()) if diff.size else None}

    def tensor_check(self, path):
        return self._guarded(self._check, path)

    def _check(self, path):
        key = path.strip("/")
        node = self._json(f"{key}/zarr.json")
        if node is None:
            raise Refusal(f"{path} is not an array or a group in the store")
        arrays = ([path] if node.get("node_type") == "array"
                  else [f"/{key}/{c}" for c in self._children(path)
                        if (self._json(f"{key}/{c}/zarr.json") or {}).get("node_type") == "array"])
        problems, lengths = [], {}
        for each in arrays:
            try:
                array, _ = self._open(each)
                labels = list(array.domain.labels)
                if "path" in labels:
                    lengths[each] = int(array.shape[labels.index("path")])
            except Refusal as exc:
                problems.append(str(exc))
        if len(set(lengths.values())) > 1:
            problems.append(f"the path axes disagree: {lengths}")
        population = ((node.get("attributes") or {}).get("population") or {}).get("N")
        if population is not None and any(n != population for n in lengths.values()):
            problems.append(f"the header says N={population}; the arrays have {sorted(set(lengths.values()))}")
        return {"error": None, "path": path, "arrays": len(arrays), "ok": not problems, "problems": problems}

    # ---- changes (a writable store) ----

    def _writable(self):
        if not self.writable:
            raise Refusal("this tensor store is read-only")

    def tensor_create(self, path, shape, dtype, labels=None, chunk=None, fill=None, attributes=None):
        return self._guarded(self._create, path, shape, dtype, labels, chunk, fill, attributes)

    def _create(self, path, shape, dtype, labels, chunk, fill, attributes):
        self._writable()
        if self._json(f"{path.strip('/')}/zarr.json") is not None:
            raise Refusal(f"{path} exists; write to it, or create another")
        shape = [int(s) for s in shape]
        labels = list(labels) if labels else [f"dim{i}" for i in range(len(shape))]
        if len(labels) != len(shape):
            raise Refusal("labels name every dimension")
        metadata = {"shape": shape, "data_type": str(np.dtype(dtype)),
                    "chunk_grid": {"name": "regular", "configuration": {"chunk_shape": list(chunk or shape)}},
                    "codecs": [{"name": "bytes", "configuration": {"endian": "little"}},
                               {"name": "zstd", "configuration": {"level": 5}}],
                    "dimension_names": labels, "attributes": attributes or {}}
        if fill is not None:
            metadata["fill_value"] = fill
        _ts().open({"driver": "zarr3", "kvstore": self._spec(path), "metadata": metadata}, context=self._ctx(),
                   create=True).result()
        self._changed()
        return {"error": None, "path": path, "shape": shape, "labels": labels}

    def tensor_write(self, path, values, index=None):
        return self._guarded(self._write_values, path, values, index)

    def _write_values(self, path, values, index):
        self._writable()
        array, _ = self._open(path)
        view = apply_index(array, index)
        data = np.asarray(values, dtype=view.dtype.numpy_dtype)
        try:
            view.write(data).result()
        except Exception as exc:
            raise Refusal(f"the values don't fit {list(view.shape)}: {exc}") from None
        return {"error": None, "path": path, "index": index, "written": int(data.size)}

    def tensor_set_attributes(self, path, attributes, replace=False):
        return self._guarded(self._set_attributes, path, attributes, replace)

    def _set_attributes(self, path, attributes, replace):
        self._writable()
        key = f"{path.strip('/')}/zarr.json"
        node = self._json(key)
        if node is None:
            raise Refusal(f"{path} is not an array or a group in the store")
        if not isinstance(attributes, dict):
            raise Refusal("attributes is an object")
        node["attributes"] = dict(attributes) if replace else {**(node.get("attributes") or {}), **attributes}
        self._kv().write(key, json.dumps(node).encode()).result()
        return {"error": None, "path": path, "attributes": sorted(node["attributes"])}

    # ---- as files ----

    def _files(self, path):
        """The text files under `path` (every key but chunks), with the README at the top."""
        prefix = path.strip("/")
        found = {"/README.md": {"content": "", "encoding": "utf-8"}} if not prefix else {}
        for key in self._keys():
            if not prefix or key == prefix or key.startswith(prefix + "/"):
                found["/" + key] = {"content": "", "encoding": "utf-8"}
        return found

    def ls(self, path):
        try:
            prefix = path.strip("/")
            files, dirs = set(), set()
            for key in self._keys():
                if prefix and not key.startswith(prefix + "/"):
                    continue
                rest = key[len(prefix) + 1:] if prefix else key
                head, sep, _ = rest.partition("/")
                (dirs if sep else files).add(head)
            if not prefix:
                files.add("README.md")
            if prefix and not files and not dirs:
                return LsResult(error=f"{path} is not a directory in the store")
            base = "/" + prefix + "/" if prefix else "/"
            return LsResult(entries=[{"path": base + d + "/", "is_dir": True} for d in sorted(dirs)]
                            + [{"path": base + f, "is_dir": False} for f in sorted(files)])
        except Exception as exc:
            return LsResult(error=f"the store can't be listed ({exc})")

    def read(self, file_path, offset=0, limit=2000):
        if file_path.strip("/") == "README.md":
            return slice_read_response({"content": README, "encoding": "utf-8"}, offset, limit)
        if _chunk(file_path):
            return ReadResult(error=f"{file_path} is a binary chunk; read its array's values with tensor_read")
        try:
            raw = self._get(file_path)
        except Exception as exc:
            return ReadResult(error=f"{file_path} can't be read ({exc})")
        if raw is None:
            if self._children(file_path):
                return ReadResult(error=f"{file_path} is a directory: ls it, or read its zarr.json")
            return ReadResult(error=f"{file_path} is not in the store")
        try:
            text = raw.decode()
        except UnicodeDecodeError:
            return ReadResult(error=f"{file_path} is binary; read tensors with tensor_read")
        return slice_read_response({"content": text, "encoding": "utf-8"}, offset, limit)

    def glob(self, pattern, path=None):
        try:
            found = _glob_search_files(self._files(path or "/"), pattern, path or "/")
        except Exception as exc:
            return GlobResult(error=str(exc))
        if found == "No files found":
            return GlobResult(matches=[])
        return GlobResult(matches=[{"path": p, "is_dir": False} for p in found.split("\n")])

    def grep(self, pattern, path=None, glob=None, *, max_count=None):
        keys = [p for p in self._files(path or "/") if p != "/README.md"]
        if len(keys) > MAX_GREP_FILES:
            return GrepResult(error=f"{len(keys)} files under {path or '/'}: grep searches at most {MAX_GREP_FILES}; "
                                    "name a narrower path")
        files = {}
        for key in keys:
            raw = self._get(key)
            try:
                files[key] = {"content": raw.decode() if raw is not None else "", "encoding": "utf-8"}
            except UnicodeDecodeError:
                continue
        if path in (None, "/"):
            files["/README.md"] = {"content": README, "encoding": "utf-8"}
        return grep_matches_from_files(files, pattern, path or "/", glob, max_count=max_count)

    def download_files(self, paths):
        out = []
        for p in paths:
            try:
                raw = self._get(p)
                out.append(FileDownloadResponse(path=p, content=raw) if raw is not None
                           else FileDownloadResponse(path=p, error="file_not_found"))
            except Exception as exc:
                out.append(FileDownloadResponse(path=p, error=str(exc)))
        return out

    def write(self, file_path, content):
        if not self.writable:
            return WriteResult(error="this tensor store is read-only")
        if self._get(file_path) is not None:
            return WriteResult(error=f"{file_path} exists; edit it instead")
        self._kv().write(file_path.strip("/"), content.encode()).result()
        self._changed()
        return WriteResult(path=file_path)

    def edit(self, file_path, old_string, new_string, replace_all=False):
        if not self.writable:
            return EditResult(error="this tensor store is read-only")
        raw = self._get(file_path)
        if raw is None:
            return EditResult(error=f"{file_path} is not in the store")
        replaced = perform_string_replacement(raw.decode(), old_string, new_string, replace_all)
        if isinstance(replaced, str):
            return EditResult(error=replaced)
        self._kv().write(file_path.strip("/"), replaced[0].encode()).result()
        return EditResult(path=file_path, occurrences=replaced[1])

    def upload_files(self, files):
        if not self.writable:
            return [FileUploadResponse(path=p, error="this tensor store is read-only") for p, _ in files]
        for p, body in files:
            self._kv().write(p.strip("/"), body).result()
        self._changed()
        return [FileUploadResponse(path=p) for p, _ in files]

    def delete(self, file_path):
        if not self.writable:
            return DeleteResult(error="this tensor store is read-only")
        self._kv().delete(file_path.strip("/")).result()
        self._changed()
        return DeleteResult(path=file_path)


def _chunk(key):
    """A zarr v3 chunk's key (`…/c/0/1`): binary, and never listed."""
    parts = key.strip("/").split("/")
    return "c" in parts[:-1] and all(p.isdigit() for p in parts[parts.index("c") + 1:])


def _clause(clause):
    if isinstance(clause, dict):
        key, op, value = clause.get("key"), clause.get("op"), clause.get("value")
    else:
        found = CLAUSE.match(str(clause))
        if not found:
            raise Refusal(f"{clause!r} is not a clause: KEY OP NUMBER, such as \"MONEYLINE:H > 0\"")
        key, op, value = found["key"], found["op"], found["value"]
    if op not in COMPARE:
        raise Refusal(f"{op!r} is not one of {sorted(COMPARE)}")
    try:
        return str(key), op, float(value)
    except (TypeError, ValueError):
        raise Refusal(f"{value!r} is not a number") from None

