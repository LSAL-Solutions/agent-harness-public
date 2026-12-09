"""A team's members answer over A2A and their answers wake the lead (members.MemberWaits, middleware.patience): the
brief goes over A2A with the lead run's push config, once per call; each turn starts with the tasks' statuses as they
are now; and a turn the lead ends while members work is neither graded nor published."""

import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")
pytest.importorskip("langgraph_sdk")

from langgraph.types import Command  # noqa: E402

from agent_harness.middleware import members as members_module  # noqa: E402
from agent_harness.middleware.members import MemberWaits, member_context  # noqa: E402
from agent_harness.middleware.patience import TeamGrader, working  # noqa: E402

PUSH = {"url": "http://127.0.0.1:2026/webhooks/a2a/lead-1", "token": "t" * 64}
SPEC = {"name": "researcher", "description": "Researches.", "graph_id": "researcher@3",
        "url": "http://agent-server:2026", "headers": {"Authorization": "Bearer aps1.run"}}


class Server:
    """The agent server as the lead reads it: member threads and their runs (LangGraph SDK, async), and its A2A
    route, where a message starts a run on the thread its context names."""

    def __init__(self):
        self.threads, self.sent, self.status = {}, [], {}

    def client(self):
        server = self

        async def listed(thread_id, limit=10):
            return server.threads.get(thread_id, [])[:limit]

        async def got(thread_id, run_id):
            return {"run_id": run_id, "status": server.status.get(run_id, "running")}

        return SimpleNamespace(runs=SimpleNamespace(list=listed, get=got))

    def a2a(self, url, headers):
        server = self

        class A2A:
            async def send(self, agent_id, text, *, context=None, push=None, strategy=None, **kw):
                sent = {"url": url, "headers": headers, "agent": agent_id, "text": text, "context": context,
                        "push": push}
                server.sent.append({**sent, **({"strategy": strategy} if strategy else {})})
                newest = {"run_id": f"run-{len(server.sent)}", "status": "pending"}
                server.threads[context] = [newest, *server.threads.get(context, [])]   # newest first, as the SDK
                return {"task": "a2a-task", "context": context, "state": "submitted"}

        return A2A()


@pytest.fixture
def server(monkeypatch):
    server = Server()
    monkeypatch.setattr("agent_harness.tools.agents.A2A", server.a2a)
    return server


def waits(server):
    middleware = MemberWaits([SPEC])
    middleware._client = lambda task, sync: server.client()
    return middleware


def runtime(push=PUSH, call="call-1"):
    configurable = {"thread_id": "lead-1", **({"aps_push": push} if push else {})}
    return SimpleNamespace(config={"configurable": configurable}, tool_call_id=call, state={})


def start_tool(middleware):
    return next(t for t in middleware.tools if t.name == "start_async_task")


def test_a_brief_goes_over_a2a_with_the_lead_runs_push_config_once_per_call(server):
    middleware = waits(server)
    start = start_tool(middleware)
    started = asyncio.run(start.coroutine(description="Who leads in sacks?", subagent_type="researcher",
                                          runtime=runtime()))
    assert isinstance(started, Command)
    [(task_id, task)] = started.update["async_tasks"].items()
    assert task_id == member_context("lead-1:call-1") == task["thread_id"] and task["run_id"] == "run-1"
    [sent] = server.sent
    assert sent == {"url": SPEC["url"], "headers": {**SPEC["headers"], "x-auth-scheme": "langsmith"},
                    "agent": "researcher@3", "text": "Who leads in sacks?", "context": task_id, "push": PUSH}
    # a restart runs the call again: its member's thread has its run, so no second brief goes out
    again = asyncio.run(start.coroutine(description="Who leads in sacks?", subagent_type="researcher",
                                        runtime=runtime()))
    assert len(server.sent) == 1 and again.update["async_tasks"][task_id]["run_id"] == "run-1"
    # another call is another member
    asyncio.run(start.coroutine(description="And in pressures?", subagent_type="researcher",
                                runtime=runtime(call="call-2")))
    assert [s["context"] for s in server.sent] == [task_id, member_context("lead-1:call-2")]


def test_a_run_without_a_push_config_starts_its_member_as_before(server):
    """No `aps_push` (a server without A2A push, a sync run): the member starts as it did, over the LangGraph SDK."""
    middleware = waits(server)
    searched = []

    async def search(metadata, limit):
        searched.append(metadata)
        return [{"thread_id": "old-thread"}]

    async def listed(thread_id, limit=10):
        return [{"run_id": "old-run", "status": "running"}]
    middleware._client = lambda task, sync: SimpleNamespace(threads=SimpleNamespace(search=search),
                                                            runs=SimpleNamespace(list=listed))
    started = asyncio.run(start_tool(middleware).coroutine(description="x", subagent_type="researcher",
                                                           runtime=runtime(push=None)))
    assert started.update["async_tasks"]["old-thread"]["run_id"] == "old-run"
    assert searched == [{"launched_by": "lead-1:call-1"}] and server.sent == []


def test_each_turn_starts_with_its_tasks_statuses_as_they_are_now(server):
    middleware = waits(server)
    server.status = {"r1": "success", "r2": "running"}
    tasks = {"t1": {"task_id": "t1", "agent_name": "researcher", "thread_id": "t1", "run_id": "r1",
                    "status": "running", "created_at": "", "last_checked_at": "", "last_updated_at": ""},
             "t2": {"task_id": "t2", "agent_name": "researcher", "thread_id": "t2", "run_id": "r2",
                    "status": "running", "created_at": "", "last_checked_at": "", "last_updated_at": ""},
             "t3": {"task_id": "t3", "agent_name": "researcher", "thread_id": "t3", "run_id": "r3",
                    "status": "success", "created_at": "", "last_checked_at": "", "last_updated_at": ""}}
    update = asyncio.run(middleware.abefore_agent({"async_tasks": tasks}, None))
    assert list(update["async_tasks"]) == ["t1"] and update["async_tasks"]["t1"]["status"] == "success"
    assert asyncio.run(middleware.abefore_agent({"async_tasks": {"t3": tasks["t3"]}}, None)) is None


def test_a_turn_ended_while_members_work_is_not_graded(monkeypatch):
    from deepagents import RubricMiddleware

    graded = []
    monkeypatch.setattr(RubricMiddleware, "after_agent", lambda self, state, runtime: graded.append(state) or {"x": 1})

    async def agraded(self, state, runtime):
        graded.append(state)
        return {"x": 1}
    monkeypatch.setattr(RubricMiddleware, "aafter_agent", agraded)
    grader = TeamGrader.__new__(TeamGrader)
    out = {"rubric": "r", "_workflow": "quantlay-game-report",
           "async_tasks": {"t1": {"task_id": "t1", "status": "running"}, "t2": {"task_id": "t2", "status": "success"}}}
    from langchain_core.messages import AIMessage
    back = {**out, "async_tasks": {"t1": {"task_id": "t1", "status": "success"}},
            "messages": [AIMessage(json.dumps({"object": "QuantlayResearchReportV2"}))]}   # the answer, at last
    assert [t["task_id"] for t in working(out)] == ["t1"] and working(back) == []
    assert grader.after_agent(out, None) is None and asyncio.run(grader.aafter_agent(out, None)) is None
    assert graded == []
    assert grader.after_agent(back, None) == {"x": 1} and asyncio.run(grader.aafter_agent(back, None)) == {"x": 1}
    assert len(graded) == 2


def test_the_leads_notes_say_the_answer_wakes_it():
    assert "Its answer wakes you when it comes" in members_module.INTERRUPT_NOTE
    assert "wait_seconds" not in members_module.INTERRUPT_NOTE
    note = members_module.queued_note({"model": "nemotron-3.5-lightning", "position": 2})
    assert "Its answer wakes you when it comes" in note and "wait_seconds" not in note
    assert json.dumps(PUSH)  # the push config is plain data a run's config carries


def test_a_follow_up_goes_over_a2a_on_the_members_thread_and_the_task_follows_its_new_run(server):
    """update_async_task: the follow-up interrupts the member's run over A2A, with the leader's push config, so its
    answer wakes the leader like the brief's (lab TEN_IND, 2026-10-16: follow-ups over the SDK woke no one)."""
    middleware = waits(server)
    start = start_tool(middleware)
    started = asyncio.run(start.coroutine(description="Sacks?", subagent_type="researcher", runtime=runtime()))
    [(task_id, task)] = started.update["async_tasks"].items()
    update = next(t for t in middleware.tools if t.name == "update_async_task")
    leader = runtime(call="call-9")
    leader.state = {"async_tasks": {task_id: task}}
    updated = asyncio.run(update.coroutine(task_id=task_id, message="And pressures.", interrupt=True, runtime=leader))
    assert server.sent[-1] == {"url": SPEC["url"], "headers": {**SPEC["headers"], "x-auth-scheme": "langsmith"},
                               "agent": "researcher@3", "text": "And pressures.", "context": task_id, "push": PUSH,
                               "strategy": "interrupt"}
    after = updated.update["async_tasks"][task_id]
    assert after["run_id"] == "run-2" and after["status"] == "running" and after["thread_id"] == task_id
    # still working and no interrupt: the guard answers instead, and nothing is sent
    refused = asyncio.run(update.coroutine(task_id=task_id, message="More.", interrupt=False, runtime=leader))
    assert len(server.sent) == 2 and "Its answer wakes you when it comes" in refused.content
