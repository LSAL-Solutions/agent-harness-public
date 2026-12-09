"""TensorBackend: a TensorStore as files and as tensors, behind HarnessBackend's checks. The store here is laid out as
quantmodel's src/tensors writes it: a published population group with keyed columns, a game's full run, a family."""

import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")
ts = pytest.importorskip("tensorstore")
np = pytest.importorskip("numpy")

from deepagents.backends import StateBackend

from agent_harness.agents import AgentVersion, Memory
from agent_harness.agents.capabilities import Tensors
from agent_harness.backend import HarnessBackend, Mount, MountTable
from agent_harness.backend.tensors import Refusal, TensorBackend, apply_index
from agent_harness.backend.tensor_memory import MemoryGuard, MemoryPolicy, MIB
from agent_harness.settings import HarnessSettings

N, GAME = 64, "2026_05_TB_DAL"
KEYS16 = ["MONEYLINE:H", "TOTAL:G", "PASS_YARDS:00-0033077"]
KEYS32 = ["SEQUENCE:G"]


def array(root, key, values, labels, attributes=None, fill=0):
    spec = {"driver": "zarr3", "kvstore": f"file://{root}/{key}/",
            "metadata": {"shape": list(values.shape), "data_type": str(values.dtype),
                         "chunk_grid": {"name": "regular", "configuration": {"chunk_shape": list(values.shape)}},
                         "codecs": [{"name": "bytes", "configuration": {"endian": "little"}},
                                    {"name": "zstd", "configuration": {"level": 3}}],
                         "fill_value": fill, "dimension_names": labels, "attributes": attributes or {}},
            "create": True, "delete_existing": True}
    ts.open(spec).result().write(values).result()


def group(root, key, attributes):
    (root / key).mkdir(parents=True, exist_ok=True)
    (root / key / "zarr.json").write_text(json.dumps({"zarr_format": 3, "node_type": "group",
                                                      "attributes": attributes}))


@pytest.fixture
def store(tmp_path):
    """The store, and its columns: margin = home points minus away; the passer's yards are missing in 4 paths."""
    root = tmp_path / "store"
    rng = np.random.default_rng(5)
    margin = np.concatenate([np.full(40, 7), np.full(24, -3)]).astype(np.int16)
    total = rng.integers(30, 60, N).astype(np.int16)
    yards = rng.integers(150, 350, N).astype(np.int16)
    yards[:4] = -32768
    group(root, f"population/{GAME}", {"population": {
        "gameId": GAME, "N": N, "measures": [{"key": "MONEYLINE:H", "label": "Home margin"},
                                             {"key": "PASS_YARDS:00-0033077", "label": "Passing yards"}],
        "identities": {"00-0033077": {"name": "Dak Prescott", "team": "DAL"}}}})
    array(root, f"population/{GAME}/columns16", np.stack([margin, total, yards]), ["column", "path"],
          {"keys": KEYS16, "missing": -32768}, fill=-32768)
    array(root, f"population/{GAME}/columns32", np.arange(N, dtype=np.int32)[None, :], ["column", "path"],
          {"keys": KEYS32, "missing": -2147483648}, fill=-2147483648)
    totals = np.stack([np.full(N, 777), np.arange(N), np.arange(N) + 20], axis=1).astype(np.int16)
    array(root, f"population/{GAME}/totals", totals, ["path", "checkpoint"], {"missing": -32768}, fill=-32768)
    q = rng.integers(0, 14, (N, 2, 5)).astype(np.int16)
    group(root, f"games/{GAME}", {"gameId": GAME, "populations": ["aa", "bb"], "currentPopulation": "bb"})
    group(root, f"games/{GAME}/populations/aa", {"source": {"sha256": "aa"}})
    group(root, f"games/{GAME}/populations/bb", {"source": {"sha256": "bb"}})
    array(root, f"games/{GAME}/populations/aa/q", q, ["path", "team", "checkpoint"])
    array(root, f"games/{GAME}/populations/bb/q", q + 1, ["path", "team", "checkpoint"])
    (root / "profiles/teams").mkdir(parents=True)
    (root / "profiles/teams/DAL.json").write_text('{"team": "DAL", "pace": 61}')
    (root / "catalog.json").write_text(json.dumps({
        "object": "QuantlayTensorCatalogV1", "writtenAt": "2026-10-09T00:00:00Z", "layout": "v1",
        "populations": [{"gameId": GAME}], "profiles": 1,
        "games": {GAME: {"populations": ["aa", "bb"], "live_inputs": [], "currentPopulation": "bb"}},
        "families": {}}))
    return SimpleNamespace(root=root, margin=margin, total=total, yards=yards, q=q, totals=totals)


def mounted(store, writable=False):
    tensors = TensorBackend(f"file://{store.root}/", writable=writable)
    return HarnessBackend(MountTable(StateBackend(), {"/tensors/": Mount(tensors, writable=writable)}))


def test_the_store_is_files_its_chunks_are_not(store):
    backend = TensorBackend(f"file://{store.root}/")
    top = {e["path"] for e in backend.ls("/").entries}
    assert top == {"/population/", "/games/", "/profiles/", "/catalog.json", "/README.md"}
    columns = {e["path"] for e in backend.ls(f"/population/{GAME}/columns16").entries}
    assert columns == {f"/population/{GAME}/columns16/zarr.json"}
    node = json.loads(backend.read(f"/population/{GAME}/columns16/zarr.json").file_data["content"])
    assert node["dimension_names"] == ["column", "path"] and node["attributes"]["keys"] == KEYS16
    assert "tensor store" in backend.read("/README.md").file_data["content"]
    assert "binary chunk" in backend.read(f"/population/{GAME}/columns16/c/0/0").error
    assert "directory" in backend.read(f"/population/{GAME}").error
    assert [m["path"] for m in backend.glob("DAL.json").matches] == ["/profiles/teams/DAL.json"]
    assert backend.grep("pace", "/profiles").matches[0]["path"] == "/profiles/teams/DAL.json"
    assert "read-only" in backend.write("/notes.json", "{}").error


def test_index_transforms_are_tensorstores_own_and_nothing_else(store):
    backend = TensorBackend(f"file://{store.root}/")
    q, _ = backend._open(f"/games/{GAME}/populations/aa/q")
    assert apply_index(q, "t[d['path'][0:8]]").shape == (8, 2, 5)
    assert apply_index(q, "0:8, 1").shape == (8, 5)
    assert apply_index(q, "[d['team'][0]]").domain.labels == ("path", "checkpoint")
    assert apply_index(q, "t.oindex[[0, 2], :, 4]").shape == (2, 2)
    assert apply_index(q, "t[d['path'].stride[8]]").shape == (8, 2, 5)
    assert apply_index(q, "t[d['path'].translate_to[100]]").domain.inclusive_min[0] == 100
    assert apply_index(q, "t.T").domain.labels == ("checkpoint", "team", "path")
    for hostile in ("t.__class__", "__import__('os')", "t.read()", "open('/etc/passwd')", "t[lambda: 1]",
                    "d['path']"):
        with pytest.raises(Refusal):
            apply_index(q, hostile)


def test_invalid_reads_report_the_array_shape_and_axis_labels(store):
    backend = mounted(store)
    path = f"/tensors/population/{GAME}/columns16"
    result = backend.tensor_read(path, index="0:4095, 7")
    assert result["error"].startswith("OUT_OF_RANGE") and "\n" not in result["error"]
    assert result["shape"] == [len(KEYS16), N]
    assert result["labels"] == ["column", "path"]
    assert "shape [3, 64]" in result["error"] and "dimensions ['column', 'path']" in result["error"]
    refusal = backend.tensor_read(path, index="t.invalid")
    assert "not an index-transform operation" in refusal["error"]


def test_views_reorder_and_change_rank_without_changing_stored_arrays(store):
    backend = mounted(store)
    before = {p: p.read_bytes() for p in store.root.rglob("*") if p.is_file()}
    path = f"/tensors/games/{GAME}/populations/aa/q"
    view = backend.tensor_view(path, index="t[d['path'][0:8]].T")
    assert view["error"] is None and view["path"] == path
    assert view["source_domain"]["shape"] == [N, 2, 5]
    assert view["labels"] == ["checkpoint", "team", "path"] and view["shape"] == [5, 2, 8]
    assert view["memory"]["tensor_payload_buffers"] == 0 and not view["materialized"]
    assert view["source_unchanged"] and view["transform"]["output"]
    assert "kvstore" not in json.dumps(view) and str(store.root) not in json.dumps(view)
    overlay = backend.tensor_view(path, index="t[:, newaxis, ...]")
    assert overlay["error"] is None and overlay["shape"] == [N, 1, 2, 5]
    keyed = backend.tensor_view(f"/tensors/population/{GAME}/columns16", select=[KEYS16[2], KEYS16[0]], index="t.T")
    assert keyed["error"] is None and keyed["shape"] == [N, 2]
    for unsupported in ("t.reshape(640)", "t.copy()", "t.read()", "t.write([0])"):
        assert backend.tensor_view(path, index=unsupported)["error"]
    assert {p: p.read_bytes() for p in store.root.rglob("*") if p.is_file()} == before


def test_view_uses_metadata_even_when_http_chunks_are_forbidden(store):
    requested = []

    class MetadataOnly(SimpleHTTPRequestHandler):
        def do_GET(self):
            requested.append(self.path)
            if "/c/" in self.path:
                self.send_error(403, "Tensor payload reads forbidden")
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(MetadataOnly, directory=str(store.root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        backend = TensorBackend(f"http://127.0.0.1:{server.server_port}/")
        path = f"/games/{GAME}/populations/aa/q"
        view = backend.tensor_view(path, index="t[d['team'][1]].T")
        assert view["error"] is None and view["shape"] == [5, N]
        plan = backend.tensor_calculate(path, request={"operation": "stats", "index": "t[d['team'][1]].T"})
        assert plan["error"] is None and plan["object"] == "TensorAllocationPlanV1"
        assert requested and all(p.endswith("zarr.json") for p in requested)
        assert backend.tensor_read(path, index="t[0, 0, 0]")["error"]
        assert any("/c/" in p for p in requested)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_typed_calculation_plan_does_not_read_payload_and_runtime_rechecks_resources(store, tmp_path):
    available = [256 * MIB]
    guard = MemoryGuard(MemoryPolicy(8 * MIB, .1, 128 * MIB),
                        lambda: {"available_bytes": available[0], "capacity_bytes": 256 * MIB, "device": "cpu"}, tmp_path / "lock")
    tensors = TensorBackend(f"file://{store.root}/", memory_guard=guard)
    backend = HarnessBackend(MountTable(StateBackend(), {"/tensors/": Mount(tensors, writable=False)}))
    request = {"operation": "query", "path": f"/tensors/population/{GAME}",
               "where": ["PASS_YARDS:00-0033077 >= 250"], "given": ["MONEYLINE:H > 0"]}
    plan = backend.tensor_calculate(request)
    assert plan["error"] is None and plan["decision"]["verdict"] == "safe"
    assert plan["object"] == "TensorAllocationPlanV1" and plan["sources"][0]["path"].startswith("/tensors/")
    available[0] = 30 * MIB
    blocked = backend.tensor_calculate(request, "run")
    assert blocked["allocation"]["verdict"] == "unsafe" and "reserve" in blocked["error"]
    # Calling the old tool is subject to the same check.
    assert backend.tensor_query(request["path"], request["where"], request["given"])["allocation"]["verdict"] == "unsafe"
    available[0] = 256 * MIB
    result = backend.tensor_calculate(request, "run")
    assert result["error"] is None and result["allocation"]["advisory_only"] is False
    assert result["given_count"] == 40
    assert result["joint_count"] == int(((store.yards >= 250) & (store.margin > 0)).sum())


def test_physical_chunk_work_and_unknown_codecs_are_budgeted_before_read(store, tmp_path):
    guard = MemoryGuard(MemoryPolicy(1 * MIB, .1, 128 * MIB),
                        lambda: {"available_bytes": 256 * MIB, "capacity_bytes": 256 * MIB}, tmp_path / "lock")
    backend = TensorBackend(f"file://{store.root}/", memory_guard=guard)
    plan = backend.tensor_calculate(f"/games/{GAME}/populations/aa/q", request={"operation": "read", "index": "t[0, 0, 0]"})
    source = plan["sources"][0]
    assert source["raw_bytes"] == 2 and source["chunk_scratch_bytes"] == 2 * store.q.nbytes
    assert plan["estimated_peak_bytes"] > source["raw_bytes"]
    path = store.root / f"games/{GAME}/populations/aa/q/zarr.json"
    node = json.loads(path.read_text())
    node["codecs"].append({"name": "unsupported_allocation"})
    path.write_text(json.dumps(node))
    denied = backend.tensor_calculate(f"/games/{GAME}/populations/aa/q", request={"operation": "read"})
    assert denied["error"]  # Metadata open or estimator refuses an unknown codec.


def test_a_population_answers_counts_lines_and_shapes(store):
    backend = mounted(store)
    path = f"/tensors/population/{GAME}"
    found = backend.tensor_keys(path, match="prescott yards")
    assert found["keys"] == [{"key": "PASS_YARDS:00-0033077", "label": "Passing yards", "player": "Dak Prescott",
                              "team": "DAL"}]
    wins = backend.tensor_query(path, ["MONEYLINE:H > 0"])
    assert wins["where_count"] == 40 and wins["count"] == 40 and wins["paths"] == N and wins["path"] == path
    assert "given_count" not in wins and "joint_count" not in wins and "reading" not in wins
    big = backend.tensor_query(path, ["PASS_YARDS:00-0033077 >= 250"], given=["MONEYLINE:H > 0"])
    expected = int(((store.yards >= 250) & (store.margin > 0) & (store.yards != -32768)).sum())
    where_count = int(((store.yards >= 250) & (store.yards != -32768)).sum())
    assert big["where_count"] == where_count and big["where_count"] != expected
    assert big["count"] == expected and big["joint_count"] == expected and big["given_count"] == 40
    assert big["share_given"] == pytest.approx(expected / 40)
    assert big["reading"] == f"Of the 40 paths meeting given, {expected} also meet where ({expected / 40:.1%})."
    lines = backend.tensor_thresholds(path, "PASS_YARDS:00-0033077", [249.5])
    assert lines["missing"] == 4 and lines["count"] == N - 4
    assert lines["lines"][0]["over"] == int((store.yards[4:] > 249.5).sum())
    hist = backend.tensor_histogram(path, key="TOTAL:G", bins=5)
    assert sum(hist["counts"]) == N
    joint = backend.tensor_joint(path, "TOTAL:G", "MONEYLINE:H", bins=3)
    assert int(np.sum(joint["counts"])) == N
    assert "not a column" in backend.tensor_query(path, ["NOPE > 1"])["error"]
    assert "not a clause" in backend.tensor_query(path, ["MONEYLINE:H is big"])["error"]


def test_reads_and_statistics_through_index_transforms(store):
    backend = mounted(store)
    columns = f"/tensors/population/{GAME}/columns16"
    read = backend.tensor_read(columns, index="t[d['path'][0:6]]", select={"column": ["PASS_YARDS:00-0033077"]})
    assert read["values"] == [[None, None, None, None, int(store.yards[4]), int(store.yards[5])]]
    selected = backend.tensor_read(columns, select=["PASS_YARDS:00-0033077"])
    assert selected["values"] == [[None, None, None, None, *store.yards[4:].astype(int).tolist()]]
    invalid = backend.tensor_read(columns, select=4)
    assert "select must be {\"<dimension>\": [\"<key>\", …]} or a list of keys" in invalid["error"]
    assert read["labels"] == ["column", "path"]
    assert "a read returns at most" in backend.tensor_read(f"/tensors/games/{GAME}/populations/aa/q",
                                                          max_cells=10)["error"]
    stats = backend.tensor_stats(columns, select=["PASS_YARDS:00-0033077"])
    assert stats["count"] == N - 4 and stats["missing"] == 4
    per = backend.tensor_stats(f"/tensors/games/{GAME}/populations/aa/q", over=["path", "checkpoint"])
    assert [s["at"] for s in per["summaries"]] == [{"team": 0}, {"team": 1}]
    assert per["summaries"][0]["mean"] == pytest.approx(float(store.q[:, 0, :].mean()), rel=1e-5)
    info = backend.tensor_info(columns)
    assert info["dtype"] == "int16" and info["labels"] == ["column", "path"]
    assert info["attributes"]["keys"]["count"] == 3
    game = backend.tensor_info(f"/tensors/games/{GAME}")
    assert game["kind"] == "group" and game["children"] == ["populations"]


def test_maintenance_compares_runs_and_checks_groups(store):
    backend = mounted(store)
    runs = f"/tensors/games/{GAME}/populations"
    diff = backend.tensor_compare(f"{runs}/aa/q", f"{runs}/bb/q")
    assert diff["equal"] == 0 and diff["mean_difference"] == 1.0 and diff["other"] == f"{runs}/bb/q"
    assert backend.tensor_check(f"/tensors/population/{GAME}")["ok"] is True
    catalog = backend.tensor_catalog()
    assert catalog["games"][GAME]["currentPopulation"] == "bb" and catalog["populations"] == [GAME]
    assert catalog["currentWeek"] == "2026_05" and catalog["currentSlate"] == [GAME]
    assert catalog["writtenAt"] == "2026-10-09T00:00:00Z" and catalog["layout"] == "v1"
    assert catalog["profiles"] == 1 and catalog["families"] == {}


def test_catalog_honors_an_explicit_current_week(store):
    path = store.root / "catalog.json"
    catalog = json.loads(path.read_text())
    catalog["currentWeek"] = "2026_04"
    catalog["populations"] = [{"gameId": "2026_04_DET_CAR"}, {"gameId": GAME}]
    path.write_text(json.dumps(catalog))

    result = TensorBackend(f"file://{store.root}/").tensor_catalog()

    assert result["currentWeek"] == "2026_04"
    assert result["currentSlate"] == ["2026_04_DET_CAR"]


def test_catalog_derives_the_latest_population_week_and_limits_the_slate(store):
    path = store.root / "catalog.json"
    catalog = json.loads(path.read_text())
    catalog["populations"] = [{"gameId": "2026_04_DET_CAR"}, {"gameId": GAME},
                               {"gameId": "2026_05_MIA_BUF"}, {"gameId": "unknown_GAME"}]
    path.write_text(json.dumps(catalog))

    result = TensorBackend(f"file://{store.root}/").tensor_catalog()

    assert result["currentWeek"] == "2026_05"
    assert result["currentSlate"] == [GAME, "2026_05_MIA_BUF"]


@pytest.mark.parametrize(("catalog", "current_week", "slate"), [
    ({}, None, []),
    ({"populations": [{"gameId": "unknown_GAME"}]}, None, []),
    ({"currentWeek": "2026_04", "populations": [{"gameId": GAME}]}, "2026_04", []),
    ({"currentWeek": "invalid", "populations": [{"gameId": GAME}]}, None, []),
])
def test_catalog_without_a_matching_week_has_an_empty_slate(store, catalog, current_week, slate):
    (store.root / "catalog.json").write_text(json.dumps(catalog))

    result = TensorBackend(f"file://{store.root}/").tensor_catalog()

    assert result["currentWeek"] == current_week
    assert result["currentSlate"] == slate


def test_changes_go_only_to_a_store_that_takes_them(store):
    reading = mounted(store)
    assert reading.tensor_write(f"/tensors/games/{GAME}/populations/aa/q", [[[0] * 5] * 2])["error"] == \
        "/tensors/ is read-only"
    writing = mounted(store, writable=True)
    made = writing.tensor_create("/tensors/derived/home_points", shape=[N], dtype="int16", labels=["path"])
    assert made["path"] == "/tensors/derived/home_points"
    writing.tensor_write("/tensors/derived/home_points", store.q[:, 0, :].sum(axis=1).tolist())
    writing.tensor_set_attributes("/tensors/derived/home_points", {"from": "q, summed over checkpoints"})
    back = writing.tensor_read("/tensors/derived/home_points", index="t[0:3]")
    assert back["values"] == store.q[:3, 0, :].sum(axis=1).tolist()
    assert writing.tensor_info("/tensors/derived/home_points")["attributes"]["from"].startswith("q, summed")
    assert "exists" in writing.tensor_create("/tensors/derived/home_points", shape=[1], dtype="int16")["error"]


def test_a_store_over_http_is_listed_from_its_index(store):
    every = [str(p.relative_to(store.root)) for p in store.root.rglob("*") if p.is_file()]
    keys = sorted(k for k in every if "/c/" not in k and not k.startswith("c/"))      # what the migration indexes
    (store.root / "index.json").write_text(json.dumps({"keys": keys}))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(store.root)))
    httpd.RequestHandlerClass.log_message = lambda *a: None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        backend = TensorBackend(f"http://127.0.0.1:{httpd.server_port}/")
        assert {e["path"] for e in backend.ls("/").entries} >= {"/population/", "/games/", "/catalog.json"}
        assert backend.tensor_query(f"/population/{GAME}", ["MONEYLINE:H > 0"])["count"] == 40
    finally:
        httpd.shutdown()


def test_tensor_slate_summarizes_explicit_games_at_the_final_checkpoint(store):
    result = mounted(store).tensor_slate(game_ids=[GAME])
    expected = store.totals[:, -1].astype(np.float64)
    assert result["error"] is None and result["errors"] == []
    row = result["games"][0]
    assert row["gameId"] == GAME and row["count"] == N
    assert row["mean"] == row["median"] == 51.5
    assert row["p05"] == pytest.approx(float(np.quantile(expected, 0.05)))
    assert row["p95"] == pytest.approx(float(np.quantile(expected, 0.95)))


def test_tensor_slate_discovers_week_prefix_and_sorts_by_mean(store):
    for game_id, value in (("2026_05_TB_BUF", 60), ("2026_05_TB_ARI", 40)):
        group(store.root, f"population/{game_id}", {})
        values = np.full((N, 3), value, dtype=np.int16)
        array(store.root, f"population/{game_id}/totals", values, ["path", "checkpoint"])
    catalog_path = store.root / "catalog.json"
    catalog = json.loads(catalog_path.read_text())
    catalog["populations"].extend([{"gameId": "2026_05_TB_BUF"}, {"gameId": "2026_05_TB_ARI"}])
    catalog_path.write_text(json.dumps(catalog))
    result = mounted(store).tensor_slate(week_prefix="2026_05_")
    assert result["error"] is None and result["errors"] == []
    assert [row["gameId"] for row in result["games"]] == ["2026_05_TB_BUF", GAME, "2026_05_TB_ARI"]
    assert [row["mean"] for row in result["games"]] == [60, 51.5, 40]


def test_tensor_slate_keeps_valid_summaries_when_game_data_is_invalid_or_missing(store):
    group(store.root, "population/2026_05_BROKEN", {})
    result = mounted(store).tensor_slate(game_ids=[GAME, "bad/id", "2026_05_MISSING", "2026_05_BROKEN"])
    assert [row["gameId"] for row in result["games"]] == [GAME]
    assert len(result["errors"]) == 3
    assert "invalid game ID" in result["errors"][0]["error"]
    assert "not a population group" in result["errors"][1]["error"]
    assert "not an array or a group" in result["errors"][2]["error"]
    assert mounted(store).tensor_slate(game_ids=GAME)["error"]


def test_the_tensors_scope_mounts_the_store_and_brings_the_tools(store):
    agent = AgentVersion(agent_id="desk", kind="deep-agent", description="d", model="nemotron-3-nano-omni",
                         memory=("tensors",))
    settings = HarnessSettings(tensorstore_url=f"file://{store.root}/")
    backend = Memory(settings=settings).contribute(SimpleNamespace(agent=agent, backend=None)).backend
    assert backend.tensor_mounts() == {"/tensors/": False}
    given = Tensors().contribute(SimpleNamespace(agent=agent, backend=backend))
    names = {t.name for t in given.tools}
    assert {"tensor_query", "tensor_slate", "tensor_view", "tensor_calculate"} <= names and "tensor_write" not in names
    assert given.claims == frozenset({"harness.tensors"}) and "/skills/" in given.skills
    assert all(t.metadata["harness"]["effect"] == "read" for t in given.tools)
    unset = Memory(settings=HarnessSettings()).contribute(SimpleNamespace(agent=agent, backend=None))
    assert unset.backend.tensor_mounts() == {}
    named = AgentVersion(agent_id="desk", kind="deep-agent", description="d", model="nemotron-3-nano-omni",
                         tools=("harness.tensors",))
    with pytest.raises(ValueError, match="no tensor store"):
        Tensors().contribute(SimpleNamespace(agent=named, backend=unset.backend))


def test_typed_request_cannot_change_resource_policy_or_request_arbitrary_code():
    from agent_harness.tools.tensors import TensorCalculation
    for request in ({"operation": "query", "path": "/tensors/p", "where": ["X > 0"], "floor_bytes": 0},
                    {"operation": "eval", "path": "/tensors/p"},
                    {"operation": "read", "path": "/tensors/p", "given": ["X > 0"]},
                    {"operation": "compare", "path": "/tensors/p"}):
        with pytest.raises(ValueError):
            TensorCalculation.model_validate(request)
    request = TensorCalculation.model_validate({"operation": "query", "path": "/tensors/p", "where": ["X > 0"]})
    assert request.model_dump(exclude_none=True) == {"operation": "query", "path": "/tensors/p", "where": ["X > 0"]}

