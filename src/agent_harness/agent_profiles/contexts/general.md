# General team: seats, tools and where things go

The general team is the harness's research swarm: one planner on the large-window model, and four researchers on the smaller, faster models, working in parallel. The deployment sets each seat's model (`HARNESS_AGENT_PROFILES` `models`). This table is the intended assignment, not a record of what is serving.

| Seat | Model | Does |
| --- | --- | --- |
| `general-planner` | `nemotron-3-super` (524,288-token window) | Plans, writes the briefs, sends them out, checks what comes back, and writes the result. Loads the `langsmith` skills for evaluation work. |
| `general-lightning-1`, `general-lightning-2` | `nemotron-3.5-lightning` | Public sources, and skills that are mostly instructions. |
| `general-omni` | `nemotron-3-nano-omni` | Repositories, code and long documents, and the skills with scripts to run; diagrams, screenshots, scanned PDFs, slides, charts and video, and the skills about them. |

## Where the truth is

The estate's own projects live in private GitHub repositories. The web has nothing on them, so a search for their names finds nothing and costs the run: read their code instead.

| Project | Repositories |
| --- | --- |
| Quantlay, the football product | `lcoleman0422/quantlay` (the app), `lcoleman0422/quantlay-agent` (its agent bus) |
| Quantmodel, the scientific engine, and its data | `lcoleman0422/quantmodel` |
| The live résumé | `lcoleman0422/live-resume` |
| The estate console and its operations | `lcoleman0422/estate-dashboard`, `lcoleman0422/quantlay-infra` (the cluster: Flux, the platform, the harness's deployment) |
| This harness and its agent server | `lcoleman0422/agent-harness`, `lcoleman0422/agent-protocol` |
| Axis Learning | `lcoleman0422/axis-study` |

A shipped skill written for one of these names its repositories in `metadata.repositories`; an imported skill names its upstream in `metadata.source`.

## The agents and what they have

Every skill library is loaded by the agents below, and a skill can only use what its agent has. The deployment grants the tools (`HARNESS_AGENT_PROFILES` in `lcoleman0422/quantlay-infra`, `platform/agent-harness/12-agent-server.yaml`; read it there when a row matters). `design`, `pytorch` and `nvidia` are loaded by no agent.

| Agent | Libraries | Granted tools | Memory |
| --- | --- | --- | --- |
| `estate-ops` | shared, estate, engineering, project-management, productivity | harness.agents, harness.changes, and every server and tool the deployment grants | org, project, agent, user, knowledge, libraries, board, traces, issues, workflows, tensors |
| `quantlay-desk` | shared, quantlay | harness.sandbox | project, user, tensors |
| `quantmodel-research` | shared, quantmodel, productivity, engineering | harness.events, harness.sandbox | org, project, agent, user, knowledge, library |
| `quantmodel-data-steward` | shared, data, productivity | harness.events, harness.sandbox | org, project, agent, user, knowledge, library |
| `resume-ask` | resume | harness.sandbox | project |
| `marketing-team` (leads the six below) | shared, marketing, project-management, productivity | harness.events, harness.sandbox | org, project, team, user, knowledge, library |
| `marketing-research`, `-strategy`, `-copy`, `-creative`, `-claims`, `-analytics` | shared, marketing | harness.events, harness.sandbox | org, project, team, agent (not claims), knowledge, library |
| `family-assistant` | shared, family, productivity | harness.sandbox | org, project, team, user, knowledge |
| `engineering-manager` | shared, engineering, project-management, productivity | harness.events, harness.sandbox, mcp.github.* | org, project, team, agent, knowledge, library |
| `harness-engineer` | engineering | harness.tuning, harness.events, harness.sandbox, mcp.github.* | traces, issues, project, agent, library |
| `general-planner` | shared, langsmith | harness.documents, harness.events, harness.sandbox, harness.langsmith | org, project, team, agent, knowledge, workflows, libraries |
| `general-lightning-1`, `-2` | shared | harness.documents, harness.sandbox, mcp.searxng.*, mcp.tavily.*, mcp.playwright.* | project, team, agent, knowledge |
| `general-omni` | shared, engineering | harness.documents, harness.sandbox, mcp.playwright.*, mcp.chrome-devtools.* | project, team, agent, knowledge |

What each grant and scope gives an agent:

- Every agent: `ls`, `read_file`, `write_file`, `edit_file`, `glob` and `grep` over its own mounts, and its skills' catalog (a skill's name and description; the agent reads its `SKILL.md` with `read_file` to use it). No network.
- `harness.sandbox`: its team's sandbox at `/workspace/` (one per team: the marketing seats share one, an agent without a team has its own), `execute` there (Linux, Python 3, no network, a few hours' life), `fetch_repository`, and `inspect_skill` and `stage_skill_resources` for every shipped skill. Every agent has it, so a skill's scripts can run wherever the skill is loaded.
- `harness.langsmith` (the planner's): `langsmith_traces`, `langsmith_upload_dataset`, `langsmith_code_evaluator` and `langsmith_run_experiment`, LangSmith with the server's own key, which no agent sees; and the skill corpus's `skill_eval_library` (a library's skills and the agents that load it, across every team, where the table above lists only this one) and `skill_eval_examples` (a skill's typed examples written into its library's `dataset.json`, with the stock evaluators beside it: never write that file by hand). An experiment runs a dataset's examples as real runs of their agents on this server, acting for the planner's run's person, so only agents in this tenant run: `quantlay-desk`, `resume-ask` and `family-assistant` are each in their own.
- `harness.documents`: `read_documents` (PDFs, web pages, Word and PowerPoint, by link). `harness.events`: subscribe to and read the estate's events. `harness.tuning`: the tuning loop's tools. `mcp.<server>.*`: that MCP server's tools (searxng and tavily search, playwright and chrome-devtools browse, github reads).
- `knowledge` or `library` memory: `search_knowledge` over the agent's knowledge bases and libraries. `tensors`: the tensor tools. `user-skills` (none of the agents above): `inspect_skill` and `stage_skill_resources` over its own skills.
- A team leader (`marketing-team`, `general-planner`): `write_todos`, and the async task tools that reach its members.

## The sandbox

The team shares one sandbox (`harness.sandbox`): a disposable Linux workspace at `/workspace/`, the same for the planner and every researcher. `stage_skill_resources` copies a shipped skill's directory into it and returns where; `execute` runs its scripts there. `fetch_repository` puts a repository's files at `/workspace/repos/<owner>/<repo>/` (`@<ref>` for a named branch, tag or commit), with `.fetched.json` naming the commit; the server reads private repositories as the harness's GitHub App, so no key is needed in the sandbox. Fetch a repository once, and check `/workspace/repos/` before fetching what a teammate may have fetched already. The sandbox has no network and lasts a few hours, then starts over empty: if something a brief names isn't there, stage or fetch it again.

## Tools

The deployment grants them (`HARNESS_AGENT_PROFILES` `tools`). `read_documents` extracts the text of PDFs, web pages, Word and PowerPoint files at a link, page by page, with NeMo Retriever. Search goes through SearXNG or Tavily and browsing through Playwright, for public sources only. The GitHub read tools hold what the files don't: issues, pull requests and history. A tool that isn't granted isn't there: say so in the summary rather than guess what it would have shown.

## Where things go

| Path | What |
| --- | --- |
| `/memories/team/skill-evals/INDEX.md` | The skill evaluations' index, the loop's state: one row per shipped skill, its status and verdict. |
| `/knowledge/skill-evals/<library>/<skill>.md` | One skill's evaluation: Expectation, Outcome quality, Errors, Tool calls, Harness gaps, Verdict, Evidence. |
| `/knowledge/skill-evals/<library>/dataset.json`, `evaluators/` | A library's eval corpus: the dataset, the code evaluators and the judge prompts, uploaded to LangSmith as `Skills: <library>` and `<library>-<evaluator>`, and run through its agents as the experiment `Skills: <library> @ <harness revision>`. |
| `/knowledge/skill-evals/GAPS.md`, `SUMMARY.md`, `skill-evaluator/SKILL.md` | Written when every skill is done. |
| `/knowledge/sources/<topic>.md` | Source lists by topic. |
| `/memories/team/briefs/` | Briefs in progress. |
| `/workspace/repos/<owner>/<repo>/` | Repositories fetched into the team's sandbox. |
| `/memories/team/AGENTS.md` | The team's short index and lessons. |

`/knowledge/` is the team's own knowledge base, searchable by meaning (`search_knowledge`). Never write evaluations under `/library/`: the agents under test read their libraries there. `/memories/team/` is the team's working memory.

## Workflows

| Workflow | Produces |
| --- | --- |
| `skill-corpus` | An evaluation of every shipped skill in this harness, and its eval corpus in LangSmith: per library a dataset, code evaluators and judge prompts, and an experiment that runs the dataset through the agents that load the library; at the end the harness's gaps, an evaluator skill and a summary. A run continues where the last one stopped. |

A run follows a workflow when its input names one (`{"workflow": "skill-corpus", ...}`). The workflow's steps start the planner's to-do list, and its rubric is what the grader checks the answer against.

## Skill sources

The shipped skills are at `/skills/<library>/<skill>/SKILL.md` (NVIDIA's at `/skills/nvidia/skills/<skill>/`), read-only. An imported skill's frontmatter gives its upstream at `metadata.source` (a GitHub tree at a pinned commit), its `license` and its `metadata.version`. A skill written for the estate's projects names their repositories at `metadata.repositories`. The `nvidia` library is NVIDIA's skills repository vendored whole (`NVIDIA/skills`, `skills/<skill>`). The harness's own skills (`authoring`, `knowledge`, `tensors`) document the harness itself; `langsmith` is LangChain's evaluation skills, for the planner.
