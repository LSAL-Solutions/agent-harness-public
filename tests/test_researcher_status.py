"""Cross-run status lookup for async researcher tasks."""

import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("langchain")

from agent_harness.tools.researcher_status import researcher_status_tools
from agent_harness.middleware.recovery import INCOMPLETE_RESEARCH


class ApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"request failed ({status_code})")
        self.response = SimpleNamespace(status_code=status_code)


class TaskClient:
    def __init__(self, *, thread=None, runs=None, thread_error=None, runs_error=None):
        self.thread = thread or {"values": {"messages": [
            {"type": "ai", "content": "Research completed with cited notes."},
            {"type": "tool", "content": "last tool result"},
        ]}}
        self.run_values = runs if runs is not None else [{"status": "success"}]
        self.thread_error, self.runs_error = thread_error, runs_error
        self.calls = []
        self.threads = SimpleNamespace(get=self.get_thread)
        self.runs = SimpleNamespace(list=self.list_runs)

    async def get_thread(self, *, thread_id):
        self.calls.append(("thread", thread_id))
        if self.thread_error:
            raise self.thread_error
        return self.thread

    async def list_runs(self, *, thread_id, limit):
        self.calls.append(("runs", thread_id, limit))
        if self.runs_error:
            raise self.runs_error
        return self.run_values


def tool_call(client=None, server=None):
    return researcher_status_tools(server=server, agents=client)[0]


def call(tool, **arguments):
    return json.loads(asyncio.run(tool.ainvoke(arguments)))


@pytest.mark.parametrize(("run_status", "expected"), [
    ("pending", "running"), ("running", "running"), ("success", "success"),
    ("error", "error"), ("interrupted", "interrupted"),
])
def test_status_reads_latest_run_and_last_ai_message(run_status, expected):
    client = TaskClient(runs=[{"status": run_status}])
    result = call(tool_call(client), task_id="research-thread")
    assert result == {"status": expected, "message_preview": "Research completed with cited notes."}
    assert client.calls == [("thread", "research-thread"), ("runs", "research-thread", 1)]


def test_a_brief_naming_files_is_not_read_for_notes():
    """A file a brief names (a SKILL.md to read, a note by template) is no evidence of a note the run must write."""
    client = TaskClient(thread={"values": {"messages": [
        {"type": "human", "content": "For each skill, produce a note at /knowledge/skill-evals/shared/<skill>.md. "
                                     "First look at the skill's SKILL.md under /skills/shared/<skill>/."},
        {"type": "ai", "content": "shared/context-packet: works; none"},
    ]}})

    assert call(tool_call(client), task_id="research-thread") == {
        "status": "success", "message_preview": "shared/context-packet: works; none"}


def test_success_with_intent_only_final_message_is_incomplete():
    client = TaskClient(thread={"values": {"messages": [
        {"type": "human", "content": "Research the question."},
        {"type": "ai", "content": "Let me read the source files.",
         "response_metadata": {"finish_reason": "stop"}},
    ]}})

    assert call(tool_call(client), task_id="research-thread")["status"] == "incomplete"


def test_success_with_a_marked_blank_final_message_is_incomplete():
    client = TaskClient(thread={"values": {"messages": [
        {"type": "ai", "content": "", "response_metadata": {INCOMPLETE_RESEARCH: True}},
    ]}})

    assert call(tool_call(client), task_id="research-thread") == {"status": "incomplete", "message_preview": ""}


def test_only_a_confirmed_thread_404_is_missing():
    client = TaskClient(thread_error=ApiError(404))
    assert call(tool_call(client), task_id="absent") == {"status": "missing", "message_preview": None}
    assert client.calls == [("thread", "absent")]


@pytest.mark.parametrize("client", [
    TaskClient(thread_error=ApiError(403)),
    TaskClient(thread_error=ConnectionError("server unavailable")),
    TaskClient(runs_error=ApiError(404)),
    TaskClient(runs_error=ConnectionError("run lookup failed")),
    TaskClient(runs=[]),
    TaskClient(thread={"values": {"messages": "unreadable"}}),
    TaskClient(runs=[{"status": "unknown"}]),
])
def test_lookup_and_parse_failures_are_unavailable(client):
    assert call(tool_call(client), task_id="research-thread") == {
        "status": "unavailable", "message_preview": None}


def test_missing_server_configuration_is_unavailable():
    assert call(tool_call(), task_id="research-thread") == {"status": "unavailable", "message_preview": None}


def test_blank_task_id_is_unavailable_without_looking_up_a_thread():
    client = TaskClient()
    assert call(tool_call(client), task_id=" ") == {"status": "unavailable", "message_preview": None}
    assert client.calls == []


def test_server_client_uses_the_callers_auth(monkeypatch):
    import langgraph_sdk

    client = TaskClient()
    options = {}

    def get_client(**kwargs):
        options.update(kwargs)
        return client

    async def close():
        options["closed"] = True

    client.aclose = close
    monkeypatch.setattr(langgraph_sdk, "get_client", get_client)
    tool = tool_call(server={"url": "http://agent-server", "headers": {"Authorization": "Bearer caller"}})
    assert call(tool, task_id="research-thread")["status"] == "success"
    assert options == {"url": "http://agent-server", "headers": {"Authorization": "Bearer caller"},
                       "api_key": None, "closed": True}
