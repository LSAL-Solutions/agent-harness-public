"""tool_call_validity: are the tool calls the agent made well formed?

A call is valid when its name is a tool the agent has and its arguments are a JSON object, and the model's own tool calls
that failed to parse (`invalid_tool_calls`) are invalid. The tools it has are `reference.tools_available` when the example
lists them, else every tool Deep Agents gives an agent (the harness's `DEEP_AGENT_TOOLS`) and the knowledge tools
(`search_knowledge`, `ask_knowledge`); a name outside them (a model that calls `python` where it has `execute`) is a
hallucinated tool.

    score   the share of the run's calls that are valid; nothing to score (None) for a run that made none
    extra   calls, invalid
"""

import re

KNOWN = {"ls", "read_file", "write_file", "edit_file", "glob", "grep", "delete", "execute", "write_todos", "task",
         "start_async_task", "check_async_task", "update_async_task", "cancel_async_task", "list_async_tasks",
         "compact_conversation", "search_knowledge", "ask_knowledge"}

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


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    known = set(reference.get("tools_available") or KNOWN)
    problems = []
    for call in record["tool_calls"]:
        wrong = []
        if call["name"] not in known:
            wrong.append(f"{call['name']!r} is not a tool this agent has")
        if not isinstance(call["args"], dict):
            wrong.append(f"{call['name']}: arguments are {type(call['args']).__name__}, not an object")
        if wrong:
            problems.append("; ".join(wrong))
    for call in record["invalid_tool_calls"]:
        name = _get(call, "name") or "?"
        problems.append(f"invalid tool call {name}: {str(_get(call, 'error') or 'could not be parsed')[:120]}")
    total = len(record["tool_calls"]) + len(record["invalid_tool_calls"])
    if not total:
        return {"score": None, "comment": "no tool calls"}
    comment = f"{total} calls, all valid" if not problems else f"{len(problems)} of {total} calls invalid: " + " | ".join(problems[:6])
    return {"score": (total - len(problems)) / total, "comment": comment[:1900],
            "extra": {"calls": total, "invalid": len(problems)}}
