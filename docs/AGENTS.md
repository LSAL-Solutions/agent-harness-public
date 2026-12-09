# Agents, teams and their leaders

`agent_harness.agents` makes every agent the same way. An agent is a versioned record. Each piece an agent can have
is a capability that contributes its part. One builder turns a record into a graph. A team is an agent whose
members are other agents, and its leader is the team's own agent. There is no Team class and no mixin.

```python
from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, standard
from agent_harness.context import fleet

registry = AgentRegistry(store)                    # the LangGraph store: PostgresStore in production
registry.save(AgentVersion(agent_id="researcher", kind="deep-agent", description="Reads and reports.",
                           instructions="...", model="nemotron-3-nano-omni", tools=("mcp.searxng.*",)))
registry.save(AgentVersion(agent_id="football", kind="team", description="Football research.",
                           instructions="...", model="nemotron-3-super", members=("researcher@latest",)))

builder = AgentBuilder(registry, fleet(), standard(found), server_url="http://agent-server:2026")
leader = builder.build("football@latest")          # a graph; agent-protocol serves it
```

## Records (`records.py`)

An `AgentVersion` is immutable. `registry.save()` writes the next version and moves `latest` to it, and
`registry.rollback()` moves `latest` back. This is LangGraph Agent Server's assistants model, so a run, a benchmark
or a team pins the version it uses (`researcher@3`).

| Field | What |
|---|---|
| `kind` | `deep-agent`, `team`, or `graph` (a code-defined graph, `graph: "module:factory"`) |
| `model` | the model card it runs on, as its card says ([no effort levels](CONTEXT.md#no-effort-levels)) |
| `route` | instead of a model, the route its calls take: `plan`, `research`, `vision`, `code`, `task` (Routing, below). A record with neither runs on its kind's route. A route whose only model is the frontier runs the agent on the provider's model and nothing on the fleet ([MODEL_ROUTING.md](MODEL_ROUTING.md#the-frontier-model-alone)) |
| `instructions` | its system prompt |
| `tools` | tool refs, each provided by a capability: `mcp.<server>.*`, `mcp.<server>.<tool>`, `harness.knowledge`, `harness.tuning`, `harness.events`, `harness.documents`, `harness.sandbox`, `harness.langsmith`, `harness.researcher_status`, `harness.agents`, `harness.changes` |
| `members` | a team's members, as agent refs |
| `skills` | its A2A card's skills |
| `skill_sources` | the filesystem skill libraries Deep Agents discovers, separate from the A2A card |
| `compaction` | the `compact_conversation` tool |
| `typed` | a typed response contract: the agent replies from its model's typed head when the head is sure ([TYPED.md](TYPED.md)) |
| `memory` | the memory it keeps across threads: `user`, `agent`, `org`, `skills`, `project`, `team`, `user-skills`, and the mounts for traces, issues, knowledge, a library, tensors and the shipped workflows (below) |
| `middleware` | the optional middleware it turns on, each off unless named: call limits, PII, context editing, tool selection, a rubric, frontier tool search; a `graph` kind takes `parallel` ([MIDDLEWARE.md](MIDDLEWARE.md#what-a-record-turns-on)) |
| `interrupt_on` | the tool calls a person approves first, as Deep Agents' `interrupt_on`: tool name → `true`, `false` or `{allowed_decisions, description?, when?}` ([AGENT_TOOLS.md](AGENT_TOOLS.md#the-agents-own-rules-interrupt_on)) |

The [platform operating map](AGENT_MEMORY_AND_SKILLS.md) adds reviewed platform, marketing and household personas,
memory seeds and workflow skills. The [integration guide](PLATFORM_AGENT_INTEGRATION.md) explains optional bootstrap
on this same builder/source, with no deployment configuration changed by default.

A team's members must exist when it is saved. A team isn't its own member, and only a team has members.

## Capabilities (`capabilities.py`)

A capability is anything with `contribute(build) -> Contribution`. The contribution holds tools, middleware, local
subagents, the middleware each local subagent also gets, and the tool refs it provides. `standard()` is the list
every harness agent has, in its order:

| Capability | Contributes |
|---|---|
| `ToolErrors` | a tool that raises tells the model instead of ending the run (first: the outermost tool wrapper) |
| `Sandbox` | a sandbox the agent's team shares, as its backend: `execute`, its files at `/workspace/`, and `fetch_repository`, a GitHub repository's files there, for `harness.sandbox` ([AGENT_TOOLS.md](AGENT_TOOLS.md#the-team-sandbox)) |
| `Memory` | the agent's backend, with its memory scopes in the store by whom each run is for (below) |
| `LangSmith` | the tracing project's runs, datasets and evaluators, and experiments through this server, for `harness.langsmith` |
| `ResearcherStatus` | the latest run and last AI message of a task from an earlier planner run (`incomplete` when its last reply stayed blank or announced an unperformed step after retry), for `harness.researcher_status` |
| `Context` | offloading and summarization sized to the agent's model ([CONTEXT.md](CONTEXT.md)), to it and its local subagents |
| `Mcp` | the MCP tools its refs name ([AGENT_TOOLS.md](AGENT_TOOLS.md)) |
| `Knowledge` | the knowledge skill, the chunk analyst and the grounding rubric, for `harness.knowledge`; `search_knowledge` is bound from the first call for an agent that retrieves first, a skill tool otherwise |
| `Retrieves` | the visitor's question searched in the mounts `metadata.retrieve_first` names before the run, its best passages following the question on each model call ([BACKEND.md](BACKEND.md#served-agents)) |
| `Tuning` | the tuning loop's tools, for `harness.tuning` ([TUNING.md](TUNING.md)) |
| `Events` | subscribing to events, reading them back and reporting on them, for `harness.events` ([EVENTS.md](EVENTS.md)) |
| `Agents` | the agents online in the estate, in the prompt at each model call, and `wake_agent`, `agent_task` and `answer_agent` to hand one work over A2A, for `harness.agents` ([AGENT_TOOLS.md](AGENT_TOOLS.md#agents-over-a2a-harnessagents)) |
| `Changes` | change management: a `mutate` tool runs only inside a change a person approved once (`request_change`, `close_change`), for `harness.changes` ([AGENT_TOOLS.md](AGENT_TOOLS.md#change-management-harnesschanges)) |
| `Documents` | `read_documents`: the text of documents at links, page by page, extracted in-process with NeMo Retriever, for `harness.documents` ([AGENT_TOOLS.md](AGENT_TOOLS.md#documents)) |
| `SkillTools` | the tools a skill library brings (`tools/skill_tools.py`), shown once the model reads the skill that lists them (`metadata.include_tools`): `check_guide` of the `axis-learning` library, for an agent that loads it ([PLATFORM_CALLS.md](PLATFORM_CALLS.md)) |
| `Platforms` | what the run's platform adds to the system message, and a call's text and rubric for a run whose input names one; a grader for any run that brings a rubric, on `HARNESS_GRADER` ([PLATFORM_CALLS.md](PLATFORM_CALLS.md)) |
| `Workflows` | a run that names a shipped workflow starts with its steps as the to-do list and its rubric as the run's, for an agent with the `workflows` scope; a grader where the record has none ([WORKFLOWS.md](WORKFLOWS.md)) |
| `Typed` | replies read from the model's typed head when the head is sure, for a record with a `typed` contract ([TYPED.md](TYPED.md)) |
| `ToolRetries` | retries of a transient failure for read-only tools; a tool that changes or sends something never retries |
| `Planning` | the to-do list (`write_todos`) for team leaders, the `plan` route and agents that run workflows |
| `Members` | a leader's view of members that stop for a person: what they ask, and their next run once answered |
| `Approvals` | the run's Cedar policy on every tool call, over every tool before it, and the record's `interrupt_on`, in one pause per turn. An entry naming a tool the agent doesn't have (its own or Deep Agents') is refused |
| `ReaderSafety` | final replies from reader-audience agents that recommend wagers are replaced by a short refusal and supported alternative |
| `Options` | the middleware the record turns on (`middleware`); a rubric's grader reads the agent's files to check them |
| `Routing` | which model serves each call: the route's pick (below), or a fallback for an agent pinned to one model; then model retries and endpoint circuit breaking |

Where each of LangChain's and Deep Agents' built-in middleware runs, and the ones not used: [MIDDLEWARE.md](MIDDLEWARE.md).

A capability sees the tools contributed before it (`build.tools`), which is how `Approvals` knows each tool's
effect, and the backend so far (`build.backend`), which `Memory` replaces. A tool ref that no capability provides
is refused when the agent is built, so a typo fails loudly.

## Memory

An agent's `memory` scopes keep what it learns across threads, in the store, apart for each tenant and person:

| Scope | Mounted at | Namespace | The agent |
|---|---|---|---|
| `user` | `/memories/user/` | `(tenant, "user", label(person))` | reads and writes it, for that person only |
| `agent` | `/memories/agent/` | `(tenant, "agent", agent_id)` | reads and writes it, for everyone it works for |
| `org` | `/policies/` | `(tenant, "org", "policies")` | reads it; people write it through the store API |
| `skills` | `/skills/org/`, `/skills/learned/` | `(tenant, "org", "skills")`, `(tenant, "agent", agent_id, "skills")` | reads the organization's, and writes its own |
| `project` | `/memories/project/` | `(tenant, "project", metadata.memory_project)` | reads it; operators maintain approved context |
| `team` | `/memories/team/` | `(tenant, "team", metadata.memory_team)` | reads and writes shared task context |
| `user-skills` | `/skills/learned/` | `(tenant, "skill-user", metadata.memory_domain, label(person))` | writes skills with references, scripts and assets for this person/domain |
| `traces` | `/traces/` | `("aps", "traces")`: agent-protocol's run traces, every tenant's | reads them ([the tuning loop](TUNING.md)) |
| `issues` | `/issues/` | `("aps", "tuning", "issues")` | reads them; its tuning tools change them |
| `knowledge` | `/knowledge/` | `(tenant, "knowledge", metadata.knowledge_base)` | writes what it finds and finds it again by meaning (`search_knowledge`); documents people attach are kept under `/knowledge/uploads/` |
| `library` | `/library/<name>/`, one per library | `(tenant, "library", name)`, for each skill library it loads, or each of `metadata.libraries` | reads and searches its libraries by meaning, read-only; `python -m agent_harness.backend.library` loads files into one |
| `libraries` | `/library/<name>/`, one per shipped skill library | `(tenant, "library", name)` | reads and searches every shipped skill library by meaning, read-only (the general planner) |
| `workflows` | `/workflows/` | the shipped workflows (`src/agent_harness/workflows/`), not the store | reads them; a run whose input names one follows it ([WORKFLOWS.md](WORKFLOWS.md)) |
| `board` | `/board/` | the estate console's Work board in Postgres (`HARNESS_BOARD_DATABASE`, else agent-protocol's `APS_DATABASE`), not the store | reads it, with its own open issues listed in `/board/README.md`, and changes it as itself by editing the files ([BOARD.md](BOARD.md)) |

- **Whom a run is for** comes from the runtime (`backend.namespaces.caller`). On agent-protocol that's
  `server_info.user`, with the tenant and the person the run acts for. Elsewhere it's the run's `RunContext`
  (`tenant_id`, `acting_for`). A run with neither fails at once rather than share anyone's memory.
- **Labels:** a store label can't contain a dot, so a person is kept as `label(person)`: `alice@acme.test` is
  `alice@acme~2Etest`.
- **What the agent sees:** each scope's `AGENTS.md` is in its prompt (Deep Agents' `memory=`), and it updates
  them with `edit_file`. A skill it writes under `/skills/learned/` is listed in its next thread.
- **What it can't write:** `/policies/`, `/skills/org/`, `/memories/project/`, `/library/`, the shipped skills,
  `/workflows/`, `/traces/` and `/issues/`. Each scope is a mount on the agent's `HarnessBackend` ([the backend](BACKEND.md)), and these are
  read-only mounts. The backend also keeps every stored file (no `delete` under a scope) and limits a file the
  model writes to 128 KiB; the thread's own files at `/` can be deleted.
- **Versions:** a new version keeps what the agent learned, since the namespace has the agent's id, not its
  version.
- **Platform preferences:** optional `metadata.memory_domain` uses `(tenant, "project-user", domain, label(person))`
  for user memory. Records without it retain the original user namespace. Optional `metadata.memory_tenant` binds
  scoped reads to a configured tenant; pack profiles set it, and `metadata.memory_tenants` when a profile group is
  deployed to several tenants, each reading its own. The raw protocol store API still authorizes by tenant.
- **Approved project context:** `metadata.memory_project` and `metadata.memory_team` name the required stable ids
  for the new scopes. Project file writes are denied along with policies and approved skills. Configured
  `skill_sources` selects packaged libraries explicitly.
- **Shipped skills:** an agent without a backend of its own also gets the shipped skills at `/skills/`, so
  `harness.knowledge` reads its skill there.

`user-skills` requires a `memory_domain` and cannot be combined with the legacy shared `skills` scope.
It includes the shipped `skill-authoring` workflow, `inspect_skill` and `stage_skill_resources`, and refreshes
discovery at each run boundary. With `org` memory, `/skills/org/` is also available read-only for reviewed shared
bundles. Curated sources take precedence over learned names. See [authoring and resources](SKILL_AUTHORING.md)
for creation, same-thread reuse, binary assets and the configured sandbox execution path.

## Routing (`routing.py`)

An agent on a route runs on the route's home model (the largest window: its context and summaries), and each model
call goes to the model the route picks for it, with NeMo Switchyard (`middleware.SwitchyardRoutingMiddleware`):

| Route | Picks |
|---|---|
| `plan` | Super: planning, orchestration, complex multi-step work. Team leaders run on it by default |
| `research` | Lightning: research, RAG, exploration, small tool calls |
| `vision` | Omni, which takes the call's images or video |
| `code` | Omni for easy to moderate work, escalated to Super (then the frontier model) by the stage router |
| `task` | a judge labels each user turn (plan, research, vision, code-easy, code-hard) and routes it. Deep agents with no model or route run on it |

A team's routing is its records: the leader's route, and each member's. Deployments add routes and the frontier model with `HARNESS_ROUTES` and `HARNESS_FRONTIER`
([MODEL_ROUTING.md](MODEL_ROUTING.md)).

## The builder (`builder.py`)

`AgentBuilder.build(ref)` resolves the record and makes the model from its card (`context.chat_model`). It folds
the capabilities' contributions in order and calls `assemble`.

`assemble` is the one step every Deep Agent goes through. It folds the contributions,
gives each local subagent the subagent middleware, and makes the agent with `RunContext` as its runtime context.

## Teams

A team's members are Deep Agents' **async subagents**. Each member is another agent from the registry, served by
the agent server, and runs there as a background task:
- **Separate state:** it has its own threads, checkpoints, policy check and approvals.
- **Fixed versions:** it is pinned to the version the team named when the leader was built.
- **The leader's tools:** `start_async_task`, `check_async_task`, `update_async_task`, `cancel_async_task` and
  `list_async_tasks`. Deep Agents adds them when it is given async subagents. The leader keeps working while its
  members run.

A team of teams works the same way, since a member can be a team.

The builder needs `server_url`, the agent server the members run on. The server must answer the LangGraph SDK
calls async subagents make: `POST /threads/{id}/runs`, `GET /threads/{id}/runs/{run_id}` and its cancel route.
That is agent-protocol's LangGraph-compatible surface.

**Members act for the leader's person.** agent-protocol gives every run a token (`configurable["aps_run_token"]`)
naming its tenant and the person it acts for. A member's headers (`RunHeaders`) carry the token of the run that
starts it, as `Authorization: Bearer`. Deep Agents reads the headers when it makes the member's client, inside the
leader's run. So a member run is in the same tenant and acts for the same person: its threads are that person's,
and its memory writes land in that person's scope.

## Serving (`serving.py`)

agent-protocol serves the registry's agents with `APS_AGENT_SOURCE=agent_harness.agents.serving:source`. At
startup, `source(store)` reads each model's served window and loads the MCP tools `HARNESS_MCP` names. It returns a
`RegistrySource` over the registry in the server's store, which answers three questions:

| Method | Answers |
|---|---|
| `listed()` | the agents to list (the latest version of each), with their A2A skills |
| `pin(ref)` | the exact version a ref names now: `researcher` -> `researcher@3`, or None |
| `spec(pinned)` | that version's graph, under its pinned id |

The server builds each version once and keeps it, because a saved version never changes. A thread stays on the
version it started on. Team leaders reach their members at `HARNESS_AGENT_SERVER` (by default `APS_PUBLIC_URL`),
which is this same server.

Served agents keep their working files in their thread's state, Deep Agents' default backend. What they keep
across threads is their `memory` (above). An agent with a searchable scope (`knowledge`, `library`, `libraries`) gets
the knowledge skill over it whether or not it names `harness.knowledge`; naming it with nothing to search is refused.
