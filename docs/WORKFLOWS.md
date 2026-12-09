# Workflows and the general team

A **workflow** is a piece of work a team runs again and again, kept as a file: its steps, the agent that runs it,
and the rubric its result is graded against. The **general team** is the harness's research swarm. Its planner runs
on Super, plans the work, sends it out to two Lightning researchers and an Omni researcher, and
writes the result up from their summaries. The first workflow, `skill-corpus`, has the team evaluate every shipped
skill in the harness and write the eval corpus for LangSmith. Everything runs on the local fleet, through the agent
server, so LangSmith traces each run.

## Workflows

The shipped workflows live in [`src/agent_harness/workflows/`](../src/agent_harness/workflows/README.md), one
directory each with a `WORKFLOW.md`: YAML frontmatter (`name`, `description`, `agent`, `todos`, `rubric`, and
optionally `publish`), then the instructions. `backend/workflows.py` reads and checks them, and `tests/test_workflows.py` checks every one.

An agent with the `workflows` memory scope reads them at `/workflows/`, read-only. A run follows a workflow when
its input names one:

```json
{"workflow": "skill-corpus", "messages": [{"role": "user", "content": "Run the skill-corpus workflow."}]}
```

The run then does three things (`middleware/workflows.py`, `agents.capabilities.Workflows`):

- **The to-do list** starts with the workflow's steps (`todos`, LangChain's `TodoListMiddleware`). The agent keeps
  it current with `write_todos`. An agent with the scope gets the to-do list even if it doesn't lead a team.
- **The rubric** for the run is the workflow's, in place of the record's own. A rubric the run brought itself
  stays. When the agent finishes, Deep Agents' `RubricMiddleware` grades the answer against it. The grader is the
  record's (`middleware.rubric`: its model and `max_iterations`), or a default one where the record names none.
  It reads the agent's files (`ls`, `read_file`, `glob`, `grep` over the agent's backend) to check that what the
  answer says it wrote is there. Each criterion passes or fails with a gap:

  | Verdict | Meaning | Loops back? |
  |---|---|---|
  | `satisfied` | every criterion passes | no |
  | `needs_revision` | at least one fails; the grader's feedback goes to the agent, which runs again | yes |
  | `max_iterations_reached` | still failing at the record's `max_iterations` | no |
  | `failed` | the rubric can't be evaluated against the transcript | no |
  | `grader_error` | the grader itself raised (a model timeout, a malformed response) | no |

- **The system prompt** of each model call names the workflow, where to read it, the steps the to-do list started
  with, and the rubric. None of that changes during the run, so vLLM's prefix cache holds.
- **Publishing**, for a workflow that names where its report goes (`publish: {target, function}`, `tools/publish.py`,
  the `harness.publish` tool ref). The agent writes its report to a file (`write_file`, one JSON object) and its last step
  is the tool call `publish_report(path)`: small however long the report, because the model never writes it out a second
  time as an argument (vLLM's streaming parser delivers a large object argument only when it is complete, minutes of
  silence). The file is read, checked against the report's model (`tools/quantlay_report.py`, a Pydantic model of the
  datastore's contract) and goes to the target's database for the run's tenant: `select <function>(answer, request,
  provenance)`, through a login that can run nothing else. `HARNESS_PUBLISH_DSNS` names the databases,
  `{"<target>": {"<tenant>": "postgresql://..."}}`. The request is the data of the event that started the run
  (agent-protocol's `aps_event`), else the first JSON object in its first message. A file that isn't JSON comes back with
  its line and column and the text around it, one of the wrong shape with each field named, and a refusal of the database
  (SQLSTATE class `PB4`) with every problem; the agent mends the file with `edit_file` and calls again with the same path,
  as often as it needs. Anything else comes back as "not published" with the reason. The run's policy is asked first
  (`publish.<target>`, effect `outward`). Nothing else steers the run: no reminder to publish and no check at the end, so
  the run ends when the model stops calling tools. A workflow without a `rubric` has none.

`workflow` asks for one run: it is cleared once followed. On a checkpointed thread, as every agent-protocol thread
is, a follow-up keeps the to-do list where the agent left it, and keeps the rubric until a run brings another.

## Quantlay game-report workflow

`quantlay-game-report` runs on `quantlay-report-writer`, one agent in the `quantlay-research` profile group: no team, no members and no rubric. It reads the ready event's frozen research input and the data API, researches the matchup on the public web and in TensorStore, writes a standalone pregame or checkpoint article, and ends with `publish_report`.

Quantlay's pipeline starts the workflow: when it publishes a week (a pregame request per game) and at a game's checkpoints, it posts a ready event to the agent server, and a declared subscription (`APS_SUBSCRIPTIONS`) runs the agent on it, one game at a time per environment. The event's data is the pinned `QuantlayResearchReadyV1` request, with where to read the sealed data (`dataUrl`), the public base sources cite (`dataPublicUrl`) and the game's published editions (`reportsUrl`). The agent writes `QuantlayResearchReportV2` JSON to `/knowledge/game-reports/<request.id>/report.json` and calls `publish_report` with the path; the database's contract check accepts it or names every problem.

Install this profile in its own internal research tenants (`quantlay-research-lab`, `quantlay-research-prod`) with explicit model/tool grants. The current platform tensor URL is lab; production requires an admitted matching source binding. This does not change the `quantlay-desk` reader persona or its permissions. The datastore and its contract are in `quantlay-infra/apps/quantlay-reports/`; the ready events in `quantlay/deploy/data/research-*.mjs`, and the Report tab in `lib/features/reading/research_report*.dart`.

## General-team seats

| Seat | Model | Memory | Does |
|---|---|---|---|
| `general-planner` (team leader) | `nemotron-3-super` | `org`, `project`, `team`, `agent`, `knowledge`, `libraries`, `workflows` | Plans, briefs and swarms the researchers, checks their summaries, and writes the result. Its record's rubric (sources, files, disagreements, what's open) grades every answer, unless a workflow's replaces it, with up to 3 rounds |
| `general-lightning-1`, `general-lightning-2` | `nemotron-3.5-lightning` | `project`, `team`, `agent`, `knowledge` | Public sources on the web; they split the sources |
| `general-omni` | `nemotron-3-nano-omni` | as above | Diagrams, screenshots, scanned PDFs, slides, video, in repositories and on the web |

The profile group is `general` in [`profiles.json`](../src/agent_harness/agent_profiles/profiles.json), with its
prompts, [context](../src/agent_harness/agent_profiles/contexts/general.md) and memory seeds beside the others. The
whole team shares one knowledge base, `(tenant, "knowledge", "general")`, at `/knowledge/`, searchable by meaning,
and one team memory at `/memories/team/`. Each seat's model and tools come from the deployment, as for every profile.

## The skill-corpus workflow

[`skill-corpus/WORKFLOW.md`](../src/agent_harness/workflows/skill-corpus/WORKFLOW.md) evaluates every skill the
harness ships, **in the harness**, and writes the eval corpus to LangSmith. It covers the whole skills
directory (every library, NVIDIA's 402 included), a run at a time: `/memories/team/skill-evals/INDEX.md` has a row per
skill and is the loop's state, so each run continues where the last one stopped, researches about 60 skills, writes
what is ready and ends, and the schedule starts the next.

For each skill a researcher writes `/knowledge/skill-evals/<library>/<skill>.md`:

| Section | What it says |
|---|---|
| Expectation | When it should be used and when not, what it tells the agent to do, what it should produce |
| Outcome quality | What a good result is and how to judge it |
| Errors | What broke when its scripts ran, unclear instructions, steps too exact for a local model |
| Tool calls | Every tool, script, binary, package, MCP server, host and path it uses, and whether its agents have it |
| Harness gaps | What the harness lacks for it, and the change that would close each |
| Verdict | works, works with changes, broken, or not for this harness, and keep or drop |
| Evidence | The files read and the commands run, with their exit codes |

The researchers test each skill where it runs: `inspect_skill` checks its directory, `stage_skill_resources` copies it
into the team's sandbox, and `execute` runs its scripts there. When a library's skills are all researched, the planner
writes its evaluation corpus under `/knowledge/skill-evals/<library>/`, following the `langsmith-dataset` and
`langsmith-evaluator` skills it loads (`/skills/langsmith/`): `dataset.json` (a JSON array accepted by
`langsmith dataset upload`, with requests that should use each skill, a near miss, an edge case and a trajectory where
the tool calls have a fixed order) and `evaluators/` (code evaluators and LLM-judge prompt and schema files). It
uploads them with its `harness.langsmith` tools: the dataset as `Skills: <library>` and each code evaluator as
`<library>-<evaluator>`,
after reading real runs of the library's agents with `langsmith_traces` so the evaluators' fields are the runs' own.
The judges stay files: their model is in LangSmith, where a person creates them. Then it runs the corpus through the
agents that load the library with
`langsmith_run_experiment`: each example a real run of its agent on this server, the experiment
`Skills: <library> @ <harness revision>` in LangSmith, each run scored by the code evaluators in the team's sandbox, a
call at a time until none is left; what the runs showed goes into the skills' notes, and the rows are marked
`evaluated`. Only agents in the planner's tenant run (`estate-internal`): the server refuses the examples of
`quantlay-desk`, `resume-ask` and `family-assistant`, each in a tenant of its own, and they come back as
`cannot_run`; a library no agent loads has examples with no agent, which wait. When every row is done it writes
`GAPS.md`, an evaluator skill (`skill-evaluator/SKILL.md`) and `SUMMARY.md`. None of it goes under `/library/`, where
the agents under test read.

It runs in Deep Agents' [orchestration patterns](https://docs.langchain.com/oss/python/deepagents/dynamic-subagents#patterns),
which the planner's prompt teaches on its async task tools (`start_async_task`, `check_async_task`,
`update_async_task`): a *loop until done* over the index across runs; each wave *classify and act* (each skill to the
researcher for its kind) and *fan-out*; *adversarial verification* of the verdicts that decide keep or drop (a second
researcher re-checks the evidence); each library's corpus a *synthesis*, its judge prompts *generated and filtered*,
its experiment a *loop until done* over its examples; and `GAPS.md` a *loop until done* over the notes. The
interpreter's `task()` dispatch (`langchain-quickjs`) isn't used: it calls synchronous subagents, and a team's members
are asynchronous ones on the agent server.

A run of an example is a run on the agent server for `inputs.agent` with `inputs.messages`; the evaluators read its
outputs as `answer`, `tool_calls`, `skills_read` and `errors` (`tools.langsmith.run_outputs`). The runs are real: they
are traced to `agent_harness` like any run, and they can write to their agents' memory as any run can.

**Taking it out:** the notes and the corpus are in the team's knowledge base, `(estate-internal, "knowledge",
"general")`, and the index in its memory, `(estate-internal, "team", "general")`:

```bash
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.backend.export \
    estate-internal knowledge general --prefix /skill-evals/ > skill-evals.tar.gz
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.backend.export \
    estate-internal team general --prefix /skill-evals/ > skill-evals-index.tar.gz
```

**Why:** the initial approach put evaluation corpora in skill libraries, where agents under test could read expected
answers. The workflow keeps its evaluation data in team knowledge instead, and tests what works, what the harness
lacks, and the corpus to evaluate the skills by.

## Skill libraries

Each skill library lives in `(tenant, "library", <library>)` and is mounted at `/library/<library>/`. The `library`
scope reads the skill libraries an agent loads (or those `metadata.libraries` names); the general planner's
`libraries` scope reads every shipped skill library. Both scopes are read-only, and every library is searchable by
meaning with `search_knowledge`. Curated files are loaded outside runs with
`python -m agent_harness.backend.library <tenant> <library> <files>`; evaluation notes, datasets and evaluators
belong under `/knowledge/skill-evals/`, not in libraries read by agents under test.

## Setting it up

1. **The harness** (this repository): merging builds the platform image with NeMo Retriever and its tokenizer, and
   CI promotes it.
2. **The deployment** (quantlay-infra, `platform/agent-harness/12-agent-server.yaml`): install the group, with each
   seat's model and tools, in `HARNESS_AGENT_PROFILES`, and schedule the workflow in `APS_SCHEDULES`:

   ```json
   {"tenant": "estate-internal", "profiles": ["estate", "quantmodel", "quantmodel-data", "marketing", "engineering", "general"],
    "models": {"general-planner": "nemotron-3-super", "general-lightning-1": "nemotron-3.5-lightning",
               "general-lightning-2": "nemotron-3.5-lightning", "general-omni": "nemotron-3-nano-omni"},
    "tools": {"general-planner": ["harness.documents", "harness.sandbox",
                                  "harness.langsmith", "harness.researcher_status"],
              "general-lightning-1": ["harness.documents", "harness.sandbox", "mcp.searxng.*", "mcp.tavily.*", "mcp.playwright.*"],
              "general-lightning-2": ["harness.documents", "harness.sandbox", "mcp.searxng.*", "mcp.tavily.*", "mcp.playwright.*"],
              "general-omni": ["harness.documents", "harness.sandbox", "mcp.playwright.*", "mcp.chrome-devtools.*"]}}
   ```

   ```json
   {"agent_id": "general-planner", "every_minutes": 20, "tenant_id": "estate-internal",
    "input": {"workflow": "skill-corpus", "messages": [{"role": "user", "content": "Continue the skill-corpus workflow."}]}}
   ```

   A schedule runs as the platform caller `schedule`, on a new thread each time, the first time `every_minutes`
   after the server starts, and skips its turn while its last run is still going: every 20 minutes keeps the
   evaluations going back to back until the index is done. Every agent has `harness.sandbox` (its team's sandbox),
   so a skill can run its scripts wherever it is loaded.

   For the team's sandbox (`harness.sandbox`) the server needs the warm pool it already claims from
   (`05-agent-sandbox.yaml`) with a workspace big enough for a repository, and, to fetch the estate's private
   repositories, a GitHub App installed on them with Contents: read: `HARNESS_REPOS_GITHUB_APP_ID`, `_KEY` and
   `_INSTALLATION_ID` in the server's environment (the in-cluster GitHub MCP server's App does). Without them,
   `fetch_repository` reads public repositories only.
3. **A run now**, from anything with a platform key, through the LangGraph SDK (agent-protocol serves its
   thread-run routes):

   ```python
   from langgraph_sdk import get_client

   client = get_client(url="http://agent-server.harness.internal:2026", headers={"Authorization": f"Bearer {key}"})
   thread = await client.threads.create()
   run = await client.runs.create(thread["thread_id"], "general-planner", input={
       "workflow": "skill-corpus",
       "messages": [{"role": "user", "content": "Run the skill-corpus workflow for the marketing library."}]})
   ```

4. **The traces:** the agent server traces every run to LangSmith (project `agent_harness`), with the harness
   commit that served it as `revision_id`. A run's members are runs of their own, traced the same way, and the
   grader's calls are in the planner's trace with the verdict in its metadata.


Quantlay V2 reports also carry a game-specific `matchup`, `game_flow` or `turning_point` presentation. The site owns all typography, spacing, colors, surfaces and chart tokens. The workflow researches relevant video/photo sources and image display rights, produces one or two source-bound charts when justified, interleaves visuals with prose, and records unavailable media honestly. The independent reviewer checks these alongside football claims. No arbitrary styling or embeds are accepted.
