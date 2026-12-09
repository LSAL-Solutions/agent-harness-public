"""The tensor tools (`harness.tensors`): what an agent uses to serve answers from a tensor store, and to develop and
maintain it, through `HarnessBackend.tensor_*` (fenced and checked like any file operation). The `tensors` skill says
how to use them; `backend/tensors.py` what each does.

| Tool | Effect | What |
|---|---|---|
| `tensor_catalog` | read | what the store holds: games and their current runs, families, populations |
| `tensor_info` | read | an array's shape, type, dimension names, chunks and attributes; a group's children |
| `tensor_keys` | read | a population's column keys, with each measure's label and each player's name, filtered by words |
| `tensor_view` | read | metadata-only logical permutations/overlays, preserving the source |
| `tensor_calculate` | read | typed allocation plan/run with live headroom, reserve/cap and enforced admission |
| `tensor_read` | read | values through an index transform (`t[d['path'][0:8]]`) and a selection by key |
| `tensor_stats` | read | a view's count, missing, mean, sd, min, max and quantiles, or along named dimensions |
| `tensor_slate` | read | final-checkpoint totals summaries for games, sorted by mean |
| `tensor_histogram` | read | a column's (or a view's) distribution |
| `tensor_joint` | read | two columns' joint distribution and correlation |
| `tensor_query` | read | the where-only count and, when conditional, the joint count (`count` remains joint) and share given `given` |
| `tensor_thresholds` | read | over, under and push at each line |
| `tensor_compare` | read | two arrays side by side (two runs of a game) |
| `tensor_check` | read | a group's or an array's integrity |
| `tensor_create`, `tensor_write`, `tensor_set_attributes` | edit | only where a store takes changes |

Each returns JSON: the operation's result, or `{"error": …}` the model can act on.
"""

import asyncio
import json
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from langchain.tools import tool


class TensorCalculation(BaseModel):
    """Known read-only CPU operation; operator resource limits cannot be changed here."""
    model_config = ConfigDict(extra="forbid")
    operation: Literal["read", "stats", "histogram", "joint", "query", "thresholds", "compare"]
    path: str = Field(min_length=1, max_length=1024)
    index: str | None = Field(default=None, max_length=600)
    select: dict[str, list[str]] | list[str] | None = None
    max_cells: int | None = Field(default=None, ge=1, le=50_000)
    over: list[str] | None = None
    quantiles: list[float] | None = Field(default=None, max_length=9)
    key: str | None = None
    x: str | None = None
    y: str | None = None
    where: list[str] | None = Field(default=None, max_length=128)
    given: list[str] | None = Field(default=None, max_length=128)
    bins: int | None = Field(default=None, ge=1, le=200)
    value_range: tuple[float, float] | None = None
    lines: list[float] | None = Field(default=None, min_length=1, max_length=50)
    other: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def operation_arguments(self):
        allowed = {"read": {"index", "select", "max_cells"}, "stats": {"index", "select", "over", "quantiles"},
                   "histogram": {"key", "index", "bins", "where", "value_range"}, "joint": {"x", "y", "bins", "where"},
                   "query": {"where", "given"}, "thresholds": {"key", "lines", "where"}, "compare": {"other", "index"}}
        supplied = {k for k, v in self.model_dump().items() if v is not None} - {"operation", "path"}
        if supplied - allowed[self.operation]:
            raise ValueError("Arguments do not apply to this operation")
        required = {"joint": {"x", "y"}, "query": {"where"}, "thresholds": {"key", "lines"}, "compare": {"other"}}
        if any(not getattr(self, k) for k in required.get(self.operation, ())):
            raise ValueError("Required calculation arguments are missing")
        if self.quantiles is not None and any(not 0 <= q <= 1 for q in self.quantiles):
            raise ValueError("Quantiles must be finite and within [0, 1]")
        if self.lines is not None and any(not math.isfinite(line) for line in self.lines):
            raise ValueError("Lines must be finite")
        return self


def _answer(result):
    return json.dumps(result, separators=(",", ":"), default=str)


def _tagged(effect, *tools):
    for each in tools:
        each.metadata = {"harness": {"effect": effect, "egress": []}}
    return tools


def tensor_tools(backend, mounts):
    """The tools over `backend`'s tensor mounts (`HarnessBackend.tensor_mounts()`: prefix -> takes changes)."""
    stores = ", ".join(mounts)
    default = next(iter(mounts))

    async def call(method, *args, **kwargs):
        return _answer(await asyncio.to_thread(getattr(backend, method), *args, **kwargs))

    @tool
    async def tensor_catalog(store: str = default) -> str:
        """What a tensor store holds; use currentSlate and state currentWeek for “this week” questions."""
        return await call("tensor_catalog", store)

    @tool
    async def tensor_info(path: str) -> str:
        """An array's shape, type, dimension names (labels), domain, chunks, fill value and attributes, or a group's
        attributes and children. `path` is an array or a group, such as /tensors/population/2026_05_TB_DAL/columns16
        or /tensors/games/2026_05_TB_DAL."""
        return await call("tensor_info", path)

    @tool
    async def tensor_keys(path: str, match: str = "", limit: int = 50) -> str:
        """The keys along a keyed axis: a population group's columns (/tensors/population/<gameId>), each with its
        measure's label, and its player's name and team. `match` keeps those containing every word (a player's name,
        a stat, a team, a key), such as "prescott pass yards"."""
        return await call("tensor_keys", path, match or None, limit)

    @tool
    async def tensor_view(path: str, index: str = "", select: dict[str, list[str]] | list[str] | None = None) -> str:
        """Describe a lazy view/permutation from the actual source shape and axis labels. Accepts TensorStore index
        transforms (t.T, t[d['team'][0]], t[:, newaxis, ...], transpose/stride/diagonal and keyed selection).
        Returns original and view domains plus the coordinate transform. Reads metadata only: no chunk reads,
        source writes or new tensor data buffers. Small metadata/index descriptors still use memory. Arbitrary
        reshape, copy, concatenate and numeric calculations are unsupported here; read/stats/query tools allocate
        bounded numeric buffers, so plan them with tensor_calculate and its resource guard."""
        return await call("tensor_view", path, index or None, select)

    @tool
    async def tensor_calculate(request: TensorCalculation, mode: Literal["plan", "run"] = "plan") -> str:
        """Typed CPU calculation with enforced memory admission. Start with mode=plan: inspect source/view domains,
        physical chunk scratch, temporary masks/copies/reductions/output, conservative peak bytes, actual host and
        container headroom, reserve floor, cap and safe/unsafe decision. Planning reads metadata only. Super/the
        reviewer can examine this receipt and suggest a smaller equivalent request; an LLM cannot override it.
        mode=run always replans and checks live resources under a container-wide reservation before payload reads.
        Legacy numeric tensor tools use the same guard. Unknown estimates/resources, over-cap or floor-breaching
        runs are blocked, including when resources changed after a safe plan. No source writes or GPU allocation.
        A safe plan is advisory, never a reusable execution approval."""
        return await call("tensor_calculate", request.model_dump(exclude_none=True), mode)

    @tool
    async def tensor_read(path: str, index: str = "", select: dict[str, list[str]] | list[str] | None = None,
                          max_cells: int = 0) -> str:
        """An array's values. `index` is an index transform in TensorStore's syntax over t (the array) and d
        (dimensions): t[0:8, 3] (or 0:8, 3), t[d['path'][0:100]], t[d['team'][0]][d['slot'][0:3]], t.oindex[[0, 2], :],
        t[d['path'].stride[64]], t.T. `select` picks rows of a keyed axis by name before the index applies:
        {"column": ["MONEYLINE:H", "TOTAL:G"]}, or a list of keys for a keyed column axis. A read returns a few
        thousand values at most; summarise larger views with tensor_stats."""
        return await call("tensor_read", path, index or None, select, max_cells or None)

    @tool
    async def tensor_stats(path: str, index: str = "", select: dict[str, list[str]] | list[str] | None = None,
                           over: list[str] | None = None, quantiles: list[float] | None = None) -> str:
        """A view's count, missing values, mean, sd, min, max and quantiles (index and select as tensor_read).
        `over` reduces only the named dimensions, keeping one summary for each position of the others, such as
        over=["path"] on a box score [path, team, slot, stat] for each team, slot and stat."""
        return await call("tensor_stats", path, index or None, select, over,
                          tuple(quantiles) if quantiles else (0.05, 0.25, 0.5, 0.75, 0.95))

    @tool
    async def tensor_slate(game_ids: list[str] | None = None, week_prefix: str = "", store: str = default) -> str:
        """Final-checkpoint totals count, mean, median, p05 and p95 for explicit games or a week prefix, ranked by mean."""
        return await call("tensor_slate", store, game_ids, week_prefix or None)

    @tool
    async def tensor_histogram(path: str, key: str = "", index: str = "", bins: int = 20,
                               where: list[str] | None = None) -> str:
        """A distribution: a population column's (`path` a population group, `key` a column, `where` clauses that
        filter its paths), or any view's (`path` an array, `index` as tensor_read)."""
        return await call("tensor_histogram", path, key or None, index or None, bins, where)

    @tool
    async def tensor_joint(path: str, x: str, y: str, bins: int = 10, where: list[str] | None = None) -> str:
        """Two population columns' joint distribution (counts in a bins × bins grid) and their correlation, over the
        paths that meet `where`."""
        return await call("tensor_joint", path, x, y, bins, where)

    @tool
    async def tensor_query(path: str, where: list[str], given: list[str] | None = None) -> str:
        """Put the condition ("if X") in `given` and outcome in `where`; `share_given` is P(where | given), and conditional `count` remains the joint count. For "If Dallas wins, how often does Prescott pass 250+?", use `given=["MONEYLINE:H > 0"]` and `where=["PASS_YARDS:00-0033077 >= 250"]`."""
        return await call("tensor_query", path, where, given)

    @tool
    async def tensor_thresholds(path: str, key: str, lines: list[float], where: list[str] | None = None) -> str:
        """Over, under and push at each line for a population column, over the paths that meet `where`."""
        return await call("tensor_thresholds", path, key, lines, where)

    @tool
    async def tensor_compare(path: str, other: str, index: str = "") -> str:
        """Two arrays of one shape in the same store side by side (two runs of a game's population): how many cells
        agree, and the mean and largest differences."""
        return await call("tensor_compare", path, other, index or None)

    @tool
    async def tensor_check(path: str) -> str:
        """A group's or an array's integrity: each array opens, its path axis agrees with the others and the header."""
        return await call("tensor_check", path)

    tensor_catalog.description += f" Stores: {stores}."
    for numeric in (tensor_read, tensor_stats, tensor_slate, tensor_histogram, tensor_joint, tensor_query, tensor_thresholds, tensor_compare):
        numeric.description += " Automatically enforces live host/container memory reserve and peak-allocation cap; use tensor_calculate mode=plan to inspect before execution."
    tools = [*_tagged("read", tensor_catalog, tensor_info, tensor_keys, tensor_view, tensor_calculate, tensor_read, tensor_stats, tensor_slate,
                      tensor_histogram, tensor_joint, tensor_query, tensor_thresholds, tensor_compare, tensor_check)]
    if not any(mounts.values()):
        return tuple(tools)

    @tool
    async def tensor_create(path: str, shape: list[int], dtype: str, labels: list[str] | None = None,
                            chunk: list[int] | None = None, fill: Any = None,
                            attributes: dict[str, Any] | None = None) -> str:
        """A new array in a store that takes changes: its shape, type (int16, float32, …), dimension names, chunk
        shape, fill value and attributes."""
        return await call("tensor_create", path, shape, dtype, labels, chunk, fill, attributes)

    @tool
    async def tensor_write(path: str, values: list[Any], index: str = "") -> str:
        """Values into an array of a store that takes changes, at an index transform (as tensor_read)."""
        return await call("tensor_write", path, values, index or None)

    @tool
    async def tensor_set_attributes(path: str, attributes: dict[str, Any], replace: bool = False) -> str:
        """An array's or a group's attributes in a store that takes changes, merged with what is there (or
        replacing it)."""
        return await call("tensor_set_attributes", path, attributes, replace)

    tools += _tagged("edit", tensor_create, tensor_write, tensor_set_attributes)
    return tuple(tools)

