"""number_grounding: is every number in the answer stated somewhere the agent could read it?

The numbers in the answer (digits, with thousands separators read as one number: 8,192 is 8192; and the spelled-out two to
twenty and the tens: "two" is 2, "one" is left alone, as a word that is mostly not a number) are looked up in what the run
could have drawn on: the passages put in front of the model, the tool results, the agent's seeded notes, the visitor's
question, and the figures the example's `reference.numbers` says are right. A number in none of them is unsupported.

    score   the share of the answer's distinct numbers that are supported; nothing to score (None) for an answer with no
            numbers, or for a run that carries no passages, tool results or notes to check against
    extra   numbers, unsupported

This catches a number made up, and also a number worked out from the passages (a count the model made) or one from
the model's own memory: both are "not stated". A figure with its unit attached (85%, 1 GiB, $119) is the figure.
"""

import re

TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
ONES = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
        "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
        "nineteen": 19}
UNITS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
WORDS = re.compile(r"\b(?:(" + "|".join(TENS) + r")(?:[- ](two|three|four|five|six|seven|eight|nine))?|(" + "|".join(ONES) +
                   r"))\b", re.I)
DIGITS = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)*")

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


def _words(match):
    tens, unit, one = match.groups()
    if one:
        return f" {ONES[one.lower()]} "
    return f" {TENS[tens.lower()] + (UNITS[unit.lower()] if unit else 0)} "


def numbers_in(text):
    """The distinct numbers in `text`, in order, as strings of digits (no thousands separator)."""
    text = re.sub(r"[\u2010-\u2015]", "-", str(text or ""))
    text = WORDS.sub(_words, text)
    return list(dict.fromkeys(m.group(0).replace(",", "") for m in DIGITS.finditer(text)))


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    asked = numbers_in(record["answer"])
    if not asked:
        return {"score": None, "comment": "no numbers in the answer"}
    sources = [*(record["passages"] or []), *(c["result"] or "" for c in record["tool_calls"]), _text(record["notes"])]
    if not any(s.strip() for s in sources):
        return {"score": None, "comment": "the run carries no passages, tool results or notes to check the numbers against"}
    stated = set(numbers_in(" \n ".join(sources + [record["question"]]))) | {str(n).replace(",", "") for n in reference.get("numbers", [])}
    unsupported = [n for n in asked if n not in stated]
    comment = (f"every number is stated ({', '.join(asked)})" if not unsupported
               else f"not stated anywhere the agent could read: {', '.join(unsupported)} (of {', '.join(asked)})")
    return {"score": (len(asked) - len(unsupported)) / len(asked), "comment": comment,
            "extra": {"numbers": asked, "unsupported": unsupported}}
