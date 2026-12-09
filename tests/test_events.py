"""An agent's event tools: they subscribe, read and report through the run's `aps_events` handle (agent-protocol's
`events.RunEvents`), and a report is checked against its kind's schema before anything is published. agent-protocol's
`test_harness_events.py` runs them on the server, from a webhook to the report."""

import asyncio
from uuid import uuid4

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.store.memory import InMemoryStore

from agent_harness.agents import (
    AgentBuilder,
    AgentRegistry,
    AgentVersion,
    Events,
    standard,
)
from agent_harness.context import FLEET
from agent_harness.events import REPORTS, PullRequestReport, event_tools

OMNI = "nemotron-3-nano-omni"


class Handle:
    """What agent-protocol hands a run as `aps_events`, recording what the tools ask of it."""

    def __init__(self):
        self.published, self.subs = [], {}

    async def publish(self, kind, data, *, in_reply_to=None):
        self.published.append((kind, data, in_reply_to))
        return {"id": f"e{len(self.published)}", "subject": f"hx.test.events.acme.agent.watcher.{kind}"}

    async def subscribe(self, pattern, *, match=None, wake=True, note=""):
        if " " in pattern:
            raise ValueError(f"{pattern!r}: dot-separated names")
        sub = {"id": f"sub-{len(self.subs) + 1}", "pattern": pattern, "match": match or {},
               "thread_id": "t1" if wake else None, "note": note}
        self.subs[sub["id"]] = sub
        return sub

    async def unsubscribe(self, subscription_id):
        return self.subs.pop(subscription_id, None) is not None

    async def subscriptions(self):
        return list(self.subs.values())

    async def recent(self, pattern, limit=10):
        return [{"id": "d-7", "source": "github", "kind": "pull_request.merged", "data": {"repo": "o/r", "number": 7}}]


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"id": "call-" + uuid4().hex, "name": name, "args": args}])


def run(turns, handle, *, tools=("harness.events",)):
    registry = AgentRegistry(InMemoryStore())
    agent = registry.save(AgentVersion(agent_id="watcher", kind="deep-agent", description="Watches merges.",
                                       model=OMNI, tools=tools))
    model = Scripted(messages=iter([*turns, AIMessage(content="done")]))
    graph = AgentBuilder(registry, FLEET, standard(), model_for=lambda card: model).build(agent.ref)
    configurable = {"thread_id": uuid4().hex, **({"aps_events": handle} if handle is not None else {})}
    out = asyncio.run(graph.ainvoke({"messages": [{"role": "user", "content": "Watch o/r."}]},
                                    {"configurable": configurable}))
    return {m.tool_call_id: m for m in out["messages"] if isinstance(m, ToolMessage)}, out["messages"]


def test_an_agent_subscribes_reads_back_and_reports_in_its_kinds_shape():
    handle = Handle()
    report = {"in_reply_to": "d-7", "summary": "Merged; the cache fix is live.", "repo": "o/r", "number": 7,
              "state": "merged", "actions": ["closed issue tuning-12"]}
    turns = [call("subscribe_events", pattern="github.pull_request.*", match={"repo": "o/r"}, note="merges of o/r"),
             call("recent_events", pattern="github.pull_request.*"),
             call("report_pull_request", **report),
             call("report_checks", in_reply_to="d-8", summary="red", repo="o/r", head_sha="abc", conclusion="maybe"),
             call("list_subscriptions"), call("unsubscribe_events", subscription_id="sub-1")]
    answers, _ = run(turns, handle)
    said = [m.text for m in answers.values()]
    assert said[0] == "Subscribed as sub-1: github.pull_request.* wakes this thread."
    assert '"pull_request.merged"' in said[1]
    assert said[2] == "Published hx.test.events.acme.agent.watcher.pull_request_report as e1."
    assert "conclusion" in said[3] and said[3] != "" and len(handle.published) == 1  # the bad report: not published
    assert '"merges of o/r"' in said[4] and said[5] == "Unsubscribed sub-1."
    kind, data, reply = handle.published[0]
    assert kind == "pull_request_report" and reply == "d-7"
    assert data == PullRequestReport(**report).model_dump(mode="json")
    assert data["needs_person"] is False and data["follow_ups"] == []


def test_without_a_handle_events_are_off_and_without_the_ref_there_are_no_tools():
    answers, _ = run([call("subscribe_events", pattern="github.>")], None)
    assert next(iter(answers.values())).text.startswith("Events are off")
    answers, _ = run([call("subscribe_events", pattern="github.>")], Handle(), tools=())
    assert "not a valid tool" in next(iter(answers.values())).text


def test_a_bad_pattern_is_the_models_to_fix():
    answers, _ = run([call("subscribe_events", pattern="github pull")], Handle())
    assert next(iter(answers.values())).text.startswith("Not subscribed:")


def test_every_report_is_a_tool_with_its_kinds_schema():
    names = {t.name: t for t in event_tools()}
    assert {f"report_{kind}" for kind in REPORTS} <= set(names)
    schema = names["report_pull_request"].tool_call_schema.model_json_schema()
    assert {"in_reply_to", "summary", "repo", "number", "state"} <= set(schema["required"])
    assert "config" not in schema["properties"] and "config" not in names["subscribe_events"].args
    assert Events().contribute(type("B", (), {"agent": AgentVersion(
        agent_id="x", kind="deep-agent", description="d", model=OMNI, tools=("harness.events",))})()).claims == {
        "harness.events"}
