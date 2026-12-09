"""corpus_evaluators: every code evaluator the skill corpus writes keeps the perform_eval(run, example) contract.

An online evaluator on the agent_harness project's general-planner runs (the skill-corpus loop). Wrong: an
evaluator file written under `/skill-evals/<library>/evaluators/` without a top-level `perform_eval` of one or two
arguments, a code evaluator LangSmith refused, an experiment whose evaluators didn't load or didn't run. Right: each
such file that keeps the contract, each code evaluator created or updated, each experiment scored without problems.
A run with none of these scores nothing. Upload: evals/skill-corpus/README.md.
"""

import ast
import json
import re

DATASET = re.compile(r"/skill-evals/[^/]+/dataset\.json$")
EVALUATOR = re.compile(r"/skill-evals/[^/]+/evaluators/[^/]+\.py$")


def _get(record, key, default=None):
    if isinstance(record, dict):
        return record.get(key, default)
    return getattr(record, key, default)


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(_get(b, "text", "") or "" for b in content or () if _get(b, "type") == "text")


def _calls(run):
    """Each tool call the run made, in order, with its result's text: (name, args, result)."""
    messages = _get(_get(run, "outputs") or {}, "messages") or []
    results = {_get(m, "tool_call_id"): _text(_get(m, "content")) for m in messages if _get(m, "type") == "tool"}
    found = []
    for m in messages:
        if _get(m, "type") == "ai":
            for call in _get(m, "tool_calls") or ():
                args = _get(call, "args") or {}
                found.append((_get(call, "name"), args if isinstance(args, dict) else {}, results.get(_get(call, "id"), "")))
    return found


def _score(good, bad, nothing):
    if not good and not bad:
        return {"score": None, "comment": nothing}
    comment = f"{good} right, {len(bad)} wrong" + ("".join(f"\n- {b}" for b in bad[:12]))
    return {"score": good / (good + len(bad)), "comment": comment[:1900]}


def _keeps_contract(code):
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return f"isn't valid Python ({error.msg}, line {error.lineno})"
    found = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "perform_eval"]
    if not found:
        named = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        return f"defines no perform_eval (it defines {', '.join(named) or 'no function'})"
    if len(found[0].args.posonlyargs) + len(found[0].args.args) not in (1, 2):
        return "perform_eval doesn't take (run, example)"
    return None


def perform_eval(run):
    good, bad = 0, []
    for name, args, result in _calls(run):
        path = str(args.get("file_path") or "")
        if name == "write_file" and EVALUATOR.search(path):
            wrong = _keeps_contract(str(args.get("content") or ""))
            if wrong:
                bad.append(f"{path} {wrong}")
            else:
                good += 1
        elif name == "langsmith_code_evaluator":
            if result.startswith(("Created", "Updated")):
                good += 1
            elif result.startswith("Not created"):
                bad.append(f"code evaluator {args.get('name')}: {result[:240]}")
        elif name == "langsmith_run_experiment" and result.lstrip().startswith("{"):
            try:
                said = json.loads(result)
            except ValueError:
                continue
            problems = said.get("evaluator_problems") or []
            if problems:
                bad += [f"experiment {said.get('experiment')}: {p[:200]}" for p in problems]
            elif said.get("scores"):
                good += 1
    return _score(good, bad, "no evaluator written, uploaded or run in this run")
