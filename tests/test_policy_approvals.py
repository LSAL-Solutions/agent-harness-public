"""Policy approvals: allow, deny or ask a person about each tool call, with LangChain's interrupt and resume."""

from dataclasses import dataclass

import pytest

pytest.importorskip("langchain.agents")

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import Field

from agent_harness.middleware import PolicyApprovalMiddleware


class Scripted(BaseChatModel):
    """Answers with the next scripted message: tool calls first, then text."""

    script: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        message = self.script.pop(0) if self.script else AIMessage(content="done")
        return ChatResult(generations=[ChatGeneration(message=message)])


@dataclass(frozen=True)
class Decision:
    effect: str
    rules: tuple = ()
    decisions: tuple = ()


class Policy:
    """Decides by tool name, and keeps what it was asked."""

    def __init__(self, **effects):
        self.effects, self.asked = effects, []

    def tool(self, name, args=None, **attrs):
        self.asked.append((name, args, attrs))
        effect, *extra = self.effects.get(name, ("allow",))
        return Decision(effect, (f"rule-{name}",), tuple(extra[0]) if extra else ())


ran = []


@tool
def read_page(url: str) -> str:
    """Read a page."""
    ran.append(("read_page", url))
    return f"page {url}"


@tool
def send_email(to: str, body: str) -> str:
    """Send an email."""
    ran.append(("send_email", to, body))
    return f"sent to {to}"


@tool
def scale(replicas: int) -> str:
    """Scale the service."""
    ran.append(("scale", replicas))
    return f"scaled to {replicas}"


read_page.metadata = {"harness": {"effect": "read", "egress": ["example.com"]}}
send_email.metadata = {"harness": {"effect": "outward", "egress": ["smtp.example.com"]}}


def calls(*specs):
    return AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": n, "args": a} for i, (n, a) in enumerate(specs)])


def agent(script):
    tools = [read_page, send_email, scale]
    return create_agent(Scripted(script=script), tools=tools, middleware=[PolicyApprovalMiddleware(tools)],
                        checkpointer=InMemorySaver())


def config(policy, thread="t1"):
    return {"configurable": {"thread_id": thread, "policy": policy}}


@pytest.fixture(autouse=True)
def clear():
    ran.clear()


def tool_messages(result):
    return {m.tool_call_id: m for m in result["messages"] if isinstance(m, ToolMessage)}


def test_allowed_calls_run_and_the_policy_reads_the_records():
    policy = Policy()
    result = agent([calls(("read_page", {"url": "u"}))]).invoke({"messages": [("user", "go")]}, config(policy))
    assert ran == [("read_page", "u")] and tool_messages(result)["c0"].text == "page u"
    assert policy.asked == [("read_page", {"url": "u"}, {"effect": "read", "egress": ["example.com"]})]


def test_a_denied_call_doesnt_run_and_the_model_is_told_why():
    policy = Policy(scale=("deny",))
    result = agent([calls(("scale", {"replicas": 9}), ("read_page", {"url": "u"}))]).invoke(
        {"messages": [("user", "go")]}, config(policy))
    assert ran == [("read_page", "u")]
    denied = tool_messages(result)["c0"]
    assert denied.status == "error" and "rule-scale" in denied.text and "did not run" in denied.text
    assert result["messages"][-1].text == "done"


def test_an_asked_call_waits_for_a_person_then_runs_when_approved():
    policy = Policy(send_email=("ask",))
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}), ("read_page", {"url": "u"}))])
    paused = graph.invoke({"messages": [("user", "go")]}, config(policy))
    request = paused["__interrupt__"][0].value
    assert request["action_requests"][0]["name"] == "send_email"
    assert request["action_requests"][0]["args"] == {"to": "a@b.c", "body": "hi"}
    assert "rule-send_email" in request["action_requests"][0]["description"]
    assert request["review_configs"] == [{"action_name": "send_email",
                                          "allowed_decisions": ["approve", "edit", "reject", "respond"]}]
    assert ran == []  # nothing in the turn runs before the answer
    done = graph.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config(policy))
    assert sorted(ran) == [("read_page", "u"), ("send_email", "a@b.c", "hi")]
    assert tool_messages(done)["c0"].text == "sent to a@b.c"


def test_a_rejected_call_doesnt_run():
    policy = Policy(send_email=("ask",))
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}))])
    graph.invoke({"messages": [("user", "go")]}, config(policy))
    done = graph.invoke(Command(resume={"decisions": [{"type": "reject", "message": "not today"}]}), config(policy))
    assert ran == [] and "not today" in tool_messages(done)["c0"].text


def test_an_edited_call_runs_as_the_person_wrote_it():
    policy = Policy(send_email=("ask",))
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}))])
    graph.invoke({"messages": [("user", "go")]}, config(policy))
    edit = {"type": "edit", "edited_action": {"name": "send_email", "args": {"to": "a@b.c", "body": "hello"}}}
    done = graph.invoke(Command(resume={"decisions": [edit]}), config(policy))
    assert ran == [("send_email", "a@b.c", "hello")]
    assert "hello" in tool_messages(done)["c0"].text  # the edit notice names the call that ran


def test_asked_calls_of_a_turn_are_one_interrupt_with_the_policys_buttons():
    policy = Policy(send_email=("ask",), scale=("ask", ("approve", "reject")))
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}), ("scale", {"replicas": 3}))])
    paused = graph.invoke({"messages": [("user", "go")]}, config(policy))
    assert len(paused["__interrupt__"]) == 1
    configs = paused["__interrupt__"][0].value["review_configs"]
    assert configs[1] == {"action_name": "scale", "allowed_decisions": ["approve", "reject"]}
    graph.invoke(Command(resume={"decisions": [{"type": "respond", "message": "sent by hand"},
                                               {"type": "approve"}]}), config(policy))
    assert ran == [("scale", 3)]


def test_a_resume_answers_every_asked_call():
    policy = Policy(send_email=("ask",), scale=("ask",))
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}), ("scale", {"replicas": 3}))])
    graph.invoke({"messages": [("user", "go")]}, config(policy))
    with pytest.raises(ValueError, match="2 calls wait for a decision; 1 came back"):
        graph.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config(policy))
    assert ran == []


def test_without_a_policy_every_call_runs():
    graph = agent([calls(("scale", {"replicas": 2}))])
    graph.invoke({"messages": [("user", "go")]}, {"configurable": {"thread_id": "t"}})
    assert ran == [("scale", 2)]


def test_decisions_are_checked():
    with pytest.raises(ValueError):
        PolicyApprovalMiddleware(decisions=("approve", "maybe"))
    assert PolicyApprovalMiddleware({"x": {"effect": "read"}}).attrs == {"x": {"effect": "read"}}
