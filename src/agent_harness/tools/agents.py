"""`harness.agents`: the agents online in the estate, and handing one work, over A2A.

agent-protocol serves its agents over A2A 1.0 beside its LangGraph routes (its `a2a_server.py`): one agent card at
`/.well-known/agent-card.json`, whose skills are the agents it serves now (made each time it is asked for), and
JSON-RPC at `/a2a`. A message runs on the agent its metadata `agent_id` names. Its `contextId` is the thread, so a
later message on the same context continues the same conversation. A run that stops for a person leaves its task
waiting for input, and an answer resumes it.

| Tool | What |
|---|---|
| `agents_online` | the agents the server serves now, from its card: each one's id, what it does, and the tenants it serves |
| `wake_agent` | a message to an agent, which starts its run and returns at once with the task and its context; `context` continues an earlier conversation |
| `agent_task` | a task's state: still working, its answer once done, what it asks when it waits for a person, or why it failed |
| `answer_agent` | the answer to what a waiting task asks (a decision such as `approve`, or words), which resumes it |

`KnowsAgents` puts the agents online into the agent's prompt at each model call, read from the card at most every
five minutes, so the agent always knows whom it can hand work to.

Calls go to this server (`HARNESS_AGENT_SERVER`) with the calling run's token (`agents.builder.RunHeaders`), so the
run they start acts for the same person. An agent that serves only other tenants is reached by naming its tenant
(`X-Tenant`, read from the card's `tenant:<id>` tags), which agent-protocol honours for runs acting for someone
`APS_ANY_TENANT` lists: the estate's owner, and its schedules.
"""

import json
import time
import uuid
from contextlib import asynccontextmanager

from langchain.agents.middleware import AgentMiddleware
from langchain.tools import tool
from langchain_core.messages import SystemMessage

CARD_SECONDS = 300          # how long a read of the card stands
TIMEOUT_SECONDS = 60        # one A2A call
BOARD_CONTEXTS = uuid.UUID("5f3c2b1e-8d4a-4c6b-9e7f-1a2b3c4d5e6f")   # a card's conversation: uuid5(this, "<card>/<agent>")
ANSWER = 4000               # characters of an answer or a question kept


def card_context(card_id, agent_id):
    """The A2A context (the thread) a board card's work runs in with `agent_id`: the same each time it is woken
    for the card, so it picks up where it was."""
    return str(uuid.uuid5(BOARD_CONTEXTS, f"{card_id}/{agent_id}"))


def roster(card):
    """The agents an agent card lists, from its skills: one entry per agent (`<agent>` or `<agent>.<skill>`), with
    what it does, the tenants it serves (`tenant:<id>` tags) and its skills."""
    agents = {}
    for skill in card.skills:
        agent_id, _, own = skill.id.partition(".")
        entry = agents.setdefault(agent_id, {"agent_id": agent_id, "name": skill.name if not own else agent_id,
                                             "description": skill.description if not own else "", "tenants": [],
                                             "skills": []})
        if own:
            entry["skills"].append({"id": own, "name": skill.name, "description": skill.description})
        for tag in skill.tags:
            if tag.startswith("tenant:") and tag[7:] not in entry["tenants"]:
                entry["tenants"].append(tag[7:])
    return sorted(agents.values(), key=lambda a: a["agent_id"])


def _text(parts):
    return "\n".join(p.text for p in parts if p.text)[:ANSWER]


def _data(parts):
    from google.protobuf.json_format import MessageToDict
    return [MessageToDict(p.data) for p in parts if p.HasField("data")]


def task_view(task):
    """A task as a tool reports it: `{task, context, state}`, with `answer` once it is done, `asks` (and the
    interrupts it waits on) when it waits for a person, and `error` when it failed or was refused."""
    from a2a.types.a2a_pb2 import TaskState
    state = TaskState.Name(task.status.state).removeprefix("TASK_STATE_").lower().replace("_", "-")
    view = {"task": task.id, "context": task.context_id, "state": state}
    message = task.status.message if task.status.HasField("message") else None
    if state == "completed":
        view["answer"] = "\n\n".join(_text(a.parts) for a in task.artifacts) or (_text(message.parts) if message else "")
    elif state in ("input-required", "auth-required") and message is not None:
        view["asks"] = _text(message.parts)
        interrupts = [i for d in _data(message.parts) if isinstance(d, dict) for i in d.get("interrupts", [])]
        if interrupts:
            view["interrupts"] = interrupts
    elif state in ("failed", "rejected", "canceled") and message is not None:
        view["error"] = _text(message.parts)
    return view


class A2A:
    """This server's agents over A2A (`a2a-sdk`), with the headers of the run calling: `headers` is read at each
    call, so `RunHeaders` gives the token of the run making it."""

    def __init__(self, url, headers=None, *, transport=None):
        self.url, self.headers, self.transport = url.rstrip("/"), headers if headers is not None else {}, transport
        self._card, self._read = None, 0.0

    @asynccontextmanager
    async def _http(self, tenant=None):
        import httpx
        headers = {**dict(self.headers), **({"X-Tenant": tenant} if tenant else {})}
        async with httpx.AsyncClient(headers=headers, timeout=TIMEOUT_SECONDS, transport=self.transport) as http:
            yield http

    async def card(self, *, fresh=False):
        """The server's agent card, read at most every `CARD_SECONDS` unless `fresh`."""
        if fresh or self._card is None or time.monotonic() - self._read > CARD_SECONDS:
            from a2a.client import A2ACardResolver
            async with self._http() as http:
                self._card = await A2ACardResolver(http, self.url).get_agent_card()
            self._read = time.monotonic()
        return self._card

    async def online(self, *, fresh=False):
        return roster(await self.card(fresh=fresh))

    def known(self):
        """The agents online as last read, without reading again: None before the first read."""
        return roster(self._card) if self._card is not None else None

    @asynccontextmanager
    async def _client(self, tenant):
        from a2a.client import ClientConfig, ClientFactory
        card = await self.card()
        async with self._http(tenant) as http:
            client = ClientFactory(ClientConfig(httpx_client=http, streaming=False, polling=True)).create(card)
            yield client

    async def send(self, agent_id, text, *, context=None, task=None, data=None, tenant=None, run_metadata=None,
                   push=None, strategy=None):
        """A message to `agent_id`, which starts its run (or resumes `task`) and returns at once: the task.
        `run_metadata` goes on the run, and on the event its end publishes (agent-protocol `runs.<status>`). `push`
        (`{"url", "token"}`, a run's `aps_push`) is where the task's answer is pushed: the calling run's thread, which
        the answer wakes (agent-protocol `wakes.py`). `strategy` (`interrupt` or `enqueue`) is how a message to a
        context whose run still works meets that run; without one the server refuses it while the run works."""
        from a2a.types.a2a_pb2 import (
            Message,
            Part,
            Role,
            SendMessageConfiguration,
            SendMessageRequest,
            TaskPushNotificationConfig,
        )
        from google.protobuf import struct_pb2
        from google.protobuf.json_format import ParseDict
        parts = [Part(text=text)] if text else []
        if data is not None:
            parts.append(Part(data=ParseDict(data, struct_pb2.Value())))
        message = Message(role=Role.ROLE_USER, parts=parts, message_id=str(uuid.uuid4()), context_id=context or "",
                          task_id=task or "",
                          metadata={"agent_id": agent_id, **({"run_metadata": run_metadata} if run_metadata else {}),
                                    **({"multitask_strategy": strategy} if strategy else {})})
        request = SendMessageRequest(message=message)
        if push:
            request = SendMessageRequest(message=message, configuration=SendMessageConfiguration(
                task_push_notification_config=TaskPushNotificationConfig(url=push["url"], token=push["token"])))
        async with self._client(tenant) as client:
            async for event in client.send_message(request):
                if event.HasField("task"):
                    return task_view(event.task)
                return {"task": None, "context": event.message.context_id, "state": "completed",
                        "answer": _text(event.message.parts)}
        raise RuntimeError("the server sent no task back")

    async def task(self, task_id, *, tenant=None):
        from a2a.types.a2a_pb2 import GetTaskRequest
        async with self._client(tenant) as client:
            return task_view(await client.get_task(GetTaskRequest(id=task_id)))

    async def cancel(self, task_id, *, tenant=None):
        from a2a.types.a2a_pb2 import CancelTaskRequest
        async with self._client(tenant) as client:
            return task_view(await client.cancel_task(CancelTaskRequest(id=task_id)))


def _tenant():
    """The tenant of the run calling, or None outside a run."""
    try:
        from langgraph.runtime import get_runtime

        from agent_harness.backend.namespaces import caller
        return caller(get_runtime())[0]
    except Exception:  # outside a graph, or a run that names no one
        return None


async def tenant_for(a2a, agent_id):
    """The tenant to name when reaching `agent_id`: none when it serves the calling run's tenant (or says nothing
    of tenants), else the first it serves."""
    served = next((a["tenants"] for a in await a2a.online() if a["agent_id"] == agent_id), None)
    if served is None:
        raise LookupError(f"{agent_id} is not online: agents_online lists who is")
    mine = _tenant()
    return None if not served or mine in served else served[0]


def _error(exc):
    return json.dumps({"error": f"{type(exc).__name__}: {exc}"[:500]})


def agent_tools(a2a):
    """The four tools over `a2a` (an `A2A`, or a stand-in with the same methods)."""

    @tool
    async def agents_online() -> str:
        """The agents online in the estate now, from the agent server's A2A card: each one's id, what it does, the
        tenants it serves, and its skills. Hand work to one with wake_agent."""
        try:
            return json.dumps(await a2a.online(fresh=True))
        except Exception as exc:
            return _error(exc)

    @tool
    async def wake_agent(agent_id: str, request: str, context: str = "") -> str:
        """Hand `request` to the agent `agent_id`: it starts a run of that agent over A2A and returns at once with
        the task and its context. Write the request so the agent can do it alone: what, why, where to report.
        `context`: an earlier task's context, to continue that conversation. Follow it with agent_task."""
        try:
            return json.dumps(await a2a.send(agent_id, request, context=context or None,
                                             tenant=await tenant_for(a2a, agent_id)))
        except Exception as exc:
            return _error(exc)

    @tool
    async def agent_task(agent_id: str, task: str) -> str:
        """The state of a task wake_agent started on `agent_id`: working, its answer once it is done, what it asks
        when it waits for a person (answer it with answer_agent), or why it failed."""
        try:
            return json.dumps(await a2a.task(task, tenant=await tenant_for(a2a, agent_id)))
        except Exception as exc:
            return _error(exc)

    @tool
    async def answer_agent(agent_id: str, task: str, answer: str = "", decision: str = "") -> str:
        """Answer what a waiting task on `agent_id` asks, which resumes it: `decision` (approve, edit, reject,
        respond) for an approval it waits on, with `answer` as the message; or `answer` alone for a question."""
        if decision:
            made = {"type": decision, **({"message": answer} if answer and decision in ("reject", "respond") else {})}
            data = {"decisions": [made]}
        else:
            data = {"resume": answer}
        try:
            tenant = await tenant_for(a2a, agent_id)
            known = await a2a.task(task, tenant=tenant)
            return json.dumps(await a2a.send(agent_id, "", context=known["context"], task=task, data=data,
                                             tenant=tenant))
        except Exception as exc:
            return _error(exc)

    for found in (agents_online, wake_agent, agent_task, answer_agent):
        found.metadata = {"harness": {"effect": "read" if found.name in ("agents_online", "agent_task")
                                      else "outward", "egress": []}}
    return [agents_online, wake_agent, agent_task, answer_agent]


def describe(agents, me=None):
    """The agents online, as the prompt lists them."""
    lines = ["## Agents online in the estate", "",
             "Hand one work with wake_agent (agent id, the request); follow it with agent_task."]
    for a in agents:
        if a["agent_id"] == me:
            continue
        where = f" ({', '.join(a['tenants'])})" if a["tenants"] else ""
        what = " ".join(a["description"].split()) or "; ".join(s["name"] for s in a.get("skills", []))
        lines.append(f"- {a['agent_id']}{where}: {what[:200]}")
    return "\n".join(lines)


class KnowsAgents(AgentMiddleware):
    """The agents online, at the end of the system prompt at each model call (the card read at most every
    `CARD_SECONDS`, so the prompt holds still between reads and the prefix cache with it). A call made synchronously
    lists the agents as last read, if any; the server runs agents asynchronously."""

    def __init__(self, a2a, me=None):
        super().__init__()
        self.a2a, self.me = a2a, me

    def _with(self, request, agents):
        if not agents:
            return request
        content = [*(request.system_message.content_blocks if request.system_message else []),
                   {"type": "text", "text": f"\n\n{describe(agents, self.me)}"}]
        return request.override(system_message=SystemMessage(content=content))

    async def awrap_model_call(self, request, handler):
        try:
            agents = await self.a2a.online()
        except Exception:  # the card can't be read now: the agent works without the list
            agents = None
        return await handler(self._with(request, agents))

    def wrap_model_call(self, request, handler):
        known = getattr(self.a2a, "known", None)
        return handler(self._with(request, known() if callable(known) else None))
