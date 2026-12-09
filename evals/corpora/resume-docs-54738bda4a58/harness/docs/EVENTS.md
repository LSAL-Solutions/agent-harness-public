# Events

Agents follow what happens around them and are woken by it: a pull request merged, checks that failed, a run that
ended, another agent's report, any webhook. Once an agent has handled an event, it writes back a report shaped by
the event's kind. Both go through NATS JetStream.

agent-protocol owns the stream:
- **Webhooks:** it checks their signatures and publishes them as events.
- **Runs:** every run publishes its end as an event.
- **Subscriptions:** it keeps them and starts the runs they ask for.

Its [server README](https://github.com/lcoleman0422/agent-protocol/tree/main/server#events) has that side. This page
covers the agent's side: the tools (`events/tools.py`) and the reports (`events/reports.py`).

## Turning it on

Give the record the `harness.events` tool ref. For a profile agent, add it to the tenant's `tools` in
`HARNESS_AGENT_PROFILES`:

```yaml
HARNESS_AGENT_PROFILES: >-
  [..., {"tenant": "estate-internal", "profiles": ["harness", ...],
         "tools": {"harness-engineer": ["harness.tuning", "harness.events", "mcp.github.*"]}}]
```

The tools need agent-protocol with `APS_NATS_URL` set. Each run's config then carries `aps_events`, its handle on
events. The handle holds the connection, keeps the agent in its run's tenant and publishes as the agent, so the tools
hold no credentials. Anywhere else, each tool answers that events are off.

## The tools

| Tool | What |
|---|---|
| `subscribe_events(pattern, match, wake_this_thread, note)` | a run of this agent for every event `pattern` names whose data has the fields in `match` |
| `unsubscribe_events(subscription_id)` | drops one of this agent's subscriptions |
| `list_subscriptions()` | this agent's subscriptions, with the thread each wakes |
| `recent_events(pattern, limit)` | the latest events `pattern` names, oldest first, from the last week (at most 50) |
| `report_pull_request`, `report_checks`, `report_run`, `report_event` | the agent's report on an event it handled (below) |

**Patterns** are over `<source>.<kind>`, with NATS's wildcards: `*` for one part, `>` for the rest. A pattern
that isn't one comes back to the model as the tool's answer.

| Pattern | Events |
|---|---|
| `github.pull_request.merged` | a pull request merged; `github.pull_request.closed` is one closed without merging |
| `github.pull_request.*` | anything on a pull request: `opened`, `synchronize`, `ready_for_review`, `merged`, ... |
| `github.pull_request_review.*`, `github.issue_comment.*` | reviews and comments |
| `github.check_suite.completed`, `github.workflow_run.*` | CI that finished; `data.conclusion` says how |
| `runs.*`, `runs.error` | runs that ended, or only the ones that failed (`data.agent_id`, `data.run_id`) |
| `agent.reviewer.>` | another agent's reports |
| `<webhook>.>` | anything a webhook source sends |

**`match`** names fields that the event's `data` must hold, with exactly those values. For example,
`{"repo": "lcoleman0422/agent-harness", "number": 46}` is one pull request, and `{"agent_id": "researcher"}` is one
agent's runs.

## Woken by an event

A matching event starts a run of the agent. Its message names the subscription and carries the event:

````text
Event d-7 matched your subscription sub-3f2a to github.pull_request.merged (issue tuning-12). Handle it, and when
you report on it, name it as in_reply_to.

```json
{"id": "d-7", "tenant": "estate-internal", "source": "github", "kind": "pull_request.merged",
 "data": {"repo": "lcoleman0422/agent-harness", "number": 46, "merged_by": "...", ...}}
```
````

- **Which thread.** With `wake_this_thread` (the default), the run goes on the thread that subscribed, after any
  run there, so the agent picks up with what it knew. If that thread waits on a person, the event starts a new
  thread rather than break in. Without `wake_this_thread`, each event starts a new thread.
- **As whom.** The run acts for whoever's run subscribed, so their thread and memory are its own.
- **Loops.** An agent's own events never wake it. Runs that wake each other through their events stop after ten in
  a row.

## Reports

A report is a tool whose arguments are the report's schema. The model fills it, and LangChain checks it before
anything is published. A report that doesn't fit comes back as the tool's error, and nothing is published. Each one
is published as `agent.<agent_id>.<name>_report`, with `origin.in_reply_to` naming the event it answers. Other
agents and platforms subscribe to reports like any other event: `agent.<agent_id>.>`.

| Tool | For | Fields, beyond the common ones |
|---|---|---|
| `report_pull_request` | `github.pull_request.*`, reviews, comments | `repo`, `number`, `state` (`opened`, `updated`, `reviewed`, `commented`, `merged`, `closed`, `reopened`), `actions` |
| `report_checks` | `github.check_suite.*`, `check_run.*`, `workflow_run.*` | `repo`, `head_sha`, `conclusion` (GitHub's), `failing`, `cause` |
| `report_run` | `runs.*` | `run_id`, `agent_id`, `status` (`success`, `error`, `interrupted`), `result` |
| `report_event` | anything else | `source`, `kind` |

Every report has:
- `in_reply_to`: the event's id;
- `summary`: what happened and what the agent did, in a sentence or two;
- `needs_person`: whether a person must act now;
- `follow_ups`: what should happen next.

A report kind is a model in `events/reports.py`, with an entry in `REPORTS`. A new entry becomes its own
`report_<name>` tool.

## Example: the harness engineer watches its PRs

`propose_fix` opens a draft PR. With `harness.events`, the engineer then subscribes to that PR's merge and close:
`github.pull_request.merged` and `github.pull_request.closed`, each with `match: {"repo": ..., "number": ...}`
and the issue as the note. The merge wakes the run's thread at once, not at the next scheduled scan. The
engineer:
1. closes the issue;
2. reports with `report_pull_request`, `state: merged`;
3. unsubscribes.

A close without a merge reopens the issue with the reviewer's reason.
