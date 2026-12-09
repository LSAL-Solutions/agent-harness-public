"""answer_graded: right, partly right or wrong against what the reference says a right answer states.

`answer_correct`'s `says` semantics (a list of groups of alternatives; a group is met when the answer has one alternative as a
whole word or phrase, case-insensitive; ask-p1's spellings: curly quotes, thousands separators, en dashes), graded in three:
every group met is right, some but not all is partly right, none (or no answer) is wrong. ask-trajectory writes one group
per fact the question needs (what_changed: the current state and the earlier one; multi_step: one per step), so "partly"
is the answer that has the first step, or the new state and not the old.

    score   1 right, 0.5 partly right, 0 wrong
    extra   label (`right`, `partly` or `wrong`), groups, met

The label is also in `comment`. An example with no `says` scores nothing. `answer_correct` stays the binary version (1 only
for right). The judge `answer_key` grades against the example's `answer_key` text instead, for what this cannot read.
"""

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

def _norm(text):
    text = str(text).lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[   ]", " ", text)
    text = re.sub(r"[‐‑‒–]", "-", text)
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _has(text, alternatives):
    t = _norm(text)
    return any(re.search(r"(?<!\w)" + re.escape(_norm(a)) + r"(?!\w)", t) for a in alternatives)


def perform_eval(run, example=None):
    record, groups = _record(run), _reference(example).get("says")
    if not groups:
        return {"score": None, "comment": "the example has no `says`: nothing to match"}
    answer = record["answer"]
    missing = [g for g in groups if not (answer and _has(answer, g))]
    met = len(groups) - len(missing)
    label = "right" if not missing else ("partly" if met else "wrong")
    score = {"right": 1.0, "partly": 0.5, "wrong": 0.0}[label]
    detail = "no answer" if not answer else ("every group is met" if not missing
                                             else "missing: " + "; ".join("/".join(map(str, g)) for g in missing))
    return {"score": score, "comment": f"{label}: {detail}", "extra": {"label": label, "groups": len(groups), "met": met}}
