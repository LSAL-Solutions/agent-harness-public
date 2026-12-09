"""retrieval: did the retrieval put the documents that hold the answer in front of the model?

recall, hit, precision, nDCG and MRR over `retrieved`, the ranked list of document paths (best first), against the
example's `reference.docs`: a list of groups, each a list of paths of which any one counts (a question that needs two
documents has two groups). `k` is `reference.k`, else 5.

    score   recall@k: the share of the groups with a path in the first k
    extra   k, recall_at_k, hit_at_k (1 when any group is met), mrr (1 / the rank of the first path that counts, over the
            whole list; 0 when none does), and
            recall_at_1, recall_at_3, recall_at_5, recall_at_8: recall at those cutoffs, whatever k is
            hit_at_1: 1 when the first path is in a group
            precision_at_k: the share of the distinct documents in the first k that belong to any group (0 for none)
            ndcg_at_k: nDCG over the first k with binary relevance per group: a document is relevant when it is in a group
            no better-ranked document has met yet; the ideal puts min(k, number of groups) relevant documents first

`retrieved` is what the retrieval put in front of the model: retrieve-first's passages are in the model request only and
in no trace, so scripts/run_evals.py runs that code in-process and puts the list in its record. A LangSmith or trace run
with no `retrieved` scores nothing. Paths compare without their `/library/<name>` prefix.
"""

import math
import re

DEFAULT_K = 5
CUTOFFS = (1, 3, 5, 8)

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


def _groups(docs):
    return [[_path(p) for p in ([g] if isinstance(g, str) else g)] for g in docs or ()]


def _recall(groups, ranked, n):
    return sum(any(p in ranked[:n] for p in group) for group in groups) / len(groups)


def _ndcg(groups, ranked, k):
    """nDCG@k with binary relevance per group: a document gains 1 when it is in a group not yet met by a better-ranked one."""
    pending, gain = [set(g) for g in groups], 0.0
    for rank, path in enumerate(ranked[:k], 1):
        met = [g for g in pending if path in g]
        if met:
            gain += 1 / math.log2(rank + 1)
            pending = [g for g in pending if g not in met]
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(k, len(groups)) + 1))
    return gain / ideal


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    groups, found = _groups(reference.get("docs")), record["retrieved"]
    if not groups:
        return {"score": None, "comment": "the example names no documents"}
    if found is None:
        return {"score": None, "comment": "the run carries no `retrieved` list"}
    k = int(reference.get("k") or DEFAULT_K)
    ranked = [_path(p) for p in found]
    top = ranked[:k]
    met = [any(p in top for p in group) for group in groups]
    first = next((i for i, p in enumerate(ranked, 1) if any(p in group for group in groups)), None)
    recall, hit, mrr = sum(met) / len(groups), float(any(met)), (1 / first if first else 0.0)
    distinct = list(dict.fromkeys(top))
    wanted = {p for group in groups for p in group}
    extra = {"k": k, "recall_at_k": recall, "hit_at_k": hit, "mrr": mrr,
             **{f"recall_at_{n}": _recall(groups, ranked, n) for n in CUTOFFS},
             "hit_at_1": float(first == 1),
             "precision_at_k": sum(p in wanted for p in distinct) / len(distinct) if distinct else 0.0,
             "ndcg_at_k": _ndcg(groups, ranked, k)}
    missing = ["|".join(g) for g, ok in zip(groups, met, strict=True) if not ok]
    comment = f"recall@{k} {recall:.2f}, hit@{k} {hit:.0f}, MRR {mrr:.2f}; retrieved {', '.join(ranked) or 'nothing'}"
    return {"score": recall, "comment": comment + (f"; missing {', '.join(missing)}" if missing else ""), "extra": extra}
