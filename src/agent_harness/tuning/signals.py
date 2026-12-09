"""Signals: the failures a run's trace shows, each one a kind and what sets it apart.

| Kind | When | `detail` |
|---|---|---|
| `run_error` | the run ended in an error | the error's type (`RuntimeError`) |
| `tool_error` | a tool raised (`ToolErrorMiddleware`'s message), or answered with an error status | the tool, and the exception's type |
| `invalid_tool_call` | the model's tool call couldn't be parsed | the tool it meant |
| `rejected`, `edited` | a person rejected or edited a tool call the agent proposed | the tool |
| `call_limit` | a model or tool call limit ended the run or blocked a call | which limit |
| `empty_answer` | the run succeeded and its last message says nothing and calls nothing | `final` |

A signal's `evidence` is a short excerpt for whoever reads the issue. Recovered failures (a retry or fallback
that then succeeded) are not signals: the run did its job.
"""

import re
from dataclasses import dataclass

FAILED = re.compile(r"(?P<tool>\S+) failed with (?P<error>[A-Za-z_][\w.]*)")
LIMITS = ("Model call limits exceeded", "Tool call limit")  # how a call limit's message starts
EXCERPT = 400


@dataclass(frozen=True)
class Signal:
    kind: str
    detail: str
    evidence: str


def text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p if isinstance(p, str) else str(p.get("text", "")) for p in content
                        if isinstance(p, str | dict))
    return str(content or "")


def excerpt(value):
    value = " ".join(str(value).split())
    return value if len(value) <= EXCERPT else value[:EXCERPT] + "…"


def signals(trace):
    """The failures in one trace (agent-protocol's `traces.py` format), in the order the run met them."""
    messages = trace.get("messages") or []
    found = [_run_error(trace.get("error"))] if trace.get("status") == "error" else []
    for message in messages:
        found += _message_signals(message)
    found += [signal for signal in map(_answer_signal, trace.get("answers") or ()) if signal is not None]
    if trace.get("status") == "success" and messages and _says_nothing(messages[-1]):
        found.append(Signal("empty_answer", "final", "the run's last message was empty"))
    return found


def _run_error(error):
    error = error or "error"
    return Signal("run_error", error.split(":", 1)[0].strip() or "error", excerpt(error))


def _message_signals(message):
    body = text(message.get("content"))
    if message.get("type") == "tool" and message.get("status") == "error":
        return [_tool_signal(message.get("name"), body)]
    if message.get("type") == "ai":
        return _ai_signals(message, body)
    return []


def _tool_signal(name, body):
    """A tool's error: a call limit that blocked it, or what it raised (`<tool> failed with <Error>`)."""
    failed = FAILED.search(body)
    name = name or (failed["tool"] if failed else "tool")
    if "Tool call limit exceeded" in body:
        return Signal("call_limit", f"tool {name}", excerpt(body))
    return Signal("tool_error", f"{name}: {failed['error']}" if failed else name, excerpt(body))


def _ai_signals(message, body):
    """A model turn's tool calls that couldn't be parsed, then the call limit it says it hit."""
    found = []
    for call in message.get("invalid_tool_calls") or ():
        name = call.get("name") if isinstance(call, dict) else None
        found.append(Signal("invalid_tool_call", name or "unknown", excerpt(call)))
    if body.startswith(LIMITS) or "limit exceeded (" in body:
        found.append(Signal("call_limit", "model" if body.startswith("Model") else "tool", excerpt(body)))
    return found


def _answer_signal(answer):
    """A person's reject or edit of a proposed call; None for any other answer."""
    decision = answer.get("decision") if isinstance(answer, dict) else None
    kind = decision.get("type") if isinstance(decision, dict) else None
    if kind not in ("reject", "edit"):
        return None
    said = decision.get("message") if kind == "reject" else decision.get("edited_action")
    return Signal("rejected" if kind == "reject" else "edited", answer.get("tool") or "tool",
                  excerpt({"proposed": answer.get("args"), "person": said}))


def _says_nothing(message):
    return message.get("type") == "ai" and not text(message.get("content")).strip() and not message.get("tool_calls")
