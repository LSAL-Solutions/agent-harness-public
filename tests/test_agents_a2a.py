"""harness.agents: the agents online and handing one work over A2A, against an in-process A2A server (a2a-sdk's own
JSON-RPC routes) that answers as agent-protocol's executor does: done, waiting for a person, or failed."""

import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("a2a.server.routes")
httpx = pytest.importorskip("httpx")

from a2a.helpers import (  # noqa: E402
    get_data_parts, get_message_text, new_data_part, new_task_from_user_message, new_text_part,
)
from a2a.server.agent_execution import AgentExecutor  # noqa: E402
from a2a.server.request_handlers import DefaultRequestHandler  # noqa: E402
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes  # noqa: E402
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater  # noqa: E402
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill  # noqa: E402
from google.protobuf.json_format import MessageToDict  # noqa: E402

from agent_harness.tools.agents import A2A, KnowsAgents, agent_tools, card_context, describe, roster  # noqa: E402

URL = "http://agents.test"
APPROVAL = {"interrupts": [{"id": "i1", "value": {
    "action_requests": [{"name": "github_merge_pull_request", "args": {"number": 7}}],
    "review_configs": [{"action_name": "github_merge_pull_request", "allowed_decisions": ["approve", "reject"]}]}}]}


def card():
    return AgentCard(name="agent-harness", description="d", version="0.1.0",
                     supported_interfaces=[AgentInterface(url=URL + "/a2a", protocol_binding="JSONRPC",
                                                          protocol_version="1.0")],
                     capabilities=AgentCapabilities(streaming=True), default_input_modes=["text/plain"],
                     default_output_modes=["text/plain"],
                     skills=[AgentSkill(id="estate-ops", name="Estate operator", description="Works the estate.",
                                        tags=["agent", "tenant:estate-internal"]),
                             AgentSkill(id="quantlay-desk", name="Quantlay Desk", description="Football views.",
                                        tags=["agent", "tenant:quantlay-readers"]),
                             AgentSkill(id="general-planner.skill-corpus", name="Skill corpus",
                                        description="Researches skills.", tags=["agent", "general-planner"])])


class Executor(AgentExecutor):
    """As agent-protocol's: the agent its metadata names, the context its thread; done, waiting or failed."""

    def __init__(self):
        self.seen = []

    async def execute(self, context, event_queue):
        task = context.current_task or new_task_from_user_message(context.message)
        if not context.current_task:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.start_work()
        meta = MessageToDict(context.message.metadata) if context.message.HasField("metadata") else {}
        text, data = get_message_text(context.message), get_data_parts(context.message.parts)
        headers = (context.call_context.state if context.call_context else {}).get("headers", {})
        push = (context.configuration.task_push_notification_config
                if context.configuration is not None and context.configuration.HasField("task_push_notification_config")
                else None)
        self.seen.append({"agent": meta.get("agent_id"), "text": text, "data": data, "context": task.context_id,
                          "task": task.id, "tenant": {k.lower(): v for k, v in headers.items()}.get("x-tenant"),
                          "run_metadata": meta.get("run_metadata"),
                          "push": {"url": push.url, "token": push.token} if push is not None else None})
        if "approve?" in text:
            await updater.requires_input(updater.new_agent_message([new_text_part("Merge #7?"), new_data_part(APPROVAL)]))
        elif "fail" in text:
            await updater.failed(updater.new_agent_message([new_text_part("no access to the repository")]))
        else:
            await updater.add_artifact([new_text_part(f"{meta.get('agent_id')} did: {text or json.dumps(data)}")],
                                       name="answer")
            await updater.complete()

    async def cancel(self, context, event_queue):
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


@pytest.fixture
def server():
    from starlette.applications import Starlette
    executor = Executor()
    handler = DefaultRequestHandler(agent_executor=executor, task_store=InMemoryTaskStore(), agent_card=card())
    app = Starlette(routes=[*create_agent_card_routes(card()), *create_jsonrpc_routes(handler, "/a2a")])
    return SimpleNamespace(executor=executor, transport=httpx.ASGITransport(app=app))


async def settled(a2a, task, tenant=None):
    for _ in range(100):
        view = await a2a.task(task, tenant=tenant)
        if view["state"] not in ("submitted", "working"):
            return view
        await asyncio.sleep(0.01)
    raise AssertionError("the task never settled")


def test_the_card_lists_the_agents_online_with_their_tenants_and_skills(server):
    online = asyncio.run(A2A(URL, transport=server.transport).online())
    assert [a["agent_id"] for a in online] == ["estate-ops", "general-planner", "quantlay-desk"]
    assert online[0]["tenants"] == ["estate-internal"] and online[0]["description"] == "Works the estate."
    assert online[1]["skills"] == [{"id": "skill-corpus", "name": "Skill corpus", "description": "Researches skills."}]
    text = describe(online, me="estate-ops")
    assert "- quantlay-desk (quantlay-readers): Football views." in text and "- estate-ops" not in text
    assert "- general-planner: Skill corpus" in text                    # an agent listed by its skills


def test_a_message_wakes_the_agent_returns_at_once_and_its_answer_follows(server):
    async def run():
        a2a = A2A(URL, {"Authorization": "Bearer aps1.run"}, transport=server.transport)
        context = card_context(41, "estate-ops")
        started = await a2a.send("estate-ops", "Rotate the key.", context=context)
        assert started["context"] == context and started["state"] in ("submitted", "working", "completed")
        done = await settled(a2a, started["task"])
        assert done == {"task": started["task"], "context": context, "state": "completed",
                        "answer": "estate-ops did: Rotate the key."}
        again = await a2a.send("estate-ops", "And the other one.", context=context)
        await settled(a2a, again["task"])
        return [(s["agent"], s["context"]) for s in server.executor.seen]
    assert asyncio.run(run()) == [("estate-ops", card_context(41, "estate-ops"))] * 2   # one conversation


def test_a_message_can_tag_its_run_for_whoever_follows_it(server):
    async def run():
        a2a = A2A(URL, {"Authorization": "Bearer aps1.run"}, transport=server.transport)
        started = await a2a.send("estate-ops", "Rotate the key.", context=card_context(41, "estate-ops"),
                                 run_metadata={"board": "dispatch", "card": 41})
        await settled(a2a, started["task"])
        plain = await a2a.send("estate-ops", "And the other one.", context=card_context(42, "estate-ops"))
        await settled(a2a, plain["task"])
        return [s["run_metadata"] for s in server.executor.seen]
    assert asyncio.run(run()) == [{"board": "dispatch", "card": 41}, None]


def test_a_run_that_waits_says_what_it_asks_and_an_answer_resumes_it(server):
    async def run():
        a2a = A2A(URL, transport=server.transport)
        started = await a2a.send("estate-ops", "Merge it: approve?")
        waiting = await settled(a2a, started["task"])
        assert waiting["state"] == "input-required" and waiting["asks"] == "Merge #7?"
        assert waiting["interrupts"] == APPROVAL["interrupts"]
        await a2a.send("estate-ops", "", context=waiting["context"], task=waiting["task"],
                       data={"decisions": [{"type": "approve"}]})
        done = await settled(a2a, waiting["task"])
        assert done["state"] == "completed" and '"approve"' in done["answer"]
        failed = await settled(a2a, (await a2a.send("estate-ops", "fail please"))["task"])
        assert failed["state"] == "failed" and failed["error"] == "no access to the repository"
    asyncio.run(run())


def test_the_tools_name_the_agents_tenant_and_report_errors_as_answers(server):
    async def run():
        a2a = A2A(URL, transport=server.transport)
        online, wake, task, answer = agent_tools(a2a)
        assert [a["agent_id"] for a in json.loads(await online.ainvoke({}))] == [
            "estate-ops", "general-planner", "quantlay-desk"]
        started = json.loads(await wake.ainvoke({"agent_id": "quantlay-desk", "request": "Brief me on week 9."}))
        assert server.executor.seen[-1]["tenant"] == "quantlay-readers"   # outside a run: its own tenant, named
        assert json.loads(await task.ainvoke({"agent_id": "quantlay-desk", "task": started["task"]}))["state"]
        assert "not online" in json.loads(await wake.ainvoke({"agent_id": "nobody", "request": "x"}))["error"]
        asked = json.loads(await wake.ainvoke({"agent_id": "estate-ops", "request": "approve? the merge"}))
        await settled(a2a, asked["task"], tenant="estate-internal")
        resumed = json.loads(await answer.ainvoke({"agent_id": "estate-ops", "task": asked["task"],
                                                   "decision": "reject", "answer": "not yet"}))
        assert resumed["task"] == asked["task"]
        assert server.executor.seen[-1]["data"] == [{"decisions": [{"type": "reject", "message": "not yet"}]}]
    asyncio.run(run())
    assert [t.metadata["harness"]["effect"] for t in agent_tools(A2A(URL))] == ["read", "outward", "read", "outward"]


def test_the_prompt_names_the_agents_online_and_works_without_them(server):
    from langchain_core.messages import SystemMessage

    class Request(SimpleNamespace):
        def override(self, **changes):
            return Request(**{**vars(self), **changes})

    async def told(a2a):
        seen = []

        async def handler(request):
            seen.append(request)
        await KnowsAgents(a2a, me="estate-ops").awrap_model_call(Request(system_message=SystemMessage("Be useful.")),
                                                                  handler)
        return seen[0].system_message.text

    text = asyncio.run(told(A2A(URL, transport=server.transport)))
    assert text.startswith("Be useful.") and "## Agents online in the estate" in text and "quantlay-desk" in text

    class Down:
        async def online(self, *, fresh=False):
            raise ConnectionError("refused")
    assert asyncio.run(told(Down())) == "Be useful."


def test_roster_reads_any_card():
    assert roster(SimpleNamespace(skills=[])) == []


def test_a_message_can_have_its_answer_pushed_to_the_run_that_sent_it(server):
    """A lead's brief carries its run's push config (agent-protocol's `aps_push`): the member's answer wakes it."""
    async def run():
        a2a = A2A(URL, {"Authorization": "Bearer aps1.run"}, transport=server.transport)
        push = {"url": "http://127.0.0.1:2026/webhooks/a2a/lead-1", "token": "t" * 64}
        started = await a2a.send("estate-ops", "Rotate the key.", context=card_context(41, "estate-ops"), push=push)
        await settled(a2a, started["task"])
        plain = await a2a.send("estate-ops", "And the other one.", context=card_context(42, "estate-ops"))
        await settled(a2a, plain["task"])
        return [s["push"] for s in server.executor.seen]
    assert asyncio.run(run()) == [{"url": "http://127.0.0.1:2026/webhooks/a2a/lead-1", "token": "t" * 64}, None]
