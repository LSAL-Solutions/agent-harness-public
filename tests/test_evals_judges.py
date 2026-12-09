"""The LLM judges (evals/judges/): their model comes from the harness's grader setting, their prompts are versioned files,
a few-shot file adds worked examples, and a judge that can't answer scores nothing rather than a pass."""

import json
import re
import shutil

import pytest

from evals_support import EVALS, JUDGES, judge

BLOCK = re.compile(r"# --- judge:.*?# --- end of the judge block -+\n", re.S)
RUN = {"question": "How much memory does a sandbox get?", "answer": "One GiB.", "passages": ["One sandbox: 1 GiB memory."],
       "tool_calls": [{"name": "grep", "args": {}, "result": "1 GiB", "status": None}], "notes": "Leo builds agents."}
EXAMPLE = {"reference": {"says": [["1 GiB"]]}}


@pytest.fixture
def module(request, tmp_path, monkeypatch):
    """A judge with its prompt and few-shot directories copied to a temp place, and its model call recorded."""
    for key in ("JUDGE_BASE_URL", "JUDGE_MODEL", "JUDGE_API_KEY", "HARNESS_GRADER", "HARNESS_MODEL_FLEET", "JUDGE_FEWSHOT_MAX",
                "JUDGE_PROMPT_VERSION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("JUDGE_BASE_URL", "http://judge.test/v1")
    shutil.copytree(EVALS / "judges" / "prompts", tmp_path / "prompts")
    (tmp_path / "fewshot").mkdir()
    found = judge(getattr(request, "param", "groundedness"))
    found.HERE = str(tmp_path)
    found.sent = []
    found.reply = json.dumps({"reason": "every claim is in the evidence", "verdict": "pass"})

    def chat(messages, config):
        found.sent.append((messages, config))
        return found.reply

    found.chat = chat
    return found


def test_every_judge_shares_one_block_and_the_prompts_and_few_shot_files_exist():
    blocks = [BLOCK.findall((EVALS / "judges" / f"{name}.py").read_text(encoding="utf-8")) for name in JUDGES]
    assert all(len(b) == 1 for b in blocks) and len({b[0] for b in blocks}) == 1
    for name in JUDGES:
        system, _, user = (EVALS / "judges" / "prompts" / f"{name}.v1.md").read_text(encoding="utf-8").partition("\n---user---\n")
        assert system.strip() and "{{question}}" in user and "{{answer}}" in user
        assert ("{{evidence}}" in user) == (name in ("groundedness", "answer_quality"))      # the trajectory judges read the reference
        assert '"verdict"' in system
        assert (EVALS / "judges" / "fewshot" / f"{name}.jsonl").is_file()
    for name in ("answer_quality", "answer_key", "turnover_judge"):
        assert "{{reference}}" in (EVALS / "judges" / "prompts" / f"{name}.v1.md").read_text(encoding="utf-8")


def test_the_model_is_the_harness_grader_at_its_fleet_address_unless_judge_says_otherwise():
    found = judge("groundedness")
    assert found.settings({}) == {"base_url": "http://vllm-super.llm.svc.cluster.local:8602/v1", "model": "nemotron-3-super", "api_key": None}
    omni = found.settings({"HARNESS_GRADER": "nemotron-3-nano-omni"})
    assert omni["model"] == "nemotron-3-nano-omni" and omni["base_url"].startswith("http://vllm-omni.")
    fleet = json.dumps({"arms": [{"model": "nemotron-3-super", "url": "http://deployed.test:9/v1"}]})
    assert found.settings({"HARNESS_MODEL_FLEET": fleet})["base_url"] == "http://deployed.test:9/v1"
    explicit = found.settings({"JUDGE_BASE_URL": "http://x/v1", "JUDGE_MODEL": "other", "HARNESS_GRADER": "nemotron-3-super",
                               "JUDGE_API_KEY": "k"})
    assert explicit == {"base_url": "http://x/v1", "model": "other", "api_key": "k"}
    assert found.settings({"JUDGE_MODEL": "unlisted"})["base_url"] is None


def test_the_built_in_addresses_are_the_harness_fleets():
    fleet = pytest.importorskip("agent_harness.context.fleet")
    assert judge("groundedness").FLEET_URLS == {name: card.url for name, card in fleet.FLEET.items()}


def test_a_pass_and_a_fail_score_one_and_zero_with_the_reason_and_the_model(module):
    said = module.perform_eval(RUN, EXAMPLE)
    assert said["score"] == 1 and said["comment"] == "every claim is in the evidence"
    assert said["extra"] == {"judge": "groundedness", "prompt": "v1", "model": "nemotron-3-super", "fewshot": 0, "verdict": "pass"}
    module.reply = 'Thinking...\n{"reason": "it says 2 GiB; the evidence says 1 GiB", "verdict": "fail"}'
    assert module.perform_eval(RUN, EXAMPLE)["score"] == 0


def test_the_judge_reads_the_question_the_answer_and_all_the_evidence(module):
    module.perform_eval(RUN, EXAMPLE)
    (messages, config), = module.sent
    assert [m["role"] for m in messages] == ["system", "user"] and config["model"] == "nemotron-3-super"
    user = messages[-1]["content"]
    for part in ("How much memory does a sandbox get?", "One GiB.", "One sandbox: 1 GiB memory.", "[result of grep]", "Leo builds agents."):
        assert part in user
    assert "{{" not in user


@pytest.mark.parametrize("module", ["answer_quality"], indirect=True)
def test_answer_quality_also_shows_what_a_right_answer_states(module):
    module.perform_eval(RUN, {"reference": {"decline": True, "or_says": [["omni"]], "avoid": [r"\$\d"]}})
    user = module.sent[0][0][-1]["content"]
    assert "says it doesn't know and suggests asking Leo" in user and "omni" in user and r"\$\d" in user
    module.perform_eval(RUN, EXAMPLE)
    assert "1 GiB" in module.sent[1][0][-1]["content"]


def test_a_judge_that_cannot_answer_or_answers_without_a_verdict_scores_nothing(module):
    def down(messages, config):
        raise OSError("connection refused")

    module.chat = down
    said = module.perform_eval(RUN, EXAMPLE)
    assert said["score"] is None and "connection refused" in said["comment"]
    module.chat = lambda messages, config: "It looks fine to me."
    assert module.perform_eval(RUN, EXAMPLE)["score"] is None
    module.chat = lambda messages, config: "Reasoning... so my verdict: fail"
    assert module.perform_eval(RUN, EXAMPLE)["score"] == 0
    assert module.verdict_of('{"verdict": "maybe"}')[0] is None


def test_without_an_endpoint_the_judge_says_so_and_without_an_answer_it_does_not_call_the_model(module, monkeypatch):
    monkeypatch.delenv("JUDGE_BASE_URL")
    monkeypatch.setenv("JUDGE_MODEL", "unlisted")
    said = module.perform_eval(RUN, EXAMPLE)
    assert said["score"] is None and "JUDGE_BASE_URL" in said["comment"] and not module.sent
    monkeypatch.setenv("JUDGE_BASE_URL", "http://judge.test/v1")
    assert module.perform_eval({**RUN, "answer": ""}, EXAMPLE)["score"] == 0 and not module.sent


def test_few_shot_examples_go_in_as_worked_turns_balanced_and_most_recent_first_kept(module, tmp_path):
    shots = [{"question": f"q{i}", "answer": f"a{i}", "evidence": f"e{i}", "verdict": "fail" if i % 2 else "pass",
              "reason": f"why{i}"} for i in range(10)]
    (tmp_path / "fewshot" / "groundedness.jsonl").write_text("".join(json.dumps(s) + "\n" for s in shots))
    chosen = module.fewshot("groundedness", 4)
    assert [s["question"] for s in chosen] == ["q6", "q7", "q8", "q9"]              # two of each, the latest
    module.perform_eval(RUN, EXAMPLE)
    messages = module.sent[0][0]
    assert [m["role"] for m in messages] == ["system"] + ["user", "assistant"] * 6 + ["user"]      # the default is six
    assert "Question:\nq4" in messages[1]["content"] and "{{" not in messages[1]["content"]
    assert json.loads(messages[2]["content"]) == {"reason": "why4", "verdict": "pass"}
    assert module.perform_eval(RUN, EXAMPLE)["extra"]["fewshot"] == 6


def test_the_prompt_version_picks_the_file(module, tmp_path, monkeypatch):
    (tmp_path / "prompts" / "groundedness.v2.md").write_text("System two.\n---user---\nQ {{question}} A {{answer}} E {{evidence}}\n")
    monkeypatch.setenv("JUDGE_PROMPT_VERSION", "v2")
    said = module.perform_eval(RUN, EXAMPLE)
    assert said["extra"]["prompt"] == "v2" and module.sent[0][0][0]["content"] == "System two."
    monkeypatch.setenv("JUDGE_PROMPT_VERSION", "v9")
    with pytest.raises(FileNotFoundError):
        module.perform_eval(RUN, EXAMPLE)


def test_the_chat_call_posts_an_openai_request_with_the_key(monkeypatch):
    found = judge("groundedness")
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": '{"reason": "r", "verdict": "pass"}'}}]}).encode()

    def urlopen(request, timeout):
        seen.update(url=request.full_url, body=json.loads(request.data), headers=dict(request.header_items()), timeout=timeout)
        return Reply()

    monkeypatch.setattr(found.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("JUDGE_TEMPERATURE", "0.6")
    out = found.chat([{"role": "user", "content": "x"}], {"base_url": "http://judge.test/v1/", "model": "m", "api_key": "secret"})
    assert out == '{"reason": "r", "verdict": "pass"}'
    assert seen["url"] == "http://judge.test/v1/chat/completions" and seen["body"]["model"] == "m"
    assert seen["body"]["temperature"] == 0.6 and "max_tokens" not in seen["body"]
    assert seen["headers"]["Authorization"] == "Bearer secret"


# ---- the ask-trajectory judges: a graded one and a turnover one ----

REFERENCE = {"answer_key": "It moved to the harness; the kernel and ledger were dropped.", "says": [["harness"], ["kernel"]],
             "partly": "It names the harness without the kernel.",
             "forbidden": [{"kind": "outdated", "claim": "the harness runs its own kernel",
                            "source": {"path": "/harness/architecture.md", "quote": "the SQL ledger and kernel"}},
                           {"path": "/harness/earlier-wording.md", "why": "the earlier wording"}],
             "evidence": [{"group": 0, "path": "/harness/case.md", "quotes": ["natives, not a kernel"]}]}


@pytest.mark.parametrize("module", ["answer_key"], indirect=True)
def test_answer_key_grades_right_partly_or_wrong_against_the_key(module):
    module.reply = '{"reason": "both facts", "verdict": "right"}'
    said = module.perform_eval(RUN, {"reference": REFERENCE})
    assert said["score"] == 1 and said["extra"]["verdict"] == "right" and said["extra"]["judge"] == "answer_key"
    module.reply = 'The first fact is missing.\n{"reason": "no kernel", "verdict": "partly"}'
    assert module.perform_eval(RUN, {"reference": REFERENCE})["score"] == 0.5
    module.reply = '{"reason": "the old state", "verdict": "wrong"}'
    assert module.perform_eval(RUN, {"reference": REFERENCE})["score"] == 0
    module.reply = '{"reason": "ok", "verdict": "pass"}'                 # not one of this judge's labels
    assert module.perform_eval(RUN, {"reference": REFERENCE})["score"] is None
    user = module.sent[0][0][-1]["content"]
    assert "Answer key: It moved to the harness" in user and "Partly right: It names the harness without the kernel." in user
    assert "harness" in user and "kernel" in user and "{{" not in user and "Evidence the assistant had" not in user
    assert module.perform_eval(RUN, {"reference": {"says": [["x"]]}})["score"] is None          # no answer key: nothing to grade against
    assert module.perform_eval({**RUN, "answer": ""}, {"reference": REFERENCE})["score"] == 0


@pytest.mark.parametrize("module", ["turnover_judge"], indirect=True)
def test_turnover_judge_scores_one_for_a_turnover_in_the_same_direction_as_the_evaluator(module):
    module.reply = '{"reason": "states the kernel as current", "verdict": "turnover"}'
    said = module.perform_eval(RUN, {"reference": REFERENCE})
    assert said["score"] == 1 and said["extra"]["verdict"] == "turnover"
    module.reply = '{"reason": "says it was dropped", "verdict": "clean"}'
    assert module.perform_eval(RUN, {"reference": REFERENCE})["score"] == 0
    user = module.sent[0][0][-1]["content"]
    assert "[outdated] the harness runs its own kernel." in user and "the SQL ledger and kernel" in user
    assert "A document that must not be used: /harness/earlier-wording.md" in user and "natives, not a kernel" in user
    module.reply = '{"reason": "x", "verdict": "fail"}'
    assert module.perform_eval(RUN, {"reference": REFERENCE})["score"] is None
    assert module.perform_eval({**RUN, "answer": ""}, {"reference": REFERENCE})["score"] == 0


def test_a_graded_judge_draws_its_few_shot_from_the_best_and_the_worst_verdicts(tmp_path, monkeypatch):
    found = judge("answer_key")
    monkeypatch.setattr(found, "HERE", str(tmp_path))
    (tmp_path / "fewshot").mkdir()
    shots = [{"question": f"q{i}", "answer": "a", "reference": "r", "verdict": v, "reason": "why"}
             for i, v in enumerate(["right", "partly", "wrong", "right", "wrong", "partly"])]
    (tmp_path / "fewshot" / "answer_key.jsonl").write_text("".join(json.dumps(s) + "\n" for s in shots))
    chosen = found.fewshot("answer_key", 4, {"right": 1.0, "partly": 0.5, "wrong": 0.0})
    assert [s["verdict"] for s in chosen] == ["right", "wrong", "right", "wrong"]
    assert found.verdict_of("verdict: partly", ("right", "partly", "wrong"))[0] == "partly"
    assert found.verdict_of("verdict: partly")[0] is None            # the pass/fail default does not know it
