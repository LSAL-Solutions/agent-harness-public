"""Shared by the eval tests (tests/test_evals_*.py): modules loaded by path, and the datasets as rows."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
DATASETS = ("ask-retrieval", "ask-grounding", "ask-tool-use", "ask-trajectory", "gtm-tasks")
EVALUATORS = ("retrieval", "answer_correct", "declined", "number_grounding", "tool_call_validity", "policy_compliance",
              "trajectory", "complete_retrieval", "answer_graded", "turnover")
JUDGES = ("groundedness", "answer_quality", "answer_key", "turnover_judge")


def load(path, name=None):
    """A module from a file, without putting its directory on sys.path."""
    path = ROOT / path
    spec = importlib.util.spec_from_file_location(name or path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def evaluator(name):
    return load(f"evals/evaluators/{name}.py", f"eval_{name}")


def judge(name):
    return load(f"evals/judges/{name}.py", f"judge_{name}")


def rows(dataset):
    path = EVALS / "datasets" / dataset / "examples.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def manifest(dataset):
    return json.loads((EVALS / "datasets" / dataset / "manifest.json").read_text(encoding="utf-8"))
