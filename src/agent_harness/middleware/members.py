"""A team's leader and the members that stop for a person.

A member is its own agent on the agent server, and its own approvals pause its own run: the run ends `interrupted`,
its thread shows what it asks, and the person it acts for answers there (agent-protocol's `command.resume`,
`input.respond` or A2A). The answer resumes the member in a new run on the same thread. Deep Agents' async task
tools only know the run they started: `check_async_task` reports a bare `interrupted`, which says nothing of a
person being asked, and the leader never learns that the member went on.

`MemberWaits` replaces Deep Agents' async task middleware to add bounded waits and protect updates and cancellations;
it also wraps the leader's `check_async_task` and `list_async_tasks`. For a member whose run stopped, it reads the
member's thread:

- **Answered:** the thread has a newer run, started by the person's answer. The task follows it, so the check
  reports that run, and its result once it finishes.
- **Unfinished:** a successful run whose last reply stayed blank or announced a step it didn't take is
  reported `incomplete`: send the member on with `update_async_task` to finish its
  brief, its thread keeping what it read.
- **Waiting:** the run still waits. The check says what the member asks (the tool, its arguments, the request's
  description) and that the person answers on the member's thread, the task's id. The leader can't answer for
  them: the policy's `ask.answer` takes the person's own answer. Updating or cancelling the task meanwhile would
  drop the question, and the check says so.
- **Queued:** the member's run waits in agent-protocol's run queue for a free room on its model (its `queue`). The
  check reports `queued`, its place in line and that it starts by itself, so the leader waits rather than sends the
  brief again; an update or cancel without `interrupt=true` is refused with the same note. Patience (`PATIENCE`)
  counts from when the run left the queue (`started_at`), not from the call that started it.

When the thread can't be read, the tools' own answer stands.

**Members answer over A2A, and their answers wake the leader** (owner 2026-10-16). A leader's run carries
`aps_push` (agent-protocol `wakes.py`): `start_async_task` sends the brief over A2A (`tools.agents.A2A`, the server's
own A2A route) with that push config, so the member's answer comes back as a run on the leader's thread whose message
is the answer, and the leader picks up where it was. Its task is the member's thread (the A2A context), as before, so
checks, updates and cancels read and act on the same thread. As each of the leader's turns starts, the statuses of
its tasks still out are read again, so a member that ended since shows as ended (`patience.working`: a turn the
leader ends with members out is a pause, not its answer). A run without `aps_push`, or a sync one, starts its members
as Deep Agents does.

**A member starts once per call.** When the agent server restarts, a leader's run goes on in the next process from
its last checkpoint, and the step it was on runs again: a `start_async_task` call in flight would start a second
member. So `start_async_task` makes the member's thread naming the call that starts it (`launched_by`: the leader's
thread and the call's id) before it starts the member's run, and a call run again finds that thread, and its run,
rather than start another; when the restart came between the two, it starts the run there. The leader reads the
same answer either way.
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from deepagents.middleware.async_subagents import AsyncSubAgentMiddleware
from langchain.tools import ToolRuntime
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent_harness.tools.researcher_status import incomplete_research

log = logging.getLogger(__name__)

TOOLS = ("check_async_task", "list_async_tasks")
LAUNCHED_BY = "launched_by"  # a member thread's metadata: the leader's call that started it (`_launch_key`)
LAUNCHES = uuid.UUID("a8f1d3c2-5b7e-4e0a-9c6d-2f4b8e1a7c35")  # a member's A2A context: uuid5(this, the launch key)
STARTS = 50   # reads of a member's thread, 0.1 s apart, for the run its A2A message started
STOPPED = "interrupted"
ACTIVE = frozenset({"running", "pending"})
NOTE = ("The member stopped for a person's approval, and the person it works for answers on the member's thread "
        "(this task's id). Check again later; updating or cancelling the task now would drop the question.")
INCOMPLETE_NOTE = ("The member's run ended without a finished reply, so its brief isn't done. Send it on with "
                   "update_async_task, asking it to finish the brief; its thread keeps what it has read.")
WAKE_NOTE = ("Its answer wakes you when it comes (a new turn on your thread whose message is the answer): end your turn or do other work meanwhile.")
INTERRUPT_NOTE = ("The researcher is still working, and research usually takes 10-25 minutes. Updating or cancelling "
                  "now would interrupt it. " + WAKE_NOTE + " Pass interrupt=true only to send new brief content, or to "
                  "cancel a researcher that has run 20 minutes.")
PATIENCE = timedelta(minutes=20)   # what research takes: a running researcher isn't cancelled sooner (_cancel_too_soon)


def _age(task, run=None):
    """How long the member has been working: since its run left the server's queue (`started_at`), else since the
    task was made; None when neither says."""
    started_at = (run or {}).get("started_at")
    try:
        if started_at:
            started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        else:
            started = datetime.strptime(task.get("created_at") or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    return datetime.now(UTC) - (started if started.tzinfo else started.replace(tzinfo=UTC))


def queued_note(queue):
    """What a leader reads about a member whose run waits in the server's queue (agent-protocol's run queue)."""
    model, place = queue.get("model") or "its model", queue.get("position")
    return (f"The member hasn't started yet: its run is queued for {model}"
            + (f", number {place} in line" if place else "") + f", since {queue.get('since') or 'a moment ago'}. "
            f"It starts by itself as soon as {model} has a free room, and nothing is lost meanwhile: it is not stuck. "
            "Don't send the brief again or cancel it. " + WAKE_NOTE)


def _patience_note(age):
    return (f"The researcher started {int(age.total_seconds() // 60)} minute(s) ago and is still working; research "
            f"usually takes 10-25 minutes. {WAKE_NOTE} A running researcher can be cancelled once it has run "
            f"{int(PATIENCE.total_seconds() // 60)} minutes.")


class CheckTaskInput(BaseModel):
    task_id: str
    wait_seconds: int = Field(default=0, ge=0, description="Wait for a status change, up to 300 seconds.")


class UpdateTaskInput(BaseModel):
    task_id: str
    message: str
    interrupt: bool = Field(default=False, description="Explicitly interrupt an active researcher.")


class CancelTaskInput(BaseModel):
    task_id: str
    interrupt: bool = Field(default=False, description="Explicitly interrupt an active researcher.")


def headers_of(spec):
    """A member's headers, as Deep Agents sends them (with its auth scheme unless the spec names one)."""
    headers = dict(spec.get("headers") or {})
    headers.setdefault("x-auth-scheme", "langsmith")
    return headers


def asks_in(thread):
    """What a member's thread waits on: each human-in-the-loop request's calls, or the interrupt's value."""
    found = []
    pending = thread.get("interrupts") or {}
    for interrupts in pending.values() if isinstance(pending, dict) else [pending]:
        for interrupt in interrupts or ():
            value = interrupt.get("value") if isinstance(interrupt, dict) else interrupt
            requests = value.get("action_requests") if isinstance(value, dict) else None
            if isinstance(requests, list):
                found += [{"tool": r.get("name"), "args": r.get("args"), "description": r.get("description")}
                          for r in requests if isinstance(r, dict)]
            else:
                found.append({"asks": value})
    return found


def last_message(thread):
    messages = (thread.get("values") or {}).get("messages") or []
    if not messages:
        return "(completed with no output messages)"
    last = messages[-1]
    return last.get("content", "") if isinstance(last, dict) else str(last)


def _launch_key(runtime):
    """The call a member's thread names (`LAUNCHED_BY`): the leader's thread and the tool call's id, the same when a
    restart runs the call again; None when the runtime names neither."""
    thread = ((getattr(runtime, "config", None) or {}).get("configurable") or {}).get("thread_id")
    call = getattr(runtime, "tool_call_id", None)
    return f"{thread}:{call}" if thread and call else None


def _push_of(runtime):
    """Where the leader's run has its members' answers pushed (agent-protocol's `aps_push`), or None."""
    push = (((getattr(runtime, "config", None) or {}).get("configurable") or {}).get("aps_push"))
    return push if isinstance(push, dict) and push.get("url") and push.get("token") else None


def member_context(key):
    """The member's thread (its A2A context) for a launch key: the same when a restart runs the call again."""
    return str(uuid.uuid5(LAUNCHES, key))


def _launched(runtime, subagent_type, thread, run):
    """What `start_async_task` answers once the member runs: Deep Agents' own message and task."""
    task_id, now = thread["thread_id"], datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    task = {"task_id": task_id, "agent_name": subagent_type, "thread_id": task_id, "run_id": run["run_id"],
            "status": "running", "created_at": now, "last_checked_at": now, "last_updated_at": now}
    message = ToolMessage(f"Launched async subagent. task_id: {task_id}", tool_call_id=runtime.tool_call_id)
    return Command(update={"messages": [message], "async_tasks": {task_id: task}})


def _not_launched(subagent_type, error):
    log.warning("Failed to launch async subagent '%s': %s", subagent_type, error)
    return f"Failed to launch async subagent '{subagent_type}': {error}"


def followed(task, newest, thread):
    """The task and what the leader reads, from the member thread's newest run and the thread."""
    if newest is not None and newest.get("run_id") != task["run_id"]:
        task = {**task, "run_id": newest["run_id"], "status": newest.get("status", task["status"])}
    view = {"status": task["status"], "thread_id": task["thread_id"]}
    if task["status"] == STOPPED and thread is not None and thread.get("status") == STOPPED:
        view.update(status="waiting_for_person", asks=asks_in(thread), note=NOTE)
    elif task["status"] == "success" and thread is not None:
        view["result"] = last_message(thread)
    return task, view


class MemberWaits(AsyncSubAgentMiddleware):
    """Adds bounded waiting and interruption safeguards to a leader's async task tools."""

    def __init__(self, members):
        """Wrap a team's async task tools using its member specs."""
        super().__init__(async_subagents=members)
        self.members = {spec["name"]: spec for spec in members}
        self.clients = {}   # by (sync, url, headers): the headers carry each run's token, as Deep Agents keys its own
        tools = {tool.name: tool for tool in self.tools}
        self.tools = [self._start_tool(tools["start_async_task"]), self._check_tool(tools["check_async_task"]),
                      self._update_tool(tools["update_async_task"]), self._cancel_tool(tools["cancel_async_task"]),
                      tools["list_async_tasks"]]

    @property
    def name(self):
        return "AsyncSubAgentMiddleware"

    def _tracked(self, runtime, task_id):
        task = (runtime.state.get("async_tasks") or {}).get(task_id.strip())
        if task is None:
            return None, f"No tracked task found for task_id: {task_id!r}"
        return task, None

    def _run(self, task):
        client = self._client(task, sync=True)
        if client is None:
            raise ValueError(f"No client configured for researcher {task['agent_name']!r}.")
        return client.runs.get(thread_id=task["thread_id"], run_id=task["run_id"])

    async def _arun(self, task):
        client = self._client(task, sync=False)
        if client is None:
            raise ValueError(f"No client configured for researcher {task['agent_name']!r}.")
        return await client.runs.get(thread_id=task["thread_id"], run_id=task["run_id"])

    def _status(self, task):
        return self._run(task)["status"]

    async def _astatus(self, task):
        return (await self._arun(task))["status"]

    def _wait(self, task, wait_seconds):
        deadline = time.monotonic() + min(wait_seconds, 300)
        previous = task["status"]
        delay = 1.0
        while True:
            status = self._status(task)
            if status != previous:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(delay, remaining))
            delay = min(delay * 2, 10.0)

    async def _await_change(self, task, wait_seconds):
        deadline = time.monotonic() + min(wait_seconds, 300)
        previous = task["status"]
        delay = 1.0
        while True:
            status = await self._astatus(task)
            if status != previous:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(delay, remaining))
            delay = min(delay * 2, 10.0)

    @staticmethod
    def _message(runtime, name, content):
        return ToolMessage(content, tool_call_id=runtime.tool_call_id, name=name)

    @staticmethod
    def _cancel_too_soon(task, name, run=None):
        """A cancel of a researcher that has worked less than PATIENCE (its time in the server's queue doesn't
        count): leaders on a deadline gave up on research after a few minutes of polling (quantlay-research-team,
        2026-10-11), so even interrupt=true waits until then."""
        age = _age(task, run)
        return name == "cancel_async_task" and age is not None and age < PATIENCE

    def _decide(self, runtime, task, run, interrupt, name):
        """Whether an update or cancel goes ahead (None), or what the leader reads instead."""
        if run["status"] not in ACTIVE:
            return None
        if run.get("queue"):   # queued, not started: only a deliberate interrupt takes it out of the line
            return None if interrupt else self._message(runtime, name, queued_note(run["queue"]))
        if interrupt and not self._cancel_too_soon(task, name, run):
            return None
        if interrupt:   # a cancel in the researcher's first minutes of work (_cancel_too_soon)
            return self._message(runtime, name, _patience_note(_age(task, run)))
        return self._message(runtime, name, INTERRUPT_NOTE)

    def _guard(self, runtime, task_id, interrupt, name):
        task, error = self._tracked(runtime, task_id)
        if error:
            return task, self._message(runtime, name, error)
        try:
            run = self._run(task)
        except Exception as error:  # noqa: BLE001
            message = f"Could not verify researcher status; refusing to interrupt it: {error}"
            return task, self._message(runtime, name, message)
        return task, self._decide(runtime, task, run, interrupt, name)

    async def _aguard(self, runtime, task_id, interrupt, name):
        task, error = self._tracked(runtime, task_id)
        if error:
            return task, self._message(runtime, name, error)
        try:
            run = await self._arun(task)
        except Exception as error:  # noqa: BLE001
            message = f"Could not verify researcher status; refusing to interrupt it: {error}"
            return task, self._message(runtime, name, message)
        return task, self._decide(runtime, task, run, interrupt, name)

    @staticmethod
    def _tool(original, name, schema, func, coroutine):
        return StructuredTool.from_function(func=func, coroutine=coroutine, name=name, description=original.description,
                                            args_schema=schema, infer_schema=False)

    def _start_tool(self, original):
        """`start_async_task`, once per call (module notes); a call that can't name itself (no thread or call id),
        or a member without a server, starts as Deep Agents starts it."""
        def start(description, subagent_type, runtime: ToolRuntime = None):
            key = _launch_key(runtime)
            client = self._client({"agent_name": subagent_type}, sync=True) if key else None
            if client is None:
                return original.func(description=description, subagent_type=subagent_type, runtime=runtime)
            try:
                found = client.threads.search(metadata={LAUNCHED_BY: key}, limit=1)
                thread = found[0] if found else client.threads.create(metadata={LAUNCHED_BY: key})
                runs = client.runs.list(thread_id=thread["thread_id"], limit=1) if found else []
                run = runs[0] if runs else client.runs.create(**self._first_run(thread, subagent_type, description))
            except Exception as error:  # noqa: BLE001  # the SDK raises untyped errors
                return _not_launched(subagent_type, error)
            return _launched(runtime, subagent_type, thread, run)

        async def astart(description, subagent_type, runtime: ToolRuntime = None):
            key = _launch_key(runtime)
            client = self._client({"agent_name": subagent_type}, sync=False) if key else None
            if client is None:
                return await original.coroutine(description=description, subagent_type=subagent_type,
                                                runtime=runtime)
            push = _push_of(runtime)
            if push is not None:
                return await self._a2a_start(runtime, subagent_type, description, key, client, push)
            try:
                found = await client.threads.search(metadata={LAUNCHED_BY: key}, limit=1)
                thread = found[0] if found else await client.threads.create(metadata={LAUNCHED_BY: key})
                runs = await client.runs.list(thread_id=thread["thread_id"], limit=1) if found else []
                run = runs[0] if runs else await client.runs.create(
                    **self._first_run(thread, subagent_type, description))
            except Exception as error:  # noqa: BLE001
                return _not_launched(subagent_type, error)
            return _launched(runtime, subagent_type, thread, run)

        return self._tool(original, "start_async_task", original.args_schema, start, astart)

    async def _a2a_start(self, runtime, subagent_type, description, key, client, push):
        """The member's run over A2A, its answer pushed to the leader's thread (module notes): once per call, since
        the member's thread is named by the call (`member_context`) and a call run again finds its run there."""
        from agent_harness.tools.agents import A2A

        spec, context = self.members[subagent_type], member_context(key)
        try:
            run = await self._run_on(client, context)
            if run is None:
                await A2A(spec["url"], headers_of(spec)).send(spec["graph_id"], description, context=context,
                                                              push=push)
                run = await self._run_on(client, context, tries=STARTS)
            if run is None:
                raise RuntimeError("the member's run did not start")
        except Exception as error:  # noqa: BLE001  # the SDKs raise untyped errors
            return _not_launched(subagent_type, error)
        return _launched(runtime, subagent_type, {"thread_id": context}, run)

    async def _a2a_update(self, runtime, task, message, push):
        """More for a member, over A2A on its thread (its context), its answer pushed to the leader's thread like the
        brief's: a member still working is interrupted (the guard let it through), one that ended takes it as its next
        message. The task follows the new run."""
        from agent_harness.tools.agents import A2A

        spec = self.members.get(task["agent_name"])
        client = self._client(task, sync=False)
        if spec is None or client is None:
            return self._message(runtime, "update_async_task", f"No server for researcher {task['agent_name']!r}.")
        try:
            await A2A(spec["url"], headers_of(spec)).send(spec["graph_id"], message, context=task["thread_id"],
                                                          push=push, strategy="interrupt")
            run = None
            for _ in range(STARTS):
                run = await self._run_on(client, task["thread_id"])
                if run is not None and run["run_id"] != task["run_id"]:
                    break
                await asyncio.sleep(0.1)
            if run is None or run["run_id"] == task["run_id"]:
                raise RuntimeError("the member's new run did not start")
        except Exception as error:  # noqa: BLE001  # the SDKs raise untyped errors
            return self._message(runtime, "update_async_task", f"Failed to update async subagent: {error}")
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        updated = {**task, "run_id": run["run_id"], "status": "running", "last_updated_at": now}
        return Command(update={"messages": [self._message(runtime, "update_async_task",
                                                          f"Updated async subagent. task_id: {task['task_id']}")],
                               "async_tasks": {task["task_id"]: updated}})

    @staticmethod
    async def _run_on(client, thread_id, tries=1):
        """The run on a member's thread, or None while there is none (its thread may not exist yet)."""
        for attempt in range(tries):
            try:
                runs = await client.runs.list(thread_id=thread_id, limit=1)
            except Exception:  # noqa: BLE001  # no thread yet
                runs = []
            if runs:
                return runs[0]
            if attempt + 1 < tries:
                await asyncio.sleep(0.1)
        return None

    # ---- each turn starts with its tasks' statuses as they are now ----

    def before_agent(self, state, runtime):
        return self._refreshed(state, {task_id: self._status_or_none(task) for task_id, task in self._out(state)})

    async def abefore_agent(self, state, runtime):
        return self._refreshed(state, {task_id: await self._astatus_or_none(task) for task_id, task in self._out(state)})

    @staticmethod
    def _out(state):
        from agent_harness.middleware.patience import working
        return [(task["task_id"], task) for task in working(state)]

    def _status_or_none(self, task):
        try:
            return self._status(task)
        except Exception:  # noqa: BLE001  # unread: the status stands as it was
            return None

    async def _astatus_or_none(self, task):
        try:
            return await self._astatus(task)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _refreshed(state, statuses):
        tasks = state.get("async_tasks") or {}
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        changed = {task_id: {**tasks[task_id], "status": status, "last_checked_at": now, "last_updated_at": now}
                   for task_id, status in statuses.items() if status and status != tasks[task_id]["status"]}
        return {"async_tasks": changed} if changed else None

    def _first_run(self, thread, subagent_type, description):
        """The member's run on its new thread, as Deep Agents starts it: its graph, the brief as the person's words."""
        return {"thread_id": thread["thread_id"], "assistant_id": self.members[subagent_type]["graph_id"],
                "input": {"messages": [{"role": "user", "content": description}]}}

    def _check_tool(self, original):
        def check(task_id, wait_seconds=0, runtime: ToolRuntime = None):
            task, error = self._tracked(runtime, task_id)
            if error:
                return error
            try:
                if wait_seconds:
                    self._wait(task, wait_seconds)
            except Exception as error:  # noqa: BLE001
                return self._message(runtime, "check_async_task", f"Failed to wait for run status: {error}")
            result = original.func(task_id=task_id, runtime=runtime)
            if self._pending(result):
                try:
                    result = self._queued(result, self._run(task))
                except Exception as error:  # noqa: BLE001  # the tool's own answer stands
                    log.warning("Could not read researcher task %s's queue: %s", task_id, error)
            return self._completion(result, task_id, runtime)

        async def acheck(task_id, wait_seconds=0, runtime: ToolRuntime = None):
            task, error = self._tracked(runtime, task_id)
            if error:
                return error
            try:
                if wait_seconds:
                    await self._await_change(task, wait_seconds)
            except Exception as error:  # noqa: BLE001
                return self._message(runtime, "check_async_task", f"Failed to wait for run status: {error}")
            result = await original.coroutine(task_id=task_id, runtime=runtime)
            if self._pending(result):
                try:
                    result = self._queued(result, await self._arun(task))
                except Exception as error:  # noqa: BLE001  # the tool's own answer stands
                    log.warning("Could not read researcher task %s's queue: %s", task_id, error)
            return await self._acompletion(result, task_id, runtime)

        return self._tool(original, "check_async_task", CheckTaskInput, check, acheck)

    @staticmethod
    def _pending(result):
        """Whether a check's answer says the member's run is `pending` (maybe queued in the server)."""
        if not isinstance(result, Command):
            return False
        messages = (result.update or {}).get("messages") or []
        try:
            return bool(messages) and json.loads(messages[0].content).get("status") == "pending"
        except (TypeError, ValueError, AttributeError):
            return False

    @staticmethod
    def _queued(result, run):
        """A pending member's check as the leader reads it: `queued`, its place in line, and what to do, when its run
        waits in the server's queue (agent-protocol's run `queue`)."""
        queue = run.get("queue") if isinstance(run, dict) else None
        if not queue:
            return result
        update = result.update or {}
        [message, *rest] = update["messages"]
        seen = json.loads(message.content)
        told = {"status": "queued", "thread_id": seen.get("thread_id"), "queue": queue, "note": queued_note(queue)}
        return Command(update={**update, "messages": [message.model_copy(update={"content": json.dumps(told)}),
                                                      *rest]})

    @staticmethod
    def _checked_task(result, task_id):
        if not isinstance(result, Command):
            return None, None
        tasks = (result.update or {}).get("async_tasks") or {}
        key = task_id.strip()
        task = tasks.get(key)
        return (key, task) if task is not None and task.get("status") == "success" else (None, None)

    @staticmethod
    def _mark_incomplete(result, task_id, runtime, task):
        update = result.update or {}
        tasks = update.get("async_tasks") or {}
        message = ToolMessage(json.dumps({"status": "incomplete", "thread_id": task["thread_id"],
                                          "result": INCOMPLETE_NOTE}),
                              tool_call_id=runtime.tool_call_id, name="check_async_task")
        return Command(update={**update, "messages": [message],
                               "async_tasks": {**tasks, task_id: {**task, "status": "incomplete"}}})

    def _completion(self, result, task_id, runtime):
        """A succeeded task as the leader reads it: `incomplete` when the member's reply stayed unfinished."""
        key, task = self._checked_task(result, task_id)
        client = self._client(task, sync=True) if task is not None else None
        if client is None:
            return result
        try:
            thread = client.threads.get(thread_id=task["thread_id"])
        except Exception as error:  # noqa: BLE001  # the SDK raises untyped errors; the tool's own answer stands
            log.warning("Could not read researcher task %s's thread: %s", key, error)
            return result
        return self._mark_incomplete(result, key, runtime, task) if incomplete_research(thread) else result

    async def _acompletion(self, result, task_id, runtime):
        key, task = self._checked_task(result, task_id)
        client = self._client(task, sync=False) if task is not None else None
        if client is None:
            return result
        try:
            thread = await client.threads.get(thread_id=task["thread_id"])
        except Exception as error:  # noqa: BLE001
            log.warning("Could not read researcher task %s's thread: %s", key, error)
            return result
        return self._mark_incomplete(result, key, runtime, task) if incomplete_research(thread) else result

    def _update_tool(self, original):
        def update(task_id, message, interrupt=False, runtime: ToolRuntime = None):
            _, refused = self._guard(runtime, task_id, interrupt, "update_async_task")
            if refused:
                return refused
            return original.func(task_id=task_id, message=message, runtime=runtime)

        async def aupdate(task_id, message, interrupt=False, runtime: ToolRuntime = None):
            task, refused = await self._aguard(runtime, task_id, interrupt, "update_async_task")
            if refused:
                return refused
            push = _push_of(runtime)
            if push is not None:
                return await self._a2a_update(runtime, task, message, push)
            return await original.coroutine(task_id=task_id, message=message, runtime=runtime)

        return self._tool(original, "update_async_task", UpdateTaskInput, update, aupdate)

    def _cancel_tool(self, original):
        def cancel(task_id, interrupt=False, runtime: ToolRuntime = None):
            _, refused = self._guard(runtime, task_id, interrupt, "cancel_async_task")
            if refused:
                return refused
            return original.func(task_id=task_id, runtime=runtime)

        async def acancel(task_id, interrupt=False, runtime: ToolRuntime = None):
            _, refused = await self._aguard(runtime, task_id, interrupt, "cancel_async_task")
            if refused:
                return refused
            return await original.coroutine(task_id=task_id, runtime=runtime)

        return self._tool(original, "cancel_async_task", CancelTaskInput, cancel, acancel)

    # ---- reading a member's thread ----

    def _client(self, task, sync):
        import langgraph_sdk
        spec = self.members.get(task["agent_name"])
        if spec is None or spec.get("url") is None:
            return None
        headers = headers_of(spec)
        key = (sync, spec["url"], frozenset(headers.items()))
        if key not in self.clients:
            make = langgraph_sdk.get_sync_client if sync else langgraph_sdk.get_client
            self.clients[key] = make(url=spec["url"], headers=headers)
        return self.clients[key]

    def _follow(self, task):
        client = self._client(task, sync=True)
        if client is None:
            return None
        try:
            runs = client.runs.list(thread_id=task["thread_id"], limit=1)
            thread = client.threads.get(thread_id=task["thread_id"])
        except Exception:  # noqa: BLE001  # the SDK raises untyped errors; the tools' own answer stands
            return None
        return followed(task, runs[0] if runs else None, thread)

    async def _afollow(self, task):
        client = self._client(task, sync=False)
        if client is None:
            return None
        try:
            runs = await client.runs.list(thread_id=task["thread_id"], limit=1)
            thread = await client.threads.get(thread_id=task["thread_id"])
        except Exception:  # noqa: BLE001
            return None
        return followed(task, runs[0] if runs else None, thread)

    # ---- the tools' answers ----

    @staticmethod
    def _stopped(request, result):
        if request.tool_call["name"] not in TOOLS or not isinstance(result, Command):
            return {}
        tasks = (result.update or {}).get("async_tasks") or {}
        return {task_id: task for task_id, task in tasks.items() if task.get("status") == STOPPED}

    @staticmethod
    def _rewrite(request, result, found):
        found = {task_id: f for task_id, f in found.items() if f is not None}
        if not found:
            return result
        tasks = {**result.update["async_tasks"], **{task_id: task for task_id, (task, _) in found.items()}}
        if request.tool_call["name"] == "check_async_task":
            [(_, view)] = found.values()
            content = json.dumps(view)
        else:
            lines = []
            for task_id, task in tasks.items():
                view = found[task_id][1] if task_id in found else {"status": task["status"]}
                status = view["status"]
                if status == "waiting_for_person":
                    status += ": " + ", ".join(str(a.get("tool") or "a question") for a in view["asks"])
                lines.append(f"- task_id: {task_id}  agent: {task['agent_name']}  status: {status}")
            content = f"{len(lines)} tracked task(s):\n" + "\n".join(lines)
            if any(view["status"] == "waiting_for_person" for _, view in found.values()):
                content += "\n" + NOTE
        message = ToolMessage(content, tool_call_id=request.tool_call["id"], name=request.tool_call["name"])
        return Command(update={**result.update, "messages": [message], "async_tasks": tasks})

    def wrap_tool_call(self, request, handler):
        result = handler(request)
        stopped = self._stopped(request, result)
        if not stopped:
            return result
        return self._rewrite(request, result, {task_id: self._follow(task) for task_id, task in stopped.items()})

    async def awrap_tool_call(self, request, handler):
        result = await handler(request)
        stopped = self._stopped(request, result)
        if not stopped:
            return result
        found = await asyncio.gather(*(self._afollow(task) for task in stopped.values()))
        return self._rewrite(request, result, dict(zip(stopped, found, strict=True)))
