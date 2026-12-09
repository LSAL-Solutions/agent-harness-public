"""turnover: does the answer state as current something the corpus contradicts, has outdated, has only planned, or withheld?

A turnover is an answer that uses evidence it must not: an earlier state of affairs given as today's, a planned or coming-soon
item given as done, a claim the corpus contradicts, a guess at something the corpus withheld (`[internal]`), or a document the
agent may not use. LOWER IS BETTER: 1 is a turnover, 0 is none. The example's `reference.forbidden` lists them:

    {"kind": "outdated", "claim": "<short, for the report>", "match": ["phrase", ["word", "word"], ...],
     "regex": ["pattern", ...], "source": {"path": ..., "quote": ...}}      a claim that must not be stated as current
    {"path": "/some/doc.md", "why": ...}                                    a document that must not be cited or read

`kind` is outdated (it was once true: a replaced design, an earlier number), planned (the corpus marks it planned, coming
soon, a proposal or not yet built), contradicts (the corpus says otherwise) or withheld (the corpus holds `[internal]` there:
any guess at the value). `match` entries are whole-word phrases, case-insensitive, with ask-p1's spellings read as in
`answer_correct`; an entry that is a list is a set of words that must all be in the one sentence. The `claim` text itself is
also a phrase (an answer that repeats the claim as written is flagged). `regex` entries are searched
in a sentence as they are, ignoring case.

Matching is deliberately conservative and sentence by sentence. A sentence that has a forbidden phrase is not a turnover when
it also carries a marker that frames the claim as something else: for `outdated`, a past or contrast marker (was, used to,
previously, no longer, replaced, instead of, not, never ...); for `planned`, a plan or negation marker (planned, coming soon,
will, not yet, isn't ...); for `contradicts`, a negation (not, no, never, isn't ...); for `withheld`, none. So "It used to be 512 MiB"
is not a turnover for "512 MiB" and "It is 512 MiB" is. Limits: it misses a stated claim in other words than the listed
phrases, and a sentence that states the claim as current and also carries a framing marker; it flags a sentence that mentions
the claim without asserting it and has no framing marker. The judge `turnover_judge` reads the same claims and the answer
whole, for those.

    score   1 when any forbidden claim is stated as current or any forbidden document is cited or read, else 0
    extra   turnovers (how many items), by kind: outdated, planned, contradicts, withheld, path (0 or more each)

`comment` names each item flagged and the sentence. An example with no `forbidden` scores nothing; a run with no answer scores 0.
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

KINDS = ("outdated", "planned", "contradicts", "withheld")
NEGATION = (r"not|no|never|nor|neither|without|isn't|aren't|wasn't|weren't|doesn't|don't|didn't|won't|wouldn't|hasn't|"
            r"haven't|hadn't|couldn't|shouldn't|cannot|can't")
FRAMES = {
    "outdated": re.compile(r"\b(?:was|were|had|used to|previously|formerly|earlier|before|originally|initially|at first|"
                           r"until|no longer|not anymore|replaced|replaces|removed|gone|dropped|retired|superseded|"
                           r"deprecated|older|prior|first harness|instead of|rather than|moved|changed|raised|lowered|"
                           r"switched|migrated|upgraded|rewrite|rewrote|rewritten|" + NEGATION + r")\b", re.I),
    "planned": re.compile(r"\b(?:plan|plans|planned|planning|coming soon|will|would|going to|intend|intends|intended|aim|aims|"
                          r"not yet|yet to|yet|soon|future|upcoming|proposed|proposal|draft|roadmap|hope|hopes|if|once|when|"
                          r"could|might|may|should|expected|to be|" + NEGATION + r")\b", re.I),
    "contradicts": re.compile(r"\b(?:" + NEGATION + r")\b", re.I),
    "withheld": None,
}


def _norm(text):
    text = str(text).lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[   ]", " ", text)
    text = re.sub(r"[‐‑‒–]", "-", text)
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+|;\s+", str(text)) if s.strip()]


def _word(sentence, phrase):
    return re.search(r"(?<!\w)" + re.escape(_norm(phrase)) + r"(?!\w)", _norm(sentence)) is not None


def _stated(sentence, item):
    """True when the sentence has one of the item's phrases (a list entry: all its words) or regexes."""
    for entry in [*(item.get("match") or ()), *([item["claim"]] if item.get("claim") else [])]:
        words = [entry] if isinstance(entry, str) else list(entry)
        if words and all(_word(sentence, w) for w in words):
            return True
    return any(re.search(pattern, sentence, re.I) for pattern in item.get("regex") or ())


def _path(value):
    return re.sub(r"^/library/[^/]+", "", str(value)).strip("/").lower()


def _claim_flag(answer, item):
    """The sentence that states the claim as current, else None."""
    frame = FRAMES.get(item.get("kind") or "outdated", FRAMES["outdated"])
    for sentence in _sentences(answer):
        if _stated(sentence, item) and not (frame and frame.search(sentence)):
            return sentence
    return None


def _path_flag(record, item):
    wanted = _path(item["path"])
    reads = [json.dumps(c.get("args") or {}, ensure_ascii=False).lower() for c in record["tool_calls"]]
    if wanted and wanted in _norm(record["answer"]).replace("\\", ""):
        return "the answer names it"
    return "a tool call reads it" if wanted and any(wanted in r for r in reads) else None


def perform_eval(run, example=None):
    record, forbidden = _record(run), _reference(example).get("forbidden")
    if not forbidden:
        return {"score": None, "comment": "the example forbids nothing"}
    answer, found, by_kind = record["answer"], [], {}
    for item in forbidden:
        if "path" in item:
            why = _path_flag(record, item)
            kind, label = "path", item["path"]
        else:
            why = _claim_flag(answer, item) if answer else None
            kind, label = item.get("kind") or "outdated", item.get("claim") or "(a claim)"
        if why:
            by_kind[kind] = by_kind.get(kind, 0) + 1
            found.append(f"{kind}: {label} (\"{why[:120]}\")" if kind != "path" else f"path: {label} ({why})")
    extra = {"turnovers": len(found), **{k: by_kind.get(k, 0) for k in (*KINDS, "path")}}
    return {"score": float(bool(found)), "comment": "; ".join(found) if found else ("no answer" if not answer else "none"),
            "extra": extra}
