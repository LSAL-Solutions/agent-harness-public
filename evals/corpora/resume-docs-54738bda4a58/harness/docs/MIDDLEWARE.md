# Agent middleware: what runs where

Every registry agent, team leader and member is built by one builder from its record (`agents/`), through one
`assemble` step. So each piece of LangChain's and Deep
Agents' built-in middleware has one place in the harness: a capability in `standard()`, an option on the record, or
nowhere, for a reason. Code: `agents/capabilities.py`, `middleware/recovery.py`, `middleware/options.py`,
`middleware/members.py`, `agents/builder.py`, `context/fleet.py`.

## Where middleware lives

| Layer | Middleware |
|---|---|
| Registry agents (single agents, team leaders, members), served by agent-protocol | the capabilities in `standard()`, in their order, plus what the record turns on |
| agent-protocol | none: it serves graphs, and carries what their middleware raises (interrupts, errors) to each protocol |
| Platforms (the résumé, Quantlay, the GTM team, the ops board, Axis Learning) | their agents' records: route, `interrupt_on`, `memory`, `skill_sources`, `middleware`. Nothing per platform in code |

## On every agent

In `standard()`'s order (the first is the outermost wrapper):

| Capability | Middleware | What it does |
|---|---|---|
| `ToolErrors` | LangChain's `ToolErrorMiddleware` | A tool that raises becomes an error `ToolMessage` naming the tool and the exception's type, and the model decides what to do. Without it, any exception but bad arguments ends the run, so an MCP server timing out failed the whole task. The exception's own message stays out, since it may carry internal detail. First, so it catches what the other tool middleware raise too |
| `Memory`, `Context`, `Mcp`, `Knowledge`, `Typed` | Deep Agents' filesystem, memory, skills and summarization; the knowledge skill and rubric; the typed head | as [AGENTS.md](AGENTS.md) describes |
| `Retrieves` | `RetrieveFirst` (harness) | For an agent whose record names `metadata.retrieve_first`: the latest human message, without the section trailer, is searched in those mounts before the run, and each mount's passages that fit its own budget follow it on each model call, under "Here is the information from the knowledge base for this question", a section per mount in the order named (never in the saved history). The model has `search_knowledge` from its first call (`Knowledge` binds it for such an agent, where it is otherwise a skill tool shown once the skill is read) for what it chooses to look up, and for the archive, which the block names only when it holds something (an archive is empty until a corpus supersedes a file). A mount whose search fails adds nothing and is logged; the others still answer. Between the search and the budget sits the agent's ranker, `metadata.retrieve_first_ranker` (below): the search's own cosine order unless the record says another |
| `ToolRetries` | LangChain's `ToolRetryMiddleware` (as `ReadToolRetry`) | A read-only tool (its record says `read`, and Deep Agents' `ls`, `read_file`, `glob`, `grep`) retries a transient failure twice with backoff. A tool that changes or sends something never retries on its own: its first try may have landed |
| `Agents` | `KnowsAgents` (harness) | For `harness.agents`: the agents online in the estate at the end of the system prompt at each model call, read from the agent server's A2A card at most every five minutes, so the prompt holds still between reads ([AGENT_TOOLS.md](AGENT_TOOLS.md#agents-over-a2a-harnessagents)) |
| `Changes` | `ChangeManagement` (harness) | For `harness.changes`: a tool whose effect is `mutate` runs only inside a change a person approved once with `request_change` (LangChain's human-in-the-loop interrupt), until `close_change` or eight hours; outside one, the model is told to ask for the change first ([AGENT_TOOLS.md](AGENT_TOOLS.md#change-management-harnesschanges)) |
| `SkillTools` | Deep Agents' `SkillsMiddleware`, with the tools the agent's libraries bring | `check_guide` (`axis-learning`) is shown once the model reads the skill that lists it ([PLATFORM_CALLS.md](PLATFORM_CALLS.md)) |
| `Platforms` | `PlatformCalls` (harness), and Deep Agents' `RubricMiddleware` where neither the record nor `Workflows` gives one, on `HARNESS_GRADER` | The run's platform's text at the end of the system message, and a call's text and rubric for a run whose input names one ([PLATFORM_CALLS.md](PLATFORM_CALLS.md)); any run that brings a rubric is graded |
| `Workflows` | `FollowWorkflow` (harness), and Deep Agents' `RubricMiddleware` where the record names no rubric | A run whose input names a shipped workflow starts with its steps as the to-do list and its rubric as the run's; each model call's system prompt names the workflow, its steps and the rubric, unchanged through the run so vLLM's prefix cache holds ([WORKFLOWS.md](WORKFLOWS.md)) |
| `Planning` | LangChain's `TodoListMiddleware` | `write_todos`, for team leaders, agents on the `plan` route and agents that run workflows. Deep Agents 0.7.23 no longer gives it to every agent |
| `Members` | `MemberWaits` (harness) | A leader's `check_async_task` and `list_async_tasks` say what a member waiting for a person asks, and follow the member's next run once the person answers (below) |
| `Approvals` | `PolicyApprovalMiddleware` (LangChain's `HumanInTheLoopMiddleware`) | the run's Cedar policy and the record's `interrupt_on`, in one pause per turn ([AGENT_TOOLS.md](AGENT_TOOLS.md#policy-approvals)) |
| `Options` | what the record turns on (below) | after `Approvals`, so a call over a limit is stopped before anyone is asked about it |
| `Routing` | `SwitchyardRoutingMiddleware`, or LangChain's `ModelFallbackMiddleware`; then `ModelRetryMiddleware` and the endpoint circuit breaker; then the record's `tool_search` | On a route, Switchyard picks each call's model ([MODEL_ROUTING.md](MODEL_ROUTING.md)). Pinned to one model, a failed call falls back to the fleet's models that take everything it takes and hold its window, smallest first (Lightning's: Omni, then Super; Omni and Super have none). An agent on a route of the frontier model alone has no fallback and no judge: a failed call retries on the frontier and never reaches the fleet ([MODEL_ROUTING.md](MODEL_ROUTING.md#the-frontier-model-alone)). Timeouts go directly to failover or fallback; other transient failures retry on that model. Three consecutive timeout or connection failures open that model's endpoint for five minutes, so later calls skip it in the route or fallback order |

**Rankers for retrieve-first.** `RetrieveFirst` searches each named mount for its best 24 passages by cosine, then a ranker orders
them and the mount's budget (8 passages, 4 documents, 6,000 tokens) admits from the top. The ranker is the record's
`metadata.retrieve_first_ranker` (`agents.profiles`: a deployment's `rankers`, or an eval arm's `ranker`); an agent that sets none
is as it was. The block's format, the budgets and the order of the mounts do not change, so two rankers differ only in which
passages the budget meets first. The same code (`retrieval/rankers.py`, `rank`) is what the in-process eval runs
([EVALS.md](EVALS.md#rankers)).

| `retrieve_first_ranker` | The order | Settings |
|---|---|---|
| `cosine` (default) | the search's own | none |
| `rerank` | a cross-encoder (NVIDIA `llama-nemotron-rerank-1b-v2` on vLLM) scores each passage against the question: `POST {HARNESS_RERANK_URL}/rerank` with `{model, query, documents}`, the answer's `results[].index` and `relevance_score` | `HARNESS_RERANK_URL`, `HARNESS_RERANK_MODEL` (`llama-nemotron-rerank-1b-v2`), `HARNESS_RERANK_TIMEOUT_SECONDS` (10) |
| `euler_frenet` | the candidates as an evidence graph, ranked by the Euler-Frenet kernel (`retrieval/euler_frenet.py`): reward minus cost for each candidate's walk toward the question, pulled by links, lineage, corrections and nearness. The graph's rules, and what the corpus has and has not for them, are in `retrieval/rankers.py` | `HARNESS_EMBED_URL` (the candidates and the question are embedded again, with the model's prompts), `HARNESS_RANKER_AUTHORITY` |

A ranker never fails a run: one that cannot run (a rerank server that is down or unset, an embedding model that errors, an
answer that is malformed) logs a warning and leaves the cosine order, and an unknown name is refused when the agent is built. The
in-process eval is stricter: it raises, so an arm that fell back is an error and not a copy of the cosine arm.

**What retries.** Read-only tools and model calls use `recovery.transient`: connection and timeout errors, a
provider's retryable `ModelError`, and HTTP statuses that say to try again (408, 425, 429, 5xx). Model retries
exclude timeouts; 429/5xx retries remain unchanged. ChatNVIDIA reports statuses as `[503] ...`, and httpx, OpenAI
and Anthropic errors are recognized by class name. A bad request, a context that's too long or a tool's own error
never retries.

**No general-purpose subagent.** The fleet's harness profile (`register_fleet`, which the builder calls) turns off
Deep Agents' general-purpose subagent, so fleet agents have no `task` tool. The harness's agents hand work to async
members, each its own agent with its own approvals, and the general-purpose subagent would run the agent's tools
without them.

## What a record turns on

`AgentVersion.middleware`: each is off unless named, with LangChain's own parameter names, and `model` for a fleet
card (the route's judge, else the agent's own model, by default). A setting that names a tool must name one the
agent has.

| Name | Middleware | Settings |
|---|---|---|
| `model_call_limit` | `ModelCallLimitMiddleware` | `thread_limit`, `run_limit`, `exit_behavior` (`end`, `error`) |
| `tool_call_limit` | `ToolCallLimitMiddleware`, one per entry | a list: `tool_name` (none: every tool), `thread_limit`, `run_limit`, `exit_behavior` (`continue`, `error`, `end`) |
| `pii` | `PIIMiddleware`, one per type | a list: `pii_type` (`email`, `credit_card`, `ip`, `mac_address`, `url`, or a name with a `detector` regex), `strategy` (`block`, `redact`, `mask`, `hash`), `apply_to_input`, `apply_to_output`, `apply_to_tool_results` |
| `context_editing` | `ContextEditingMiddleware` with `ClearToolUsesEdit` | `trigger` (tokens), `keep`, `clear_at_least`, `clear_tool_inputs`, `exclude_tools`, `placeholder` |
| `tool_selector` | `LLMToolSelectorMiddleware` | `model`, `max_tools`, `always_include` |
| `rubric` | Deep Agents' `RubricMiddleware` (beta), and the record's rubric for a run that names none (a workflow's replaces it). The grader reads the agent's files (`ls`, `read_file`, `glob`, `grep` over its backend) to check what the answer says it wrote, and a tool that fails tells it rather than ending its turn | `rubric` (the text), `model` (the grader), `max_iterations` |
| `tool_search` | `FrontierToolSearch`: LangChain's `ProviderToolSearchMiddleware` on the calls whose model has server-side tool search (the frontier model) | `tools`: the tools to defer. Calls to the vLLM fleet keep every tool as it is |
| `parallel` | NVIDIA's LangGraph compiler, parallel mode (`builder.parallel`) | a `graph` kind only: `true` runs the graph's independent steps at once |

```python
AgentVersion(agent_id="visitor-guide", kind="deep-agent", description="...", route="research",
             middleware={"model_call_limit": {"run_limit": 30},
                         "pii": [{"pii_type": "email", "strategy": "redact"}]})
```

Where they fit: call limits and PII on visitor-facing platform agents; context editing on small windows with many
tool results; a tool selector only for very large tool sets, since it changes the tool list every
turn and so the prefix vLLM caches; a rubric for agents with a definition of done; tool search only where the
frontier model serves calls.

## A leader and members that stop for a person

A member's own approvals pause its own run on the agent server. The person it acts for answers on the member's
thread (agent-protocol's `command.resume`, `input.respond` or A2A), which resumes it in a new run. Deep Agents'
async task tools only know the run they started, so `MemberWaits` reads the member's thread for a stopped run:

- **Waiting:** the check reports `waiting_for_person`, with what the member asks (tool, arguments, description) and
  that the person answers on the member's thread. Updating or cancelling the task would drop the question, and the
  check says so.
- **Answered:** the task follows the thread's newer run, so a later check reports it and its result.

## Not used, and why

| Middleware or library | Why not |
|---|---|
| LangChain's `ShellToolMiddleware` | an agent with `harness.sandbox` runs commands through its team sandbox's `execute` (agent-sandbox pool), with a call scope that never runs a command twice |
| LangChain's `FilesystemFileSearchMiddleware` | Deep Agents' filesystem already has `glob` and `grep` over the agent's backend |
| LangChain's `LLMToolEmulator` in production | a bench adds it (`Emulated`, last), so an LLM answers for the tools it names |
| `langchain-nvidia-switchyard` | NVIDIA's own Switchyard middleware is experimental, buffered only (no token streaming), rejects images and video (the `vision` route needs them), has no retry or failover, and needs Switchyard built from source. The harness's `SwitchyardRoutingMiddleware` covers routing |
| `langchain-nvidia-openshell` | an alpha sandbox backend; the harness uses agent-sandbox |
| `langchain-nvidia-trt` | Triton TensorRT; the fleet serves on vLLM |
| `langchain-nvidia-langgraph`, speculative mode | it gives up checkpoints, streaming and interrupts. Parallel mode is the `parallel` option. The package isn't on PyPI yet: install it from langchain-nvidia's `libs/langgraph` (with `nvidia-nat-app`) where a graph uses it |
