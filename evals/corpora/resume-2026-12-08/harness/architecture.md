# The harness: how it is built

The rewrite, on LangChain and LangGraph natives: an agent is a versioned record, one builder assembles it from stock
Deep Agents pieces with the harness's checks around them, and the agent server serves it. This page gives the layers
from the foundation up, the fence round a sandbox, the mounts, the capabilities and the fleet. The technical drawing is
agent-harness 0.2.0, the rewrite of October 2026.

## The layers, foundation up

1. HarnessBackend: a CompositeBackend that checks once per file operation (path, mount, size), then routes by path. A
   refusal comes back as the tool's own answer.
2. The mounts: stock backends under one table. The team's sandbox is the default; the store holds memory, policies and
   traces; vectors hold knowledge and libraries; the board is files; and tensors, skills and workflows are read-only.
3. Approvals: every tool call is checked against a Cedar policy and is allowed, denied or asked. All the asked calls in a
   turn are one pause, answered approve, edit, reject or respond.
4. Recovery: a tool's error goes to the model, only read-only tools retry, and models retry and fall back across the
   fleet.
5. Routing: NeMo Switchyard picks a model per call by task type (plan, research, vision, code, task), with a judge once
   per user turn, and failover.
6. Memory by scope: user, agent, org, project, team, skills, traces and issues, each tenant- and person-scoped, with
   write-deny rules.
7. The tuning loop: run traces become issues. A fix arrives as a draft pull request with a regression test, and is
   never merged by the agent.

## The fence round a sandbox

Code runs in a sandbox, and the sandbox is fenced.

- Egress: none at all. Ingress only from the agent server.
- Quota: 24 pods; CPU 3 requested and 12 limit; memory 3 GiB requested and 24 GiB limit.
- One sandbox: 500m CPU, 1 GiB memory and 5 GiB disk (a 4 GiB workspace and a 256 MiB scratch), with a read-only root,
  no capabilities and no service-account token.
- Claims: one per team and six-hour window, claimed on first use from a warm pool of two. It ends at its shutdown time
  even if the harness is down.
- Commands: 120 seconds each, 32 KiB of output, and 128 KiB per file.
- Lost replies: a command cut off mid-run is reported as unknown and never run twice.

## The mounts of a served agent

A served agent's files are in its team's sandbox, or in thread state without one. Its memory is in the store, by scope.

- `/` (the default): the team's sandbox, or StateBackend without one.
- `/memories/` and `/skills/learned/`: StoreBackend, by scope.
- `/policies/`, `/traces/` and `/issues/`: StoreBackend, read-only.
- `/knowledge/`: VectorBackend.
- `/library/`: VectorBackend, read-only.
- `/board/`: BoardBackend, the work schema.
- `/tensors/`: TensorBackend, a tensor store as files and as tensors.
- `/skills/` and `/workflows/`: the shipped skills and workflows, read-only.

## The capabilities, in their fixed order

One builder, the same order for every agent; a record turns the optional ones on.

- ToolErrors: a tool's error goes back to the model.
- Sandbox: a team's sandbox, with its files, execute and fetch_repository.
- Memory: the store mounts, by scope, with write-deny rules.
- LangSmith: traces, datasets and evaluators, with the server's own key.
- ResearcherStatus: the latest run of a researcher task.
- Context: offload at 15%, summarize at 85%, keep 10%, sized to the model.
- Mcp: MCP servers as tools, with keys kept server-side.
- Knowledge: search_knowledge and ask_knowledge, by meaning.
- Tensors: a tensor store read as files and as tensors.
- Tuning: scan_traces, update_issue and propose_fix.
- Events: subscribe to what happens, and report on it.
- Agents: who is online, and handing one work over A2A.
- Changes: a tool that changes the estate runs only inside a change a person approved.
- Documents: read_documents, the text of documents at links.
- SkillTools: the tools a skill library brings, shown once its skill is read.
- Platforms: what the run's platform adds to the prompt, and a call's rubric.
- Workflows: a run that names a workflow starts with its steps as the to-do list.
- Publishing: publish_report, the last step of a workflow.
- Typed: replies read from logprobs, committed or unstable.
- ToolRetries: read-only tools retry.
- Planning: write_todos, for leaders and the plan route.
- Members: async subagents, waited for.
- Approvals: the Cedar policy and interrupt_on.
- ReaderSafety: a guard on the final replies of reader-facing agents.
- Options: call limits, PII, context editing, tool selection and a rubric.
- Routing: Switchyard, per call.

## The fleet: the language models the harness runs on

The harness's agents run on three language models, Nemotron 3 Nano Omni, Nemotron 3.5 Lightning and Nemotron 3.5 Super VL,
served by vLLM on three DGX Spark nodes. The agent calls the card's server directly, with its context window read from
the server.

- Nemotron 3 Nano Omni: 262,144 tokens of context; text, image and video; the default.
- Nemotron 3.5 Lightning: 1,048,576 tokens; research and fast turns.
- Nemotron 3.5 Super VL: 524,288 tokens; the plan route and the capable half of the code route.

Beside them, Nemotron 3 Embed 1B is the embedding model that knowledge and libraries are searched with.

## Gone with the rewrite

Each of these was in the first harness; the rewrite keeps Deep Agents and LangGraph as they are instead: the SQL ledger
and kernel, the supervisor class, plan mode, the model gateway, the benchmark suite, the Reflector, NatsObjectBase, the
estate bridge and agent-service. That is a statement about the harness's code: the résumé's own fallback route still calls an
agent-service address for a model, which is the site's setting, not part of the rewritten harness.
