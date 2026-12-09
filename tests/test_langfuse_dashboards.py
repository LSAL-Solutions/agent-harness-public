"""scripts/langfuse_dashboards.py against a fake Langfuse (httpx.MockTransport): the definitions in evals/langfuse/ are valid for the
widget API, the payloads it sends, that a second run creates nothing new and an edit updates only what changed, that it never touches
an object it did not make, the dry run, the model prices and the widget queries it reads back. No network and no Langfuse."""

import json
import math

import pytest

from evals_support import load
from langfuse_fake import ENV, FakeLangfuse

dash = load("scripts/langfuse_dashboards.py", "langfuse_dashboards")

# What the live widget API (v4.94, "version v1") allows, read from its refusals: a dimension outside these is a 400.
DIMENSIONS = {
    "observations": {"id", "traceId", "traceName", "environment", "parentObservationId", "type", "name", "level", "version", "tags",
                     "providedModelName", "promptName", "promptVersion", "userId", "sessionId", "traceRelease", "traceVersion",
                     "startTimeMonth", "toolNames", "calledToolNames"},
    "scores-numeric": {"traceName", "tags", "userId", "sessionId", "traceRelease", "traceVersion", "observationName", "observationModelName",
                       "observationPromptName", "observationPromptVersion", "id", "environment", "name", "source", "dataType", "traceId",
                       "configId", "timestampMonth", "timestampDay", "observationId", "value"},
}
DIMENSIONS["scores-boolean"] = DIMENSIONS["scores-numeric"] - {"value"} | {"booleanValue"}
DIMENSIONS["scores-categorical"] = DIMENSIONS["scores-numeric"] - {"value"} | {"stringValue"}
CHARTS = {"LINE_TIME_SERIES", "AREA_TIME_SERIES", "BAR_TIME_SERIES", "HORIZONTAL_BAR", "VERTICAL_BAR", "PIE", "NUMBER", "HISTOGRAM", "PIVOT_TABLE"}
AGGREGATIONS = {"sum", "avg", "count", "max", "min", "p50", "p75", "p90", "p95", "p99", "histogram", "uniq"}
HIGH_CARDINALITY = {"id", "traceId", "userId", "sessionId"}      # the metrics API takes these only in a top-N query


def sync(fake, *argv, env=ENV):
    lines = []
    code = dash.main(list(argv), env=env, client=fake.client(), say=lines.append)
    return code, lines


def connect(fake):
    return dash.lfp.Langfuse("http://lf.test", "pk-test", "sk-test", fake.client())


def widget(name="W", **more):
    return {"name": name, "description": "d", "view": "observations", "chartType": "BAR_TIME_SERIES", "dimensions": [{"field": "name"}],
            "metrics": [{"measure": "count", "agg": "count"}], "filters": [], **more}


def board(widgets, file="x.json", name="Board"):
    return {"name": name, "description": "about", "file": file, "widgets": widgets}


# ---- the definitions in the repository ----

def test_every_dashboard_widget_is_one_the_widget_api_accepts():
    boards = dash.load_dashboards()
    assert len(boards) == 5 and sum(len(b["widgets"]) for b in boards) > 50
    for b in boards:
        assert b["name"] and b["description"] and len(b["widgets"]) == len({w["name"] for w in b["widgets"]})
        for w in b["widgets"]:
            assert w["view"] in DIMENSIONS and w["chartType"] in CHARTS and w["metrics"], w["name"]
            assert {d["field"] for d in w["dimensions"]} <= DIMENSIONS[w["view"]], (w["name"], w["dimensions"])
            assert all(m["agg"] in AGGREGATIONS and m["measure"] for m in w["metrics"]), w["name"]
            assert all({"column", "operator", "type"} <= set(f) and "value" in f for f in w["filters"]), w["name"]
            assert all("key" in f for f in w["filters"] if f["type"].endswith("Object")), w["name"]
            assert 1 <= w["layout"]["width"] <= 12 and w["layout"]["height"] >= 2
            series = w["chartType"] in dash.TIME_SERIES
            assert not series or len(w["metrics"]) == 1                      # the UI charts a time series' first metric only
            if w["chartType"] == "HISTOGRAM":
                assert w["metrics"][0]["agg"] == "histogram" and not w["dimensions"]
            if {d["field"] for d in w["dimensions"]} & HIGH_CARDINALITY:
                assert not series and w["chartConfig"]["row_limit"] <= 1000, w["name"]


def test_widget_names_are_unique_across_the_files(tmp_path):
    for name in ("a.json", "b.json"):
        (tmp_path / name).write_text(json.dumps({"name": name, "widgets": [widget("same")]}))
    with pytest.raises(SystemExit, match="unique"):
        dash.load_dashboards(tmp_path)


def test_the_model_prices_are_the_ones_the_owner_gave_per_million_tokens():
    models = {m["modelName"]: m for m in dash.load_models()}
    assert set(models) == {"claude-haiku-5-5", "claude-sonnet-5-5", "nemotron-3-super", "nemotron-3-nano-omni", "nemotron-3.5-lightning"}
    standard, big = models["claude-haiku-5-5"]["pricingTiers"]
    assert (standard["isDefault"], standard["priority"], standard["conditions"]) == (True, 0, [])
    expect = {"input": 1e-07, "output": 5e-07, "input_cache_read": 1e-08, "input_cache_creation": 1.25e-07, "input_cache_creation_5m": 1.25e-07,
              "input_cache_creation_1h": 2e-07, "input_cached_tokens": 1e-08, "output_reasoning": 5e-07, "output_reasoning_tokens": 5e-07}
    assert standard["prices"] == expect
    assert (big["isDefault"], big["priority"]) == (False, 1)
    assert big["conditions"] == [{"usageDetailPattern": "^input", "operator": "gt", "value": 100000}]
    assert big["prices"]["input"] == 5e-07 and big["prices"]["output"] == 2.5e-06 and big["prices"]["input_cache_read"] == 5e-08
    assert big["prices"]["input_cache_creation_5m"] == 6.25e-07 and big["prices"]["input_cache_creation_1h"] == 1e-06
    sonnet = models["claude-sonnet-5-5"]["pricingTiers"]
    assert len(sonnet) == 1 and sonnet[0]["prices"]["input"] == 2e-06 and sonnet[0]["prices"]["output"] == 1e-05
    assert sonnet[0]["prices"]["input_cache_read"] == 1e-07 and sonnet[0]["prices"]["input_cache_creation"] == 2.5e-06
    assert sonnet[0]["prices"]["input_cache_creation_1h"] == 4e-06
    for local in ("nemotron-3-super", "nemotron-3-nano-omni", "nemotron-3.5-lightning"):
        (tier,) = models[local]["pricingTiers"]
        assert tier["prices"] == {"input": 0, "output": 0} and tier["isDefault"]


def test_the_match_patterns_match_the_names_traces_carry_and_nothing_near_them():
    import re
    pattern = {m["modelName"]: re.compile(m["matchPattern"].replace("(?i)", ""), re.I) for m in dash.load_models()}
    assert all(pattern["claude-haiku-5-5"].search(n) for n in ("claude-haiku-5-5", "Claude-Haiku-5-5", "claude-haiku-5-5-20261201", "anthropic/claude-haiku-5-5"))
    assert not any(pattern["claude-haiku-5-5"].search(n) for n in ("claude-haiku-5-50", "claude-haiku-4-5", "my-claude-haiku-5-5", "claude-sonnet-5-5"))
    assert pattern["claude-sonnet-5-5"].search("claude-sonnet-5-5") and not pattern["claude-sonnet-5-5"].search("claude-haiku-5-5")
    assert pattern["nemotron-3-super"].search("nemotron-3-super") and not pattern["nemotron-3-super"].search("nemotron-3-super-fp8")
    assert pattern["nemotron-3.5-lightning"].search("nemotron-3.5-lightning") and not pattern["nemotron-3.5-lightning"].search("nemotron-3x5-lightning")


def test_a_price_per_million_becomes_the_exact_price_per_token():
    assert dash.per_token(0.1) == 1e-07 and dash.per_token(2) == 2e-06 and dash.per_token(0) == 0 and dash.per_token(0.125) == 1.25e-07


# ---- the grid ----

def test_widgets_flow_left_to_right_into_twelve_columns_and_a_row_is_as_tall_as_its_tallest():
    widgets = [widget("a", layout={"width": 6, "height": 6}), widget("b", layout={"width": 3, "height": 3}),
               widget("c", layout={"width": 3, "height": 4}), widget("d", layout={"width": 12, "height": 5}), widget("e")]
    placed = dash.placements_of(widgets, {w["name"]: f"id-{w['name']}" for w in widgets})
    assert [(p["x"], p["y"], p["width"], p["height"]) for p in placed] == [(0, 0, 6, 6), (6, 0, 3, 3), (9, 0, 3, 4), (0, 6, 12, 5), (0, 11, 6, 6)]
    assert {p["type"] for p in placed} == {"widget"} and placed[0]["widgetId"] == "id-a" and placed[0]["id"] == "a"
    assert dash.placement_id("Production · Agent runs per day (ms)!") == "production-agent-runs-per-day-ms"


# ---- widgets and dashboards ----

def test_the_first_run_creates_each_widget_then_the_dashboard_with_its_grid():
    fake = FakeLangfuse()
    boards = [board([widget("one", layout={"width": 6, "height": 6}), widget("two", chartType="PIVOT_TABLE",
                                                                       chartConfig={"row_limit": 200, "defaultSort": {"column": "count_count", "order": "DESC"}})])]
    lines = []
    lf = connect(fake)
    count = dash.sync_dashboards(lf, boards, lines.append)
    assert count["widgets"] == {"created": 2, "updated": 0, "unchanged": 0} and count["dashboards"]["created"] == 1
    posted = [w for w in fake.writes if w[0] == "POST"]
    assert [p[1] for p in posted] == ["/api/public/unstable/dashboard-widgets"] * 2 + ["/api/public/unstable/dashboards"]
    first = posted[0][2]
    assert first["description"] == "d [as code: evals/langfuse/dashboards/x.json]" and first["chartConfig"] == {"type": "BAR_TIME_SERIES"}
    assert first["metrics"] == [{"measure": "count", "agg": "count"}] and first["dimensions"] == [{"field": "name"}] and "layout" not in first
    assert posted[1][2]["chartConfig"] == {"type": "PIVOT_TABLE", "row_limit": 200, "defaultSort": {"column": "count_count", "order": "DESC"}}
    dashboard = posted[2][2]
    assert dashboard["name"] == "Board" and dashboard["description"].endswith("[as code: evals/langfuse/dashboards/x.json]")
    ids = {w["name"]: w["id"] for w in fake.widgets.values()}
    assert [(p["widgetId"], p["id"], p["x"], p["y"], p["width"], p["height"]) for p in dashboard["definition"]["widgets"]] == [
        (ids["one"], "one", 0, 0, 6, 6), (ids["two"], "two", 6, 0, 6, 6)]


def test_a_second_run_changes_nothing_and_makes_no_duplicates():
    fake = FakeLangfuse()
    code, first = sync(fake, "--only", "dashboards")
    assert code == 0 and any("created" in line for line in first)
    writes = len(fake.writes)
    code, second = sync(fake, "--only", "dashboards")
    assert code == 0 and len(fake.writes) == writes
    assert all("unchanged" in line for line in second[1:])
    boards = dash.load_dashboards()
    assert len(fake.widgets) == sum(len(b["widgets"]) for b in boards) and len(fake.dashboards) == len(boards)


def test_an_edited_widget_is_updated_in_place_and_the_others_are_left(monkeypatch, tmp_path):
    fake = FakeLangfuse()
    lf = connect(fake)
    boards = [board([widget("keep"), widget("edit")])]
    dash.sync_dashboards(lf, boards, lambda s: None)
    fake.writes.clear()
    boards[0]["widgets"][1]["metrics"] = [{"measure": "latency", "agg": "p95"}]
    count = dash.sync_dashboards(lf, boards, lambda s: None)
    assert count["widgets"] == {"created": 0, "updated": 1, "unchanged": 1} and count["dashboards"]["unchanged"] == 1
    assert [(m, p.rsplit("/", 1)[0]) for m, p, _ in fake.writes] == [("PATCH", "/api/public/unstable/dashboard-widgets")]
    assert len(fake.widgets) == 2 and {w["metrics"][0]["agg"] for w in fake.widgets.values()} == {"count", "p95"}


def test_a_widget_added_to_a_dashboard_is_placed_and_the_dashboard_updated():
    fake = FakeLangfuse()
    lf = connect(fake)
    dash.sync_dashboards(lf, [board([widget("a")])], lambda s: None)
    fake.writes.clear()
    count = dash.sync_dashboards(lf, [board([widget("a"), widget("b")])], lambda s: None)
    assert count["dashboards"]["updated"] == 1 and [w[0] for w in fake.writes] == ["POST", "PATCH"]
    (dashboard,) = fake.dashboards.values()
    assert [p["id"] for p in dashboard["definition"]["widgets"]] == ["a", "b"]


def test_a_widget_or_dashboard_of_the_same_name_that_is_not_ours_is_refused_and_untouched():
    fake = FakeLangfuse()
    fake.widgets["w-own"] = {"id": "w-own", **widget("Mine"), "description": "made by hand", "chartConfig": {"type": "BAR_TIME_SERIES"}}
    lf = connect(fake)
    with pytest.raises(SystemExit, match="not made by this script"):
        dash.sync_dashboards(lf, [board([widget("Mine")])], lambda s: None)
    assert fake.writes == [] and fake.widgets["w-own"]["description"] == "made by hand"
    fake.widgets.clear()
    fake.dashboards["d-own"] = {"id": "d-own", "name": "Board", "description": "mine", "definition": {"widgets": []}, "filters": []}
    with pytest.raises(SystemExit, match="not made by this script"):
        dash.sync_dashboards(lf, [board([widget("W")])], lambda s: None)
    assert fake.dashboards["d-own"]["description"] == "mine"
    assert not any(w[0] in ("DELETE",) for w in fake.writes)


def test_a_dry_run_reads_and_writes_nothing():
    fake = FakeLangfuse()
    code, lines = sync(fake, "--dry-run")
    assert code == 0 and fake.writes == [] and fake.widgets == {} and fake.models == {}
    assert sum("would be created" in line for line in lines) == len(dash.load_models()) + 5
    assert all(r.method == "GET" for r in fake.requests)


def test_a_dry_run_without_credentials_counts_the_files_and_a_real_run_refuses():
    lines = []
    assert dash.main(["--dry-run"], env={}, say=lines.append) == 0 and "5 models, 5 dashboards" in lines[0]
    with pytest.raises(SystemExit, match="LANGFUSE_PUBLIC_KEY"):
        dash.main([], env={}, say=lines.append)


def test_refused_keys_end_the_run_with_a_message_and_no_key(capsys):
    fake = FakeLangfuse()
    lines = []
    assert dash.main([], env={**ENV, "LANGFUSE_SECRET_KEY": "sk-wrong"}, client=fake.client(), say=lines.append) == 2
    shown = capsys.readouterr().err + " ".join(lines)
    assert "keys are refused" in shown and "sk-wrong" not in shown and fake.writes == []


# ---- model prices ----

def test_models_are_put_under_ids_of_their_own_with_their_tiers():
    fake = FakeLangfuse()
    code, lines = sync(fake, "--only", "models")
    assert code == 0 and [w[0] for w in fake.writes] == ["PUT"] * 5
    method, path, body = fake.writes[0]
    assert path == "/api/public/models/agent-harness-claude-haiku-5-5"
    assert set(body) == {"modelName", "matchPattern", "unit", "pricingTiers"} and body["unit"] == "TOKENS"
    assert [t["name"] for t in body["pricingTiers"]] == ["Standard", "Over 100K prompt tokens"]
    assert "inputPrice" not in body                                 # flat prices and tiers are exclusive in the API


def test_a_second_run_leaves_the_models_alone_and_a_changed_price_replaces_one():
    fake = FakeLangfuse()
    sync(fake, "--only", "models")
    fake.writes.clear()
    code, lines = sync(fake, "--only", "models")
    assert fake.writes == [] and all("unchanged" in line for line in lines[1:])
    fake.models["agent-harness-claude-sonnet-5-5"]["pricingTiers"][0]["prices"]["input"] = 3e-06
    code, lines = sync(fake, "--only", "models")
    assert [w[1] for w in fake.writes] == ["/api/public/models/agent-harness-claude-sonnet-5-5"]
    assert math.isclose(fake.models["agent-harness-claude-sonnet-5-5"]["pricingTiers"][0]["prices"]["input"], 2e-06)


def test_a_project_model_of_the_same_name_under_another_id_is_reported_and_left():
    fake = FakeLangfuse()
    fake.models["theirs"] = {"id": "theirs", "scope": "PROJECT", "modelName": "claude-haiku-5-5", "matchPattern": "x", "unit": "TOKENS", "pricingTiers": []}
    code, lines = sync(fake, "--only", "models")
    assert any("CONFLICT" in line and "claude-haiku-5-5" in line for line in lines)
    assert "agent-harness-claude-haiku-5-5" not in fake.models and fake.models["theirs"]["matchPattern"] == "x"
    assert len(fake.writes) == 4                                    # the other four were made


def test_a_built_in_langfuse_model_of_the_same_name_does_not_stop_the_project_model():
    fake = FakeLangfuse()
    fake.models["builtin"] = {"id": "builtin", "scope": "LANGFUSE", "modelName": "claude-haiku-5-5", "matchPattern": "x", "unit": "TOKENS", "pricingTiers": []}
    sync(fake, "--only", "models")
    assert "agent-harness-claude-haiku-5-5" in fake.models and fake.models["builtin"]["matchPattern"] == "x"


# ---- reading a widget back ----

START, END = "2026-11-08T00:00:00Z", "2026-12-08T00:00:00Z"


def test_a_time_series_is_queried_by_day_with_its_first_metric():
    q = dash.widget_query(widget(metrics=[{"measure": "latency", "agg": "p95"}, {"measure": "count", "agg": "count"}]), START, END)
    assert q["timeDimension"] == {"granularity": "day"} and q["metrics"] == [{"measure": "latency", "aggregation": "p95"}]
    assert q["dimensions"] == [{"field": "name"}] and "orderBy" not in q and "config" not in q and (q["fromTimestamp"], q["toTimestamp"]) == (START, END)


def test_a_bar_is_queried_with_a_row_limit_and_its_first_metric_descending():
    q = dash.widget_query(widget(chartType="HORIZONTAL_BAR", chartConfig={"row_limit": 20}, metrics=[{"measure": "value", "agg": "avg"}]), START, END)
    assert "timeDimension" not in q and q["orderBy"] == [{"field": "avg_value", "direction": "desc"}] and q["config"] == {"row_limit": 20}


def test_a_pivot_is_ordered_by_its_default_sort_and_a_histogram_has_bins_and_no_order():
    pivot = widget(chartType="PIVOT_TABLE", chartConfig={"row_limit": 200, "defaultSort": {"column": "p95_latency", "order": "ASC"}},
                   metrics=[{"measure": "count", "agg": "count"}, {"measure": "latency", "agg": "p95"}])
    q = dash.widget_query(pivot, START, END)
    assert q["orderBy"] == [{"field": "p95_latency", "direction": "asc"}] and len(q["metrics"]) == 2 and q["config"] == {"row_limit": 200}
    hist = dash.widget_query(widget(chartType="HISTOGRAM", chartConfig={"bins": 8}, dimensions=[], metrics=[{"measure": "value", "agg": "histogram"}]), START, END)
    assert "orderBy" not in hist and hist["config"] == {"row_limit": 100, "bins": 8}
    assert "config" not in dash.widget_query(widget(), START, END) and dash.widget_query(widget(chartType="NUMBER"), START, END)["orderBy"][0]["field"] == "count_count"


def test_verify_runs_every_widget_query_and_reports_rows_and_errors():
    fake = FakeLangfuse(metrics={"scores-numeric": (400, {"message": "no such dimension"})})
    lf = connect(fake)
    boards = [board([widget("ok"), widget("bad", view="scores-numeric")])]
    lines = []
    results = dash.verify(lf, boards, lines.append, now=dash.datetime(2026, 12, 8, tzinfo=dash.UTC))
    assert results[0] == ("ok", "1 rows, 1 with data") and results[1][1].startswith("ERROR 400")
    query = json.loads(fake.requests[0].url.params["query"])
    assert (query["fromTimestamp"], query["toTimestamp"]) == ("2026-11-08T00:00:00Z", "2026-12-08T00:00:00Z")


def test_the_command_verifies_and_exits_nonzero_when_a_widget_query_fails():
    fake = FakeLangfuse(metrics={"scores-numeric": (400, {"message": "no"})})
    code, lines = sync(fake, "--only", "dashboards", "--verify")
    assert code == 1 and any("widget queries failed" in line for line in lines)
    code, lines = sync(FakeLangfuse(), "--only", "dashboards", "--verify")
    assert code == 0


def test_listing_follows_the_pages():
    fake = FakeLangfuse(page_size=2)
    for i in range(5):
        fake.widgets[f"w{i}"] = {"id": f"w{i}", "name": f"n{i}", "description": ""}
    lf = connect(fake)
    assert [w["name"] for w in dash.listed(lf, "/api/public/unstable/dashboard-widgets")] == [f"n{i}" for i in range(5)]
