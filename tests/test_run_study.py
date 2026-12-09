"""scripts/run_study.py: the arms found from the spec's rankers, the order of the trials, the scheduler, the model check, the
held-out gate and its ledger, the session record, and the ranker-settings fingerprint. A fake agent server on
httpx.MockTransport, stubbed retrievals and a synthetic dataset: no network, no model, no Langfuse, and nothing of the real
held-out rows."""

import asyncio
import copy
import hashlib
import json
import random
import re
from pathlib import Path

import httpx
import pytest

from evals_support import ROOT, load, manifest as real_manifest

yaml = pytest.importorskip("yaml")
pytest.importorskip("langchain_core")

study = load("scripts/run_study.py", "run_study_under_test")
rankers = study._rankers()
SERVED_CORPUS, RERANK_ENDPOINT = study.served_corpus, study.rerank_endpoint       # the real ones, before a fixture replaces them
EXAMPLES_SHA256 = study.examples_sha256
SPEC_FILE = ROOT / "evals" / "experiments" / "ask-trajectory-rankers-v2.yaml"
OLD_SPEC_FILE = ROOT / "evals" / "experiments" / "ask-trajectory-rankers.yaml"
HASH = "0123456789abcdef" * 4
HEAD = "a" * 40
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")
IMAGE = "registry.local:5000/personal/resume-corpus@sha256:" + "8c" * 32
MTIME = 1796731200                                       # the synthetic snapshot's one file's mtime in its image
CONTENT = study.corpus_snapshot.content_sha256({"resume": {"/a.md": [hashlib.sha256(b"# A\n").hexdigest(), MTIME]}})
MODEL = "claude-haiku-5-5"
RERANK_REPORT = {"id": "llama-nemotron-rerank-1b-v2", "root": "nvidia/llama-nemotron-rerank-1b-v2", "max_model_len": 8192}


# ---- a synthetic dataset, agents and server ----

def row(kind, n, split):
    return {"id": f"syn.{kind}-{n}-{split}", "split": split, "kind": kind, "source": {"origin": "test"},
            "inputs": {"agent": "resume-ask", "question": f"Tell me about {kind} {n} {split}?", "looking": "the work page"},
            "reference": {"docs": [[f"/{kind}/a{n}.md"], [f"/{kind}/b{n}.md"]], "says": [[f"{kind}-{n} fact"]],
                          "forbidden": [{"kind": "outdated", "claim": f"old {kind} {n}", "match": [f"old {kind} {n}"]}]}}


DEV = [row(kind, n, "dev") for kind in KINDS for n in range(2)]
HELDOUT = [row(kind, 0, "heldout") for kind in KINDS]
ROWS = DEV + HELDOUT


def listing(agent_id, ranker=None, *, arm=None, record=HASH, model=MODEL):
    meta = {"memory_tenant": "resume-visitors", "model": model, "profile_group": "resume", "eval_record_hash": record,
            **({"eval_of": "resume-ask", "eval_arm": arm} if arm else {}), **({"retrieve_first_ranker": ranker} if ranker else {})}
    return {"agent_id": agent_id, "metadata": {k: v for k, v in meta.items() if v is not None}}


AGENTS = (listing("resume-ask"), listing("resume-ask-eval-rerank", "rerank", arm="rerank"),
          listing("resume-ask-eval-euler", "euler_frenet", arm="euler"))


def synthetic_manifest(tmp_path, examples_sha="ab" * 32):
    notes = tmp_path / "notes"
    notes.mkdir(exist_ok=True)
    (notes / "a.md").write_text("# A\n")
    files = {"a.md": hashlib.sha256(b"# A\n").hexdigest()}
    (tmp_path / "notes.SOURCE.json").write_text(json.dumps({"library": "resume", "files": files, "mtimes": {"a.md": MTIME}}))
    return {"name": "syn", "version": "1", "evaluators": ["retrieval", "complete_retrieval", "answer_graded", "turnover"],
            "judges": [], "retrieval": True, "examples_sha256": examples_sha,
            "source": {"corpora": [{"library": "resume", "path": str(notes), "source": str(tmp_path / "notes.SOURCE.json"),
                                    "mount": "/library/resume/", "image": IMAGE}], "corpus": {"commit": "c0ffee"}}}


FREEZE_FILLS = ("dataset_sha256", "corpus_content_sha256", "corpus_snapshot_files_sha256", "harness_sha", "agent_record_hash",
                "candidate_pool", "estimated_cost_usd")


def spec_dict(**changes):
    """A draft spec for the synthetic dataset: the real pre-registration's shape, with its own counts. The real spec is frozen
    now, so what its freeze commit filled is null again here (`frozen_spec` fills it from what the code computes)."""
    spec = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))
    spec["status"] = "draft"
    spec["freeze"].update(dict.fromkeys(FREEZE_FILLS), ranker_settings=dict.fromkeys(rankers.NAMES),
                          seeds={"question_order": None, "bootstrap": spec["freeze"]["seeds"]["bootstrap"]})
    spec["same_for_all_arms"]["candidate_pool"] = None
    spec["arms"]["rerank"] = {"ranker": spec["arms"]["rerank"]["ranker"], "model": None}
    spec["arms"]["euler_frenet"] = {"ranker": spec["arms"]["euler_frenet"]["ranker"], "settings": None, "settings_sha256": None}
    spec["dataset"].update(name="syn", version="1", counts={"dev": dict.fromkeys(KINDS, 2), "heldout": dict.fromkeys(KINDS, 1)})
    spec["same_for_all_arms"]["corpus"]["image"] = spec["freeze"]["corpus_image"] = IMAGE
    spec["same_for_all_arms"]["corpus"]["content_sha256"] = CONTENT
    spec.update(changes)
    return spec


def write_spec(tmp_path, spec, name="spec.yaml"):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    return path


class Retrieval:
    """A retrieval standing in for the shared in-process one: what each ranker retrieves is the first step, or both."""

    corpus, docs_corpus, live_path = "stub", None, "/library/resume/"

    def __init__(self, ranker):
        self.ranker = ranker

    def run(self, question, source="live"):
        found = {r["inputs"]["question"]: r for r in ROWS}[question]["reference"]["docs"]
        docs = [g[0] for g in found][:2 if self.ranker == "euler_frenet" else 1]
        return {"retrieved": docs, "candidates": docs, "passages": [f"text of {d}" for d in docs], "retrieval_s": 0.1,
                "passages_n": len(docs), "passages_tokens": 5}


RETRIEVALS = {name: Retrieval(name) for name in rankers.NAMES}


class Fake:
    """An agent server: `threads` is the thread posts in order, `in_flight` and `most` how many runs overlapped, `answered`
    the stream requests (agent, question). `model(agent, n)` is the model that answers the n-th run; `fails(agent, question)`
    gives a status code (or raises) for a run; `on_stream` is called at the start of each run."""

    def __init__(self, agents=AGENTS, *, revision=HEAD, model=lambda agent, n: MODEL, fails=lambda agent, q: None,
                 on_stream=None, answer=None):
        self.agents, self.revision, self.model, self.fails, self.on_stream = list(agents), revision, model, fails, on_stream
        self.answer = answer or (lambda agent, q: "Both facts: " + " ".join(f"{k}-{n} fact" for k in KINDS for n in range(2)))
        self.threads, self.answered, self.in_flight, self.most, self.requests, self.bodies = [], [], 0, 0, [], []

    async def handler(self, request):
        self.requests.append(request)
        path = request.url.path
        if path == "/info":
            return httpx.Response(200, json={"version": "1", "host": {"kind": "self-hosted", "revision_id": self.revision}})
        if path == "/agents/search":
            return httpx.Response(200, json=self.agents)
        if path == "/threads":
            self.threads.append(f"t-{len(self.threads) + 1}")
            self.in_flight += 1
            self.most = max(self.most, self.in_flight)
            return httpx.Response(200, json={"thread_id": self.threads[-1]})
        if path.endswith("/runs/stream"):
            body = json.loads(request.content)
            self.bodies.append(body)
            human = body["input"]["messages"][0]
            question, agent = human["content"].split("\n\n(The visitor", 1)[0], body["assistant_id"]
            self.answered.append((agent, question))
            if self.on_stream:
                self.on_stream(agent, question)
            await asyncio.sleep(0.005)                      # runs overlap, as they would on a server
            self.in_flight -= 1
            failure = self.fails(agent, question)
            if failure is not None:
                if isinstance(failure, Exception):
                    raise failure
                return httpx.Response(failure, text="the server is unwell")
            n = len(self.answered)
            messages = [human, {"type": "ai", "content": [{"type": "text", "text": self.answer(agent, question)}],
                                "response_metadata": {"model_name": self.model(agent, n)}}]
            events = [("metadata", {"run_id": f"run-{n}"}), ("values", {"messages": messages})]
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events))
        return httpx.Response(404)

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    manifest = synthetic_manifest(tmp_path)
    monkeypatch.setenv("EVAL_KEY_RESUME_VISITORS", "platform-key")
    monkeypatch.delenv("HARNESS_REVISION", raising=False)
    monkeypatch.setattr(study.evalkit, "dataset", lambda name, root=None: (manifest, ROWS))
    monkeypatch.setattr(study, "manifest_of", lambda name, root=None: manifest)
    monkeypatch.setenv("EVAL_HELDOUT_LEDGER", str(tmp_path / "ledger" / "heldout-ledger.jsonl"))
    monkeypatch.setattr(study, "served_corpus", lambda *a, **k: {"image": IMAGE, "images": [IMAGE], "digest": IMAGE.split("@")[1],
                                                                  "complete": True, "completed": "2026-12-08T22:32:47Z",
                                                                  "content_sha256": CONTENT})
    monkeypatch.setattr(study, "rerank_endpoint", lambda args=None, client=None: dict(RERANK_REPORT))
    monkeypatch.setattr(study, "examples_sha256", lambda name, root=None: manifest["examples_sha256"])
    monkeypatch.setattr(study, "checkout_facts", lambda path=None: (HEAD, []))
    monkeypatch.setattr(study.evalkit, "checkout_revision", lambda path=None: HEAD[:12])
    return manifest


def args_for(tmp_path, spec_path, *argv):
    return study.parser().parse_args([str(spec_path), "--out", str(tmp_path / "out"), "--server", "http://fake", *argv])


def session_for(tmp_path, spec, *argv, fake=None, retrievals=RETRIEVALS, spec_name="spec.yaml", **extra):
    fake = fake or Fake()
    path = write_spec(tmp_path, spec, spec_name)
    return fake, asyncio.run(study.run_session(args_for(tmp_path, path, *argv), fake.client(), retrievals=retrievals, **extra))


def frozen_spec(tmp_path, world, **changes):
    """The synthetic spec, frozen: every field the freeze commit fills, filled from what the code computes here."""
    spec = spec_dict()
    settings = study.ranker_settings(spec)
    spec.update(status="frozen")
    spec["freeze"].update(dataset_sha256=world["examples_sha256"], corpus_snapshot_files_sha256=study.snapshot_files_sha256(world),
                          harness_sha=HEAD, agent_record_hash=HASH, ranker_settings=settings, candidate_pool=24,
                          seeds={"question_order": 424242, "bootstrap": 20261208}, estimated_cost_usd=12.5)
    spec["freeze"].update(corpus_image=IMAGE, corpus_content_sha256=CONTENT)
    spec["same_for_all_arms"]["candidate_pool"] = 24
    spec["arms"]["rerank"].update(model=settings["rerank"]["settings"]["rerank_model"], served=dict(RERANK_REPORT))
    spec["arms"]["euler_frenet"].update(settings=settings["euler_frenet"]["settings"], settings_sha256=settings["euler_frenet"]["sha256"])
    spec.update(changes)
    return spec


# ---- the ranker-settings fingerprint ----

def test_the_settings_of_a_ranker_are_what_its_result_depends_on_and_read_when_asked():
    ef = rankers.settings_of("euler_frenet")
    assert ef["ranker"] == "euler_frenet" and ef["candidate_pool"] == rankers.candidate_pool() == 24
    assert {"SCALE", "MAX_DIMS", "MAX_NODES", "MAX_EDGES", "LINEAGE_WEIGHT", "LINEAGE_GAP", "SUPPORT_WEIGHT", "NAMED_MAX", "TITLE_MIN",
            "CORRECTS_WEIGHT", "PROXIMITY_NEIGHBOURS", "PROXIMITY_MIN", "DUPLICATE_ABOVE", "STALE_DAYS"} <= set(ef["constants"])
    assert ef["constants"]["SUPPORT_WEIGHT"] == rankers.SUPPORT_WEIGHT and ef["kernel"]["steps"] == 6 and ef["kernel"]["step_size"] == 0.25
    assert re.fullmatch(r"[0-9a-f]{64}", ef["kernel"]["source_sha256"])
    assert rankers.settings_of("cosine") == {"ranker": "cosine", "candidate_pool": 24}
    from agent_harness.settings import HarnessSettings
    assert rankers.settings_of("rerank", HarnessSettings(rerank_model="other"))["rerank_model"] == "other"
    with pytest.raises(ValueError, match="not a ranker"):
        rankers.settings_of("bm25")


def test_the_hash_moves_with_a_constant_the_pool_or_the_model_and_with_nothing_else(monkeypatch):
    from agent_harness.settings import HarnessSettings
    before = {n: rankers.settings_sha256(n) for n in rankers.NAMES}
    assert before == {n: rankers.settings_sha256(n) for n in rankers.NAMES} and len(set(before.values())) == 3
    weight = rankers.SUPPORT_WEIGHT
    monkeypatch.setattr(rankers, "SUPPORT_WEIGHT", weight + 0.05)            # what the constants are now is read, never copied
    assert rankers.settings_sha256("euler_frenet") != before["euler_frenet"]
    assert rankers.settings_sha256("cosine") == before["cosine"] and rankers.settings_sha256("rerank") == before["rerank"]
    monkeypatch.setattr(rankers, "SUPPORT_WEIGHT", weight)
    assert rankers.settings_sha256("euler_frenet") == before["euler_frenet"]
    monkeypatch.setattr(rankers, "NEW_TUNABLE", 3, raising=False)             # a number added later is found, not listed
    assert rankers.settings_of("euler_frenet")["constants"]["NEW_TUNABLE"] == 3
    assert rankers.settings_sha256("euler_frenet", pool=25) != before["euler_frenet"] != rankers.settings_sha256("cosine", pool=25)
    assert rankers.settings_sha256("rerank", HarnessSettings(rerank_model="x")) != before["rerank"]


def test_the_candidate_pool_is_retrieve_firsts_per_mount_default_read_from_its_source():
    import inspect
    from agent_harness.middleware.retrieve_first import RetrieveFirst
    assert rankers.candidate_pool() == inspect.signature(RetrieveFirst.__init__).parameters["per_mount"].default
    from agent_harness.middleware.retrieve_first import Budget
    assert study.code_budget() == {"passages": Budget.passages, "documents": Budget.documents, "tokens": Budget.tokens}


# ---- the arms the spec names ----

def by_agent(*agents):
    return {a["agent_id"]: a for a in agents}


def test_each_arm_of_the_spec_is_the_one_agent_that_runs_its_ranker():
    arms = study.resolve_arms(by_agent(*AGENTS), spec_dict())
    assert [(a["name"], a["agent"], a["arm"], a["ranker"]) for a in arms] == [
        ("cosine", "resume-ask", None, "cosine"), ("rerank", "resume-ask-eval-rerank", "rerank", "rerank"),
        ("euler_frenet", "resume-ask-eval-euler", "euler", "euler_frenet")]
    assert {a["eval_record_hash"] for a in arms} == {HASH} and {a["model"] for a in arms} == {MODEL}
    odd = [AGENTS[0], listing("resume-ask-eval-rr", "rerank", arm="rr"), listing("resume-ask-eval-ef", "euler_frenet", arm="ef")]
    assert [a["arm"] for a in study.resolve_arms(by_agent(*odd), spec_dict())] == [None, "rr", "ef"]        # the ranker decides, not the name


@pytest.mark.parametrize("agents, why", [
    ((AGENTS[0], AGENTS[2]), "arm rerank: 0 agents"),
    ((*AGENTS, listing("resume-ask-eval-rr2", "rerank", arm="rr2")), "arm rerank: 2 agents"),
    ((AGENTS[0], listing("resume-ask-eval-plain", None, arm="plain"), AGENTS[2], AGENTS[1]), None),   # a sibling with no ranker is not an arm
    ((listing("resume-ask", "euler_frenet"), *AGENTS[1:]), "the live agent resume-ask runs the euler_frenet ranker"),
    ((AGENTS[0], listing("resume-ask-eval-rerank", "rerank", arm="rerank", record="f" * 64), AGENTS[2]), "eval_record_hash ffffffffffff"),
    ((AGENTS[0], listing("resume-ask-eval-rerank", "rerank", arm="rerank", record=None), AGENTS[2]), "has no eval_record_hash"),
    ((listing("resume-ask", record=None), *AGENTS[1:]), "resume-ask has no eval_record_hash"),
    ((AGENTS[0], listing("resume-ask-eval-rerank", "rerank", arm="rerank", model="nemotron-3-super"), AGENTS[2]), "do not answer on one model"),
    ((AGENTS[1], AGENTS[2]), "'resume-ask' is not on the server"),
    ((AGENTS[0], {**AGENTS[1], "agent_id": "resume-ask-eval-other"}, AGENTS[2]), "says it is the arm 'rerank'"),
    ((AGENTS[0], listing("resume-ask-eval-rerank", "rerank", arm="rerank"), {**AGENTS[2], "metadata": {**AGENTS[2]["metadata"], "eval_of": "quantlay-desk"}}), "arm euler_frenet: 0 agents"),
])
def test_an_arm_is_refused_unless_exactly_one_agent_matches_it_and_the_arms_share_a_record(agents, why):
    if why is None:
        assert len(study.resolve_arms(by_agent(*agents), spec_dict())) == 3
        return
    with pytest.raises(SystemExit, match=re.escape(why)):
        study.resolve_arms(by_agent(*agents), spec_dict())


def test_a_spec_arm_that_is_not_a_ranker_is_refused(tmp_path):
    spec = spec_dict()
    spec["arms"]["bm25"] = {"ranker": "a made-up one"}
    with pytest.raises(SystemExit, match="the arm 'bm25' is not a ranker"):
        study.load_spec(write_spec(tmp_path, spec))
    with pytest.raises(SystemExit, match="has no freeze"):
        study.load_spec(write_spec(tmp_path, {k: v for k, v in spec_dict().items() if k != "freeze"}))


# ---- the order ----

def test_the_order_is_seeded_each_pass_is_its_own_shuffle_and_the_arms_interleave_question_by_question():
    questions, arms = [f"q{n}" for n in range(6)], ["cosine", "rerank", "euler_frenet"]
    order = study.trial_order(questions, arms, 3, 20261208)
    assert order == study.trial_order(list(reversed(questions)), arms, 3, 20261208)                # the input's order is not the seed's
    assert order != study.trial_order(questions, arms, 3, 7) and len(order) == 3 * 6 * 3
    rng = random.Random("20261208:2")                                                             # pass 2, as the spec says it is made
    shuffled = sorted(questions)
    rng.shuffle(shuffled)
    expected = []
    for q in shuffled:
        names = list(arms)
        rng.shuffle(names)
        expected += [(2, q, a) for a in names]
    assert order[18:36] == expected
    for p in (1, 2, 3):
        mine = [t for t in order if t[0] == p]
        assert sorted((q, a) for _, q, a in mine) == sorted((q, a) for q in questions for a in arms)       # every trial of the pass, once
        for i in range(0, 18, 3):                                                                   # a question's three arms are neighbours
            assert len({q for _, q, _ in mine[i:i + 3]}) == 1 and {a for _, _, a in mine[i:i + 3]} == set(arms)
    assert len({tuple(q for _, q, _ in order[i:i + 18:3]) for i in (0, 18, 36)}) == 3             # three passes, three orders


def test_trials_start_in_order_at_most_c_at_a_time_and_none_before_every_earlier_one_has_started():
    async def go(concurrency, n=9):
        started, running, most, finished = [], 0, 0, []
        gates = {i: asyncio.Event() for i in range(n)}

        async def work(item):
            nonlocal running, most
            started.append(item)
            running += 1
            most = max(most, running)
            await gates[item].wait()
            running -= 1
            finished.append(item)

        task = asyncio.create_task(study.schedule(list(range(n)), work, concurrency))
        await asyncio.sleep(0.02)
        assert started == list(range(concurrency))                                                    # no more than C started, and in order
        for i in range(n):
            gates[i].set()
            await asyncio.sleep(0.01)
            assert started == list(range(len(started))) and running <= concurrency                   # never out of order, never too many
        records = await task
        assert started == list(range(n)) and sorted(finished) == list(range(n)) and most <= concurrency
        return records

    for c in (1, 2, 4):
        records = asyncio.run(go(c))
        assert [r["trial"] for r in records] == list(range(9)) and all(r["started"] <= r["ended"] for r in records)


def test_nothing_new_starts_once_the_session_is_halted_but_the_trials_in_flight_finish():
    halted, started, finished = [], [], []

    async def work(item):
        started.append(item)
        await asyncio.sleep(0.01)
        if item == 2:
            halted.append(item)
        finished.append(item)

    records = asyncio.run(study.schedule(list(range(10)), work, 2, halted=lambda: bool(halted)))
    assert sorted(finished) == sorted(started) and len(started) < 10 and {0, 1, 2} <= set(started)
    assert [r["trial"] for r in records] == started


def test_a_trial_that_raises_is_recorded_and_ends_the_session_there():
    async def work(item):
        if item == 1:
            raise RuntimeError("boom")
        await asyncio.sleep(0)

    records = asyncio.run(study.schedule(list(range(6)), work, 1))
    assert records[1]["error"] == "RuntimeError: boom" and len(records) == 2


def test_the_model_watch_takes_the_first_id_and_flags_a_different_one_never_a_missing_one():
    watch = study.ModelWatch()
    watch.see("a", [])
    watch.see("b", ["claude-haiku-5-5"])
    watch.see("c", [])
    watch.see("d", ["claude-haiku-5-5"])
    assert watch.changed is None
    watch.see("e", ["claude-haiku-5-5-20261201"])
    watch.see("f", ["other"])
    assert watch.changed == {"trial": "e", "expected": ["claude-haiku-5-5"], "answered": ["claude-haiku-5-5-20261201"]}


# ---- a dev session ----

def test_a_dev_session_runs_every_arm_every_pass_in_the_seeded_order_and_writes_a_result_file_for_each(tmp_path):
    fake, (session, path) = session_for(tmp_path, spec_dict(), "--passes", "2", "--seed", "5", "--concurrency", "3")
    assert session["status"] == "finished" and path == tmp_path / "out" / "studies" / "ask-trajectory-rankers-v2" / path.parent.name / "session.json"
    assert re.fullmatch(r"dev-\d{8}T\d{6}Z", path.parent.name)
    questions = sorted(r["id"] for r in DEV)
    order = study.trial_order(questions, ["cosine", "rerank", "euler_frenet"], 2, 5)
    assert [(t["pass"], t["question"], t["arm"]) for t in session["trials"]] == order and len(order) == 2 * 8 * 3
    assert fake.most <= 3 and fake.most > 1                                                        # overlapped, within the limit
    agent_of = {"cosine": "resume-ask", "rerank": "resume-ask-eval-rerank", "euler_frenet": "resume-ask-eval-euler"}
    assert [a for a, _ in fake.answered] == [agent_of[t["arm"]] for t in session["trials"]]       # started in the order, on each arm's agent
    assert all(t["status"] == "success" and t["models"] == [MODEL] and t["run_id"] and t["started"] <= t["ended"] for t in session["trials"])
    assert {t["thread_id"] for t in session["trials"]} == set(fake.threads) and len(fake.threads) == len(order)         # a fresh thread each
    assert session["answered_models"] == [MODEL] and session["not_started"] == 0
    files = {arm: passes for arm, passes in session["results"].items()}
    assert set(files) == {"cosine", "rerank", "euler_frenet"} and all(set(p) == {"1", "2"} for p in files.values())
    paths = [tmp_path / "out" / rel for passes in files.values() for rel in passes.values()]
    assert len({str(p) for p in paths}) == 6 and all(p.is_file() for p in paths)
    for arm, passes in files.items():
        for number, rel in passes.items():
            result = json.loads((tmp_path / "out" / rel).read_text())
            assert re.search(rf"/dev/\d{{8}}T\d{{6}}Z-p{number}-", rel) and result["partial"] is False and result["examples_run"] == 8
            assert result["arm"] == ("live" if arm == "cosine" else {"rerank": "rerank", "euler_frenet": "euler"}[arm])
            assert result["ranker"] == arm and result["study"]["pass"] == int(number) and result["concurrency"] == 3
            assert result["retrieval"]["ranker"] == arm and result["agent"] == agent_of[arm] and result["eval_record_hash"] == HASH
            assert [e["id"] for e in result["examples"]] == [r["id"] for r in DEV]                  # the dataset's order in each file
    assert len({json.loads((tmp_path / "out" / rel).read_text())["date"] for rel in files["cosine"].values()}) == 2   # a date per run
    recorded = json.loads(path.read_text())
    assert recorded == json.loads(json.dumps(session)) and recorded["spec"]["sha256"] == hashlib.sha256((tmp_path / "spec.yaml").read_bytes()).hexdigest()
    assert recorded["freeze"] == spec_dict()["freeze"] and recorded["seed"] == 5 and recorded["passes"] == 2 and recorded["split"] == "dev"
    assert recorded["checkout_revision"] == HEAD[:12] and recorded["server"]["revision"] == HEAD
    assert {a["agent"]: a["eval_record_hash"] for a in recorded["arms"]} == dict.fromkeys(agent_of.values(), HASH)
    assert len((path.parent / "trials.jsonl").read_text().splitlines()) == len(order)
    assert not (tmp_path / "ledger").exists()                                                      # a dev session is not on the ledger


def test_the_result_files_are_what_evidence_and_the_langfuse_push_read_and_no_two_runs_share_a_name(tmp_path, world):
    import evidence
    import langfuse_push
    _, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "3")
    found, excluded = evidence.latest(tmp_path / "out", lambda name: None)
    assert excluded == [] and sorted(key[-2:] for key in found) == [("cosine", "live"), ("euler_frenet", "euler"), ("rerank", "rerank")]
    assert all(len(runs) == 3 for runs in found.values())                                          # an arm's three passes, oldest first
    names = []
    for passes in session["results"].values():
        for rel in passes.values():
            result = json.loads((tmp_path / "out" / rel).read_text())
            plan = langfuse_push.build_plan(result, dataset=(world, ROWS))
            names.append(plan["run"]["name"])
    assert len(names) == len(set(names)) == 9 and all(name.startswith("syn@1/") for name in names)


def test_a_dev_session_defaults_to_the_specs_passes_and_the_default_seed(tmp_path):
    _, (session, _) = session_for(tmp_path, spec_dict())
    assert session["passes"] == 3 and session["seed"] == 20261208 and len(session["trials"]) == 3 * 8 * 3


def test_a_trial_that_errors_or_is_refused_stays_in_the_results_as_no_answer_and_is_not_retried(tmp_path):
    first = DEV[0]["inputs"]["question"]

    def fails(agent, question):
        if question == first and agent == "resume-ask-eval-rerank":
            return 500
        if question == DEV[1]["inputs"]["question"] and agent == "resume-ask":
            return httpx.ReadTimeout("took too long")
        return None

    fake, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1", fake=Fake(fails=fails))
    assert session["status"] == "finished" and len(session["trials"]) == 24
    by = {(t["question"], t["arm"]): t for t in session["trials"]}
    assert by[(DEV[0]["id"], "rerank")]["status"] == "refused" and by[(DEV[1]["id"], "cosine")]["status"] == "error"
    assert "ReadTimeout" in by[(DEV[1]["id"], "cosine")]["error"] and len(fake.answered) == 24            # no retry
    result = json.loads((tmp_path / "out" / session["results"]["rerank"]["1"]).read_text())
    example = next(e for e in result["examples"] if e["id"] == DEV[0]["id"])
    assert example["status"] == "refused" and example["answer"] == "" and example["scores"]["answer_graded"]["score"] == 0.0
    assert result["partial"] is False and result["summary"]["runs"] == {"success": 7, "refused": 1}
    assert len(session["answered_models"]) == 1


def test_a_changed_model_id_stops_the_session_and_what_finished_is_written_as_stopped(tmp_path):
    fake = Fake(model=lambda agent, n: MODEL if n <= 5 else "claude-haiku-5-5-20261215")
    fake, (session, path) = session_for(tmp_path, spec_dict(), "--passes", "1", "--concurrency", "1", fake=fake)
    assert session["status"] == "stopped" and session["stop_reason"]["answered model changed"]["answered"] == ["claude-haiku-5-5-20261215"]
    assert session["stop_reason"]["answered model changed"]["expected"] == [MODEL]
    assert len(session["trials"]) == 6 == len(fake.answered) and session["not_started"] == 24 - 6      # no trial started after the sixth
    assert session["answered_models"] == sorted([MODEL, "claude-haiku-5-5-20261215"])
    assert json.loads(path.read_text())["status"] == "stopped"
    written = [json.loads((tmp_path / "out" / rel).read_text()) for passes in session["results"].values() for rel in passes.values()]
    assert written and all(w["partial"] is True and w["study"]["status"] == "stopped" for w in written)   # what finished, not for evidence
    assert sum(w["examples_run"] for w in written) == 6


def test_main_exits_zero_for_a_finished_session_and_non_zero_for_a_stopped_a_failed_or_a_refused_one(tmp_path, monkeypatch, capsys):
    path = write_spec(tmp_path, spec_dict())
    for status, code in (("finished", 0), ("stopped", 3), ("failed", 4)):
        async def fake_session(args, status=status):
            return {"status": status}, None
        monkeypatch.setattr(study, "run_session", fake_session)
        assert study.main([str(path)]) == code
    for problems, code in (([], 0), (["the gate is not met"], 2)):
        async def dry(args, problems=problems):
            return {"problems": problems}, None
        monkeypatch.setattr(study, "run_session", dry)
        assert study.main([str(path), "--dry-run"]) == code

    async def refusing(args):
        raise study.Refused("the held-out session is refused: because")
    monkeypatch.setattr(study, "run_session", refusing)
    assert study.main([str(path)]) == 2 and "refused: because" in capsys.readouterr().err


def test_a_dry_run_resolves_the_arms_and_prints_the_order_and_the_counts_and_runs_nothing(tmp_path, capsys):
    fake, (found, path) = session_for(tmp_path, spec_dict(), "--dry-run", "--passes", "2")
    printed = capsys.readouterr().out
    assert path is None and found["trials"] == found["answers"] == 2 * 8 * 3 and found["problems"] == []
    assert "ask-trajectory-rankers-v2 (draft) on dev: 8 questions, 2 passes, 3 arms, seed 20261208" in printed
    assert "48 trials (2 passes x 8 questions x 3 arms): 48 answers by claude-haiku-5-5" in printed
    assert printed.count(" pass 1 ") + printed.count(" pass 2 ") == 48 and printed.count(HASH) == 3
    assert "arm euler_frenet" in printed and "agent resume-ask-eval-euler" in printed
    assert not fake.threads and not fake.answered and not (tmp_path / "out").exists()


def test_the_arms_come_from_the_spec_and_a_refused_arm_stops_everything_before_a_trial(tmp_path):
    fake = Fake(agents=(AGENTS[0], AGENTS[1]))
    with pytest.raises(SystemExit, match="arm euler_frenet: 0 agents"):
        session_for(tmp_path, spec_dict(), fake=fake)
    assert not fake.threads
    spec = spec_dict()
    del spec["arms"]["rerank"]                                                  # another spec, another set of arms
    _, (session, _) = session_for(tmp_path, spec, "--passes", "1")
    assert [a["name"] for a in session["arms"]] == ["cosine", "euler_frenet"] and len(session["trials"]) == 1 * 8 * 2


def test_the_split_the_spec_registered_is_the_split_that_runs(tmp_path):
    spec = spec_dict()
    spec["dataset"]["counts"]["dev"]["multi_step"] = 9
    with pytest.raises(SystemExit, match="the dev split has"):
        session_for(tmp_path, spec)
    spec = spec_dict()
    spec["dataset"]["version"] = "2"
    with pytest.raises(SystemExit, match="version 2"):
        session_for(tmp_path, spec)


def test_dev_results_are_pushed_when_asked_and_a_held_out_session_is_never_pushed(tmp_path, monkeypatch):
    import langfuse_push
    pushed = []
    monkeypatch.setattr(langfuse_push, "push", lambda path, **kw: pushed.append((str(path), kw.get("public"))) or {"url": "u"})
    _, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1", "--langfuse", "--public")
    assert len(pushed) == 3 and all(public is True for _, public in pushed)
    assert sorted(session["langfuse"]) == sorted(rel for passes in session["results"].values() for rel in passes.values())
    pushed.clear()
    _, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1")
    assert not pushed and session["langfuse"] is None
    with pytest.raises(SystemExit, match="--public goes with --langfuse"):
        session_for(tmp_path, spec_dict(), "--public")


# ---- the held-out gate ----

@pytest.fixture
def frozen(tmp_path, world):
    spec = frozen_spec(tmp_path, world)
    return spec, world, tmp_path


def gate(spec, world, tmp_path, *argv, arms=True, **kw):
    args = args_for(tmp_path, write_spec(tmp_path, spec), "--split", "heldout", "--heldout", *argv)
    shared = {"arms": study.resolve_arms(by_agent(*AGENTS), spec), "info": {"host": {"revision_id": HEAD[:12]}}} if arms else {}
    return study.heldout_problems(spec, world, args=args, **{**shared, **kw})


def test_a_frozen_spec_on_the_frozen_code_passes_every_check(frozen):
    spec, world, tmp_path = frozen
    assert gate(spec, world, tmp_path) == []
    assert gate(spec, world, tmp_path, arms=False) == []


def mutate(path, value):
    def apply(spec, world):
        node = spec
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return apply


@pytest.mark.parametrize("change, why", [
    (mutate(["status"], "draft"), "status is 'draft', not 'frozen'"),
    (mutate(["freeze", "dataset_sha256"], None), "freeze.dataset_sha256 unfilled"),
    (mutate(["freeze", "corpus_snapshot_files_sha256"], None), "freeze.corpus_snapshot_files_sha256 unfilled"),
    (mutate(["freeze", "corpus_content_sha256"], None), "freeze.corpus_content_sha256 unfilled"),
    (mutate(["freeze", "harness_sha"], None), "freeze.harness_sha unfilled"),
    (mutate(["freeze", "agent_record_hash"], None), "freeze.agent_record_hash unfilled"),
    (mutate(["freeze", "ranker_settings", "cosine"], None), "freeze.ranker_settings.cosine unfilled"),
    (mutate(["freeze", "ranker_settings", "rerank"], None), "freeze.ranker_settings.rerank unfilled"),
    (mutate(["freeze", "ranker_settings", "euler_frenet"], None), "freeze.ranker_settings.euler_frenet unfilled"),
    (mutate(["freeze", "candidate_pool"], None), "freeze.candidate_pool unfilled"),
    (mutate(["freeze", "seeds", "question_order"], None), "freeze.seeds.question_order unfilled"),
    (mutate(["freeze", "estimated_cost_usd"], "null # answers: 70 x 3 runs x 3 arms"), "freeze.estimated_cost_usd is not a number"),
    (mutate(["arms", "rerank", "model"], None), "arms.rerank.model unfilled"),
    (mutate(["freeze", "dataset_sha256"], "cd" * 32), "freeze.dataset_sha256 cdcdcdcdcdcd is not the manifest's examples_sha256"),
    (mutate(["freeze", "corpus_snapshot_files_sha256"], "ef" * 32), "freeze.corpus_snapshot_files_sha256 efefefefefef is not the snapshots'"),
    (mutate(["freeze", "corpus_content_sha256"], "ef" * 32), "freeze.corpus_content_sha256 efefefefefef is not the snapshots' content"),
    (mutate(["freeze", "harness_sha"], "b" * 40), "freeze.harness_sha bbbbbbbbbbbb is neither this checkout's HEAD"),
    (mutate(["freeze", "agent_record_hash"], "9" * 64), "freeze.agent_record_hash 999999999999 is not the arms' eval_record_hash"),
    (mutate(["freeze", "ranker_settings", "euler_frenet"], {"sha256": "0" * 64}), "freeze.ranker_settings.euler_frenet 000000000000 is not"),
    (mutate(["freeze", "ranker_settings", "cosine"], "1" * 64), "freeze.ranker_settings.cosine 111111111111 is not"),
    (mutate(["freeze", "candidate_pool"], 25), "freeze.candidate_pool 25 is not the candidate pool in the code (24"),
    (mutate(["freeze", "budget"], {"passages": 9, "documents": 4, "tokens": 6000, "per": "mount"}), "freeze.budget"),
    (mutate(["freeze", "corpus_image"], "registry.local:5000/other@sha256:" + "11" * 32), "freeze.corpus_image is not the one image"),
    (mutate(["arms", "euler_frenet", "settings_sha256"], "2" * 64), "arms.euler_frenet.settings_sha256 is not"),
])
def test_a_held_out_session_is_refused_for_each_check_the_freeze_makes(frozen, change, why):
    spec, world, tmp_path = frozen
    change(spec, world)
    found = gate(spec, world, tmp_path)
    assert any(why in problem for problem in found), found


def test_a_dataset_whose_file_is_not_its_manifests_is_refused_and_so_is_a_changed_snapshot(frozen, monkeypatch):
    spec, world, tmp_path = frozen
    with monkeypatch.context() as other:
        other.setattr(study, "examples_sha256", lambda name, root=None: "00" * 32)
        assert any("examples file is not the one its manifest's examples_sha256 names" in p for p in gate(spec, world, tmp_path))
    (tmp_path / "notes" / "a.md").write_text("# changed\n")
    assert any("corpus snapshot resume is not what its SOURCE.json lists (a.md)" in p for p in gate(spec, world, tmp_path))


def test_a_dirty_tree_or_a_different_commit_or_a_server_on_another_revision_is_refused(frozen, monkeypatch):
    spec, world, tmp_path = frozen
    assert any("uncommitted changes to tracked files (scripts/run_evals.py)" in p
               for p in gate(spec, world, tmp_path, checkout=(HEAD, ["scripts/run_evals.py"])))
    assert any("git state cannot be read" in p for p in gate(spec, world, tmp_path, checkout=(None, None)))
    later = "c" * 40
    spec_file = study._relative(tmp_path / "spec.yaml")
    monkeypatch.setattr(study, "changed_between", lambda sha, path=None: [spec_file, "src/agent_harness/retrieval/rankers.py"])
    found = gate(spec, world, tmp_path, checkout=(later, []))
    assert any("more than the spec changed since it (src/agent_harness/retrieval/rankers.py)" in p for p in found)
    monkeypatch.setattr(study, "changed_between", lambda sha, path=None: [spec_file])           # the freeze commit: the spec and nothing else
    assert gate(spec, world, tmp_path, checkout=(later, []), info={"host": {"revision_id": later[:12]}}) == []
    assert gate(spec, world, tmp_path, checkout=(later, []), info={"host": {"revision_id": HEAD[:12]}}) == []
    found = gate(spec, world, tmp_path, checkout=(later, []), info={"host": {"revision_id": "dddddddddddd"}})
    assert any("the server runs revision dddddddddddd, not the frozen aaaaaaaaaaaa" in p for p in found)
    assert any("the server runs revision unknown" in p for p in gate(spec, world, tmp_path, info={}))
    monkeypatch.setattr(study, "changed_between", lambda sha, path=None: None)
    assert any("neither this checkout's HEAD" in p for p in gate(spec, world, tmp_path, checkout=(later, [])))


def test_a_changed_kernel_constant_moves_the_settings_hash_and_the_held_out_session_is_refused(frozen, monkeypatch):
    spec, world, tmp_path = frozen
    with monkeypatch.context() as other:
        other.setattr(rankers, "SUPPORT_WEIGHT", rankers.SUPPORT_WEIGHT + 0.05)
        found = gate(spec, world, tmp_path)
    assert len(found) == 2 and "freeze.ranker_settings.euler_frenet" in found[0] and "arms.euler_frenet.settings_sha256" in found[1]
    monkeypatch.setenv("HARNESS_RERANK_MODEL", "another-cross-encoder")
    found = gate(spec, world, tmp_path)
    assert len(found) == 2 and "freeze.ranker_settings.rerank" in found[0] and "arms.rerank.model" in found[1]


@pytest.mark.parametrize("flags, why", [
    (("--langfuse",), "never pushed to Langfuse or made public"),
    (("--langfuse", "--public"), "never pushed to Langfuse or made public"),
    (("--seed", "5"), "not --seed"),
    (("--passes", "2"), "exactly the spec's 3 passes"),
])
def test_the_held_out_flags_that_would_open_it_up_are_refused(frozen, flags, why):
    spec, world, tmp_path = frozen
    assert any(why in p for p in gate(spec, world, tmp_path, *flags))


def test_the_held_out_split_runs_only_with_heldout_and_only_through_the_gate(tmp_path, world):
    spec = frozen_spec(tmp_path, world)
    path = write_spec(tmp_path, spec)
    fake = Fake()
    for argv, why in ((("--split", "heldout"), "only with --heldout"), (("--heldout",), "--heldout goes with --split heldout"),
                      (("--split", "heldout", "--heldout", "--langfuse"), "never pushed"),
                      (("--split", "heldout", "--heldout", "--seed", "3"), "not --seed")):
        with pytest.raises(SystemExit, match=why):
            asyncio.run(study.run_session(args_for(tmp_path, path, *argv), fake.client(), retrievals=RETRIEVALS))
    draft = write_spec(tmp_path, {**spec, "status": "draft"}, "draft.yaml")
    with pytest.raises(SystemExit, match="status is 'draft'"):
        asyncio.run(study.run_session(args_for(tmp_path, draft, "--split", "heldout", "--heldout"), fake.client(), retrievals=RETRIEVALS))
    assert not fake.requests and not (tmp_path / "ledger").exists()                             # nothing was asked of the server


# ---- a held-out session and its ledger ----

def heldout(tmp_path, world, *argv, fake=None, spec=None, **extra):
    spec = spec or frozen_spec(tmp_path, world)
    return session_for(tmp_path, spec, "--split", "heldout", "--heldout", *argv, fake=fake, **extra)


def ledger(tmp_path):
    return [json.loads(line) for line in (tmp_path / "ledger" / "heldout-ledger.jsonl").read_text().splitlines()]


def test_a_held_out_session_runs_in_the_frozen_seed_and_is_on_the_ledger_before_its_first_trial_and_after_its_last(tmp_path, world):
    seen = []
    fake, (session, path) = heldout(tmp_path, world, fake=Fake(on_stream=lambda a, q: seen.append(
        len(ledger(tmp_path)) if (tmp_path / "ledger" / "heldout-ledger.jsonl").exists() else 0)))
    assert session["status"] == "finished" and session["split"] == "heldout" and session["seed"] == 424242 and session["passes"] == 3
    assert [(t["pass"], t["question"], t["arm"]) for t in session["trials"]] == study.trial_order(
        sorted(r["id"] for r in HELDOUT), ["cosine", "rerank", "euler_frenet"], 3, 424242) and len(session["trials"]) == 3 * 4 * 3
    assert set(seen) == {1}                                                                      # the started line was there for every trial
    lines = ledger(tmp_path)
    assert [line["status"] for line in lines] == ["started", "finished"]
    spec_sha = hashlib.sha256((tmp_path / "spec.yaml").read_bytes()).hexdigest()
    for line in lines:
        assert (line["spec"], line["spec_sha256"], line["dataset_sha256"], line["revision"], line["session"]) == (
            "ask-trajectory-rankers-v2", spec_sha, world["examples_sha256"], HEAD, session["session"])
    assert lines[0]["started"] <= lines[1]["ended"] and "ended" not in lines[0]
    assert all("/heldout/" in rel for passes in session["results"].values() for rel in passes.values())
    assert session["freeze"]["seeds"]["question_order"] == 424242 and session["langfuse"] is None


def test_a_second_held_out_session_for_the_same_spec_dataset_and_revision_is_refused_once_one_finished_or_stopped(tmp_path, world):
    heldout(tmp_path, world)
    fake = Fake()
    for argv in ((), ("--repeat-unfinished",)):
        with pytest.raises(SystemExit, match="was run once already .*finished"):
            heldout(tmp_path, world, *argv, fake=fake)
    assert not fake.requests or all(r.url.path in ("/agents/search", "/info") for r in fake.requests)      # nothing ran
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "finished"]
    # a stopped session counts as the run too
    (tmp_path / "ledger" / "heldout-ledger.jsonl").unlink()
    stopped = Fake(model=lambda agent, n: MODEL if n <= 2 else "other-model")
    _, (session, _) = heldout(tmp_path, world, "--concurrency", "1", fake=stopped)
    assert session["status"] == "stopped" and [line["status"] for line in ledger(tmp_path)] == ["started", "stopped"]
    with pytest.raises(SystemExit, match="was run once already .*stopped"):
        heldout(tmp_path, world, "--repeat-unfinished")


def test_the_ledger_counts_the_same_spec_and_dataset_at_any_revision(tmp_path, world):
    heldout(tmp_path, world)
    entries = study.ledger_entries()
    same = ("ask-trajectory-rankers-v2", world["examples_sha256"])
    with pytest.raises(SystemExit, match="was run once already"):
        study.ledger_check(entries, *same)
    for other in (("another-study", same[1]), (same[0], "ee" * 32)):
        assert study.ledger_check(entries, *other) == []


def test_a_session_that_died_needs_repeat_unfinished_and_the_repeat_is_recorded(tmp_path, world):
    entry = {"spec": "ask-trajectory-rankers-v2", "spec_sha256": "x", "dataset_sha256": world["examples_sha256"], "revision": HEAD,
             "started": "2026-12-09T09:00:00Z", "session": "heldout-20261209T090000Z", "status": "started"}
    study.ledger_append(entry)                                                                   # a session that never wrote its last line
    fake = Fake()
    with pytest.raises(SystemExit, match=r"did not finish \(heldout-20261209T090000Z\).*--repeat-unfinished"):
        heldout(tmp_path, world, fake=fake)
    assert not fake.threads and len(ledger(tmp_path)) == 1
    _, (session, _) = heldout(tmp_path, world, "--repeat-unfinished")
    assert session["status"] == "finished" and session["repeats"] == ["heldout-20261209T090000Z"]
    lines = ledger(tmp_path)
    assert [line["status"] for line in lines] == ["started", "started", "finished"] and lines[1]["repeats"] == ["heldout-20261209T090000Z"]
    with pytest.raises(SystemExit, match="was run once already"):
        heldout(tmp_path, world, "--repeat-unfinished")                                          # now it has finished


def test_a_session_that_failed_is_on_the_ledger_as_failed_and_is_repeated_whole(tmp_path, world, monkeypatch):
    real, calls = study.run_evals.merged, []

    def broken(record, index):
        calls.append(1)
        if len(calls) == 4:
            raise KeyError("a bug in the runner")
        return real(record, index)

    monkeypatch.setattr(study.run_evals, "merged", broken)
    _, (session, _) = heldout(tmp_path, world, "--concurrency", "1")
    assert session["status"] == "failed" and "KeyError" in session["stop_reason"] and len(session["trials"]) == 4
    assert session["trials"][3]["status"] == "failed" and session["not_started"] == 3 * 4 * 3 - 4
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "failed"]
    with pytest.raises(SystemExit, match="did not finish"):
        heldout(tmp_path, world)
    monkeypatch.setattr(study.run_evals, "merged", real)
    _, (again, _) = heldout(tmp_path, world, "--repeat-unfinished")
    assert again["status"] == "finished" and again["repeats"] == [session["session"]] and len(again["trials"]) == 36
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "failed", "started", "finished"]


@pytest.mark.parametrize("error", [httpx.ConnectError("All connection attempts failed"),
                                   httpx.RemoteProtocolError("peer closed connection without sending complete message body")])
def test_a_lost_connection_to_the_server_fails_the_session_and_it_is_repeated_whole(tmp_path, world, error):
    """A trial whose request could not reach the server, or whose stream was cut, is not the arm's answer: the session halts
    as failed at the first one (heldout-20261209T133743Z was marked finished with 462 such trials), and the repeat runs every
    trial again. A timeout or a refusal stays the arm's result and halts nothing (the test above)."""
    calls = []

    def fails(agent, question):
        calls.append(1)
        return error if len(calls) > 5 else None

    _, (session, _) = heldout(tmp_path, world, "--concurrency", "1", fake=Fake(fails=fails))
    lost = session["stop_reason"]["connection to the server lost"]
    assert session["status"] == "failed" and lost["error"].startswith(type(error).__name__) and lost["trial"].startswith("pass 1 ")
    assert len(session["trials"]) == 6 and session["not_started"] == 3 * 4 * 3 - 6
    assert [t["status"] for t in session["trials"]] == ["success"] * 5 + ["error"]
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "failed"]
    _, (again, _) = heldout(tmp_path, world, "--repeat-unfinished")
    assert again["status"] == "finished" and again["repeats"] == [session["session"]] and len(again["trials"]) == 36
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "failed", "started", "finished"]


def test_the_ledger_is_appended_line_by_line_and_read_back(tmp_path):
    path = tmp_path / "x" / "ledger.jsonl"
    study.ledger_append({"a": 1}, path)
    study.ledger_append({"b": 2}, path)
    assert study.ledger_entries(path) == [{"a": 1}, {"b": 2}] and study.ledger_entries(tmp_path / "none") == []
    states = study.ledger_states([{"spec": "s", "dataset_sha256": "d", "revision": "r" * 40, "session": "one", "status": "started"},
                                  {"spec": "s", "dataset_sha256": "d", "revision": "r" * 40, "session": "one", "status": "finished"},
                                  {"spec": "s", "dataset_sha256": "d", "revision": "q" * 40, "session": "two", "status": "started"},
                                  {"spec": "s", "dataset_sha256": "e", "revision": "r" * 40, "session": "three", "status": "finished"}],
                                 "s", "d")
    assert states == {"one": "finished", "two": "started"}


# ---- the freeze values ----

def test_the_freeze_values_are_the_ones_the_gate_checks(tmp_path, world, monkeypatch):
    spec = spec_dict()
    found = study.freeze_values(spec)
    assert found["freeze"]["dataset_sha256"] == world["examples_sha256"] and found["freeze"]["harness_sha"] == HEAD
    assert found["freeze"]["corpus_snapshot_files_sha256"] == study.snapshot_files_sha256(world)
    assert found["freeze"]["corpus_content_sha256"] == study.snapshot_content_sha256(world) == CONTENT
    assert found["freeze"]["candidate_pool"] == 24 and found["same_for_all_arms"]["candidate_pool"] == 24
    assert found["freeze"]["budget"] == {"passages": 8, "documents": 4, "tokens": 6000, "per": "mount"}
    assert set(found["freeze"]["ranker_settings"]) == {"cosine", "rerank", "euler_frenet"}
    filled = frozen_spec(tmp_path, world)
    for key in ("ranker_settings", "dataset_sha256", "corpus_snapshot_files_sha256", "corpus_content_sha256", "harness_sha", "candidate_pool"):
        assert found["freeze"][key] == filled["freeze"][key]
    printed = []
    study.print_freeze_values(spec, out=printed.append)
    text = "\n".join(printed)
    assert "&id" not in text and yaml.safe_load("\n".join(l for l in printed if not l.startswith("#")))["freeze"]["dataset_sha256"] == world["examples_sha256"]
    assert "freeze.agent_record_hash" in text and "the freeze commit that holds these values may change the spec and nothing else" in text


def test_the_snapshot_hash_is_the_two_source_files_files_as_one_canonical_hash():
    manifest = real_manifest("ask-trajectory")
    sources = [json.loads((ROOT / c["source"]).read_text()) for c in manifest["source"]["corpora"]]
    expected = hashlib.sha256(json.dumps({s["library"]: s["files"] for s in sources}, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode()).hexdigest()
    assert study.snapshot_files_sha256(manifest) == expected and study.snapshot_problems(manifest) == []


def test_the_real_spec_is_a_draft_with_only_the_freeze_to_fill_or_frozen_with_nothing_left_for_the_gate_but_the_server(monkeypatch):
    """A draft: the gate refuses it with nothing wrong but what the freeze commit fills. Frozen: what the freeze commit filled is
    what the code computes now, so a ranker constant, the kernel, the budget, the candidate pool, the dataset or a snapshot that
    changes after the freeze fails here, before it can reach a held-out session. The test holds before and after the freeze commit,
    which changes the spec and nothing else."""
    monkeypatch.setattr(study, "examples_sha256", EXAMPLES_SHA256)                   # the real file's hash against the real manifest's
    spec = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))
    assert set(spec["arms"]) == set(rankers.NAMES) and spec["supersedes"] == "ask-trajectory-rankers"
    assert spec["same_for_all_arms"]["answer_model"]["arm_agents"].startswith("eval-only")
    args = study.parser().parse_args([str(SPEC_FILE), "--split", "heldout", "--heldout"])
    if spec["status"] == "draft":
        problems = study.heldout_problems(spec, real_manifest("ask-trajectory-v2"), args=args, checkout=(HEAD, []))
        text = "\n".join(problems)
        for path in ("freeze.dataset_sha256", "freeze.harness_sha", "freeze.agent_record_hash", "freeze.ranker_settings.euler_frenet",
                     "freeze.candidate_pool", "freeze.seeds.question_order", "arms.rerank.model", "arms.euler_frenet.settings_sha256"):
            assert f"{path} unfilled" in text, path
        assert "status is 'draft'" in text and "freeze.estimated_cost_usd" in text
        assert all("unfilled" in p or "status is 'draft'" in p or "estimated_cost_usd" in p for p in problems), problems  # nothing else is off
        assert spec["freeze"]["estimated_cost_usd"] is None
    else:
        assert spec["status"] == "frozen"
        monkeypatch.setattr(study, "rerank_endpoint", lambda args: spec["arms"]["rerank"]["served"])    # what the endpoint reports for it
        problems = study.heldout_problems(spec, real_manifest("ask-trajectory-v2"), args=args, checkout=(spec["freeze"]["harness_sha"], []))
        assert problems == []
        assert spec["freeze"]["estimated_cost_usd"] > 0 and spec["freeze"]["seeds"]["question_order"] is not None
    served = {"image": study.pinned_image(spec), "complete": True, "content_sha256": study.pinned_content(spec)}
    assert study.corpus_problems(spec, real_manifest("ask-trajectory-v2"), served) == []
    assert study.snapshot_content_sha256(real_manifest("ask-trajectory-v2")) == study.pinned_content(spec)       # the snapshots are the pin


def test_the_first_spec_is_superseded_by_the_second_and_no_session_runs_on_it(tmp_path):
    old = yaml.safe_load(OLD_SPEC_FILE.read_text(encoding="utf-8"))
    assert old["status"] == "superseded" and old["superseded_by"] == "ask-trajectory-rankers-v2" and old["freeze"]["dataset_sha256"] is None
    new = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))
    assert new["id"] == "ask-trajectory-rankers-v2" and new["supersedes"] == old["id"] and new["hypotheses"] == old["hypotheses"]
    assert new["overall"] == old["overall"] and new["bottleneck_rule"] == old["bottleneck_rule"]
    assert {k: v for k, v in new["statistics"].items() if k != "power"} == {k: v for k, v in old["statistics"].items() if k != "power"}
    fake = Fake()
    with pytest.raises(SystemExit, match="superseded by ask-trajectory-rankers-v2"):
        asyncio.run(study.run_session(args_for(tmp_path, OLD_SPEC_FILE), fake.client(), retrievals=RETRIEVALS))
    assert not fake.requests


# ---- the served corpus ----

def job(images=(IMAGE,), *, complete=True):
    status = {"succeeded": 1, "completionTime": "2026-12-08T22:32:47Z",
              "conditions": [{"type": "SuccessCriteriaMet", "status": "True"}, {"type": "Complete", "status": "True"}]} if complete else {"active": 1}
    return {"spec": {"template": {"spec": {"initContainers": [{"name": "corpus", "image": i} for i in images],
                                           "containers": [{"name": "load", "image": "registry.local:5000/agent-harness/agent-server@sha256:" + "74" * 32}]}}},
            "status": status}


def sequence(*readings):
    """A `served_corpus` that gives each reading once, in order, and the last one after."""
    items = list(readings)
    return lambda *a, **k: items.pop(0) if len(items) > 1 else items[0]


def kubectl(monkeypatch, found, returncode=0, stderr=""):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return type("Done", (), {"returncode": returncode, "stdout": json.dumps(found), "stderr": stderr})()

    monkeypatch.setattr(study.subprocess, "run", run)
    return calls


def test_the_served_corpus_is_the_image_the_job_loads_its_libraries_from_and_whether_the_job_is_complete(monkeypatch):
    calls, read = kubectl(monkeypatch, job()), []
    monkeypatch.setattr(study, "served_content_sha256", lambda image, client=None: read.append(image) or "cc" * 32)
    found = SERVED_CORPUS()
    assert calls == [["kubectl", "-n", "agent-harness", "get", "job", "resume-library", "-o", "json"]]
    assert found["image"] == IMAGE and found["digest"] == IMAGE.split("@")[1] and found["complete"] is True
    assert found["content_sha256"] == "cc" * 32 and read == [IMAGE]                                 # the content of the image the Job loads
    assert SERVED_CORPUS()["completed"] == "2026-12-08T22:32:47Z"
    kubectl(monkeypatch, job(complete=False))
    assert SERVED_CORPUS()["complete"] is False
    kubectl(monkeypatch, job(images=()))
    assert SERVED_CORPUS()["image"] is None and SERVED_CORPUS()["content_sha256"] is None
    kubectl(monkeypatch, job(images=(IMAGE, IMAGE.replace("8c", "9d"))))
    assert SERVED_CORPUS()["image"] is None and len(SERVED_CORPUS()["images"]) == 2          # two corpus images: nothing is served by one
    kubectl(monkeypatch, {}, returncode=1, stderr="Error from server (NotFound): jobs.batch \"resume-library\" not found")
    with pytest.raises(SystemExit, match="the served corpus cannot be read.*NotFound"):
        SERVED_CORPUS()
    kubectl(monkeypatch, job())
    monkeypatch.setattr(study, "served_content_sha256", lambda image, client=None: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    with pytest.raises(SystemExit, match="the served corpus cannot be read: the registry's .*ConnectError"):
        SERVED_CORPUS()


def test_a_session_is_refused_before_a_trial_unless_the_server_serves_the_specs_corpus_and_its_job_is_complete(tmp_path, monkeypatch, world):
    other = IMAGE.replace("8c8c", "7a7a")
    cases = (({"image": other, "images": [other], "digest": other.split("@")[1], "complete": True, "content_sha256": "7a" * 32},
              "the server serves sha256:7a7a.* with content 7a7a7a7a7a7a, the spec pins content " + CONTENT[:12]),
             ({"image": IMAGE, "images": [IMAGE], "digest": IMAGE.split("@")[1], "complete": False, "content_sha256": CONTENT},
              "Job resume-library is not complete"),
             ({"image": None, "images": [], "digest": None, "complete": True, "content_sha256": None}, "no corpus image"))
    for served, why in cases:
        monkeypatch.setattr(study, "served_corpus", lambda *a, served=served, **k: served)
        for argv in ((), ("--split", "heldout", "--heldout")):
            fake = Fake()
            spec = frozen_spec(tmp_path, world) if argv else spec_dict()
            with pytest.raises(SystemExit, match=why):
                session_for(tmp_path, spec, *argv, fake=fake)
            assert not fake.threads and not fake.answered                                          # nothing ran, dev or held-out
    monkeypatch.setattr(study, "served_corpus", lambda *a, **k: (_ for _ in ()).throw(study.Refused("the served corpus cannot be read: kubectl")))
    with pytest.raises(SystemExit, match="cannot be read"):
        session_for(tmp_path, spec_dict())
    assert not (tmp_path / "ledger").exists()


def test_a_spec_whose_snapshots_are_not_its_pinned_image_is_refused(tmp_path):
    spec = spec_dict()
    spec["same_for_all_arms"]["corpus"]["image"] = IMAGE.replace("8c8c", "7a7a")
    with pytest.raises(SystemExit, match="snapshots are from .*8c8c.*not the spec's"):
        session_for(tmp_path, spec)
    spec = spec_dict()
    spec["same_for_all_arms"]["corpus"]["image"] = "registry.local:5000/personal/resume-corpus:latest"
    with pytest.raises(SystemExit, match="does not name its snapshots' image by digest"):
        session_for(tmp_path, spec)
    spec = spec_dict()
    spec["same_for_all_arms"]["corpus"]["content_sha256"] = None
    with pytest.raises(SystemExit, match="does not pin its corpus's content"):
        session_for(tmp_path, spec)
    spec = spec_dict()
    spec["same_for_all_arms"]["corpus"]["content_sha256"] = "5e" * 32
    with pytest.raises(SystemExit, match=f"snapshots are content {CONTENT[:12]}, not the spec's 5e5e5e5e5e5e"):
        session_for(tmp_path, spec)


def test_a_snapshot_without_mtimes_cannot_be_the_pinned_content(tmp_path, world):
    source = tmp_path / "notes.SOURCE.json"
    source.write_text(json.dumps({k: v for k, v in json.loads(source.read_text()).items() if k != "mtimes"}))
    with pytest.raises(SystemExit, match="the corpus snapshots' content cannot be read .*no mtimes"):
        session_for(tmp_path, spec_dict())


def test_a_corpus_that_changes_under_a_session_stops_it_at_the_end_and_the_session_says_both_readings(tmp_path, monkeypatch):
    good = {"image": IMAGE, "images": [IMAGE], "digest": IMAGE.split("@")[1], "complete": True, "content_sha256": CONTENT}
    moved = {"image": IMAGE.replace("8c8c", "7a7a"), "images": [], "digest": "sha256:" + "7a" * 32, "complete": True, "content_sha256": "7a" * 32}
    monkeypatch.setattr(study, "served_corpus", sequence(good, moved))
    _, (session, path) = session_for(tmp_path, spec_dict(), "--passes", "1")
    assert session["status"] == "stopped" and len(session["trials"]) == 24                          # every trial ran; the end check found the change
    assert "the server serves sha256:7a7a" in session["stop_reason"]["served corpus changed"][0]
    assert session["served_corpus"]["start"]["image"] == IMAGE and session["served_corpus"]["end"]["digest"] == "sha256:" + "7a" * 32
    assert session["served_corpus"]["pinned"] == IMAGE and json.loads(path.read_text())["status"] == "stopped"
    assert session["served_corpus"]["content_sha256"] == CONTENT


def test_a_new_image_with_the_same_content_is_the_same_corpus_and_the_session_finishes(tmp_path, monkeypatch):
    """A docs sync writes the source commits into files the loader never loads, so the digest moves while the content does not."""
    good = {"image": IMAGE, "images": [IMAGE], "digest": IMAGE.split("@")[1], "complete": True, "content_sha256": CONTENT}
    other = IMAGE.replace("8c8c", "7a7a")
    resynced = {"image": other, "images": [other], "digest": other.split("@")[1], "complete": True, "content_sha256": CONTENT}
    monkeypatch.setattr(study, "served_corpus", sequence(resynced, resynced))
    _, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1")
    assert session["status"] == "finished" and session["served_corpus"]["start"]["image"] == other
    monkeypatch.setattr(study, "served_corpus", sequence(good, resynced))
    _, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1")
    assert session["status"] == "finished" and session["served_corpus"]["end"]["digest"] == other.split("@")[1]


def test_a_held_out_session_whose_corpus_changed_is_stopped_and_stopped_is_on_the_ledger(tmp_path, world, monkeypatch):
    good = {"image": IMAGE, "images": [IMAGE], "digest": IMAGE.split("@")[1], "complete": True, "content_sha256": CONTENT}
    monkeypatch.setattr(study, "served_corpus", sequence(good, {"image": None, "images": [], "digest": None, "complete": False}))
    _, (session, _) = heldout(tmp_path, world)
    assert session["status"] == "stopped" and "is not complete" in session["stop_reason"]["served corpus changed"][0]
    assert [line["status"] for line in ledger(tmp_path)] == ["started", "stopped"]


def test_the_dry_run_says_what_the_server_serves_and_whether_it_is_the_specs(tmp_path, capsys, monkeypatch):
    fake, (found, _) = session_for(tmp_path, spec_dict(), "--dry-run")
    assert found["problems"] == [] and "served corpus: " + IMAGE in capsys.readouterr().out
    monkeypatch.setattr(study, "served_corpus", lambda *a, **k: {"image": None, "images": [], "digest": None, "complete": False})
    fake, (found, _) = session_for(tmp_path, spec_dict(), "--dry-run", fake=Fake())
    printed = capsys.readouterr().out
    assert len(found["problems"]) == 2 and "2 not met" in printed and not fake.threads


# ---- what the rerank endpoint says ----

def models(*entries, status=200):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(status, json={"object": "list", "data": list(entries)})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_the_rerank_endpoint_is_asked_what_it_serves_and_what_it_says_is_the_cross_encoders_identity(monkeypatch):
    monkeypatch.delenv("HARNESS_RERANK_URL", raising=False)
    entry = {"id": "llama-nemotron-rerank-1b-v2", "object": "model", "root": "nvidia/llama-nemotron-rerank-1b-v2", "max_model_len": 8192, "owned_by": "vllm"}
    client, seen = models({"id": "another", "root": "x"}, entry)
    assert RERANK_ENDPOINT(None, client) == RERANK_REPORT and seen == ["http://vllm-rerank.llm.internal:8605/v1/models"]      # the default endpoint
    args = study.parser().parse_args(["spec.yaml", "--rerank-url", "http://rerank.test:9000/v1"])
    client, seen = models(entry)
    RERANK_ENDPOINT(args, client)
    assert seen == ["http://rerank.test:9000/v1/models"]                                                  # --rerank-url, /v1 not doubled
    monkeypatch.setenv("HARNESS_RERANK_URL", "http://from-env.test")
    assert study.rerank_url_of(None) == "http://from-env.test" and study.rerank_url_of(args) == "http://rerank.test:9000/v1"
    client, _ = models({"id": "served-under-another-name", "root": "r", "max_model_len": 512})
    assert RERANK_ENDPOINT(None, client) == {"id": "served-under-another-name", "root": "r", "max_model_len": 512}      # the only model it serves
    for entries, why in (((), "does not serve"), (({"id": "a"}, {"id": "b"}), "does not serve")):
        with pytest.raises(SystemExit, match=why):
            RERANK_ENDPOINT(None, models(*entries)[0])
    with pytest.raises(SystemExit, match="cannot be read for its model"):
        RERANK_ENDPOINT(None, models(status=503)[0])


def test_the_rerank_arms_frozen_settings_include_what_its_endpoint_reports_and_the_hash_moves_with_it(monkeypatch, tmp_path, world):
    spec = spec_dict()
    settings = study.ranker_settings(spec)
    assert settings["rerank"]["settings"]["served"] == RERANK_REPORT and settings["rerank"]["settings"]["rerank_model"] == RERANK_REPORT["id"]
    assert "served" not in settings["euler_frenet"]["settings"] and "served" not in settings["cosine"]["settings"]
    monkeypatch.setattr(study, "rerank_endpoint", lambda args=None, client=None: {**RERANK_REPORT, "root": "a-newer-revision"})
    moved = study.ranker_settings(spec)
    assert moved["rerank"]["sha256"] != settings["rerank"]["sha256"] and moved["euler_frenet"]["sha256"] == settings["euler_frenet"]["sha256"]
    found = study.freeze_values(spec)
    assert found["arms"]["rerank"] == {"model": RERANK_REPORT["id"], "served": {**RERANK_REPORT, "root": "a-newer-revision"}}
    assert found["freeze"]["ranker_settings"]["rerank"]["settings"]["served"]["root"] == "a-newer-revision"


def test_a_held_out_session_is_refused_when_the_rerank_endpoint_no_longer_reports_what_was_frozen(tmp_path, world, monkeypatch):
    frozen = frozen_spec(tmp_path, world)
    args = args_for(tmp_path, write_spec(tmp_path, frozen), "--split", "heldout", "--heldout")
    assert study.heldout_problems(frozen, world, args=args, checkout=(HEAD, [])) == []
    monkeypatch.setattr(study, "rerank_endpoint", lambda args=None, client=None: {**RERANK_REPORT, "max_model_len": 4096})
    problems = study.heldout_problems(frozen, world, args=args, checkout=(HEAD, []))
    assert len(problems) == 2 and "freeze.ranker_settings.rerank" in problems[0] and "arms.rerank.served is not what the rerank endpoint reports" in problems[1]


# ---- the ledger, and what the trials carry ----

def test_the_ledger_is_one_durable_file_the_environment_names_else_the_canonical_checkouts(monkeypatch, tmp_path):
    monkeypatch.delenv("EVAL_HELDOUT_LEDGER")
    assert study.evalkit.heldout_ledger() == Path("/home/leoc619/agent_harness/var/evals/heldout-ledger.jsonl")
    monkeypatch.setenv("EVAL_HELDOUT_LEDGER", str(tmp_path / "somewhere" / "ledger.jsonl"))
    study.ledger_append({"a": 1})
    assert (tmp_path / "somewhere" / "ledger.jsonl").read_text() == '{"a": 1}\n' and study.ledger_entries() == [{"a": 1}]
    assert str(study.evalkit.RESULTS) not in str(study.evalkit.heldout_ledger())                  # not under this checkout's var/evals


def test_every_trial_of_a_held_out_session_carries_eval_split_heldout_in_its_run_config_and_a_dev_trial_dev(tmp_path, world):
    fake, (session, _) = heldout(tmp_path, world)
    assert session["status"] == "finished" and len(fake.bodies) == len(session["trials"]) == 36
    for body in fake.bodies:
        assert body["config"]["metadata"]["eval_split"] == "heldout" and body["config"]["tags"][:2] == ["eval", "syn"]
        assert body["config"]["metadata"]["dataset"] == "syn" and body["config"]["metadata"]["example_id"].startswith("syn.")
    assert {b["assistant_id"] for b in fake.bodies} == {"resume-ask", "resume-ask-eval-rerank", "resume-ask-eval-euler"}      # the live agent too
    fake, (session, _) = session_for(tmp_path, spec_dict(), "--passes", "1")
    assert {b["config"]["metadata"]["eval_split"] for b in fake.bodies} == {"dev"}


# ---- run_evals: one retrieval shared by the arms ----

def test_a_retrieval_is_cloned_with_another_ranker_without_loading_the_corpus_again(tmp_path, monkeypatch):
    pytest.importorskip("deepagents")
    run_evals = study.run_evals
    calls = []

    def embed(texts):
        calls.append(len(texts))
        return [[1.0, 0.0, float(len(t) % 3), 0.05] for t in texts]

    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.md").write_text("# Alpha\n\nPressure sacks edge, and [more](b.md).\n")
    (root / "b.md").write_text("# Beta\n\nBudget salary cap.\n")
    base = run_evals.Retrieval(root, embed=embed, dims=4)
    loaded = sum(calls)
    clone = base.with_ranker("euler_frenet")
    assert sum(calls) == loaded and clone is not base and clone.ranker == "euler_frenet" and base.ranker == "cosine"
    assert clone.backend is base.backend and clone.paths == base.paths and clone.corpus == base.corpus
    assert clone.first is not base.first and clone.first.ranker == "euler_frenet" and base.first.ranker == "cosine"
    assert clone.first.budget == base.first.budget and clone.first.strict is True
    assert clone.run("pressure sacks")["candidates"] and base.run("pressure sacks")["candidates"]
    assert sum(calls) > loaded                                       # a question is embedded each time, the corpus was only the first
    built = []
    monkeypatch.setattr(run_evals, "build_retrieval", lambda args, ranker: built.append(ranker) or base)
    args = run_evals.parser().parse_args(["ask-trajectory", "--embed-url", "http://embed.test/v1", "--rerank-url", "http://rerank.test/v1"])
    found = run_evals.build_retrievals(args, ["cosine", "rerank", "euler_frenet", "cosine"])
    assert built == ["cosine"] and list(found) == ["cosine", "rerank", "euler_frenet"]                    # one index, built once
    assert found["cosine"] is base and {r.backend for r in found.values()} == {base.backend}
    assert [r.first.ranker for r in found.values()] == ["cosine", "rerank", "euler_frenet"]


def test_the_retrievals_of_a_study_are_checked_for_their_servers_before_anything_loads(monkeypatch):
    run_evals = study.run_evals
    monkeypatch.delenv("HARNESS_EMBED_URL", raising=False)
    monkeypatch.delenv("HARNESS_RERANK_URL", raising=False)
    args = run_evals.parser().parse_args(["ask-trajectory", "--embed-url", "http://embed.test/v1"])
    with pytest.raises(SystemExit, match="--rerank-url or HARNESS_RERANK_URL"):
        run_evals.build_retrievals(args, ["cosine", "rerank", "euler_frenet"])
    with pytest.raises(SystemExit, match="--embed-url or HARNESS_EMBED_URL"):
        run_evals.build_retrievals(run_evals.parser().parse_args(["ask-trajectory"]), ["cosine"])
