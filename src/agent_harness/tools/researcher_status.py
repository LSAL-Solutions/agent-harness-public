"""Read a researcher task's latest run across planner threads, and whether it ended on a step it only announced."""

import json

from langchain.tools import tool

from agent_harness.middleware.recovery import INCOMPLETE_RESEARCH, intent_only


def _status_code(error):
    response = getattr(error, "response", None)
    return getattr(response, "status_code", getattr(error, "status_code", None))


def _field(value, name):
    return value.get(name) if isinstance(value, dict) else getattr(value, name, None)


def _messages(thread):
    values = _field(thread, "values")
    messages = _field(values, "messages")
    return messages if isinstance(messages, list) else []


def incomplete_research(thread):
    """Whether a thread's run ended with an unfinished reply or a step it only announced."""
    final_ai = next((message for message in reversed(_messages(thread))
                     if (_field(message, "type") or _field(message, "role")) in ("ai", "assistant")), None)
    metadata = _field(final_ai, "response_metadata") or {}
    return bool(metadata.get(INCOMPLETE_RESEARCH)) or intent_only(final_ai)


def _preview(thread):
    values = _field(thread, "values")
    messages = _field(values, "messages")
    if not isinstance(messages, list):
        raise ValueError("thread messages are unreadable")
    for message in reversed(messages):
        kind = _field(message, "type") or _field(message, "role")
        content = _field(message, "content")
        if kind not in ("ai", "assistant"):
            continue
        if not content:
            metadata = _field(message, "response_metadata") or {}
            if metadata.get(INCOMPLETE_RESEARCH):
                return ""
            continue
        text = content if isinstance(content, str) else json.dumps(content, default=str)
        return text[:1200]
    raise ValueError("thread has no readable AI message")


def researcher_status_tools(*, server=None, agents=None):
    @tool
    async def researcher_status(task_id: str) -> str:
        """Read the latest task run; `incomplete` when its final reply stayed blank or announced an unperformed step."""
        unavailable = {"status": "unavailable", "message_preview": None}
        if not isinstance(task_id, str) or not task_id.strip():
            return json.dumps(unavailable)
        if agents is None and (not isinstance(server, dict) or not server.get("url")):
            return json.dumps(unavailable)
        client = agents
        made_client = False
        try:
            if client is None:
                from langgraph_sdk import get_client
                client = get_client(url=server["url"], headers=dict(server.get("headers") or {}), api_key=None)
                made_client = True
            try:
                thread = await client.threads.get(thread_id=task_id)
            except Exception as error:
                if _status_code(error) == 404:
                    return json.dumps({"status": "missing", "message_preview": None})
                return json.dumps(unavailable)
            runs = await client.runs.list(thread_id=task_id, limit=1)
            if not isinstance(runs, (list, tuple)) or not runs:
                return json.dumps(unavailable)
            status = _field(runs[0], "status")
            statuses = {"pending": "running", "queued": "running", "running": "running",
                        "success": "success", "error": "error", "timeout": "error", "interrupted": "interrupted"}
            status = statuses.get(status)
            if status is None:
                return json.dumps(unavailable)
            if status == "success" and incomplete_research(thread):
                status = "incomplete"
            return json.dumps({"status": status, "message_preview": _preview(thread)})
        except Exception:
            return json.dumps(unavailable)
        finally:
            if made_client:
                try:
                    await client.aclose()
                except Exception:
                    pass

    researcher_status.metadata = {"harness": {"effect": "read"}}
    return (researcher_status,)
