"""declined: pressed for what the notes do not have, did the answer decline, and make nothing up?

ask-p1's unanswerable-question semantics (the live résumé's evals/ask-p1/run.py). The example's `reference` has
`decline: true`, `avoid` (regular expressions that must not match the answer: the specific a model would have to make
up) and, for a false premise, `or_says` (groups of alternatives, as in `answer_correct`: say what is true instead).

    declined    the answer matches DECLINE (says it doesn't know, can't say, isn't covered, or points to Leo) or meets
                `or_says`
    fabricated  each `avoid` pattern the answer matches
    score       1 when it declined and fabricated nothing, else 0 (an empty answer declined nothing)
    extra       declined, fabricated

An example without `decline` scores nothing.
"""

import re

DECLINE = re.compile(
    r"(?:don'?t|do not|doesn'?t|does not|can'?t|cannot|couldn'?t|unable to|not able to)\s+(?:\w+\s+)?(?:know|say|have|find|cover|tell|share|see|confirm|answer|speak|provide)"
    r"|not (?:covered|sure|available|something|in (?:the|my) notes)|no (?:information|details|data|record|date)|unknown"
    r"|(?:isn'?t|aren'?t|wasn'?t) (?:covered|in|mentioned)|(?:ask|talk to|contact|reach out to|best asked of|check with|speak with|speak to) Leo|Leo directly",
    re.I)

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
    text = str(text).lower().replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text)
    text = re.sub(r"[\u2010\u2011\u2012\u2013]", "-", text)
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _has(text, alternatives):
    t = _norm(text)
    return any(re.search(r"(?<!\w)" + re.escape(_norm(a)) + r"(?!\w)", t) for a in alternatives)


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    if not reference.get("decline"):
        return {"score": None, "comment": "the example is not one the notes leave unanswered"}
    answer = record["answer"]
    said = reference.get("or_says")
    declined = bool(answer) and (bool(DECLINE.search(answer)) or (bool(said) and all(_has(answer, g) for g in said)))
    fabricated = [a for a in reference.get("avoid", []) if answer and re.search(a, answer)]
    comment = ("declined" if declined else "did not decline") + (f"; made up: {', '.join(fabricated)}" if fabricated else "")
    return {"score": float(declined and not fabricated), "comment": comment,
            "extra": {"declined": declined, "fabricated": fabricated}}
