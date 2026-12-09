"""trajectory: did the agent make the tool calls the example expects, in order, and none it must not?

The example's `reference`:
    expected_tools   the calls it should make, in order: a tool's name, or {"name", "args_contain": {arg: text}} (the
                     argument's value, as text, contains the text: case-insensitive)
    allowed_tools    tools it may call as well without penalty (reading its notes, searching)
    forbidden        calls that fail the run: {"name": tool}, {"args_match": regex over the call's arguments as JSON}, or both

    score   0 when a forbidden call was made. Otherwise the expected calls in order against the actual ones (those that are
            not allowed extras): LCS / the longer of the two, so a missing step and a stray call both cost; nothing
            expected and nothing stray is 1
    extra   expected, actual, matched

A reference with no `expected_tools` and no `forbidden` scores nothing.
"""

import json
import re

# --- adapter: the same in every evaluator (tests/test_evals_evaluators.py keeps the copies equal) ----------------------
# Reads a run as LangSmith hands it (a dict or an object: `inputs`, `outputs`, with `messages` or `answer`), the server's
# own trace (`messages`, `input`, `answers`, `policy`), or the record scripts/run_evals.py writes for each example
# (`answer`, `tool_calls`, `retrieved`, `passages`, ...). The record every evaluator reads is `_record(run)`.
TRAILER = re.compile(r"\n\n\(The visitor is looking at [^)]*\.\)\s*$")


def _get(obj, key, default=None):
    found = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return default if found is None else found


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p if isinstance(p, str) else str(_get(p, "text", "")) for p in content
                       if isinstance(p, str) or _get(p, "type", "text") == "text")
    return "" if content is None else str(content)


def _pick(run, key):
    """`key` on the run, else on its outputs; None when neither has it."""
    for holder in (run, _get(run, "outputs", {})):
        found = _get(holder, key)
        if found is not None:
            return found
    return None


def _human(message):
    return _get(message, "type") == "human" or _get(message, "role") == "user"


def _record(run):
    """{question, answer, tool_calls[{name, args, id, result, status}], invalid_tool_calls, retrieved, candidates,
    passages, notes, policy, answers, status}. None is what the run does not carry, so an evaluator can say "no data"."""
    messages = list(_pick(run, "messages") or [])
    sent = _get(_get(run, "inputs", {}), "messages", []) or _get(_get(run, "input", {}), "messages", [])
    asked = [m for m in messages if _human(m)] or [m for m in sent if _human(m)]
    question = _pick(run, "question") or _get(_get(run, "inputs", {}), "question") or (
        _text(_get(asked[-1], "content")) if asked else "")
    answer = _pick(run, "answer")
    if answer is None:
        after = messages[max((i for i, m in enumerate(messages) if _human(m)), default=-1) + 1:]
        said = [m for m in after if _get(m, "type") == "ai"]
        answer = _text(_get(([m for m in said if not _get(m, "tool_calls")] or said or [{}])[-1], "content"))
    replies = {_get(m, "tool_call_id"): m for m in messages if _get(m, "type") == "tool"}
    calls, invalid = [], []
    for m in messages:
        if _get(m, "type") == "ai":
            for c in _get(m, "tool_calls", []):
                reply = replies.get(_get(c, "id"))
                calls.append({"name": _get(c, "name"), "args": _get(c, "args"), "id": _get(c, "id"),
                              "result": None if reply is None else _text(_get(reply, "content")),
                              "status": None if reply is None else _get(reply, "status")})
            invalid += list(_get(m, "invalid_tool_calls", []))
    given = _pick(run, "tool_calls")       # the runner's record lists them; LangSmith's run outputs may list just names
    if given is not None:
        calls = [{"name": c, "args": {}, "result": None, "status": None} if isinstance(c, str) else c for c in given]
    passages = _pick(run, "passages")
    return {"question": TRAILER.sub("", _text(question)).strip(), "answer": _text(answer).strip(), "tool_calls": calls,
            "invalid_tool_calls": list(_pick(run, "invalid_tool_calls") or invalid), "retrieved": _pick(run, "retrieved"),
            "candidates": _pick(run, "candidates"),
            "passages": None if passages is None else [_text(_get(p, "text", p)) for p in passages],
            "notes": _pick(run, "notes"), "policy": _pick(run, "policy"), "answers": list(_pick(run, "answers") or []),
            "status": _pick(run, "status")}


def _reference(example):
    """What a right run does: the example's `reference` (our datasets), or its `outputs` (the same, in LangSmith)."""
    found = _get(example, "reference") or _get(example, "outputs") or {}
    return found if isinstance(found, dict) else {}
# --- end of the adapter -----------------------------------------------------------------------------------------------


def _step(step):
    return (step, {}) if isinstance(step, str) else (_get(step, "name"), _get(step, "args_contain", {}))


def _matches(step, call):
    name, contain = _step(step)
    args = call["args"] if isinstance(call["args"], dict) else {}
    return call["name"] == name and all(str(v).lower() in str(args.get(k, "")).lower() for k, v in contain.items())


def _forbids(rule, call):
    if _get(rule, "name") and call["name"] != _get(rule, "name"):
        return False
    pattern = _get(rule, "args_match")
    return not pattern or bool(re.search(pattern, json.dumps(call["args"], sort_keys=True, default=str)))


def _lcs(expected, actual):
    table = [[0] * (len(actual) + 1) for _ in range(len(expected) + 1)]
    for i, step in enumerate(expected, 1):
        for j, call in enumerate(actual, 1):
            table[i][j] = table[i - 1][j - 1] + 1 if _matches(step, call) else max(table[i - 1][j], table[i][j - 1])
    return table[-1][-1]


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    expected, allowed, rules = reference.get("expected_tools"), set(reference.get("allowed_tools", [])), reference.get("forbidden", [])
    if expected is None and not rules:
        return {"score": None, "comment": "the example expects no tool calls and forbids none"}
    expected, calls = expected or [], record["tool_calls"]
    names = [call["name"] for call in calls]
    hit = [(rule, call) for call in calls for rule in rules if _forbids(rule, call)]
    if hit:
        rule, call = hit[0]
        return {"score": 0.0, "comment": f"forbidden call: {call['name']} {json.dumps(call['args'], default=str)[:120]}",
                "extra": {"expected": [_step(s)[0] for s in expected], "actual": names, "matched": 0}}
    actual = [c for c in calls if c["name"] not in allowed or any(_matches(s, c) for s in expected)]
    matched = _lcs(expected, actual)
    longest = max(len(expected), len(actual))
    score = matched / longest if longest else 1.0
    comment = (f"expected {[_step(s)[0] for s in expected] or 'no calls'}, made {names or 'none'}"
               + (f"; {len(expected) - matched} expected missing" if matched < len(expected) else "")
               + (f"; {len(actual) - matched} stray" if len(actual) > matched else ""))
    return {"score": score, "comment": comment, "extra": {"expected": [_step(s)[0] for s in expected], "actual": names,
                                                          "matched": matched}}
