"""The skill corpus's online evaluators (evals/skill-corpus/): each scores a general-planner run from its tool calls
and what the harness's guards answered, as LangSmith hands it the run (a dict)."""

import importlib.util
import json
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parent.parent / "evals" / "skill-corpus"


def evaluator(name):
    spec = importlib.util.spec_from_file_location(name, EVALS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.perform_eval


def run(*calls):
    """A planner run's outputs: an AI message per call, and the tool message answering it."""
    messages = []
    for n, (name, args, result) in enumerate(calls):
        messages.append({"type": "ai", "content": "", "tool_calls": [{"name": name, "args": args, "id": f"c{n}"}]})
        messages.append({"type": "tool", "tool_call_id": f"c{n}", "content": result})
    return {"outputs": {"messages": messages}}


WROTE = ("skill_eval_examples", {"library": "estate", "skill": "estate-operations"}, '{"written": "..."}')
UPLOADED = ("langsmith_upload_dataset", {"file_path": "/knowledge/skill-evals/estate/dataset.json"}, "Uploaded 4 examples")
BY_HAND = ("write_file", {"file_path": "/knowledge/skill-evals/estate/dataset.json", "content": "[]"}, "Updated file")


def test_corpus_json_counts_hand_written_datasets_and_refused_uploads_as_wrong():
    perform_eval = evaluator("corpus_json")
    assert perform_eval(run(WROTE, UPLOADED))["score"] == 1
    said = perform_eval(run(BY_HAND, ("langsmith_upload_dataset", {"file_path": "/d.json"},
                                      "Not uploaded: /d.json isn't JSON: Expecting ','")))
    assert said["score"] == 0 and "wrote /knowledge/skill-evals/estate/dataset.json by hand" in said["comment"]
    unfit = ("skill_eval_examples", {}, "Not written: the arguments need fixing:\n- examples.0.must")
    assert perform_eval(run(unfit, WROTE))["score"] == pytest.approx(0.5)
    assert perform_eval(run(("read_file", {"file_path": "/x"}, "...")))["score"] is None


def test_corpus_evaluators_checks_the_contract_of_what_is_written_uploaded_and_run():
    perform_eval = evaluator("corpus_evaluators")
    wrong = ("write_file", {"file_path": "/knowledge/skill-evals/estate/evaluators/skill_used.py",
                            "content": "def skill_used(run, example):\n    return True\n"}, "Updated file")
    right = ("write_file", {"file_path": "/knowledge/skill-evals/estate/evaluators/must_not.py",
                            "content": "def perform_eval(run, example):\n    return {'score': 1}\n"}, "Updated file")
    said = perform_eval(run(wrong, right))
    assert said["score"] == pytest.approx(0.5) and "defines no perform_eval (it defines skill_used)" in said["comment"]
    made = ("langsmith_code_evaluator", {"name": "estate-skill_used"}, "Created the code evaluator 'estate-skill_used'")
    refused = ("langsmith_code_evaluator", {"name": "x"}, "Not created: /e.py defines no top-level perform_eval")
    assert perform_eval(run(made, refused))["score"] == pytest.approx(0.5)
    scored = ("langsmith_run_experiment", {}, json.dumps({"experiment": "Skills: estate @ abc",
                                                          "scores": {"skill_used": {"mean": 1}},
                                                          "evaluator_problems": []}))
    broken = ("langsmith_run_experiment", {}, json.dumps({"experiment": "Skills: estate @ abc", "scores": {},
                                                          "evaluator_problems": ["skill_used didn't load: ..."]}))
    assert perform_eval(run(scored))["score"] == 1 and perform_eval(run(broken))["score"] == 0


def test_corpus_agents_reads_the_guards_answers():
    perform_eval = evaluator("corpus_agents")
    refused = ("skill_eval_examples", {"library": "estate", "skill": "estate-operations"},
               "Not written:\n- example 0 runs on general-lightning-1, which doesn't load estate: use one of estate-ops")
    said = perform_eval(run(refused, WROTE, UPLOADED))
    assert said["score"] == pytest.approx(2 / 3) and "doesn't load estate" in said["comment"]
    upload = ("langsmith_upload_dataset", {"file_path": "/d.json"},
              "Not uploaded: examples run on agents that don't load their library: example 0: ...")
    assert perform_eval(run(upload))["score"] == 0
    assert perform_eval(run(BY_HAND))["score"] is None          # a hand-written file is corpus_json's to count
