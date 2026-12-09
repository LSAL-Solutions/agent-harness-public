# Agent tools: MCP servers, tool records, policy approvals and knowledge

Three pieces the rewrite's agents use, each built on what LangChain and Deep Agents already provide. The design
is on the [registries canvas](https://claude.ai/artifact/9j3uRU36ApLmDT8vPefM1p): sections 5 (tool registry)
and 6 (permissions).

| Piece | Code | Built on |
|---|---|---|
| MCP servers as tools, and the record every tool gets | `src/agent_harness/tools/` | `langchain.mcp.MCPAdapter` (FastMCP 4) |
| Allow, deny or ask a person about each tool call | `src/agent_harness/middleware/approvals.py` | LangChain's `HumanInTheLoopMiddleware` |
| Knowledge bases behind the `knowledge` skill | `src/agent_harness/retrieval/`, `src/agent_harness/skills/knowledge/` | Deep Agents' `SkillsMiddleware`, subagents and `RubricMiddleware`; `NVIDIARAGRetriever` |
| The agents online, and handing one work over A2A (`harness.agents`) | `src/agent_harness/tools/agents.py` | `a2a-sdk`'s client, agent-protocol's A2A server |
| A change to the estate approved once, as a change (`harness.changes`) | `src/agent_harness/middleware/changes.py` | LangChain's human-in-the-loop interrupt |

Which agents get which of these is decided where agents are created.

## MCP servers

```python
from agent_harness.tools import McpServer, load_mcp_tools

found = await load_mcp_tools(McpServer.from_env())      # found.tools, found.records, found.errors
```

`HARNESS_MCP` is a JSON list of server records (`tools/mcp.py` has the fields). In short:

- **`name`** prefixes the server's tools (`cloudflare_execute`).
- **`url`** is an in-cluster service or a hosted server, over streamable HTTP.
- **`headers`** carry keys. `${NAME}` is read from the harness's environment when it connects, so a key stays
  server-side: it never reaches a model, a tool's arguments or a log.
- **`include`** limits the server's tools to the ones named.
- **`effects`** classes a tool for the policy, overriding the server's annotations.
- **`egress`** names the hosts the tools reach.

A server that can't be reached, or whose key isn't set, gives no tools and is named in `errors`. The others load.

The servers planned for the `mcp` namespace and elsewhere:

| Where | Servers |
|---|---|
| Shared, in the `mcp` namespace | Playwright, SearXNG, Kubernetes, Flux, Prometheus, GitHub, Chrome DevTools, DBHub |
| Hosted by others | Cloudflare, LangChain docs |
| Inside the coding sandbox | Serena, Dart & Flutter |

The quantlay-infra PR for the namespace comes next.

## Tool records

Every tool has a `ToolRecord` (`tools/records.py`): its name, description, input schema, source and server, and
its **effect**: `read`, `edit`, `test`, `mutate` or `outward`. Policies speak in effects ("outward needs a person
on a platform run") more often than in tool names.

For an MCP tool, the effect comes from the server's annotations, read with the spec's defaults. A tool that says
nothing is taken to destroy and to reach the open world, so it is `mutate`. The operator's `effects` entry wins
(`annotations_by="operator"`). The record also rides on the LangChain tool as `metadata["harness"]`, where the
approval middleware reads it.

`harness.researcher_status` grants the read-only `researcher_status` tool, which checks a task thread's latest run
across planner runs and previews its last AI message. A successful run is `incomplete` when its last reply stayed
blank or announced an unperformed step after its retry (`middleware.recovery`). It reports `missing` only for a
confirmed 404; unreadable or unavailable server data remains `unavailable`.

## Policy approvals

```python
from agent_harness.middleware import PolicyApprovalMiddleware

agent = create_deep_agent(model, tools=tools, middleware=[PolicyApprovalMiddleware(tools)], checkpointer=saver)
agent.invoke(input, {"configurable": {"thread_id": thread, "policy": run_policy}})
```

The protocol server puts the run's Cedar policy in its config (`configurable["policy"]`, `ap_server.policy.RunPolicy`).
After each model turn, the middleware asks it about every tool call, passing the tool's effect and egress:

- **allow**: the call runs.
- **deny**: the call doesn't run. The model gets an error naming the rules that denied it.
- **ask**: the run pauses with LangChain's human-in-the-loop interrupt. `action_requests` holds the tool, its
  arguments and the rules that asked; `review_configs` holds `allowed_decisions`. A UI built for LangChain's
  interrupts shows it as it is.

The run resumes with `Command(resume={"decisions": [...]})`: `approve`, `edit`, `reject` or `respond`, one per
asked call. All asked calls of a turn are one interrupt, and nothing in the turn runs before the answer. With no
policy in the config, every call runs, as the policy allows by default.

### The agent's own rules (`interrupt_on`)

An agent can also name the tool calls a person approves first, as Deep Agents'
[`interrupt_on`](https://docs.langchain.com/oss/python/deepagents/human-in-the-loop) does: on the middleware
(`PolicyApprovalMiddleware(tools, interrupt_on=...)`), or on a registry agent's record (`AgentVersion.interrupt_on`,
[AGENTS.md](AGENTS.md)).

```python
interrupt_on = {
    "send_email": {"allowed_decisions": ["approve", "edit", "reject"]},
    "write_file": {"allowed_decisions": ["approve", "reject"], "description": "A write outside the workspace",
                   "when": [{"arg": "file_path", "not_matches": "/workspace/*"}]},
    "execute": True,      # every decision
    "read_file": False,   # never asks
}
```

- **`when`** pauses the call only when one of its conditions holds: `matches` when the argument is there and
  matches the glob, `not_matches` when it is missing or doesn't match. On the middleware, `when` may also be
  LangChain's predicate on the `ToolCallRequest`.
- **With the policy:** the rules ask whether or not a policy is set. A call the policy denies never waits. A call
  both ask about offers the decisions both allow (the policy's, if they share none).
- **One pause per turn:** the rules and the policy share the turn's one interrupt. Deep Agents' own `interrupt_on`
  would add a second middleware and a second pause, so the harness never passes it to `create_deep_agent`.
- **What the person reads:** the rule's `description`, or one naming the tool, its arguments and who asked.

What the interrupt and the answers hold (LangChain's `HITLRequest` and decisions):

| | Shape | What happens |
|---|---|---|
| The interrupt | `{"action_requests": [{name, args, description}], "review_configs": [{action_name, allowed_decisions}]}` | one entry each per paused call, in order; agent-protocol shows it as `__interrupt__: [{id, value}]` |
| `approve` | `{"type": "approve"}` | the call runs |
| `edit` | `{"type": "edit", "edited_action": {"name", "args"}}` | the edited call runs; its result opens with a note naming what ran instead |
| `reject` | `{"type": "reject", "message"?}` | the call doesn't run; the model gets an error with the message, or one telling it not to retry |
| `respond` | `{"type": "respond", "message"}` | the call doesn't run; the message is its result |

agent-protocol refuses an answer that doesn't fit before any run starts (422 `invalid_decision`). Elsewhere, a
decision outside the call's `allowed_decisions`, or a count that doesn't match the paused calls, fails the resumed
run.

Deep Agents' subagents don't inherit the main agent's middleware. Where agents are created, each subagent that
has tools gets its own `PolicyApprovalMiddleware`.

agent-protocol carries the interrupt to a UI or another agent and back
([lcoleman0422/agent-protocol#2](https://github.com/lcoleman0422/agent-protocol/pull/2)):

- `interrupts` on threads and in their history;
- `command: {"resume": ...}` on runs;
- the streaming protocol's `input.requested`, answered with `input.respond`;
- A2A's `input-required` with the request as a data part, answered with a data part;
- the `ask.answer` check on who may answer, before any resume;
- the answer checked against what the run asks (the interrupts it names, and each decision's type and fields),
  before the run starts ([lcoleman0422/agent-protocol#5](https://github.com/lcoleman0422/agent-protocol/pull/5)).

## Knowledge

`HarnessRetrieval` (`retrieval/harness_retrieval.py`) holds an agent's knowledge bases and hands out the Deep
Agents pieces for each [RAG pattern](https://docs.langchain.com/oss/python/deepagents/rag):

| Pattern | Piece |
|---|---|
| Skills-guided retrieval | `search_knowledge` and `ask_knowledge`, shown once the model reads `/skills/knowledge/SKILL.md`: the agent's one `SkillsMiddleware` takes the skill and `resolve_tools` (`agents.assemble`; `skills_middleware()` on its own) |
| Todo-driven investigation | the skill's instructions: a todo per search |
| Retrieve, offload, delegate | `offload=True` saves results under `/retrieved/{batch}/`; the `chunk-analyst` reads them (`subagents()`) |
| Rubric-checked grounding | `RubricMiddleware` with a grader (`middleware()`); the run passes `rubric=GROUNDING_RUBRIC` |

The knowledge tools are skill tools, so an agent without the skill never carries them. A planner that only
delegates doesn't need them. An agent that retrieves first (`metadata.retrieve_first`) has `search_knowledge` bound from
its first call instead, since its retrieve-first block names that tool and the model is not asked to read the skill first
(a skill tool called before that is answered "not a valid tool"); `ask_knowledge` stays a skill tool.

A knowledge base is a LangChain retriever:

- **The agent's own searchable mounts** (`BackendRetriever` over `HarnessBackend.search`): `/knowledge/`, and each
  `/library/<name>/` of its `library` or `libraries` scope.
- **A RAG Blueprint's collections** (`KnowledgeBase.blueprint(...)`): `/v1/search` through `NVIDIARAGRetriever`,
  with hybrid search and reranking. `ask_knowledge` calls `/v1/generate` with `agentic: true`: the Blueprint
  plans sub-questions, searches them in parallel and answers with citations, on the models its RAG server is
  configured with.

The knowledge base is outside the harness: the harness governs the tool call, not what happens inside it.

Whether the Blueprint replaces the pgvector search is decided by an eval. The Blueprint's `rag-eval` runs on a
`train.json` built from our corpus, against both.

## Tensors

An agent with a tensor store mounted (the `tensors` memory scope; `harness.tensors`) gets the tensor tools
(`tools/tensors.py`) and the `tensors` skill, through `HarnessBackend.tensor_*` (`docs/BACKEND.md`, "Tensors"):

| Tool | Effect | What |
|---|---|---|
| `tensor_catalog` | read | what the store holds: games and their current runs, families, populations |
| `tensor_info` | read | an array's shape, type, dimension names, chunks and attributes; a group's children |
| `tensor_keys` | read | a population's column keys with each measure's label and player, filtered by words |
| `tensor_read` | read | values through an index transform in TensorStore's syntax, and a selection by key |
| `tensor_stats` | read | count, missing, mean, sd, min, max, quantiles, or along named dimensions |
| `tensor_histogram`, `tensor_joint` | read | one column's distribution, two columns' joint distribution |
| `tensor_query` | read | where-only count and conditional joint count (`count` remains joint) and share given `given` |
| `tensor_thresholds` | read | over, under and push at each line |
| `tensor_compare`, `tensor_check` | read | two arrays (two runs) side by side; a group's integrity |
| `tensor_create`, `tensor_write`, `tensor_set_attributes` | edit | only where a store takes changes |

## Documents

An agent whose record names `harness.documents` gets `read_documents` (`tools/documents.py`): the text of documents
at links, page by page, extracted in the agent server's own process with NVIDIA's NeMo Retriever Library
(`nemo-retriever` 26.8.2, the `retriever` extra, which the platform image installs).

| Tool | Effect | What |
|---|---|---|
| `read_documents` | read (egress: any host) | `links` (several at once), `first_page`, `max_chars` (20,000 per document by default) |

- **What it reads:** PDFs (pdfium, a page at a time), Word and PowerPoint files (NeMo Retriever turns them into PDFs
  with LibreOffice, which the platform image installs headless; a slide is a page), web pages (as Markdown), and text,
  Markdown and JSON files.
  Each link is fetched by the tool, up to `HARNESS_DOCUMENTS_MAX_BYTES` (50 MB by default), and its type comes
  from its content type, else its link's suffix. Text extraction only: no NIM, GPU or embedding, and a scan or picture has no text to read
  (that is Omni's job).
- **What comes back:** `## <link>`, then `### Page n` (or `### Part n` for a web page or text, chunked by tokens),
  from `first_page` on, up to `max_chars`. Where it stops, a note gives the `first_page` to read on from. A link that
  couldn't be read says why (a status, a type, an extraction error).
- **The tokenizer:** web pages and text are chunked with the tokenizer NeMo Retriever pins
  (`nvidia/llama-nemotron-embed-vl-1b-v2` at a fixed revision). The image caches it at build time under `HF_HOME`;
  `HARNESS_RETRIEVER_TOKENIZER` names a local directory with a `tokenizer.json` instead. PDFs need none.
- **One at a time:** extractions are serialized in the process, and the last 16 documents read are kept for ten
  minutes, so reading on through a long one doesn't fetch it again.

## LangSmith with the server's key

An agent whose record names `harness.langsmith` uses LangSmith with the agent server's own key (`LANGSMITH_API_KEY`,
the one the server traces with; `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT`), in the server's process
(`agents.capabilities.LangSmith`, `tools.langsmith`). The model and its sandbox never see the key, and an error that
names it says `[hidden]`. They are what LangChain's LangSmith skills do with the CLI:

| Tool | Effect | What |
|---|---|---|
| `langsmith_traces` | read | the tracing project's recent root runs, by a LangSmith `filter`: name, status, inputs, outputs and error (each cut at 1,500 characters), and the tools each called, in order |
| `langsmith_upload_dataset` | edit | a JSON array of examples (`inputs`, and `outputs` and `metadata`) from the agent's files, as a dataset; a dataset by that name gets these examples in place of its own |
| `langsmith_code_evaluator` | edit | a Python file from the agent's files that defines `perform_eval`, as a code evaluator in the workspace, updated in place by name. Attaching it to a dataset or a project is a person's step in LangSmith, as are LLM judges, whose model is configured there |
| `langsmith_run_experiment` | edit | a dataset's examples run through this server's agents, as the LangSmith experiment `<dataset> @ <LANGSMITH_REVISION_ID>`, and scored by the agent's code evaluators in its sandbox; `rescore` scores the experiment's runs again instead |
| `skill_eval_library` | read | a shipped skill library's skills and the agents that load it (from the agent records, by the builder's rule: `skill_sources`, `user-skills` for authoring, a searchable mount for knowledge, a tensors mount for tensors), each with its tenants and whether it serves the calling run's, and the default agent for its examples |
| `skill_eval_examples` | edit | one skill's examples, typed (`kind`, `request`, `expected`, `must`, `must_not`, `expected_trajectory`, `agent`), written into `/knowledge/skill-evals/<library>/dataset.json` as the JSON LangSmith takes, in place of the skill's earlier ones, with the skill-corpus workflow's stock evaluators (`skill_used.py`, `trajectory.py`) beside it; an agent that doesn't load the library is refused |

**The guards say what to fix.** A refused call names what's wrong and what to do instead: `skill_eval_examples` names
each example and field to change (an agent that doesn't load the library comes back with the ones that do); an
upload that isn't JSON names the line and, for an object closed with `]`, the bracket; an upload of a skill-corpus
example whose agent doesn't load its library names the agents that do (with the agent records); a code evaluator
without a top-level `perform_eval(run, example)` is told the contract and the stock template
(`/workflows/skill-corpus/evaluators/skill_used.py`).

**The experiment** runs each example as a real run of `inputs.agent` on `inputs.messages`, on the server the builder
names (`HARNESS_AGENT_SERVER`), with the calling run's token, as a team leader starts its members: it acts for the same
person in the same tenant, and the server's policy decides as for any run. Four run at a time, and one that hasn't
answered in 15 minutes is cancelled. The experiment keeps each run's outputs (`answer`, `tool_calls`, `skills_read`,
`errors`, from its thread's messages), its error (a failure, a cancellation, or a pause for a person nobody answered)
and the agent run's thread and run ids, against its example. A call runs the examples the experiment hasn't (20 by
default, at most 50), so the agent calls it until none is left and a stopped run loses only what was in flight; a new
harness revision is a new experiment. An example the server refuses (403, 404 or 422: another tenant's agent, the
policy) is `cannot_run` and isn't tried again in this process; one lost on the way (`not_run`) is tried by the next
call. Each `.py` file in `evaluators` that defines `perform_eval(run, example)` scores
the call's runs in the team sandbox (model-written code never runs in the server), two minutes each, and its results
become feedback named after the file. An example's run is marked (`configurable.skill_eval`), and its own
`langsmith_run_experiment` refuses, so an experiment never starts another. The examples' runs use their agents' tools
and memory as any run does.

## The team sandbox

An agent whose record names `harness.sandbox` works in a sandbox its team shares (`agents.capabilities.Sandbox`,
`backend.claims.TeamSandbox`): a disposable pod from the harness's warm pool (kubernetes-sigs/agent-sandbox,
`harness-python` in `harness-sandboxes`), with its files at `/workspace/`. The sandbox is the agent's own backend, under
its memory mounts, so its file tools read and write there, Deep Agents' offloads land there, and `execute` runs commands
there.

| Tool | Effect | What |
|---|---|---|
| `fetch_repository` | read (egress: `api.github.com`, `codeload.github.com`) | `repository` (`owner/name`), `ref` (a branch, tag or commit; the default branch when empty), `path` (one directory of a large repository) |
| `execute` | Deep Agents' own | a shell command in the workspace; past its timeout it exits 124 |
| `inspect_skill`, `stage_skill_resources` | read; edit (the sandbox) | any shipped skill's directory (`/skills/<library>/<skill>`): its structure, links and Python syntax checked, and a copy of it in the workspace to run its scripts with `execute` |
| `ls`, `glob`, `grep`, `read_file`, `write_file`, `edit_file` | Deep Agents' own | files under `/workspace/` (and the agent's mounts) |

- **One per team:** every run of the team's agents, a leader's and its members', in a tenant shares one sandbox, so a
  repository one fetches the others read at the same path. The team is the record's `metadata.memory_team`, else the
  agent itself. The claim is named after the tenant, the team and the window of `HARNESS_SANDBOX_TEAM_SECONDS` (six
  hours) the run started in, so every server process finds it; a run keeps that window's sandbox to its end, and the
  claim lasts that window and one more. A run that starts after that gets a new, empty one.
- **Repositories:** the server fetches the commit's archive from GitHub itself, keeps the files under `path`, and
  unpacks them in the sandbox at `/workspace/repos/<owner>/<repo>/` (`@<ref>` for a named ref), with `.fetched.json`
  beside them (repository, ref, commit, its date, path, when). With `HARNESS_REPOS_GITHUB_APP_ID`, `_KEY` and
  `_INSTALLATION_ID` set it reads as that GitHub App's installation, so private repositories it is installed on are
  reachable; without them, public ones only, anonymously. The token never leaves the server. Asked again for the commit
  already there, it fetches nothing. Archives are capped at `HARNESS_REPOS_MAX_BYTES` (512 MiB), the files kept at
  `HARNESS_REPOS_MAX_FILES_BYTES` (1 GiB); links and special files are left out.
- **Commands:** they reach sandboxd's `ProcessService.Execute` over gRPC, with the request and reply encoded in
  `backend/sandbox.py`, so the platform image needs `grpcio` but not the protobuf 7 runtime the client's `grpc` extra
  brings (NeMo Retriever's `nvidia-riva-client` pins protobuf 6).
- **No network of its own:** the pool's template allows no egress, so repositories come in through
  `fetch_repository`, never a `git clone` in the sandbox. The sandbox is disposable, and the server's policy lets
  commands in it run without a person, unless a record's `interrupt_on` names `execute`.

## Agents over A2A (`harness.agents`)

An agent whose record names `harness.agents` knows the agents online in the estate and can hand one work
(`tools/agents.py`, `agents.capabilities.Agents`). agent-protocol serves every agent over A2A 1.0 beside its
LangGraph routes: one agent card at `/.well-known/agent-card.json`, whose skills are the agents it serves now, and
JSON-RPC at `/a2a`. The harness talks to it with `a2a-sdk`'s client (the `platform` extra).

| Tool | Effect | What |
|---|---|---|
| `agents_online` | read | the agents the server serves now, from its card: each one's id, what it does, the tenants it serves (its card skill's `tenant:<id>` tags), and its skills |
| `wake_agent` | outward | `agent_id`, `request`: a message that starts the agent's run and returns at once with the task and its context; `context` continues an earlier task's conversation |
| `agent_task` | read | a task's state: working, its answer once done, what it asks when it waits for a person (and the interrupts), or why it failed |
| `answer_agent` | outward | the answer to what a waiting task asks, which resumes it: `decision` (`approve`, `edit`, `reject`, `respond`) for an approval, with `answer` as its message, or `answer` alone for a question |

- **Always knows who is online:** `KnowsAgents` ends the system prompt with the agents online (less the agent
  itself), read from the card at most every five minutes, so the prompt holds still between reads and the prefix
  cache with it. When the card can't be read, the agent works without the list.
- **One conversation per piece of work:** the message's `contextId` is the woken agent's thread, so a later message
  on the same context picks up where it was. The board's dispatcher gives each card its own
  ([BOARD.md](BOARD.md#cards-handed-to-agents-board-dispatch)).
- **Who it acts for:** calls go to the server the builder names (`HARNESS_AGENT_SERVER`) with the calling run's token
  (`RunHeaders`), so the run it starts acts for the same person in the same tenant, and the server's policy decides
  as for any run. An agent that serves only other tenants is reached by naming its tenant (`X-Tenant`, from the
  card's `tenant:<id>` tags), which agent-protocol honours only for runs acting for someone `APS_ANY_TENANT` lists
  (the estate's owner, and its schedules); anyone else's call is refused there.
- **Errors are answers:** an agent that isn't online, a refusal or a timeout comes back as `{"error": ...}`, so the
  model can choose another way.

## Change management (`harness.changes`)

An agent whose record names `harness.changes` may do anything its tools allow, and asks a person once per change to
the estate, not per tool call (`middleware/changes.py`, `agents.capabilities.Changes`). Reading, searching, its
sandbox, its own files, the board and preparing a pull request run freely. A tool whose effect is `mutate` (merging,
applying, deleting, writing a production database: as the operator classes each MCP server's tools in `HARNESS_MCP`'s
`effects`) runs only inside an approved change:

| Tool | Effect | What |
|---|---|---|
| `request_change` | outward | `title`, `plan` (the steps and the tool calls), `checked` (a dry run, a diff, tests), `rollback`: the run stops for a person, as LangChain's human-in-the-loop interrupt with approve and reject |
| `close_change` | edit | `outcome`: what happened (applied, verified, rolled back); the next change is asked for again |

- **Approved**, the change is the run's (`change` in its state, `{title, approved_at, until}`) for eight hours or
  until it is closed, and every `mutate` call in it runs. **Rejected**, the agent gets the person's words and
  changes nothing.
- **Outside a change**, a `mutate` call doesn't run: the model is told to ask for the change first.
- **Where the person answers:** the interrupt is LangChain's, so any client of the agent server that shows
  interrupts answers it (the thread's `interrupts`, A2A's `input-required`, `answer_agent`). For a run the board
  woke, the dispatcher puts it on the card, and the console's approve or reject resumes it. The estate console's own
  chat still talks to the ops service, so it can't answer one yet.
- **No tool-level approvals beside it:** the infra policy adds no Cedar `ask` rules for an agent with change
  management, and its record names no `interrupt_on`. The policy still denies what no one may do.
