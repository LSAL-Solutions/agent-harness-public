"""An agent's event tools (`harness.events`): subscribe to what happens, read it back, and report on it.

They work through the run's handle on events, which agent-protocol puts in each run's config as `aps_events`
(its `events.RunEvents`): it holds the JetStream connection, keeps the agent in its run's tenant, and publishes as
the agent, so the tools hold no connection or credentials of their own. Off agent-protocol, or on a server
without `APS_NATS_URL`, each tool says events are off.

- `subscribe_events(pattern, match, wake_this_thread, note)`: a run of this agent for every event `pattern` names.
- `unsubscribe_events(subscription_id)` and `list_subscriptions()`.
- `recent_events(pattern, limit)`: what happened lately, oldest first.
- `report_pull_request`, `report_checks`, `report_run`, `report_event`: the agent's structured report on an event
  it handled (`events.reports`), published as `agent.<agent_id>.<report>_report`.
"""

import json

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from agent_harness.events.reports import REPORTS

OFF = "Events are off: this run isn't on an agent-protocol server with JetStream (APS_NATS_URL)."


def handle_of(config):
    return ((config or {}).get("configurable") or {}).get("aps_events")


def reporting(name, model, covers):
    async def report(config: RunnableConfig, **fields):
        handle = handle_of(config)
        if handle is None:
            return OFF
        data = model(**fields).model_dump(mode="json")
        published = await handle.publish(f"{name}_report", data, in_reply_to=data["in_reply_to"])
        return f"Published {published['subject']} as {published['id']}."

    return StructuredTool.from_function(
        coroutine=report, name=f"report_{name}", args_schema=model,
        description=(f"Report on an event you handled ({covers}): {model.__doc__.strip()} It is published for "
                     "whoever follows this agent's reports; name the event in in_reply_to."))


def event_tools():
    @tool
    async def subscribe_events(pattern: str, config: RunnableConfig, match: dict | None = None,
                               wake_this_thread: bool = True, note: str = "") -> str:
        """Get a run whenever an event happens that `pattern` names: a pull request merged, checks that finished,
        a run that ended, a webhook. The event's message says what happened.

        Args:
            pattern: `<source>.<kind>`, with `*` for one part and `>` for the rest, such as
                `github.pull_request.merged`, `github.check_suite.*`, `runs.*` or `agent.reviewer.>`.
            match: fields the event's data must have, such as {"repo": "owner/name", "number": 46}.
            wake_this_thread: the event comes back to this thread, after what's running here; otherwise each one
                starts a new thread.
            note: why you subscribe, which each event's message repeats.
        """
        handle = handle_of(config)
        if handle is None:
            return OFF
        try:
            sub = await handle.subscribe(pattern, match=match, wake=wake_this_thread, note=note)
        except (ValueError, TypeError) as exc:
            return f"Not subscribed: {exc}"
        where = "this thread" if sub["thread_id"] else "a new thread each time"
        return f"Subscribed as {sub['id']}: {pattern} wakes {where}."

    @tool
    async def unsubscribe_events(subscription_id: str, config: RunnableConfig) -> str:
        """Stop a subscription of this agent's."""
        handle = handle_of(config)
        if handle is None:
            return OFF
        dropped = await handle.unsubscribe(subscription_id)
        return f"Unsubscribed {subscription_id}." if dropped else f"No subscription {subscription_id} of this agent's."

    @tool
    async def list_subscriptions(config: RunnableConfig) -> str:
        """This agent's subscriptions, with what each wakes."""
        handle = handle_of(config)
        if handle is None:
            return OFF
        subs = await handle.subscriptions()
        return json.dumps([{k: s.get(k) for k in ("id", "pattern", "match", "thread_id", "note")} for s in subs],
                          indent=1) if subs else "No subscriptions."

    @tool
    async def recent_events(pattern: str, config: RunnableConfig, limit: int = 10) -> str:
        """The latest events `pattern` names, oldest first, from the last week.

        Args:
            pattern: `<source>.<kind>`, with `*` for one part and `>` for the rest.
            limit: how many, at most 50.
        """
        handle = handle_of(config)
        if handle is None:
            return OFF
        try:
            found = await handle.recent(pattern, limit)
        except ValueError as exc:
            return f"Not read: {exc}"
        return json.dumps(found, indent=1) if found else f"No {pattern} events in the last week."

    return (subscribe_events, unsubscribe_events, list_subscriptions, recent_events,
            *(reporting(name, model, covers) for name, (model, covers) in REPORTS.items()))
