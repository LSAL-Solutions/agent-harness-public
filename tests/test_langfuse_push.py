"""scripts/langfuse_push.py against a fake Langfuse (httpx.MockTransport): the paths, methods and payloads it sends, that a
second push creates nothing new, where held-out results go and are refused, the dry run, and what a failed request does. No
network and no Langfuse."""

import base64
import hashlib
import json
import re
import urllib.parse

import httpx
import pytest

from evals_support import load, manifest, rows
from test_evals_runner import LIVE, Server, Stub, args_for, go, runner, sibling

push = load("scripts/langfuse_push.py", "langfuse_push")
DEV = {"LANGFUSE_PUBLIC_KEY": "pk-dev", "LANGFUSE_SECRET_KEY": "sk-dev", "LANGFUSE_BASE_URL": "http://lf-dev.test"}
HELD = {"LANGFUSE_HELDOUT_PUBLIC_KEY": "pk-held", "LANGFUSE_HELDOUT_SECRET_KEY": "sk-held",
        "LANGFUSE_HELDOUT_BASE_URL": "http://lf-held.test"}
USAGE = {"input_tokens": 1000, "output_tokens": 50, "input_token_details": {"cache_read": 800}}


class Langfuse:
    """A fake Langfuse: keeps what it is sent by id, as the real one upserts, and answers for the keys it knows."""

    def __init__(self, *, keys=(("pk-dev", "sk-dev"), ("pk-held", "sk-held")), reject_scores=(), reject_items=(), spans_status=200,
                 scores_status=202):
        self.keys, self.reject_scores, self.reject_items = dict(keys), set(reject_scores), set(reject_items)
        self.spans_status, self.scores_status = spans_status, scores_status
        self.requests, self.datasets, self.items, self.spans, self.scores = [], {}, {}, {}, {}

    def handler(self, request):
        self.requests.append(request)
        user, _, secret = base64.b64decode(request.headers.get("authorization", "Basic ")[6:]).decode().partition(":")
        if self.keys.get(user) != secret:
            return httpx.Response(401, json={"message": "Invalid credentials"})
        path, method = request.url.path, request.method
        if path == "/api/public/projects" and method == "GET":
            return httpx.Response(200, json={"data": [{"id": f"proj-{user.removeprefix("pk-")}", "name": "evals"}]})
        if path.startswith("/api/public/v2/datasets/") and method == "GET":
            name = urllib.parse.unquote(request.url.raw_path.decode().split("/api/public/v2/datasets/")[1])
            return httpx.Response(200, json=self.datasets[name]) if name in self.datasets else httpx.Response(404, json={})
        if path == "/api/public/v2/datasets" and method == "POST":
            body = json.loads(request.content)
            self.datasets[body["name"]] = {"id": f"ds-{len(self.datasets) + 1}", **body}
            return httpx.Response(200, json=self.datasets[body["name"]])
        if path == "/api/public/dataset-items" and method == "POST":
            body = json.loads(request.content)
            if body["id"] in self.reject_items:
                return httpx.Response(400, json={"message": "no"})
            self.items[body["id"]] = body
            return httpx.Response(200, json=body)
        if path == "/api/public/otel/v1/traces" and method == "POST":
            if self.spans_status >= 400:
                return httpx.Response(self.spans_status, text="unwell")
            for resource in json.loads(request.content)["resourceSpans"]:
                for scope in resource["scopeSpans"]:
                    for span in scope["spans"]:
                        self.spans[(span["traceId"], span["spanId"])] = span
            return httpx.Response(200, json={})
        if path == "/api/public/scores" and method == "POST":
            batch = json.loads(request.content)
            bad = [s for s in batch if s["name"] in self.reject_scores]
            if self.scores_status == 207:
                for s in batch:
                    if s not in bad:
                        self.scores[s["id"]] = s
                return httpx.Response(207, json={"accepted": len(batch) - len(bad), "rejected": len(bad),
                                                 "errors": [{"message": f"{s['name']} is not valid"} for s in bad]})
            if bad:
                return httpx.Response(400, json={"message": "invalid"})
            for s in batch:
                self.scores[s["id"]] = s
            return httpx.Response(202, json={"message": "Accepted"})
        return httpx.Response(404, json={"path": path})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def paths(self):
        return [(r.method, r.url.path) for r in self.requests]


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setenv("EVAL_KEY_RESUME_VISITORS", "platform-key")
    monkeypatch.delenv("HARNESS_REVISION", raising=False)
    monkeypatch.setattr(push, "pause", lambda seconds: None)
    for name in (*DEV, *HELD, "LANGFUSE_HOST"):
        monkeypatch.delenv(name, raising=False)


def result_file(tmp_path, *argv, arm=None, limit="3", usage=USAGE, chunks=True, stamp="20261208T101500Z", monkeypatch=None):
    """A result file the runner wrote against a fake agent server: `(path, result)`."""
    agents = (LIVE, sibling(arm)) if arm else (LIVE,)
    server = Server(lambda q: "It is 512 MiB.", agents=agents, usage=usage, chunks=chunks)
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    if monkeypatch:
        monkeypatch.setattr(push.evalkit, "utc", lambda now=None: stamp)
        monkeypatch.setattr(push.evalkit, "iso", lambda now=None: "2026-12-08T10:15:00Z")
    result, path = go(args_for("ask-grounding", "--limit", limit, *argv, *(["--arm", arm] if arm else []), tmp_path=tmp_path),
                      server, retrieval=stub)
    return path, result


def pushed(path, lf, env=None, **more):
    lines = []
    record = push.push(path, env=DEV if env is None else env, client=lf.client(), say=lines.append, **more)
    return record, lines


# ---- ids ----

def test_the_trace_id_of_a_run_is_the_first_sixteen_bytes_of_the_sha256_of_its_id():
    assert push.trace_id_of("run-1") == "4e65d3fbe8ad6535681b021b30785b12"
    assert push.trace_id_of("run-1") == hashlib.sha256(b"run-1").digest()[:16].hex() and len(push.trace_id_of("x")) == 32
    assert push.span_id_of("seed") == hashlib.sha256(b"seed").digest()[:8].hex()


def test_the_trace_id_is_what_the_langfuse_sdk_makes_of_a_seed():
    sdk = pytest.importorskip("langfuse")
    assert push.trace_id_of("run-1") == sdk.Langfuse.create_trace_id(seed="run-1")
    assert push.trace_id_of("a run: with / odd chars") == sdk.Langfuse.create_trace_id(seed="a run: with / odd chars")


def test_the_experiment_id_is_the_one_langfuse_derives_for_a_run_name_on_a_dataset():
    assert push.experiment_id_of("proj-1", "ds-1", "run name") == "fc9b21dad670cd8c"


def test_names_and_ids_are_made_from_the_dataset_its_version_the_split_and_the_run(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch, arm="haiku")
    assert push.dataset_name_of(result) == "ask-grounding@1/dev"
    assert push.run_name_of(result) == "ask-grounding@1/haiku/0123456789ab/20261208T101500Z"
    assert push.item_id_of(result, "ask-grounding.sandbox-memory") == "ask-grounding@1.dev.sandbox-memory"
    assert push.item_id_of(result, "odd id/with space") == "ask-grounding@1.dev.odd-id-with-space"
    assert len(push.item_id_of(result, "x" * 400)) <= 255
    assert push.nanos("2026-12-08T10:15:00Z") == 1796724900 * 10**9 and push.nanos("2026-12-08T10:15:00.250000Z") == 1796724900_250000000


# ---- one result file, pushed ----

def test_a_result_becomes_a_dataset_its_items_a_run_of_linked_traces_and_scores(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, arm="haiku", monkeypatch=monkeypatch)
    lf = Langfuse()
    record, lines = pushed(path, lf)

    assert lf.paths()[:3] == [("GET", "/api/public/projects"), ("GET", "/api/public/v2/datasets/ask-grounding@1/dev"),
                              ("POST", "/api/public/v2/datasets")]
    first = lf.requests[1]
    assert b"%2F" in first.url.raw_path and first.url.raw_path.endswith(b"ask-grounding%401%2Fdev")      # the name, encoded
    assert {r.headers["authorization"] for r in lf.requests} == {"Basic " + base64.b64encode(b"pk-dev:sk-dev").decode()}
    assert [p for p in lf.paths() if p[1] == "/api/public/dataset-items"] == [("POST", "/api/public/dataset-items")] * 3
    assert lf.paths()[-2:] == [("POST", "/api/public/otel/v1/traces"), ("POST", "/api/public/scores")]
    assert list(lf.datasets) == ["ask-grounding@1/dev"] and lf.datasets["ask-grounding@1/dev"]["metadata"]["dataset_version"] == "1"

    # the items: id, input, expected output and metadata of the example
    by_id = {r["id"]: r for r in rows("ask-grounding")}
    assert len(lf.items) == 3
    for item_id, body in lf.items.items():
        row = by_id["ask-grounding." + item_id.split(".dev.")[1]]
        assert item_id.startswith("ask-grounding@1.dev.") and body["datasetName"] == "ask-grounding@1/dev"
        assert body["input"] == {"question": row["inputs"]["question"], "looking": row["inputs"]["looking"]}
        assert body["expectedOutput"] == row["reference"]
        assert body["metadata"]["kind"] == row["kind"] and body["metadata"]["split"] == "dev"
        assert body["metadata"]["source"]["origin"] == row["source"]["origin"]

    # the run: two spans per example, in the run's own trace, carrying the experiment attributes
    experiment = push.experiment_id_of("proj-dev", "ds-1", "ask-grounding@1/haiku/0123456789ab/20261208T101500Z")
    assert record["experiment_id"] == experiment and record["run_name"] == "ask-grounding@1/haiku/0123456789ab/20261208T101500Z"
    assert len(lf.spans) == 6
    for e in result["examples"]:
        trace = hashlib.sha256(e["run_id"].encode()).digest()[:16].hex()
        spans = {s["name"]: s for (t, _), s in lf.spans.items() if t == trace}
        outer, inner = spans["experiment-item-run"], spans["experiment-item-task"]
        assert inner["parentSpanId"] == outer["spanId"] and "parentSpanId" not in outer
        attrs = {a["key"]: a["value"]["stringValue"] for a in outer["attributes"]}
        assert attrs["langfuse.experiment.id"] == experiment and attrs["langfuse.experiment.dataset.id"] == "ds-1"
        assert attrs["langfuse.experiment.name"] == record["run_name"] and attrs["langfuse.environment"] == "sdk-experiment"
        assert attrs["langfuse.experiment.item.id"] == push.item_id_of(result, e["id"])
        assert attrs["langfuse.experiment.item.root_observation_id"] == inner["spanId"]
        assert json.loads(attrs["langfuse.experiment.item.expected_output"]) == by_id[e["id"]]["reference"]
        assert json.loads(attrs["langfuse.observation.input"])["question"] == e["question"]
        assert attrs["langfuse.observation.output"] == "It is 512 MiB." and attrs["langfuse.observation.type"] == "span"
        assert json.loads(attrs["langfuse.experiment.metadata"])["arm"] == "haiku"
        assert json.loads(attrs["langfuse.observation.metadata.run_id"]) == e["run_id"]
        assert outer["startTimeUnixNano"] == str(push.nanos(e["started_at"])) and int(outer["endTimeUnixNano"]) >= int(outer["startTimeUnixNano"])
        assert {a["key"]: a["value"]["stringValue"] for a in inner["attributes"]}["langfuse.experiment.id"] == experiment
    assert len({span_id for _, span_id in lf.spans}) == 6
    assert all(re.fullmatch(r"[0-9a-f]{32}", t) and re.fullmatch(r"[0-9a-f]{16}", s) for t, s in lf.spans)

    # the scores, on the run's traces
    traces = {hashlib.sha256(e["run_id"].encode()).digest()[:16].hex() for e in result["examples"]}
    assert {s["traceId"] for s in lf.scores.values()} == traces
    names = {s["name"] for s in lf.scores.values()}
    assert {"answer_correct", "number_grounding", "latency_s", "ttft_s", "input_tokens", "output_tokens"} <= names
    for s in lf.scores.values():
        assert isinstance(s["value"], float) and s["dataType"] == "NUMERIC" and s["timestamp"] == "2026-12-08T10:15:00Z"
        assert s["metadata"]["arm"] == "haiku" and s["metadata"]["dataset"] == "ask-grounding@1" and re.fullmatch(r"[0-9a-f]{32}", s["id"])
    one = next(e for e in result["examples"] if e["scores"].get("answer_correct", {}).get("score") is not None)
    mine = {s["name"]: s for s in lf.scores.values() if s["traceId"] == push.trace_id_of(one["run_id"])}
    assert mine["input_tokens"]["value"] == 1000 and mine["output_tokens"]["value"] == 50
    assert mine["answer_correct"]["value"] == one["scores"]["answer_correct"]["score"]
    assert mine["answer_correct"]["comment"] == one["scores"]["answer_correct"]["comment"][:500]
    assert len(lf.scores) == len({s["id"] for s in lf.scores.values()})

    # what is written back
    written = json.loads(path.read_text())
    assert written["langfuse"] == record and "pk-dev" not in path.read_text() and "sk-dev" not in path.read_text()
    assert record["dataset"] == "ask-grounding@1/dev" and record["failed"] == {} and record["skipped_no_run_id"] == 0
    assert record["pushed"] == {"datasets": 1, "dataset_items": 3, "run_items": 3, "scores": len(lf.scores)}
    assert record["url"] == f"http://lf-dev.test/project/proj-dev/experiments/results?baseline={experiment}"
    assert not any("sk-dev" in line or "pk-dev" in line for line in lines)


def test_the_numeric_retrieval_extras_are_scores_named_for_their_evaluator(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    result["examples"][0]["scores"]["retrieval"] = {"score": 0.5, "comment": "c", "extra": {
        "k": 5, "recall_at_5": 0.5, "ndcg_at_k": 0.25, "hit_at_k": 1.0, "prompt": "v1", "gone": None}}
    result["examples"][0]["scores"]["retrieval_candidates"] = {"score": 1.0, "extra": {"recall_at_8": 1.0}}
    result["examples"][0]["scores"]["groundedness"] = {"score": None, "comment": "no verdict", "extra": {"hit": 1}}
    path.write_text(json.dumps(result))
    lf = Langfuse()
    pushed(path, lf)
    trace = push.trace_id_of(result["examples"][0]["run_id"])
    mine = {s["name"]: s for s in lf.scores.values() if s["traceId"] == trace}
    assert {"retrieval", "retrieval.recall_at_5", "retrieval.ndcg_at_k", "retrieval.hit_at_k", "retrieval_candidates",
            "retrieval_candidates.recall_at_8"} <= set(mine)
    assert not {"retrieval.k", "retrieval.prompt", "retrieval.gone", "groundedness", "groundedness.hit"} & set(mine)
    assert mine["retrieval.ndcg_at_k"]["value"] == 0.25 and "comment" not in mine["retrieval.ndcg_at_k"]


def test_a_long_comment_is_cut(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    result["examples"][0]["scores"]["answer_correct"]["comment"] = "x" * 900
    path.write_text(json.dumps(result))
    lf = Langfuse()
    pushed(path, lf)
    long = next(s for s in lf.scores.values() if s["name"] == "answer_correct" and len(s.get("comment", "")) > 100)
    assert len(long["comment"]) == 500 and long["comment"].endswith("…")


def test_a_second_push_of_the_same_file_creates_nothing_new(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse()
    first, _ = pushed(path, lf)
    before = {"datasets": dict(lf.datasets), "items": dict(lf.items), "spans": dict(lf.spans), "scores": dict(lf.scores)}
    again, _ = pushed(path, lf)
    assert {"datasets": lf.datasets, "items": lf.items, "spans": lf.spans, "scores": lf.scores} == before
    assert again["experiment_id"] == first["experiment_id"] and again["pushed"] == first["pushed"]
    assert json.loads(path.read_text())["langfuse"] == again


def test_each_arm_is_a_run_of_its_own_on_the_same_dataset_and_items(tmp_path, monkeypatch):
    lf = Langfuse()
    records = []
    for arm, stamp in (("haiku", "20261208T101500Z"), ("super", "20261208T101600Z")):
        path, _ = result_file(tmp_path, arm=arm, stamp=stamp, monkeypatch=monkeypatch)
        records.append(pushed(path, lf)[0])
    assert len(lf.datasets) == 1 and len(lf.items) == 3                       # shared
    assert records[0]["run_name"] != records[1]["run_name"] and records[0]["experiment_id"] != records[1]["experiment_id"]
    assert {s["metadata"]["arm"] for s in lf.scores.values()} == {"haiku", "super"}
    assert len({s["id"] for s in lf.scores.values()}) == len(lf.scores)        # ids differ by run name


def test_a_ranker_other_than_cosine_is_in_the_run_name_and_every_runs_metadata(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    assert result["ranker"] == "cosine" and push.run_name_of(result) == "ask-grounding@1/live/0123456789ab/20261208T101500Z"
    assert push.run_name_of({**result, "ranker": "euler_frenet"}) == "ask-grounding@1/live+euler_frenet/0123456789ab/20261208T101500Z"
    assert push.run_name_of({**result, "arm": "haiku", "ranker": "rerank"}) == "ask-grounding@1/haiku+rerank/0123456789ab/20261208T101500Z"
    assert push.run_name_of({k: v for k, v in result.items() if k != "ranker"}) == push.run_name_of(result)       # an older file
    plan = push.build_plan({**result, "ranker": "euler_frenet"})
    assert plan["run"]["name"].startswith("ask-grounding@1/live+euler_frenet/") and plan["run"]["metadata"]["ranker"] == "euler_frenet"
    assert "ranker euler_frenet" in plan["run"]["description"] and {s["metadata"]["ranker"] for s in plan["scores"]} == {"euler_frenet"}
    assert "ranker" not in push.build_plan({k: v for k, v in result.items() if k != "ranker"})["run"]["metadata"]
    other = push.build_plan({**result, "ranker": "rerank"})
    assert other["run"]["name"] != plan["run"]["name"]                                          # one run each: three rankers, three experiments


def test_the_live_arm_is_named_live_and_a_run_with_no_arm_field_is_too(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    assert result["arm"] == "live" and push.run_name_of(result) == "ask-grounding@1/live/0123456789ab/20261208T101500Z"
    del result["arm"]
    assert push.run_name_of(result) == push.run_name_of({**result, "arm": "live"})


# ---- the dry run ----

def test_a_dry_run_prints_the_plan_with_a_count_per_object_and_sends_nothing(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, limit="4", arm="haiku", monkeypatch=monkeypatch)

    def refuse(request):
        raise AssertionError("a dry run sends nothing")

    lines = []
    assert push.push(path, env=DEV, client=httpx.Client(transport=httpx.MockTransport(refuse)), dry_run=True, say=lines.append) is None
    text = "\n".join(lines)
    assert "dry run" in text and "ask-grounding@1/dev" in text and "ask-grounding@1/haiku/0123456789ab/20261208T101500Z" in text
    assert re.search(r"items\s+4\b", text) and re.search(r"run items\s+4 linked", text) and "8 spans" in text
    plan = push.build_plan(result)
    assert push.counts(plan) == {"datasets": 1, "dataset_items": 4, "runs": 1, "run_items": 4, "spans": 8,
                                 "scores": len(plan["scores"]), "skipped_no_run_id": 0}
    assert re.search(rf"scores\s+{len(plan['scores'])}\b", text) and "answer_correct" in text
    assert "credentials  set" in text
    assert "langfuse" not in json.loads(path.read_text())                     # and nothing written back
    assert push.main([str(path), "--dry-run"]) == 0


def test_a_dry_run_needs_no_keys_and_says_so(tmp_path, monkeypatch, capsys):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    assert push.main([str(path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "credentials  NOT SET" in out and "LANGFUSE_PUBLIC_KEY" in out


# ---- examples with no trace ----

def test_a_retrieval_only_result_has_no_trace_to_link_and_pushes_only_its_dataset_and_items(tmp_path):
    ask = {r["inputs"]["question"]: r for r in rows("ask-retrieval") if r["split"] == "dev"}
    stub = Stub({q: [p for g in r["reference"]["docs"] for p in g] for q, r in ask.items()})
    _, path = go(args_for("ask-retrieval", "--retrieval-only", "--limit", "2", tmp_path=tmp_path),
                 Server(lambda q: "x"), retrieval=stub)
    plan = push.build_plan(json.loads(path.read_text()))
    assert push.counts(plan) == {"datasets": 1, "dataset_items": 2, "runs": 0, "run_items": 0, "spans": 0, "scores": 0,
                                 "skipped_no_run_id": 2}
    lf = Langfuse()
    record, lines = pushed(path, lf)
    assert lf.paths()[-1] == ("POST", "/api/public/dataset-items") and not lf.spans and not lf.scores
    assert record["skipped_no_run_id"] == 2 and record["pushed"] == {"datasets": 1, "dataset_items": 2, "run_items": 0, "scores": 0}
    assert any("have no run_id" in line for line in lines) and any("nothing links to a trace" in line for line in lines)


def test_an_example_with_no_run_id_among_others_is_left_out_of_the_run_and_counted(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    result["examples"][1]["run_id"] = None
    path.write_text(json.dumps(result))
    lf = Langfuse()
    record, _ = pushed(path, lf)
    assert len(lf.items) == 3 and len(lf.spans) == 4 and record["skipped_no_run_id"] == 1 and record["pushed"]["run_items"] == 2
    assert push.trace_id_of("run-2") not in {s["traceId"] for s in lf.scores.values()}


# ---- held-out ----

def heldout_file(tmp_path):
    server = Server(lambda q: "x")
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    _, path = go(args_for("ask-grounding", "--split", "heldout", "--heldout", "--limit", "2", tmp_path=tmp_path), server, retrieval=stub)
    return path


def test_a_held_out_result_goes_only_to_the_held_out_project(tmp_path):
    path = heldout_file(tmp_path)
    lf = Langfuse()
    record, _ = pushed(path, lf, env={**DEV, **HELD})
    assert {r.url.host for r in lf.requests} == {"lf-held.test"}
    assert {r.headers["authorization"] for r in lf.requests} == {"Basic " + base64.b64encode(b"pk-held:sk-held").decode()}
    assert list(lf.datasets) == ["ask-grounding@1/heldout"] and record["project_id"] == "proj-held"
    assert record["url"].startswith("http://lf-held.test/project/proj-held/")


def test_a_dev_result_never_goes_to_the_held_out_project(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse()
    pushed(path, lf, env={**DEV, **HELD})
    assert {r.url.host for r in lf.requests} == {"lf-dev.test"}
    with pytest.raises(SystemExit, match="LANGFUSE_PUBLIC_KEY"):
        pushed(path, Langfuse(), env=HELD)


def test_a_held_out_result_is_refused_without_the_held_out_keys_even_with_the_dev_ones(tmp_path):
    path = heldout_file(tmp_path)
    lf = Langfuse()
    with pytest.raises(SystemExit, match="held-out Langfuse project: set LANGFUSE_HELDOUT_PUBLIC_KEY, LANGFUSE_HELDOUT_SECRET_KEY, "
                                         "LANGFUSE_HELDOUT_BASE_URL"):
        pushed(path, lf, env=DEV)
    partial = {k: v for k, v in HELD.items() if k != "LANGFUSE_HELDOUT_BASE_URL"}
    with pytest.raises(SystemExit, match="set LANGFUSE_HELDOUT_BASE_URL"):
        pushed(path, lf, env={**DEV, **partial})
    assert not lf.requests and "langfuse" not in json.loads(path.read_text())


def test_the_held_out_keys_may_not_be_the_dev_projects(tmp_path):
    path = heldout_file(tmp_path)
    lf = Langfuse()
    with pytest.raises(SystemExit, match="is the dev project's key"):
        pushed(path, lf, env={**DEV, **{**HELD, "LANGFUSE_HELDOUT_PUBLIC_KEY": "pk-dev"}})
    assert not lf.requests


def test_a_held_out_dry_run_shows_where_it_would_go_and_what_is_missing(tmp_path):
    path = heldout_file(tmp_path)
    lines = []
    push.push(path, env=DEV, dry_run=True, say=lines.append)
    text = "\n".join(lines)
    assert "held-out project (LANGFUSE_HELDOUT_*)" in text and "credentials  NOT SET" in text and "LANGFUSE_HELDOUT_BASE_URL" in text


def test_langfuse_host_is_the_base_url_when_the_base_url_is_not_set():
    env = {"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s", "LANGFUSE_HOST": "http://host.test/"}
    assert push.settings("dev", env)[:3] == ("p", "s", "http://host.test")
    assert push.settings("dev", {**env, "LANGFUSE_BASE_URL": "http://base.test"})[2] == "http://base.test"
    with pytest.raises(SystemExit, match=r"LANGFUSE_BASE_URL \(or LANGFUSE_HOST\)"):
        push.settings("dev", {"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s"})


# ---- what is refused and what fails ----

def test_refused_keys_end_the_push_with_a_clear_message_and_leave_the_result_alone(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    before = path.read_text()
    lf = Langfuse(keys=(("pk-dev", "another"),))
    with pytest.raises(SystemExit) as stop:
        pushed(path, lf)
    assert "refused" in str(stop.value) and "401" in str(stop.value) and "sk-dev" not in str(stop.value) and "pk-dev" not in str(stop.value)
    assert path.read_text() == before and len(lf.requests) == 1


def test_a_score_langfuse_rejects_is_counted_and_reported_and_the_others_go_through(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse(reject_scores={"number_grounding"})
    record, lines = pushed(path, lf)
    scored = sum(1 for e in result["examples"] if e["scores"]["number_grounding"]["score"] is not None)
    assert scored == 3 and "number_grounding" not in {s["name"] for s in lf.scores.values()}
    assert "answer_correct" in {s["name"] for s in lf.scores.values()}
    assert record["failed"]["scores"] == 3 and record["pushed"]["scores"] == len(lf.scores)
    assert any("failed: score number_grounding" in line for line in lines) and "FAILED" in lines[-2]
    assert record["pushed"]["run_items"] == 3                                       # the run itself is in


def test_a_207_answer_counts_what_langfuse_rejected(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse(reject_scores={"latency_s"}, scores_status=207)
    record, lines = pushed(path, lf)
    assert record["failed"] == {"scores": 3} and any("latency_s is not valid" in line for line in lines)
    assert "latency_s" not in {s["name"] for s in lf.scores.values()} and "answer_correct" in {s["name"] for s in lf.scores.values()}


def test_a_failed_exit_status_follows_a_failed_request(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    for name, value in {**DEV}.items():
        monkeypatch.setenv(name, value)
    lf, real = Langfuse(reject_scores={"answer_correct"}), httpx.Client
    monkeypatch.setattr(push.httpx, "Client", lambda **more: real(transport=httpx.MockTransport(lf.handler)))
    assert push.main([str(path)]) == 1
    assert push.main([str(path.with_name("missing.json"))]) == 2


def test_an_item_langfuse_rejects_is_not_linked_and_its_scores_are_not_sent(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    bad = push.item_id_of(result, result["examples"][0]["id"])
    lf = Langfuse(reject_items={bad})
    record, lines = pushed(path, lf)
    assert bad not in lf.items and len(lf.items) == 2 and len(lf.spans) == 4
    assert record["failed"]["dataset_items"] == 1 and record["failed"]["run_items"] == 1 and record["pushed"]["run_items"] == 2
    assert push.trace_id_of(result["examples"][0]["run_id"]) not in {s["traceId"] for s in lf.scores.values()}


def test_a_span_request_that_fails_is_counted_against_its_run_items_and_their_scores_are_held_back(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse(spans_status=400)
    record, lines = pushed(path, lf)
    assert record["failed"] == {"run_items": 3} and record["pushed"]["run_items"] == 0 and not lf.scores
    assert any("spans: 400" in line for line in lines)


def test_a_server_that_is_down_is_retried_and_then_is_fatal(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    sleeps, calls = [], []

    def down(request):
        calls.append(request)
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(push, "pause", sleeps.append)
    with pytest.raises(SystemExit, match="could not be reached"):
        push.push(path, env=DEV, client=httpx.Client(transport=httpx.MockTransport(down)), say=lambda line: None)
    assert len(calls) == 3 and sleeps == [0.5, 1.0]
    assert "langfuse" not in json.loads(path.read_text())


def test_a_busy_server_is_retried(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf, busy = Langfuse(), {"left": 2}

    def handler(request):
        if request.url.path == "/api/public/projects" and busy["left"]:
            busy["left"] -= 1
            return httpx.Response(503 if busy["left"] else 429, text="later")
        return lf.handler(request)

    record = push.push(path, env=DEV, client=httpx.Client(transport=httpx.MockTransport(handler)), say=lambda line: None)
    assert record["failed"] == {} and busy["left"] == 0 and len(lf.items) == 3


def test_a_dataset_that_is_not_the_one_the_run_used_is_refused(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    result["dataset_sha256"] = "0" * 64
    path.write_text(json.dumps(result))
    lf = Langfuse()
    with pytest.raises(SystemExit, match="is not the dataset the run used"):
        pushed(path, lf)
    result["dataset_sha256"] = manifest("ask-grounding")["examples_sha256"]
    result["dataset_version"] = "9"
    path.write_text(json.dumps(result))
    with pytest.raises(SystemExit, match="is not the dataset the run used"):
        pushed(path, lf)
    assert not lf.requests


def test_a_file_that_is_not_a_result_is_refused(tmp_path):
    bad = tmp_path / "x.json"
    bad.write_text("not json")
    with pytest.raises(SystemExit, match="is not a result file"):
        push.push(bad, env=DEV, dry_run=True, say=lambda line: None)
    bad.write_text(json.dumps({"dataset": "ask-grounding"}))
    with pytest.raises(SystemExit, match="not a result file"):
        push.push(bad, env=DEV, dry_run=True, say=lambda line: None)


def test_an_unknown_dataset_pushes_items_from_the_records_with_no_reference(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, monkeypatch=monkeypatch)
    plan = push.build_plan(result, dataset=(None, []))
    assert [i["expected_output"] for i in plan["items"]] == [None] * 3 and len(plan["no_row"]) == 3
    assert plan["items"][0]["input"] == {"question": result["examples"][0]["question"]}


# ---- from the runner ----

def test_the_runner_pushes_a_result_it_has_written_when_asked_to(tmp_path, monkeypatch):
    for name, value in DEV.items():
        monkeypatch.setenv(name, value)
    lf = Langfuse()
    server = Server(lambda q: "x", agents=(LIVE, sibling("haiku")), usage=USAGE, chunks=True)
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    args = args_for("ask-grounding", "--limit", "2", "--arm", "haiku", "--langfuse", tmp_path=tmp_path)
    result, path = go(args, server, retrieval=stub, langfuse=lf.client())
    assert result["langfuse"]["run_name"].startswith("ask-grounding@1/haiku/0123456789ab/") and result["langfuse"]["failed"] == {}
    assert json.loads(path.read_text()) == result and len(lf.items) == 2 and len(lf.spans) == 4
    assert runner.parser().parse_args(["ask-grounding"]).langfuse is False


def test_a_push_the_runner_cannot_make_names_the_file_and_how_to_push_it_again(tmp_path):
    server = Server(lambda q: "x")
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    args = args_for("ask-grounding", "--limit", "1", "--langfuse", tmp_path=tmp_path)
    with pytest.raises(SystemExit) as stop:
        go(args, server, retrieval=stub, langfuse=Langfuse().client())            # no LANGFUSE_* in the environment
    assert "the result is written" in str(stop.value) and "python scripts/langfuse_push.py" in str(stop.value)
    assert "LANGFUSE_PUBLIC_KEY" in str(stop.value)
    written = list((tmp_path / "evals").rglob("*.json"))
    assert len(written) == 1 and "langfuse" not in json.loads(written[0].read_text())


# ---- public traces ----

def _public_flags(spans):
    return {s["name"]: [a["value"] for a in s["attributes"] if a["key"] == push.PUBLIC] for s in spans}


def test_public_marks_each_linked_trace_public_on_its_root_span_and_nowhere_else(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, arm="haiku", monkeypatch=monkeypatch)
    lf = Langfuse()
    record, lines = pushed(path, lf, public=True)
    assert record["public"] is True and json.loads(path.read_text())["langfuse"]["public"] is True
    assert any(line.strip().startswith("public") for line in lines)
    for e in result["examples"]:
        spans = [s for (t, _), s in lf.spans.items() if t == push.trace_id_of(e["run_id"])]
        assert _public_flags(spans) == {"experiment-item-run": [{"boolValue": True}], "experiment-item-task": []}


def test_a_push_without_public_marks_nothing_and_a_later_public_push_marks_the_same_spans(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse()
    record, _ = pushed(path, lf)
    assert record["public"] is False and not any(any(flags) for flags in _public_flags(lf.spans.values()).values())
    before, scores = set(lf.spans), dict(lf.scores)
    pushed(path, lf, public=True)
    assert set(lf.spans) == before and lf.scores == scores
    assert sum(a["key"] == push.PUBLIC for s in lf.spans.values() for a in s["attributes"]) == 3


def test_a_held_out_result_is_never_made_public(tmp_path):
    path = heldout_file(tmp_path)
    lf = Langfuse()
    with pytest.raises(SystemExit, match="never made public"):
        pushed(path, lf, env={**DEV, **HELD}, public=True)
    assert lf.requests == []
    plan = push.build_plan(push.evalkit.read_result(path))
    with pytest.raises(SystemExit, match="never made public"):
        push.push_plan(plan, push.Langfuse("http://lf-held.test", "pk-held", "sk-held", lf.client()), public=True)
    assert lf.requests == []
    assert push.main([str(path), "--public"]) == 2


def test_the_runner_passes_public_through_and_refuses_it_without_langfuse_or_on_a_held_out_run(tmp_path, monkeypatch):
    for name, value in DEV.items():
        monkeypatch.setenv(name, value)
    lf = Langfuse()
    server = Server(lambda q: "x", agents=(LIVE, sibling("haiku")), usage=USAGE, chunks=True)
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    result, _ = go(args_for("ask-grounding", "--limit", "2", "--arm", "haiku", "--langfuse", "--public", tmp_path=tmp_path),
                   server, retrieval=stub, langfuse=lf.client())
    assert result["langfuse"]["public"] is True and sum(any(f) for f in _public_flags(lf.spans.values()).values()) == 1
    for argv in (("--limit", "1", "--public"), ("--split", "heldout", "--heldout", "--limit", "1", "--langfuse", "--public")):
        with pytest.raises(SystemExit, match="--public goes with --langfuse on a dev run"):
            go(args_for("ask-grounding", *argv, tmp_path=tmp_path), server, retrieval=stub)
    assert runner.parser().parse_args(["ask-grounding"]).public is False


def _sessions(spans):
    return {a["value"].get("stringValue") for s in spans for a in s["attributes"] if a["key"] == push.SESSION}


def test_a_public_push_puts_every_trace_of_the_run_in_one_eval_session_on_both_its_spans(tmp_path, monkeypatch):
    path, result = result_file(tmp_path, arm="haiku", monkeypatch=monkeypatch)
    lf = Langfuse()
    record, lines = pushed(path, lf, public=True)
    plan = push.build_plan(push.evalkit.read_result(path))
    session = push.session_of(plan)
    assert session == "eval-dev-ask-grounding-1-haiku-0123456789ab-20261208T101500Z"
    assert record["session"] == session and json.loads(path.read_text())["langfuse"]["session"] == session
    assert any(session in line for line in lines)
    for e in result["examples"]:
        spans = [s for (t, _), s in lf.spans.items() if t == push.trace_id_of(e["run_id"])]
        assert len(spans) == 2 and all(_sessions([s]) == {session} for s in spans)


def test_a_push_without_public_has_no_session_and_two_arms_have_two_sessions(tmp_path, monkeypatch):
    path, _ = result_file(tmp_path, monkeypatch=monkeypatch)
    lf = Langfuse()
    record, _ = pushed(path, lf)
    assert record["session"] is None and _sessions(lf.spans.values()) == set()
    other, _ = result_file(tmp_path, arm="haiku", stamp="20261208T101600Z", monkeypatch=monkeypatch)
    plans = [push.build_plan(push.evalkit.read_result(p)) for p in (path, other)]
    assert push.session_of(plans[0]) != push.session_of(plans[1])


def test_a_held_out_run_has_no_session(tmp_path):
    plan = push.build_plan(push.evalkit.read_result(heldout_file(tmp_path)))
    with pytest.raises(SystemExit, match="no public session"):
        push.session_of(plan)
