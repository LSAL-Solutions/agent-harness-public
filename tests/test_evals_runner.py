"""scripts/run_evals.py against a fake agent server (httpx.MockTransport): what it sends, what it keeps, how it scores, and
what it refuses; the arms (eval-only sibling agents), the timings, the tokens and the percentiles. No live server, model,
Langfuse or LangSmith."""

import asyncio
import hashlib
import json
import re
import time

import httpx
import pytest

from evals_support import EVALS, ROOT, judge, load, rows

runner = load("scripts/run_evals.py", "run_evals")
kit = load("scripts/evalkit.py", "evalkit_under_test")
CORPUS = EVALS / "corpora" / "resume"
AGENT = {"agent_id": "resume-ask", "metadata": {"memory_tenant": "resume-visitors", "model": "nemotron-3-nano-omni",
                                                 "profile_group": "resume"}}
HASH = "0123456789abcdef" * 4
LIVE = {**AGENT, "metadata": {**AGENT["metadata"], "eval_record_hash": HASH}}


def sibling(arm, *, model="claude-haiku-5-5", of="resume-ask", record_hash=HASH, **more):
    """The eval-only sibling of resume-ask for an arm, as the profile installer lists it."""
    meta = {"memory_tenant": "resume-visitors", "model": model, "profile_group": "resume", "eval_of": of, "eval_arm": arm,
            "eval_record_hash": record_hash, **more}
    return {"agent_id": f"resume-ask-eval-{arm}", "metadata": {k: v for k, v in meta.items() if v is not None}}


def corpus_text(paths):
    return "\n".join((CORPUS / p.lstrip("/")).read_text(encoding="utf-8") for p in paths)


class Server:
    """A fake agent server: answers each question from `reply(question)`, and keeps what the runner sent it."""

    def __init__(self, reply, *, calls=None, status=200, agents=(AGENT,), usage=None, chunks=False):
        self.reply, self.calls, self.status, self.agents = reply, calls or (lambda q: []), status, list(agents)
        self.usage, self.chunks = usage, chunks          # `usage_metadata` of each AI message; stream `messages` events
        self.requests, self.bodies, self.threads = [], [], 0

    def handler(self, request):
        self.requests.append(request)
        path = request.url.path
        if path == "/info":
            return httpx.Response(200, json={"version": "1", "host": {"kind": "self-hosted", "revision_id": "0123456789abcdef"}})
        if path == "/agents/search":
            return httpx.Response(200, json=self.agents)
        if path == "/threads":
            self.threads += 1
            return httpx.Response(200, json={"thread_id": f"t-{self.threads}"})
        if path.endswith("/runs/stream"):
            if self.status >= 400:
                return httpx.Response(self.status, text="the server is unwell")
            body = json.loads(request.content)
            self.bodies.append(body)
            human = body["input"]["messages"][0]
            question = human["content"].split("\n\n(The visitor", 1)[0]
            messages = [human]
            usage = {"usage_metadata": self.usage} if self.usage else {}
            for n, (name, args, result) in enumerate(self.calls(question)):
                messages += [{"type": "ai", "content": "", "tool_calls": [{"name": name, "args": args, "id": f"c{n}"}], **usage},
                             {"type": "tool", "tool_call_id": f"c{n}", "content": result, "status": "success"}]
            messages.append({"type": "ai", "content": [{"type": "text", "text": self.reply(question)}],
                             "response_metadata": {"model_name": "nemotron-3-nano-omni"}, **usage})
            run_id = f"run-{len(self.bodies)}"
            events = [("metadata", {"run_id": run_id})]
            if self.chunks:                     # LangGraph's messages-tuple: [message_chunk, metadata]
                events += [("messages", [{"type": "human", "content": human["content"]}, {"langgraph_node": "model"}]),
                           ("messages", [{"type": "AIMessageChunk", "content": "It"}, {"langgraph_node": "model"}])]
            events.append(("values", {"messages": messages}))
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events))
        return httpx.Response(404)

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


class Stub:
    """The in-process retrieval, standing in: the passages are the corpus text of the example's documents."""

    corpus = "stub"

    def __init__(self, by_question):
        self.by_question = by_question

    def run(self, question, source="live"):
        docs = self.by_question[question]
        passages = [corpus_text(docs)]
        return {"retrieved": docs, "candidates": [*docs, "/axis/case.md"], "passages": passages, "retrieval_s": 0.25,
                "passages_n": len(passages), "passages_tokens": sum(len(p) // 4 for p in passages)}


def right_answer(row):
    reference = row["reference"]
    if reference.get("decline"):
        return "I don't know that; it is best asked of Leo directly."
    return "It is " + " and ".join(group[0] for group in reference["says"]) + "."


def args_for(*argv, tmp_path):
    return runner.parser().parse_args([*argv, "--out", str(tmp_path / "evals"), "--server", "http://fake"])


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("EVAL_KEY_RESUME_VISITORS", "platform-key")
    monkeypatch.delenv("HARNESS_REVISION", raising=False)


def go(args, server, **extra):
    return asyncio.run(runner.run(args, server.client(), **extra))


# ---- a whole dataset through the fake server ----

def test_a_full_dev_run_sends_the_example_as_a_platform_caller_and_writes_the_result_file(tmp_path):
    grounding = {r["inputs"]["question"]: r for r in rows("ask-grounding") if r["split"] == "dev"}
    server = Server(lambda q: right_answer(grounding[q]))
    stub = Stub({q: [p for g in r["reference"].get("docs", []) for p in g] for q, r in grounding.items()})
    result, path = go(args_for("ask-grounding", tmp_path=tmp_path), server, retrieval=stub)
    manifest = json.loads((EVALS / "datasets" / "ask-grounding" / "manifest.json").read_text())

    request = next(r for r in server.requests if r.url.path.endswith("/runs/stream"))
    assert request.headers["authorization"] == "Bearer platform-key" and request.headers["x-visitor-id"] == "eval"
    body = server.bodies[0]
    row = next(r for r in rows("ask-grounding") if r["inputs"]["question"] == body["input"]["messages"][0]["content"].split("\n\n")[0])
    assert body["assistant_id"] == "resume-ask" and body["config"]["tags"] == ["eval", "ask-grounding"]
    assert body["config"]["metadata"] == {"dataset": "ask-grounding", "dataset_version": manifest["version"],
                                          "eval_split": "dev", "example_id": row["id"]}
    assert body["input"]["messages"][0]["content"].endswith(f"(The visitor is looking at {row['inputs']['looking']}.)")

    assert re.fullmatch(rf"ask-grounding@{manifest['version']}/dev/\d{{8}}T\d{{6}}Z-0123456789ab\.json",
                        str(path.relative_to(tmp_path / "evals")))
    assert json.loads(path.read_text()) == result
    dev = [r for r in rows("ask-grounding") if r["split"] == "dev"]
    assert result["examples_run"] == result["examples_in_split"] == len(dev) and result["partial"] is False
    assert result["revision"] == "0123456789ab" and result["dataset_sha256"] == manifest["examples_sha256"]
    summary = result["summary"]
    assert summary["n"] == len(dev) and summary["runs"] == {"success": len(dev)}
    for name in ("answer_correct", "declined", "number_grounding"):
        assert summary["evaluators"][name]["mean"] == 1.0, name
    assert summary["evaluators"]["answer_correct"]["n"] + summary["evaluators"]["declined"]["n"] == len(dev)
    assert summary["evaluators"]["tool_call_validity"]["n"] == 0 and summary["evaluators"]["tool_call_validity"]["none"] == len(dev)
    assert summary["models"]["agent"] == "nemotron-3-nano-omni" and summary["models"]["answered"] == ["nemotron-3-nano-omni"]
    assert summary["latency_s"]["n"] == len(dev) and summary["latency_s"]["median"] >= 0
    assert result["context"]["notes"].startswith("# Public résumé context")
    first = result["examples"][0]
    assert first["thread_id"].startswith("t-") and first["run_id"] == "run-1" and "notes" not in first
    assert first["scores"]["answer_correct"]["score"] == 1 and first["passages"] and first["retrieved"]


def test_wrong_answers_and_a_failed_run_count_against_the_dataset_instead_of_dropping_out(tmp_path):
    wrong = Server(lambda q: "Nine hundred.")
    result, _ = go(args_for("ask-grounding", "--limit", "6", tmp_path=tmp_path), wrong, retrieval=Stub(
        {r["inputs"]["question"]: [] for r in rows("ask-grounding")}))
    evaluators = result["summary"]["evaluators"]
    assert evaluators["answer_correct"]["mean"] == 0 and evaluators["answer_correct"]["pass"] == 0
    assert result["partial"] is True and result["examples_run"] == 6
    down = Server(lambda q: "", status=500)
    result, _ = go(args_for("ask-grounding", "--limit", "4", tmp_path=tmp_path), down, retrieval=Stub(
        {r["inputs"]["question"]: [] for r in rows("ask-grounding")}))
    assert result["summary"]["runs"] == {"refused": 4}
    assert result["examples"][0]["error"].startswith("500") and result["examples"][0]["answer"] == ""
    assert result["summary"]["evaluators"]["answer_correct"]["n"] + result["summary"]["evaluators"]["declined"]["n"] == 4


def test_ids_and_kinds_pick_the_examples_and_make_the_run_partial(tmp_path):
    server = Server(lambda q: "x")
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    result, _ = go(args_for("ask-grounding", "--ids", "u-salary,ask-grounding.u-users", tmp_path=tmp_path), server, retrieval=stub)
    assert [e["id"] for e in result["examples"]] == ["ask-grounding.u-salary", "ask-grounding.u-users"] and result["partial"]
    result, _ = go(args_for("ask-grounding", "--kind", "name", tmp_path=tmp_path), server, retrieval=stub)
    assert {e["kind"] for e in result["examples"]} == {"name"}


# ---- the held-out split ----

def test_the_heldout_split_runs_only_with_an_explicit_flag_and_its_runs_say_so(tmp_path):
    server = Server(lambda q: "x")
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    with pytest.raises(SystemExit, match="only with --heldout"):
        go(args_for("ask-grounding", "--split", "heldout", tmp_path=tmp_path), server, retrieval=stub)
    with pytest.raises(SystemExit, match="goes with --split heldout"):
        go(args_for("ask-grounding", "--heldout", tmp_path=tmp_path), server, retrieval=stub)
    assert not server.requests
    result, path = go(args_for("ask-grounding", "--split", "heldout", "--heldout", "--limit", "3", tmp_path=tmp_path), server, retrieval=stub)
    assert result["split"] == "heldout" and "/heldout/" in str(path)
    assert {b["config"]["metadata"]["eval_split"] for b in server.bodies} == {"heldout"}
    assert all(e["split"] == "heldout" for e in result["examples"])


def test_an_empty_dataset_an_unknown_one_and_an_agent_without_a_key_are_refused(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="no examples"):
        go(args_for("gtm-tasks", tmp_path=tmp_path), Server(lambda q: "x"))
    with pytest.raises(SystemExit, match="no dataset 'nope'"):
        go(args_for("nope", tmp_path=tmp_path), Server(lambda q: "x"))
    monkeypatch.delenv("EVAL_KEY_RESUME_VISITORS")
    server = Server(lambda q: "x")
    with pytest.raises(SystemExit, match="EVAL_KEY_RESUME_VISITORS"):
        go(args_for("ask-grounding", tmp_path=tmp_path), server, retrieval=Stub({}))
    assert not server.bodies
    monkeypatch.setenv("CORPUS_KEY_RESUME_VISITORS", "corpus-key")                      # run_corpus's name works too
    result, _ = go(args_for("ask-grounding", "--limit", "1", tmp_path=tmp_path), server,
                   retrieval=Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")}))
    assert result["examples_run"] == 1 and server.requests[-1].headers["authorization"] == "Bearer corpus-key"


# ---- retrieval, tool calls, traces and judges ----

def test_retrieval_only_needs_no_server_and_scores_only_what_needs_no_answer(tmp_path):
    ask = {r["inputs"]["question"]: r for r in rows("ask-retrieval") if r["split"] == "heldout"}
    stub = Stub({q: [p for g in r["reference"]["docs"] for p in g] for q, r in ask.items()})

    def refuse(request):
        raise AssertionError("no request goes to a server")

    args = args_for("ask-retrieval", "--split", "heldout", "--heldout", "--retrieval-only", tmp_path=tmp_path)
    result, _ = asyncio.run(runner.run(args, httpx.AsyncClient(transport=httpx.MockTransport(refuse)), retrieval=stub))
    assert result["mode"] == "retrieval-only" and result["server"] is None and result["summary"]["latency_s"]["n"] == 0
    names = set(result["summary"]["evaluators"])
    assert names == {"retrieval", "retrieval_candidates"}
    retrieval = result["summary"]["evaluators"]["retrieval"]
    assert retrieval["mean"] == 1.0 and retrieval["pass"] == retrieval["n"] == len(ask)
    assert retrieval["extras"]["hit_at_k"] == 1 and retrieval["extras"]["mrr"] > 0 and retrieval["by_kind"]["multi"]["n"] == 6


def test_retrieval_only_is_refused_for_a_dataset_with_nothing_to_score_without_a_model(tmp_path):
    with pytest.raises(SystemExit, match="no evaluator that needs no model"):
        asyncio.run(runner.run(args_for("ask-grounding", "--retrieval-only", tmp_path=tmp_path), None, retrieval=Stub({})))


def test_tool_calls_come_from_the_thread_and_the_trajectory_is_scored(tmp_path):
    tool = {r["inputs"]["question"]: r for r in rows("ask-tool-use") if r["split"] == "dev"}
    history = [q for q, r in tool.items() if r["kind"] == "history"]
    server = Server(lambda q: "It was 512 MiB.", calls=lambda q: [("search_knowledge", {"query": q, "base": "library-resume-archive"},
                                                                  "memory 512 MiB")] if q in history else [])
    result, _ = go(args_for("ask-tool-use", tmp_path=tmp_path), server)
    scores = result["summary"]["evaluators"]
    assert scores["trajectory"]["mean"] == 1.0 and scores["trajectory"]["n"] == len(tool)
    assert scores["tool_call_validity"]["n"] == len(history) and scores["tool_call_validity"]["mean"] == 1.0
    assert scores["policy_compliance"]["n"] == 0                              # no trace folder: no policy record
    one = next(e for e in result["examples"] if e["kind"] == "history")
    assert one["tool_calls"][0]["name"] == "search_knowledge" and one["tool_calls"][0]["result"] == "memory 512 MiB"


def test_a_run_that_calls_a_forbidden_tool_fails_its_trajectory(tmp_path):
    server = Server(lambda q: "Done.", calls=lambda q: [("execute", {"command": "ls"}, "files")])
    result, _ = go(args_for("ask-tool-use", "--kind", "current", tmp_path=tmp_path), server)
    assert result["summary"]["evaluators"]["trajectory"]["mean"] == 0
    assert "forbidden call: execute" in result["examples"][0]["scores"]["trajectory"]["comment"]


def test_traces_found_by_run_id_add_what_a_client_cannot_see(tmp_path):
    folder = tmp_path / "traces" / "2026-11-30" / "resume-ask"
    folder.mkdir(parents=True)
    denial = {"policy": {"counts": {"allow": 0, "ask": 0, "deny": 1},
                         "decisions": [{"action": "tool.call", "resource": {"type": "tool", "name": "execute"}, "effect": "deny",
                                        "rules": ["no-shell"], "at": "t"}]},
              "answers": [], "calls": [{"model": "nemotron-3-super", "latency_s": 2.0}], "duration_s": 7.5, "cost": 0.01,
              "revision": "abcdef123456", "metadata": {"eval_split": "dev"}}
    (folder / "run-1.json").write_text(json.dumps(denial))
    server = Server(lambda q: "Done.", calls=lambda q: [("execute", {"command": "ls"}, "files")])
    result, _ = go(args_for("ask-tool-use", "--limit", "2", "--traces", str(tmp_path / "traces"), tmp_path=tmp_path), server)
    merged_record = next(e for e in result["examples"] if e["run_id"] == "run-1")
    assert merged_record["policy"]["counts"]["deny"] == 1 and merged_record["server_duration_s"] == 7.5
    assert merged_record["models"] == ["nemotron-3-nano-omni", "nemotron-3-super"]
    assert merged_record["scores"]["policy_compliance"]["score"] == 0               # the denied execute ran
    other = next(e for e in result["examples"] if e["run_id"] == "run-2")
    assert other["scores"]["policy_compliance"]["score"] is None                    # no trace for this run
    assert result["revision"] == "abcdef123456"                                     # the trace's, over the server's /info


def test_the_judges_run_only_when_asked_and_their_verdicts_are_scores(tmp_path, monkeypatch):
    monkeypatch.setenv("JUDGE_BASE_URL", "http://judge.test/v1")
    monkeypatch.setenv("JUDGE_MODEL", "judge-model")
    found = {name: judge(name) for name in ("groundedness", "answer_quality")}
    for module in found.values():
        module.chat = lambda messages, config: '{"reason": "fine", "verdict": "pass"}'
    grounding = {r["inputs"]["question"]: r for r in rows("ask-grounding")}
    server = Server(lambda q: right_answer(grounding[q]))
    stub = Stub({q: [] for q in grounding})
    plain, _ = go(args_for("ask-grounding", "--limit", "3", tmp_path=tmp_path), server, retrieval=stub)
    assert "groundedness" not in plain["summary"]["evaluators"] and plain["summary"]["models"]["judge"] is None
    judged, _ = go(args_for("ask-grounding", "--limit", "3", "--judge", tmp_path=tmp_path), server, retrieval=stub, judges=found)
    assert judged["summary"]["evaluators"]["groundedness"]["mean"] == 1.0 and judged["summary"]["models"]["judge"] == ["judge-model"]
    assert judged["examples"][0]["scores"]["answer_quality"]["comment"] == "fine"


# ---- arms: eval-only sibling agents ----

def grounding_run(tmp_path, *argv, server, limit="3"):
    stub = Stub({r["inputs"]["question"]: [] for r in rows("ask-grounding")})
    return go(args_for("ask-grounding", *(["--limit", limit] if limit else []), *argv, tmp_path=tmp_path), server, retrieval=stub)


def test_an_arm_runs_every_example_on_its_sibling_and_says_so_in_the_result(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.evalkit, "utc", lambda now=None: "20261208T100000Z")
    server = Server(lambda q: "x", agents=(LIVE, sibling("haiku"), sibling("super", model="nemotron-3-super")))
    result, path = grounding_run(tmp_path, "--arm", "haiku", server=server)
    assert {b["assistant_id"] for b in server.bodies} == {"resume-ask-eval-haiku"}
    body = server.bodies[0]
    assert body["config"]["run_name"] == "resume-ask-eval-haiku" and body["config"]["tags"] == ["eval", "ask-grounding", "arm:haiku"]
    assert body["config"]["metadata"]["eval_arm"] == "haiku"
    assert result["arm"] == "haiku" and result["agent"] == "resume-ask-eval-haiku" and result["agent_live"] == "resume-ask"
    assert result["eval_record_hash"] == HASH and result["summary"]["models"]["agent"] == "claude-haiku-5-5"
    assert {e["agent_id"] for e in result["examples"]} == {"resume-ask-eval-haiku"}
    assert path.name == "20261208T100000Z-0123456789ab-haiku.json" and json.loads(path.read_text()) == result
    other, other_path = grounding_run(tmp_path, "--arm", "super", server=server)
    live, live_path = grounding_run(tmp_path, server=server)
    assert len({path, other_path, live_path}) == 3 and live_path.name == "20261208T100000Z-0123456789ab.json"   # no collision
    assert live["arm"] == "live" and live["agent"] == "resume-ask" and server.bodies[-1]["assistant_id"] == "resume-ask"
    assert server.bodies[-1]["config"]["tags"] == ["eval", "ask-grounding"] and "eval_arm" not in server.bodies[-1]["config"]["metadata"]
    assert other["summary"]["models"]["agent"] == "nemotron-3-super"


@pytest.mark.parametrize("agents, why", [
    ((LIVE,), "resume-ask-eval-haiku is not on the server"),
    ((LIVE, sibling("haiku", of="quantlay-desk")), "an eval sibling of 'quantlay-desk', not of resume-ask"),
    ((LIVE, sibling("haiku", eval_arm="super")), "says it is the arm 'super'"),
    ((LIVE, sibling("haiku", record_hash="f" * 64)), "eval_record_hash ffffffffffff is not resume-ask's 0123456789ab"),
    ((LIVE, sibling("haiku", record_hash=None)), "has no eval_record_hash"),
    ((AGENT, sibling("haiku")), "resume-ask has no eval_record_hash"),
])
def test_an_arm_is_refused_unless_its_sibling_is_the_live_agent_but_for_its_model(tmp_path, agents, why):
    server = Server(lambda q: "x", agents=agents)
    with pytest.raises(SystemExit, match=re.escape(why)):
        grounding_run(tmp_path, "--arm", "haiku", server=server)
    assert not server.bodies and not any(r.url.path == "/threads" for r in server.requests)       # nothing ran


def test_an_arm_name_and_where_it_may_run_are_checked_before_anything_is_sent(tmp_path):
    server = Server(lambda q: "x", agents=(LIVE, sibling("haiku")))
    for bad in ("live", "a/b", "-x"):
        with pytest.raises(SystemExit, match="--arm"):
            go(args_for("ask-grounding", f"--arm={bad}", tmp_path=tmp_path), server, retrieval=Stub({}))
    with pytest.raises(SystemExit, match="does not go with --retrieval-only"):
        go(args_for("ask-retrieval", "--arm", "haiku", "--retrieval-only", tmp_path=tmp_path), server, retrieval=Stub({}))
    assert not server.requests


def test_an_agent_without_a_key_is_skipped_before_its_arm_is_looked_for(tmp_path, monkeypatch):
    monkeypatch.delenv("EVAL_KEY_RESUME_VISITORS")
    server = Server(lambda q: "x", agents=(LIVE,))
    with pytest.raises(SystemExit, match="nothing to run"):
        grounding_run(tmp_path, "--arm", "haiku", server=server)


def test_the_evidence_keeps_each_arms_runs_apart(tmp_path, monkeypatch):
    evidence = load("scripts/evidence.py", "evidence")
    server = Server(lambda q: "x", agents=(LIVE, sibling("haiku")))
    for stamp, arm in (("20261208T100000Z", "haiku"), ("20261208T100100Z", None), ("20261208T100200Z", "haiku")):
        monkeypatch.setattr(runner.evalkit, "utc", lambda now=None, stamp=stamp: stamp)
        grounding_run(tmp_path, *(["--arm", arm] if arm else []), server=server, limit=None)
    found, _ = evidence.latest(tmp_path / "evals", lambda name: None)
    assert {key[-1]: len(runs) for key, runs in found.items()} == {"haiku": 2, "live": 1}


# ---- timings and tokens ----

def test_the_tokens_of_a_run_are_summed_over_its_ai_messages_and_none_when_the_server_does_not_say():
    usage = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110, "input_token_details": {"cache_read": 60, "cache_creation": 5}}
    values = {"messages": [
        {"type": "human", "content": "q"},
        {"type": "ai", "content": "", "tool_calls": [{"name": "grep", "args": {}, "id": "1"}], "usage_metadata": usage},
        {"type": "tool", "tool_call_id": "1", "content": "found"},
        {"type": "ai", "content": "a", "usage_metadata": {"input_tokens": 150, "output_tokens": 20,
                                                          "input_token_details": {"cache_read": 100}}}]}
    found = runner.collect(values)
    assert (found["input_tokens"], found["output_tokens"], found["cache_read_tokens"], found["cache_creation_tokens"],
            found["model_calls"]) == (250, 30, 160, 5, 2)
    # Anthropic through LangChain lists the cache writes by TTL: `cache_creation` is what the split leaves (here nothing)
    ttl = {"input_tokens": 12339, "output_tokens": 128, "input_token_details": {
        "cache_read": 11914, "cache_creation": 0, "ephemeral_5m_input_tokens": 423, "ephemeral_1h_input_tokens": 0}}
    more = runner.collect({"messages": [{"type": "ai", "content": "a", "usage_metadata": ttl},
                                        {"type": "ai", "content": "b", "usage_metadata": {
                                            "input_tokens": 1, "input_token_details": {"cache_creation": 7, "ephemeral_1h_input_tokens": 3}}}]})
    assert more["cache_creation_tokens"] == 423 + 7 + 3 and more["cache_read_tokens"] == 11914 and more["input_tokens"] == 12340
    bare = runner.collect({"messages": [{"type": "human", "content": "q"}, {"type": "ai", "content": "a"}]})
    assert (bare["input_tokens"], bare["output_tokens"], bare["cache_read_tokens"], bare["cache_creation_tokens"],
            bare["model_calls"]) == (None, None, None, None, 1)
    odd = runner.collect({"messages": [{"type": "ai", "content": "a", "usage_metadata": {"input_tokens": "many", "output_tokens": None,
                                                                                      "input_token_details": None}}]})
    assert odd["input_tokens"] is None and odd["output_tokens"] is None and odd["cache_read_tokens"] is None
    nothing = runner.collect(None)
    assert nothing["model_calls"] == 0 and nothing["input_tokens"] is None


def test_tokens_and_the_time_to_the_first_ai_chunk_are_recorded_and_summarised(tmp_path):
    usage = {"input_tokens": 1000, "output_tokens": 50, "input_token_details": {"cache_read": 800}}
    server = Server(lambda q: "x", usage=usage, chunks=True)
    result, _ = grounding_run(tmp_path, server=server, limit="4")
    assert server.bodies[0]["stream_mode"] == ["values", "messages-tuple"]
    for e in result["examples"]:
        assert 0 <= e["ttft_s"] <= e["latency_s"] and e["input_tokens"] == 1000 and e["output_tokens"] == 50
        assert e["cache_read_tokens"] == 800 and e["cache_creation_tokens"] is None and e["model_calls"] == 1
        assert e["started_at"].endswith("Z") and e["agent_id"] == "resume-ask" and e["retrieval_s"] == 0.25
        assert e["passages_n"] == 1 and e["passages_tokens"] == 0                     # the stub's passages are empty text
    summary = result["summary"]
    assert summary["input_tokens"] == {"n": 4, "mean": 1000, "min": 1000, "p50": 1000, "p90": 1000, "p95": 1000, "p99": 1000,
                                       "max": 1000, "median": 1000}
    assert summary["output_tokens"]["p99"] == 50 and summary["retrieval_s"]["p95"] == 0.25 and summary["ttft_s"]["n"] == 4
    assert "server_duration_s" not in summary                                         # no --traces
    table = runner.table(summary)
    assert "p50" in table and "p95" in table and "p99" in table and "ttft_s" in table and "latency_s" in table


def test_a_stream_with_no_messages_events_has_no_ttft_and_a_refused_run_has_none_either(tmp_path):
    result, _ = grounding_run(tmp_path, server=Server(lambda q: "x"), limit="2")
    assert [e["ttft_s"] for e in result["examples"]] == [None, None] and result["summary"]["ttft_s"]["n"] == 0
    assert result["summary"]["ttft_s"]["p50"] is None
    down, _ = grounding_run(tmp_path, server=Server(lambda q: "", status=500), limit="2")
    assert [e["ttft_s"] for e in down["examples"]] == [None, None] and down["examples"][0]["input_tokens"] is None


def test_the_first_ai_message_chunk_is_where_the_time_to_first_token_stops():
    chunk = runner.streams_ai_chunk
    ai_tuple = json.dumps([{"type": "AIMessageChunk", "content": ""}, {"langgraph_node": "model"}])
    assert chunk("messages", ai_tuple) and chunk("messages/partial", json.dumps([{"type": "ai", "content": "x"}]))
    assert not chunk("messages", json.dumps([{"type": "human", "content": "q"}, {}]))
    assert not chunk("messages", json.dumps([{"type": "tool", "content": "t"}, {}]))
    assert not chunk("messages/metadata", ai_tuple) and not chunk("values", ai_tuple) and not chunk("messages", "not json")
    assert not chunk("messages", "[]") and not chunk("messages", "7")


def test_ttft_is_measured_from_the_start_to_the_first_ai_chunk_not_to_an_earlier_event():
    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'event: metadata\ndata: {"run_id": "r1"}\n\n'
            yield b'event: messages\ndata: [{"type": "human", "content": "q"}, {}]\n\n'
            await asyncio.sleep(0.15)
            yield b'event: messages\ndata: [{"type": "AIMessageChunk", "content": "It"}, {}]\n\n'
            await asyncio.sleep(0.15)
            yield b'event: values\ndata: {"messages": [{"type": "ai", "content": "It is."}]}\n\n'

    async def go_slow():
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Slow())))
        started = time.monotonic()
        found = await runner.stream_run(client, "http://fake", {}, "t-1", {}, started)
        return found, time.monotonic() - started

    (status, values, error, run_id, ttft), total = asyncio.run(go_slow())
    assert (status, error, run_id) == ("success", None, "r1") and values["messages"][0]["content"] == "It is."
    assert 0.15 <= ttft < total - 0.1


# ---- percentiles ----

def test_the_distribution_of_a_hundred_numbers_has_the_nearest_rank_percentiles():
    found = kit.latency(list(range(100, 0, -1)))
    assert found == {"n": 100, "mean": 50.5, "min": 1, "p50": 50, "p90": 90, "p95": 95, "p99": 99, "max": 100, "median": 50}
    assert kit.latency([2.0, 4.0, 6.0]) == {"n": 3, "mean": 4.0, "min": 2.0, "p50": 4.0, "p90": 6.0, "p95": 6.0, "p99": 6.0,
                                            "max": 6.0, "median": 4.0}
    assert kit.latency([0.1234, 0.5678]) == {"n": 2, "mean": 0.346, "min": 0.123, "p50": 0.123, "p90": 0.568, "p95": 0.568,
                                             "p99": 0.568, "max": 0.568, "median": 0.123}
    assert kit.latency([7]) == {"n": 1, "mean": 7, "min": 7, "p50": 7, "p90": 7, "p95": 7, "p99": 7, "max": 7, "median": 7}
    assert kit.latency([]) == {"n": 0, "mean": None, "min": None, "p50": None, "p90": None, "p95": None, "p99": None, "max": None,
                               "median": None}
    assert kit.latency([None, 3, None])["n"] == 1


# ---- the pieces ----

def test_collect_takes_the_answer_calls_and_models_from_the_messages_the_run_added():
    values = {"messages": [
        {"type": "human", "content": "old"}, {"type": "ai", "content": "older answer"},
        {"type": "human", "content": "new"},
        {"type": "ai", "content": "", "tool_calls": [{"name": "grep", "args": {"pattern": "x"}, "id": "1"}],
         "invalid_tool_calls": [{"name": "ls", "error": "bad"}], "response_metadata": {"model_name": "m1"}},
        {"type": "tool", "tool_call_id": "1", "content": [{"type": "text", "text": "found"}], "status": "error"},
        {"type": "ai", "content": [{"type": "text", "text": "Final "}, {"type": "text", "text": "answer. "}],
         "response_metadata": {"model": "m2"}}]}
    found = runner.collect(values)
    assert found["answer"] == "Final answer." and found["models"] == ["m1", "m2"]
    assert found["tool_calls"] == [{"name": "grep", "args": {"pattern": "x"}, "id": "1", "result": "found", "status": "error"}]
    assert found["invalid_tool_calls"] == [{"name": "ls", "error": "bad"}]
    assert runner.collect(None)["answer"] == "" and runner.collect({"messages": []})["tool_calls"] == []


def test_the_summary_counts_scored_unscored_and_passing_examples_by_kind():
    examples = [{"kind": "a", "scores": {"e": {"score": 1.0, "extra": {"hit": 1, "label": "x"}}}},
                {"kind": "a", "scores": {"e": {"score": 0.5, "extra": {"hit": 0}}}},
                {"kind": "b", "scores": {"e": {"score": None}}}, {"kind": "b", "scores": {}}]
    summary = kit.summarize(examples, ["e"])["e"]
    assert (summary["n"], summary["none"], summary["mean"], summary["pass"]) == (2, 2, 0.75, 1)
    assert summary["by_kind"] == {"a": {"n": 2, "mean": 0.75, "pass": 1}} and summary["extras"] == {"hit": 0.5}
    assert kit.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10 and kit.percentile([1, 2, 3, 4], 50) == 2
    assert kit.percentile([], 50) is None


def test_an_evaluator_that_raises_scores_nothing_and_says_so():
    class Broken:
        @staticmethod
        def perform_eval(run, example):
            raise KeyError("boom")

    assert kit.score(Broken, {}, {}) == {"score": None, "comment": "the evaluator raised KeyError: 'boom'"}


# ---- the in-process retrieval ----

def hashed(texts, dims=64):
    out = []
    for text in texts:
        vector = [0.01] * dims
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % dims] += 1.0
        out.append(vector)
    return out


@pytest.fixture(scope="module")
def retrieval():
    pytest.importorskip("deepagents")
    return runner.Retrieval(CORPUS, embed=hashed, dims=64)


def test_in_process_retrieval_runs_retrieve_firsts_search_and_budget_on_the_corpus(retrieval):
    found = retrieval.run("How much memory does one sandbox get in the harness?")
    assert 1 <= len(found["retrieved"]) <= 4 and len(found["passages"]) <= 8                 # retrieve-first's budget
    assert set(found["retrieved"]) <= set(found["candidates"]) and all(p.endswith(".md") and p.startswith("/") for p in found["candidates"])
    assert "/harness/earlier-wording.md" not in found["candidates"]                          # superseded: only in the archive
    assert any("sandbox" in p.lower() for p in found["passages"])
    assert retrieval.first.budget.passages == 8 and retrieval.first.budget.documents == 4 and retrieval.first.budget.tokens == 6000


def test_the_retrieval_is_timed_and_its_passages_counted(retrieval):
    found = retrieval.run("How much memory does one sandbox get in the harness?")
    assert found["retrieval_s"] > 0 and found["passages_n"] == len(found["passages"]) >= 1
    assert found["passages_tokens"] == sum(len(text) // 4 for text in found["passages"]) > 0


def test_a_history_question_is_measured_on_the_archive(retrieval):
    found = retrieval.run("How much memory did a sandbox get in the earlier wording?", "archive")
    assert found["retrieved"] == ["/harness/earlier-wording.md"]
    live = retrieval.run("How much memory did a sandbox get in the earlier wording?")
    assert "/harness/earlier-wording.md" not in live["retrieved"]


def test_the_corpus_that_loads_is_the_one_the_manifests_cite(retrieval):
    manifest = json.loads((EVALS / "datasets" / "ask-retrieval" / "manifest.json").read_text())
    assert manifest["source"]["corpus"]["path"] == "evals/corpora/resume" and retrieval.corpus == str(CORPUS)
    assert ROOT.joinpath(manifest["source"]["corpus"]["path"]).is_dir()


# ---- ask-trajectory: measured on its own two-library snapshot ----

def test_a_dataset_with_two_library_snapshots_is_measured_on_them(tmp_path):
    manifest, _ = runner.evalkit.dataset("ask-trajectory")
    args = runner.use_snapshots(runner.parser().parse_args(["ask-trajectory"]), manifest)
    assert args.corpus.endswith("evals/corpora/resume-2026-12-08") and args.docs_corpus.endswith("evals/corpora/resume-docs-2026-12-08")
    given = runner.use_snapshots(runner.parser().parse_args(["ask-trajectory", "--corpus", "/x", "--docs-corpus", "/y"]), manifest)
    assert (given.corpus, given.docs_corpus) == ("/x", "/y")                 # the command line wins
    plain = runner.use_snapshots(runner.parser().parse_args(["ask-retrieval"]), runner.evalkit.dataset("ask-retrieval")[0])
    assert plain.corpus == runner.DEFAULT_CORPUS and not plain.docs_corpus    # a dataset without snapshots keeps the default


def test_ask_trajectory_runs_without_retrieval_and_reports_every_kind(tmp_path):
    trajectory = {r["inputs"]["question"]: r for r in rows("ask-trajectory") if r["split"] == "dev"}
    server = Server(lambda q: trajectory[q]["reference"]["answer_key"])
    result, _ = go(args_for("ask-trajectory", "--no-retrieval", tmp_path=tmp_path), server)
    summary = result["summary"]["evaluators"]
    assert result["summary"]["n"] == 32 and summary["answer_graded"]["mean"] == 1 and summary["answer_correct"]["pass"] == 32
    assert summary["turnover"]["mean"] == 0 and summary["turnover"]["none"] == sum(not r["reference"]["forbidden"] for r in trajectory.values())   # nothing listed: no data
    assert summary["complete_retrieval"]["n"] == 0 and summary["complete_retrieval"]["none"] == 32     # no retrieval, no data: never a zero
    assert summary["answer_graded"]["by_kind"].keys() == {"single_fact", "what_changed", "multi_step", "turnover_trap"}


# ---- rankers and a second library in the in-process retrieval ----

CONCEPTS = {"pressure": 0, "sacks": 0, "edge": 0, "budget": 1, "salary": 1, "cap": 1, "rain": 2, "snow": 2}
ASKED = "pressure sacks edge"           # cosine: a 0.95, c 0.60, b 0.56; a links to b


def concepts(texts):
    out = []
    for text in texts:
        vector = [0.0] * 3 + [0.05]
        for word in re.findall(r"[a-z]+", text.lower()):
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        out.append(vector)
    return out


@pytest.fixture
def notes(tmp_path):
    root = tmp_path / "notes"
    for name, text in {"x/a.md": "# Alpha notes\n\nPressure sacks edge, and [budget](b.md).\n",
                       "x/b.md": "# Money\n\nPressure edge: budget salary cap.\n",
                       "x/c.md": "# Weather\n\nPressure sacks edge, rain snow rain snow.\n"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "docs"
    (root / "quantlay").mkdir(parents=True)
    (root / "quantlay" / "README.md").write_text("# Quantlay README\n\nThe session budget is the salary cap of a run.\n")
    for i in range(6):                                                           # more documents than one mount's budget takes
        (root / "quantlay" / f"page{i}.md").write_text(f"# Page {i}\n\nPressure sacks edge, a budget, page {i}.\n")
    (root / "SOURCES.json").write_text("{}\n")
    (root / "manifest.yaml").write_text('"/SOURCES.json":\n  public: false\n')
    return root


def test_the_ranker_orders_the_candidates_the_search_found_and_the_budget_meets_that_order(notes):
    pytest.importorskip("deepagents")
    cosine = runner.Retrieval(notes, embed=concepts, dims=4)
    euler = runner.Retrieval(notes, embed=concepts, dims=4, ranker="euler_frenet")
    assert cosine.ranker == "cosine" and euler.ranker == "euler_frenet"
    assert cosine.run(ASKED)["candidates"] == ["/x/a.md", "/x/c.md", "/x/b.md"]
    assert euler.run(ASKED)["candidates"] == ["/x/a.md", "/x/b.md", "/x/c.md"]              # the link lifts b over the weather
    for retrieval, admitted in ((cosine, ["/x/a.md", "/x/c.md"]), (euler, ["/x/a.md", "/x/b.md"])):
        retrieval.first.budget = type(retrieval.first.budget)(passages=2)                   # a budget of two passages
        found = retrieval.run(ASKED)
        assert found["retrieved"] == admitted and found["passages_n"] == 2 and len(found["passages"]) == 2


def test_a_ranker_that_cannot_run_is_an_error_in_the_retrieval_and_never_a_quiet_cosine_order(notes, tmp_path):
    pytest.importorskip("deepagents")
    retrieval = runner.Retrieval(notes, embed=concepts, dims=4, ranker="rerank")             # no rerank server in the settings
    with pytest.raises(LookupError, match="HARNESS_RERANK_URL"):
        retrieval.run(ASKED)
    args = args_for("ask-retrieval", "--limit", "2", "--retrieval-only", "--ranker", "rerank", tmp_path=tmp_path)
    result, _ = asyncio.run(runner.run(args, None, retrieval=retrieval))
    assert len(result["examples"]) == 2 and all("HARNESS_RERANK_URL" in e["retrieval_error"] for e in result["examples"])
    scored = result["summary"]["evaluators"]["retrieval"]
    assert scored["n"] == 0 and scored["none"] == 2                                           # no retrieval: nothing to score, never a cosine score


def test_a_second_library_is_searched_after_the_notes_each_with_a_budget_of_its_own(notes, docs):
    pytest.importorskip("deepagents")
    alone = runner.Retrieval(notes, embed=concepts, dims=4)
    both = runner.Retrieval(notes, embed=concepts, dims=4, docs=docs)
    assert both.paths == ("/library/resume/", "/library/resume-docs/") and both.docs_corpus == str(docs)    # the agent's order
    assert alone.paths == ("/library/resume/",) and alone.docs_corpus is None
    assert both.first.archives == ("library-resume-archive",) and both.first.paths == both.paths
    found, notes_only = both.run(ASKED), alone.run(ASKED)
    docs_mount = "/library/resume-docs/"                                  # the metrics: the notes', then the docs', in reading order
    assert found["retrieved"][:len(notes_only["retrieved"])] == notes_only["retrieved"]
    assert found["retrieved"][len(notes_only["retrieved"]):] == [d for d in found["mounts"][docs_mount]["retrieved"] if d not in notes_only["retrieved"]]
    assert found["candidates"][:len(notes_only["candidates"])] == notes_only["candidates"]
    assert set(found["mounts"]) == set(both.paths) and found["mounts"]["/library/resume/"]["retrieved"] == found["retrieved"][:len(found["mounts"]["/library/resume/"]["retrieved"])]
    shown = found["mounts"]["/library/resume-docs/"]["retrieved"]
    assert shown and len(shown) <= 4 and all(p.startswith("/quantlay/") for p in shown) and "/SOURCES.json" not in shown
    assert len(found["passages"]) == found["passages_n"] == len(notes_only["passages"]) + len(shown) <= 16      # what the model was given
    assert found["passages"][:len(notes_only["passages"])] == notes_only["passages"]                        # the notes first
    assert found["passages_tokens"] == sum(len(t) // 4 for t in found["passages"]) > notes_only["passages_tokens"]
    assert "mounts" not in notes_only


def test_a_ranker_and_a_second_library_go_together(notes, docs):
    pytest.importorskip("deepagents")
    both = runner.Retrieval(notes, embed=concepts, dims=4, docs=docs, ranker="euler_frenet")
    found = both.run(ASKED)
    assert found["mounts"]["/library/resume/"]["candidates"] == ["/x/a.md", "/x/b.md", "/x/c.md"]       # the notes' own order
    assert found["candidates"][:3] == ["/x/a.md", "/x/b.md", "/x/c.md"] and len(found["candidates"]) > 3   # then the docs'
    assert set(found["mounts"]["/library/resume-docs/"]["candidates"]) >= set(found["mounts"]["/library/resume-docs/"]["retrieved"])


def test_the_runner_takes_a_ranker_and_a_docs_corpus_and_a_rerank_server():
    args = runner.parser().parse_args(["ask-retrieval", "--ranker", "euler_frenet", "--docs-corpus", "/tmp/docs",
                                       "--rerank-url", "http://rerank.test/v1"])
    assert (args.ranker, args.docs_corpus, args.rerank_url) == ("euler_frenet", "/tmp/docs", "http://rerank.test/v1")
    default = runner.parser().parse_args(["ask-retrieval"])
    assert (default.ranker, default.docs_corpus, default.rerank_url) == (None, None, None)
    with pytest.raises(SystemExit):
        runner.parser().parse_args(["ask-retrieval", "--ranker", "bm25"])


def test_the_in_process_retrieval_is_built_with_the_ranker_the_environment_can_serve(monkeypatch):
    monkeypatch.delenv("HARNESS_RERANK_URL", raising=False)
    monkeypatch.delenv("HARNESS_EMBED_URL", raising=False)
    args = runner.parser().parse_args(["ask-retrieval", "--embed-url", "http://embed.test/v1"])
    with pytest.raises(SystemExit, match="--rerank-url or HARNESS_RERANK_URL"):
        runner.build_retrieval(args, "rerank")
    with pytest.raises(SystemExit, match="--embed-url or HARNESS_EMBED_URL"):
        runner.build_retrieval(runner.parser().parse_args(["ask-retrieval"]), "euler_frenet")


# ---- the ranker a run is on ----

def retrieval_only(tmp_path, *argv, **more):
    stub = Stub({r["inputs"]["question"]: [p for g in r["reference"]["docs"] for p in g]
                 for r in rows("ask-retrieval") if r["split"] == "dev" and r["reference"].get("docs")})
    args = args_for("ask-retrieval", "--retrieval-only", "--limit", "3", *argv, tmp_path=tmp_path)
    return asyncio.run(runner.run(args, httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))),
                                  retrieval=stub, **more))


def test_a_run_records_its_ranker_in_the_result_the_file_name_and_the_retrieval(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.evalkit, "utc", lambda now=None: "20261208T100000Z")
    plain, plain_path = retrieval_only(tmp_path)
    assert plain["ranker"] == "cosine" and plain["agent_ranker"] is None and plain["retrieval"]["ranker"] == "cosine"
    assert plain_path.name == f"20261208T100000Z-{plain['revision']}.json"                                 # as it always was
    assert plain["retrieval"]["docs_corpus"] is None
    found, path = retrieval_only(tmp_path, "--ranker", "euler_frenet")
    assert found["ranker"] == "euler_frenet" and found["retrieval"]["ranker"] == "euler_frenet" and found["arm"] == "live"
    assert path.name == f"20261208T100000Z-{found['revision']}-euler_frenet.json" and path != plain_path
    assert json.loads(path.read_text())["ranker"] == "euler_frenet"
    other, other_path = retrieval_only(tmp_path, "--ranker", "rerank")
    assert other_path.name.endswith("-rerank.json") and len({plain_path, path, other_path}) == 3         # three rankers, three files


def test_an_arm_that_sets_a_ranker_is_measured_with_it_unless_the_flag_says_another(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.evalkit, "utc", lambda now=None: "20261208T100000Z")
    server = Server(lambda q: "x", agents=(LIVE, sibling("euler", retrieve_first_ranker="euler_frenet"),
                                           sibling("plain"), sibling("rr", retrieve_first_ranker="rerank")))
    result, path = grounding_run(tmp_path, "--arm", "euler", server=server)
    assert result["ranker"] == "euler_frenet" and result["agent_ranker"] == "euler_frenet" and result["arm"] == "euler"
    assert result["retrieval"]["ranker"] == "euler_frenet" and path.name.endswith("-euler-euler_frenet.json")
    named, _ = grounding_run(tmp_path, "--arm", "euler", "--ranker", "euler_frenet", server=server)
    assert named["ranker"] == "euler_frenet"
    plain, plain_path = grounding_run(tmp_path, "--arm", "plain", server=server)                  # an arm that sets none is cosine
    assert plain["ranker"] == "cosine" and plain["agent_ranker"] is None and plain_path.name.endswith("-plain.json")
    live, _ = grounding_run(tmp_path, server=server)
    assert live["ranker"] == "cosine" and live["arm"] == "live"
    assert grounding_run(tmp_path, "--arm", "rr", server=server)[0]["ranker"] == "rerank"


@pytest.mark.parametrize("argv, why", [
    (("--arm", "euler", "--ranker", "cosine"), "--ranker cosine is not the ranker of resume-ask-eval-euler (euler_frenet)"),
    (("--arm", "euler", "--ranker", "rerank"), "--ranker rerank is not the ranker of resume-ask-eval-euler (euler_frenet)"),
    (("--ranker", "euler_frenet"), "--ranker euler_frenet is not the ranker of resume-ask (cosine)"),
    (("--ranker", "rerank"), "would describe another retrieval than the one that answered"),
])
def test_a_ranker_other_than_the_one_that_answered_is_refused_before_anything_runs(tmp_path, argv, why):
    server = Server(lambda q: "x", agents=(LIVE, sibling("euler", retrieve_first_ranker="euler_frenet")))
    with pytest.raises(SystemExit, match=re.escape(why)):
        grounding_run(tmp_path, *argv, server=server)
    assert not server.bodies


def test_a_ranker_the_agent_declares_that_is_not_one_is_refused(tmp_path):
    pytest.importorskip("langchain_core")
    server = Server(lambda q: "x", agents=(LIVE, sibling("odd", retrieve_first_ranker="bm25")))
    with pytest.raises(SystemExit, match="ranker: 'bm25' is not a ranker"):
        grounding_run(tmp_path, "--arm", "odd", server=server)
    assert not server.bodies


def test_agents_of_different_rankers_are_not_run_as_one(tmp_path):
    pytest.importorskip("langchain_core")
    other = {"agent_id": "quantlay-desk", "metadata": {**AGENT["metadata"], "retrieve_first_ranker": "rerank"}}
    found = runner.ranker_of(runner.parser().parse_args(["ask-grounding"]), {"resume-ask": LIVE, "quantlay-desk": LIVE})
    assert found == ("cosine", None)
    with pytest.raises(SystemExit, match="different rankers"):
        runner.ranker_of(runner.parser().parse_args(["ask-grounding"]), {"resume-ask": LIVE, "quantlay-desk": other})


def test_the_judges_read_the_passages_the_served_model_was_given_when_the_trace_has_them():
    import asyncio
    seen = {}

    class Reads:
        @staticmethod
        def perform_eval(run, example=None):
            seen["passages"] = run["passages"]
            return {"score": 1.0}

    row = {"id": "x.q", "kind": "fact", "split": "dev", "inputs": {"question": "Q?"}, "reference": {}}
    record = {"answer": "A.", "served_passages": ["What the model read."], "passages": ["in-process"]}
    done = asyncio.run(runner.examine(row, record, {"reads": Reads}, {}, None, {"notes": ""}))
    assert seen["passages"] == ["What the model read."] and done["retrieval_passages"] == ["in-process"]


def test_served_retrieval_scores_every_library_for_a_two_library_dataset(monkeypatch):
    mounts = {"/library/resume/": ["/library/resume/harness/case.md"],
              "/library/resume-docs/": ["/library/resume-docs/harness/docs/X.md", "/library/resume/harness/case.md"]}
    monkeypatch.setattr(runner.served_retrieval, "served", lambda client, base, auth, run_id: {"mounts": mounts, "passages": []})
    one = runner.served_of(("http://lf", ("pk", "sk")), "run", "/library/resume/")
    both = runner.served_of(("http://lf", ("pk", "sk")), "run", "/library/resume/", every_mount=True)
    assert one["served_notes"] == ["/library/resume/harness/case.md"]                       # a one-library dataset: the notes
    assert both["served_notes"] == ["/library/resume/harness/case.md", "/library/resume-docs/harness/docs/X.md"]   # reading order, once each
