# The harness: case study

One harness. Every agent team. The agent harness (agent-harness) provides storage, approval and recovery for any agent
role, on LangChain and LangGraph natives. One class checks every file operation, a Cedar policy decides what runs and
what waits for a person, a route picks the model for each call, and every run streams from the agent server. It is the
rewrite of October 2026.

Scope: Deep Agents, LangGraph, HarnessBackend, a Cedar policy, NeMo Switchyard and Agent Protocol.

## How an agent is built

An agent is a versioned record, such as id@3, with rollback. The record names its model or route, its tools, its skills
and its members, and its memory by scope.

One builder assembles the agent from stock Deep Agents pieces, with the harness's checks around them. Capabilities are
added in a fixed order. Members run as async subagents.

The agents are served by an Agent Protocol server, with A2A. Every run is streamed, step by step, and an approval is
asked and answered on the SDK.

## The case

User need: agent teams that can be trusted with real work. Every file operation is checked, every outside effect is held
for a person where the policy says so, and every run is on record.

Engineering scope: the composite backend and its mounts; one code sandbox per team, claimed from a warm pool; Cedar
approvals, one pause per turn; recovery middleware; per-call model routing on NeMo Switchyard; memory by scope; skills
and knowledge; typed replies read from logprobs; the Work board as files; the tuning loop; the agent registry and its
builder; and serving through agent-protocol.

Product experience: ask an agent, watch its run stream step by step, and answer the one tool call the policy holds for
you.

Design decision: natives, not a kernel. The rewrite keeps Deep Agents and LangGraph as they are and puts the harness's
checks around them: one backend class, one approval middleware, one builder. That is less to own, and every piece is a
known quantity.

Proof to attach: the backend's unit tests (every mount's policy holds through the composite), the approval and
interrupt tests, and agent-protocol's contract tests against openapi.json. The agent server has been serving the
harness's agents since 8 October 2026.

## What the harness is used for

The harness comes first because every product here is a surface over the same engineering. It is what makes an agent's
work admissible, approved and recoverable, so it is the thing to show before the products that depend on it.

- Quantlay: research, tickets and Ask AI on one tensor bus; the Desk answers through typed, receipted tools.
- Axis Learning: the repo ships the standards a harness follows to write guides and maps.
- The estate console: it reads from your tools and writes only through pull requests, and its DevOps engineer runs on
  the harness.
