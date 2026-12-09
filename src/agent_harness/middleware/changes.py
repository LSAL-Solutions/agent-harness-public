"""Change management (`harness.changes`): a change to the estate is approved once, as a change, not tool by tool.

An agent may read, search, run its sandbox, write its own files, edit the board and open pull requests freely. A
tool that changes the estate itself (its record's effect is `mutate`: merging, applying, deleting, writing a
production database, as the operator classes each MCP server's tools in `HARNESS_MCP`) runs only inside an approved
change:

1. The agent asks for the change with `request_change`: what it changes, the plan (the steps and the tool calls), how
   it was checked (a dry run, a diff), and the rollback. The run stops there for a person, as LangChain's
   human-in-the-loop interrupt (`action_requests` and `review_configs`, approve or reject), which any client of the
   agent server answers, or the card the work came from when the board's dispatcher woke the agent
   (`backend.board_dispatch`).
2. Approved, the change is the run's (`change` in its state) for `HOURS`, and every `mutate` call in it runs. Rejected,
   the agent gets the person's words and changes nothing.
3. The agent closes the change with `close_change` and what happened; the next change is asked for again.

A `mutate` call outside an approved change doesn't run: the model is told to ask for the change first.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, NotRequired

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import AgentState
from langchain.tools import InjectedState, InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command, interrupt

HOURS = 8            # how long an approved change stands
GATED = ("mutate",)  # the effects that change the estate


class ChangeState(AgentState):
    change: NotRequired[dict | None]
    """The approved change the run works in: `{title, approved_at, until}`; None when there is none."""


def _now():
    return datetime.now(UTC)


def current(state):
    """The run's approved change, or None when there is none or it has run out."""
    change = (state or {}).get("change") if isinstance(state, dict) else getattr(state, "change", None)
    if not isinstance(change, dict) or not change.get("until"):
        return None
    return change if datetime.fromisoformat(change["until"]) > _now() else None


def effect(request):
    tool = getattr(request, "tool", None)
    return ((getattr(tool, "metadata", None) or {}).get("harness") or {}).get("effect")


def _refused(request):
    call = request.tool_call
    return ToolMessage(
        f"{call['name']} changes the estate, and this run has no approved change. Ask for the change first with "
        "request_change: what it changes, the plan, how you checked it, and the rollback. A person approves it once, "
        "and then its tool calls run.", name=call["name"], tool_call_id=call["id"], status="error")


@tool
def request_change(title: str, plan: str, checked: str, rollback: str, state: Annotated[dict, InjectedState],
                   tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Ask a person to approve a change to the estate before you make it: `title`, what it changes; `plan`, the steps
    and the tool calls; `checked`, how you know it works (a dry run, a diff, tests); `rollback`, how it is undone. The
    run waits for the answer. Approved, the change's tool calls run until you close it with close_change."""
    if current(state):
        return Command(update={"messages": [ToolMessage(f"A change is already approved: {current(state)['title']}. "
                                                        "Close it with close_change first.", tool_call_id=tool_call_id,
                                                        status="error")]})
    args = {"title": title, "plan": plan, "checked": checked, "rollback": rollback}
    answer = interrupt({"action_requests": [{"name": "request_change", "args": args,
                                             "description": f"A change to the estate: {title}\n\nPlan: {plan}\n\n"
                                                            f"Checked: {checked}\n\nRollback: {rollback}"}],
                        "review_configs": [{"action_name": "request_change",
                                            "allowed_decisions": ["approve", "reject"]}]})
    decisions = (answer or {}).get("decisions") if isinstance(answer, dict) else None
    decision = decisions[0] if decisions else {"type": "reject", "message": "no decision came back"}
    if decision.get("type") != "approve":
        why = decision.get("message") or "no reason given"
        return Command(update={"messages": [ToolMessage(f"The change was rejected: {why}. Change nothing; say what you "
                                                        "would do instead.", tool_call_id=tool_call_id)]})
    now = _now()
    change = {"title": title, "approved_at": now.isoformat(), "until": (now + timedelta(hours=HOURS)).isoformat()}
    return Command(update={"change": change, "messages": [ToolMessage(
        f"Approved: {title}. Its tool calls run until you close it with close_change (at most {HOURS} hours).",
        tool_call_id=tool_call_id)]})


@tool
def close_change(outcome: str, state: Annotated[dict, InjectedState],
                 tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Close the approved change with what happened (`outcome`: applied, verified, rolled back, and how). The next
    change is asked for again."""
    change = current(state)
    text = (f"Closed: {change['title']}. {outcome}" if change else "No change was open.")
    return Command(update={"change": None, "messages": [ToolMessage(text, tool_call_id=tool_call_id)]})


class ChangeManagement(AgentMiddleware):
    """`request_change` and `close_change`, and the rule that a `mutate` tool runs only inside an approved change."""

    state_schema = ChangeState
    tools = [request_change, close_change]

    def wrap_tool_call(self, request, handler):
        if effect(request) in GATED and not current(request.state):
            return _refused(request)
        return handler(request)

    async def awrap_tool_call(self, request, handler):
        if effect(request) in GATED and not current(request.state):
            return _refused(request)
        return await handler(request)


for _tool, _effect in ((request_change, "outward"), (close_change, "edit")):
    _tool.metadata = {"harness": {"effect": _effect, "egress": []}}

