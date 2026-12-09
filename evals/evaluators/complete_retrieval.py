"""complete_retrieval: did every passage the answer needs reach the model?

`retrieval` scores recall of the first k documents. This is the all-or-nothing version for questions that need more than one
passage (ask-trajectory's what_changed and multi_step kinds): the question is answerable only when every required step
is in the context, and one missing step is a failed question however good the rest was.

The example's `reference`: `docs`, a list of groups of paths, any one path of a group counts (one group per step of the
question, in order), optionally `k` (cut the retrieved list to its first k documents; the runner's list is already cut by
the budget), and `evidence`, the lines that make each group required: a list of `{group, path, quotes}` (`group` is the
index in `docs`).

    score   1 when every group has a path among the retrieved documents, else 0
    extra   groups, met, share (met / groups: the evidence recall of the document), and when the run carries `passages` (the
            admitted text) and the reference its `evidence`: quotes, quotes_found, quote_share (for each group the
            best of its documents' share of quotes found in the text, averaged over the groups: a document can be retrieved
            by a chunk that is not the one with the line the answer needs) and quotes_complete (1 when every group's
            quotes are all in the text)

`retrieved` is a list of document paths (the runner records it from retrieve-first's admitted passages); `passages` the
text. Paths compare without their `/library/<name>` prefix; quotes compare with each run of white space read as one space.
A run with no `retrieved` list, or an example with no documents, scores nothing.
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

def _path(value):
    return re.sub(r"^/library/[^/]+", "", str(value))


def _squash(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def _groups(docs):
    return [[_path(p) for p in ([g] if isinstance(g, str) else g)] for g in docs or ()]


def _quote_share(reference, groups, passages):
    """`{quotes, quotes_found, quote_share, quotes_complete}` for the evidence the reference lists; {} when it lists none."""
    evidence = [e for e in reference.get("evidence") or () if isinstance(e, dict) and e.get("quotes")]
    if not evidence or passages is None:
        return {}
    text = _squash(" ".join(passages))
    credit, total, found = [], 0, 0
    for index in range(len(groups)):
        best = 0.0
        for entry in (e for e in evidence if e.get("group") == index):
            hits = [_squash(q) in text for q in entry["quotes"]]
            total, found = total + len(hits), found + sum(hits)
            best = max(best, sum(hits) / len(hits))
        credit.append(best)
    if not total:
        return {}
    return {"quotes": total, "quotes_found": found, "quote_share": sum(credit) / len(credit),
            "quotes_complete": float(all(c == 1.0 for c in credit))}


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    groups, found = _groups(reference.get("docs")), record["retrieved"]
    if not groups:
        return {"score": None, "comment": "the example names no documents"}
    if found is None:
        return {"score": None, "comment": "the run carries no `retrieved` list"}
    ranked = [_path(p) for p in found]
    if reference.get("k"):
        ranked = ranked[:int(reference["k"])]
    met = [any(p in ranked for p in group) for group in groups]
    extra = {"groups": len(groups), "met": sum(met), "share": sum(met) / len(groups),
             **_quote_share(reference, groups, record["passages"])}
    missing = ["|".join(g) for g, ok in zip(groups, met, strict=True) if not ok]
    comment = (f"{sum(met)} of {len(groups)} required documents retrieved"
               + (f"; missing {', '.join(missing)}" if missing else "") + f"; retrieved {', '.join(ranked) or 'nothing'}")
    return {"score": float(all(met)), "comment": comment, "extra": extra}
