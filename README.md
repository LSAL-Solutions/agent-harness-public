# Agent harness

> **Public copy.** A snapshot of the private repository `LSAL-Solutions/agent-harness` at `83cc842` (2026-12-09), without its history. Left out: the planning documents (`docs/plans`, which some docs still name) and the evaluation datasets' held-out rows (held-out rows are read once, at the end of a study, and not published), so the dataset and corpus-snapshot hash checks and the tests that read them do not hold in this copy. A few private names are changed, and other projects' configuration is left out.

The harness's agents, on LangGraph: Deep Agents 0.7.23 and LangChain 1.4.3. Every agent, team leader and member is
a versioned record in a registry. One builder makes each into a graph from its record, and
[agent-protocol](https://github.com/lcoleman0422/agent-protocol) (`server/`) serves them over Agent Protocol v0.1.6
and A2A (`APS_AGENT_SOURCE=agent_harness.agents.serving:source`).

The [agent memory and platform operating map](docs/AGENT_MEMORY_AND_SKILLS.md) defines the five platform personas,
marketing team, engineering manager and family assistant, with actual memory seeds, system prompts, campaign drafts and portable
skills. The [Deep Agents integration](docs/PLATFORM_AGENT_INTEGRATION.md) registers them through the existing
agent registry and Agent Protocol source; activation and tool connections remain deployment configuration.
The [skill authoring guide](docs/SKILL_AUTHORING.md) adds reusable agent-created workflows with references,
scripts and assets, person/domain storage, per-run discovery refresh and transfer to a configured sandbox.

| Layer | Code | What it does |
| --- | --- | --- |
| Agents | `agents/` | Versioned records (model or route, tools, members, memory, skills, `interrupt_on`, middleware), the capabilities each contributes, the builder, and the source agent-protocol serves. [Agents, teams and their leaders](docs/AGENTS.md); [the registry](docs/AGENT_REGISTRY.md): which agents there are, how they are versioned, and how to add one. |
| Agent middleware | `agents/capabilities.py`, `middleware/` | Every agent: tool failures reach the model, read-only tools and model calls retry what may pass, a pinned model falls back across the fleet, policy and `interrupt_on` approvals, leaders keep a to-do list and see members waiting for a person, no general-purpose subagent. A record turns on call limits, PII, context editing, tool selection, a rubric or frontier tool search; a graph kind, NVIDIA's parallel compiler. [What runs where](docs/MIDDLEWARE.md). |
| Routing | `agents/routing.py`, `middleware/switchyard.py` | Agents run on routes by task type (`plan` Super, `research` Lightning, `vision` Qwen/Omni, `code` Qwen escalating to Super and a frontier model, `task` judged per user turn); NVIDIA NeMo Switchyard picks the model each call. [Model routing](docs/MODEL_ROUTING.md). |
| Context | `context/` | The model fleet's cards (`ChatNVIDIA` per served model), the run's context, and summarization sized to each model's window. [Context](docs/CONTEXT.md). |
| Backend | `backend/` | `HarnessBackend`, one Deep Agents `CompositeBackend` with the harness's checks in front, for every served agent: mounts, store namespaces, files found by meaning (pgvector: knowledge bases, attached documents, curated libraries), the shipped skills, the Work board, and agent-sandbox sandboxes. [The backend](docs/BACKEND.md). |
| Tools | `tools/`, `middleware/approvals.py`, `middleware/changes.py` | MCP servers as tools with keys kept server-side, documents at links read page by page with NVIDIA's NeMo Retriever (`read_documents`), the agents online in the estate and handing one work over A2A, the tool records the registry and the policy keep, Cedar policy approvals, and change management (a change to the estate approved once, not tool by tool). [Agent tools](docs/AGENT_TOOLS.md). |
| Workflows | `workflows/`, `middleware/workflows.py`, the `general` profile | Work a team runs again and again, kept as files: a run that names one starts with its steps as its to-do list and its rubric as the bar a grader checks the files it wrote against. The general team (a planner on Super with Lightning, Omni and Qwen researchers) runs `skill-corpus`: every shipped skill tested in this harness, its eval corpus uploaded to LangSmith and run through the agents that load it as experiments. [Workflows and the general team](docs/WORKFLOWS.md). |
| Platform calls | `platforms/`, `middleware/platforms.py` | A platform's key picks its overlay on every agent's system message, and `"call": "<name>"` in a run's input adds that call's text and rubric, graded on `HARNESS_GRADER` ([docs/PLATFORM_CALLS.md](docs/PLATFORM_CALLS.md)) |
| Knowledge | `retrieval/` | Knowledge bases behind the `knowledge` skill (the NVIDIA RAG Blueprint's search). [Knowledge](docs/AGENT_TOOLS.md#knowledge). |
| Memory and skills | `agents/capabilities.py` (`Memory`), `agents/profiles.py`, `agent_profiles/`, `skills/`, `skill_authoring.py` | Memory by scope (person, agent, organization, project, team, knowledge base, library, the Work board), platform personas and their skill libraries (86 skills imported under MIT: [notices](docs/THIRD_PARTY_NOTICES.md)), and skills agents write themselves. [Memory and skills](docs/AGENT_MEMORY_AND_SKILLS.md), [skill authoring](docs/SKILL_AUTHORING.md). |
| Tuning loop | `tuning/`, `agents/capabilities.py` (`Tuning`), the `harness` profile | Production runs' failures become issues, from the traces agent-protocol keeps of every run; `harness-engineer` diagnoses each against the source and proposes the fix with a regression test as a draft PR for a person to review, and a fixed issue that comes back reopens. [The tuning loop](docs/TUNING.md). |
| Evals | `evals/`, `scripts/run_evals.py`, `scripts/langfuse_push.py`, `scripts/calibrate_judge.py`, `scripts/evidence.py` | The record behind the résumé's numbers, for `resume-ask`: datasets with a held-out split that tuning never sees, code evaluators (retrieval, answer, grounding, tool calls, policy, trajectory) and LLM judges checked against Leo's labels, a runner that scores them offline against the agent server (retrieval measured by running retrieve-first's own code in-process; two models compared as arms, with latency percentiles and tokens; results pushed to Langfuse), and the one script that regenerates every published number with its n, dataset version and date. [Evals](docs/EVALS.md), and the Langfuse dashboards, model prices and review queues over them as code (`scripts/langfuse_dashboards.py`, `scripts/langfuse_queue.py`): [Dashboards](docs/DASHBOARDS.md). |
| Context in Langfuse | `scripts/langfuse_prompts.py` | The personas, role prompts, memory and context seeds, campaigns and skills, and each agent's composed instructions, as versioned prompts in Langfuse's Prompt Management: one version per change, `harness-<sha>` and `production` labels, from the deployed revision. [Context in Langfuse](docs/CONTEXT.md#context-in-langfuse). |
| Events | `events/`, `agents/capabilities.py` (`Events`) | Agents subscribe to what happens (a pull request merged, checks that failed, a run that ended, any signed webhook) on agent-protocol's NATS JetStream, are woken by it on their own thread, and report on it in a schema shaped by its kind. [Events](docs/EVENTS.md). |
| Typed responses | `typed/` | An answer read from the model's head through any vLLM server's logprobs, with how sure the head is of it, and typed yes/no checks. [Typed responses](docs/TYPED.md). |
| Work board | `backend/board.py`, `backend/board.sql`, `backend/board_files.py`, `backend/board_dispatch.py` | The estate console's `QuantlayWorkV1` board in Postgres: an agent with the `board` memory scope (`estate-ops`) changes it as files under `/board/`, NpgsqlRest serves it to the console, and a card assigned to an agent wakes that agent over A2A (`board-dispatch`), with its answer and its questions back on the card. [The Work board](docs/BOARD.md). |

## Run the tests

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e '.[dev,postgres,langgraph,langgraph-postgres,deepagents,openai,anthropic,platform,switchyard,mcp,nvidia]'
.venv/bin/python -m pytest -q
```

The board's Postgres tests need `HARNESS_TEST_POSTGRES_DSN`, and the pgvector tests `HARNESS_TEST_PGVECTOR_DSN`;
without them those tests skip. `scripts/test_postgres.py` runs the suite against a disposable loopback-only
`postgres:17` container it starts and stops itself.

## Branches

`development` is where work lands: pull requests go into it, and CI runs the suite on each one and on every push.
`main` is what's released: a pull request from `development` to `main` releases it, and only a merge to `main`
builds and promotes the platform image (below). Neither takes a force push or a deletion, and both take changes by
pull request with the suite green (quantlay-infra `ci/github/rulesets.json`).

## Deploy

`deploy/platform/Dockerfile` builds the platform image: `agent_harness` and the libraries its agents run on.
agent-protocol's server image is built on it, and the board's schema job runs
`python -m agent_harness.backend.board setup` in it. On every merge to `main`, `.github/workflows/platform.yml`
runs the suite on the cluster's runners, builds the image with the shared buildkitd, and commits its digest to
quantlay-infra `platform/agent-harness` (`ci/promote.py`), where Flux applies it. Nothing is built or pushed by hand.

The typed contracts and cells (`typed/contract.py`, `typed/cells.py`) import only the Python standard library.
`typed/cells.py` ports StateBlock's typed readout ([THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md)).
