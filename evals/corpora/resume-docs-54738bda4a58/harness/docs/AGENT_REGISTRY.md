# The agent registry

Every agent the harness serves is a **record** in the registry: a named, versioned description of the agent (its
model, prompt, tools, memory, skills, members and middleware). The builder turns a record into a graph, and
agent-protocol serves it. This page shows which agents there are, how one is made and versioned, and how to add one.

## Which agents there are

**Shipped.** The reviewed profiles in [`agent_profiles/profiles.json`](../src/agent_harness/agent_profiles/profiles.json),
one group per audience or team. This table is printed by `python -m agent_harness.agents.profiles --markdown`;
rerun it when the catalog changes.

| Group | Agent | Kind | Members | Memory | Skill libraries | What it does |
|---|---|---|---|---|---|---|
| `estate` | `estate-ops` | deep-agent | - | org, project, agent, user, knowledge, libraries, board, traces, issues, workflows, tensors, user-skills | shared, estate, engineering, project-management, productivity | The owner's operator for the whole estate: manages every platform and team, hands work to the right agent over A2A, works the Work board, and changes the estate under change management. |
| `quantlay` | `quantlay-desk` | deep-agent | - | project, user, tensors, user-skills | shared, quantlay | Explains admitted football views, their conditions, provenance and uncertainty. |
| `quantmodel` | `quantmodel-research` | deep-agent | - | org, project, agent, user, knowledge, library, user-skills | shared, quantmodel, productivity, engineering | Reviews scientific construction and reproducible execution against source and provider contracts. |
| `quantmodel-data` | `quantmodel-data-steward` | deep-agent | - | org, project, agent, user, knowledge, library, user-skills | shared, data, productivity | Traces raw, canonical, derived and runtime artifacts without changing scientific authority. |
| `resume` | `resume-ask` | deep-agent | - | project, library | resume | Answers visitors from owner-approved work evidence and directs unsupported questions to Leo. |
| `marketing` | `marketing-research` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, marketing | Researches audiences, alternatives and channel requirements with dated sources. |
| `marketing` | `marketing-strategy` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, marketing | Turns sourced audience problems and product evidence into a measurable campaign brief. |
| `marketing` | `marketing-copy` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, marketing | Writes channel-specific campaign drafts using approved claims and a defined call to action. |
| `marketing` | `marketing-creative` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, marketing | Plans real product captures, accessible assets and reproducible render manifests. |
| `marketing` | `marketing-claims` | deep-agent | - | org, project, team, knowledge, library, user-skills | shared, marketing | Checks campaign claims and source labels before any publishing decision. |
| `marketing` | `marketing-analytics` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, marketing | Measures campaign outcomes and records bounded experiment lessons with denominators. |
| `marketing` | `marketing-team` | team | marketing-research, marketing-strategy, marketing-copy, marketing-creative, marketing-claims, marketing-analytics | org, project, team, user, knowledge, library, user-skills | shared, marketing, project-management, productivity | Coordinates research, strategy, copy, creative, claim review and measurement into reviewable campaigns. |
| `quantlay-research` | `quantlay-football-researcher` | deep-agent | - | project, team, agent, knowledge, workflows | shared, quantlay | Football matchup researcher for standalone, source-bound football reports. |
| `quantlay-research` | `quantlay-context-researcher` | deep-agent | - | project, team, agent, knowledge, workflows | shared, quantlay | Context and game-script researcher for standalone, source-bound football reports. |
| `quantlay-research` | `quantlay-tensor-analyst` | deep-agent | - | project, team, agent, knowledge, workflows, tensors | shared, quantlay | TensorStore evidence analyst for standalone, source-bound football reports. |
| `quantlay-research` | `quantlay-report-reviewer` | deep-agent | - | project, team, agent, knowledge, workflows, tensors | shared, quantlay | Independent report reviewer for standalone, source-bound football reports. |
| `quantlay-research` | `quantlay-report-writer` | agent | | project, agent, knowledge, workflows, tensors | shared, quantlay | Researches, writes and publishes a standalone, source-bound football report: one agent, no team, no rubric. |
| `family` | `family-assistant` | deep-agent | - | org, project, team, user, knowledge, user-skills | shared, family, productivity | Helps a household plan its week, coordinate routines and prepare practical family workflows. |
| `engineering` | `engineering-manager` | deep-agent | - | org, project, team, agent, knowledge, library, user-skills | shared, engineering, project-management, productivity | Reviews architecture, estimates and technical risk, and balances technical debt with delivery so engineers succeed and grow. |
| `harness` | `harness-engineer` | deep-agent | - | traces, issues, project, agent, library | engineering | Finds failures in production runs, diagnoses them against the source, and proposes fixes with regression tests as draft PRs for review. |
| `core` | `worker` | team | lead | project, agent, knowledge | shared, data, productivity, marketing, flux | Research and grunt work: searches, reads, runs and summarizes with sources; escalates to lead. |
| `core` | `omni` | deep-agent | - | project, agent, knowledge | shared, engineering, data, productivity | A worker for lead on Nemotron Omni: sees images, video and scanned pages, reads code and long documents, and does whatever brief lead gives it. |
| `core` | `lead` | team | worker, omni | org, project, agent, knowledge, workflows | shared, engineering, estate, langsmith, project-management, marketing, data, productivity | Runs complex, long-horizon work and workflows, and administers the estate: code, deployments and changes to the cluster. |
| `core` | `front` | team | lead, worker | org, project, agent, knowledge, user | shared | Talks with people: answers what it can, and hands work to lead and worker. |
| `general` | `general-lightning-1` | deep-agent | - | project, team, agent, knowledge | shared | Searches the web and reads sources fast, and returns a dated, linked summary of what they say. |
| `general` | `general-lightning-2` | deep-agent | - | project, team, agent, knowledge | shared | Searches the web and reads sources fast, and returns a dated, linked summary of what they say. |
| `general` | `general-omni` | deep-agent | - | project, team, agent, knowledge | shared, engineering | Reads repositories, code and long documents, and what text extraction misses: diagrams, screenshots, scanned pages, slides and video. |
| `general` | `general-planner` | team | general-lightning-1, general-lightning-2, general-omni | org, project, team, agent, knowledge, workflows, libraries | shared, langsmith | Plans research across many sources, swarms it out to its Lightning and Omni researchers, and writes the sourced result up. |
| `axis-learning` | `axis-omni` | deep-agent | - | project, axis | axis-learning | Axis Learning's Omni: copies photos of a student's schoolwork out, writes study guides from them, and helps her study in the study helper; reads the household's guides. |
| `axis-learning` | `axis-lightning` | deep-agent | - | project, axis | - | Axis Learning's Lightning: checks a student's written answers as typed reads, and reads the household's guides. |

**Deployed.** A group is installed when the deployment lists it: `HARNESS_AGENT_PROFILES` on the
`agent-server-profiles` Job in quantlay-infra (`platform/agent-harness/12-agent-server.yaml`). Each entry gives
the tenant its agents serve, and each agent's `models` (or `routes`) and `tools`. An agent with no model there runs on
`nemotron-3-nano-omni`, and one with no tools gets only what its capabilities give every agent (files, memory,
to-dos where it plans, its members). An agent in `routes` runs on that route instead of a model:
`"routes": {"resume-ask": "haiku"}` on the résumé's deployment, with `haiku` a route of the frontier model alone
(`HARNESS_ROUTES`, `HARNESS_FRONTIER`; [MODEL_ROUTING.md](MODEL_ROUTING.md#the-frontier-model-alone)). The profile's
prompt, memory and libraries are unchanged. An agent named in both `models` and `routes` is refused, and a changed
route is a new version, as a changed model is. A deployment's `arms` adds eval-only siblings of an agent, `<agent>-eval-<arm>`,
with its record on another model, route or retrieve-first ranker (`"arms": {"resume-ask": {"super": {"model": "nemotron-3-super"},
"euler": {"ranker": "euler_frenet"}}}`); the agent and its siblings share one `eval_record_hash` ([EVALS.md](EVALS.md#10-eval-arms)).
A deployment's `rankers` (`{"<agent>": "<ranker>"}`) sets the `metadata.retrieve_first_ranker` of an agent that retrieves first
(`cosine`, `rerank` or `euler_frenet`; none is cosine, [MIDDLEWARE.md](MIDDLEWARE.md)).

**Live.** The registry itself, with each agent's versions, in agent-protocol's Postgres:

```sh
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.agents.records list
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.agents.records history general-planner
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.agents.records show general-planner@1
```

`list` prints each agent's latest version (`@1 of 2` after a rollback), kind, model or route, members and tools.
The server lists them too, to any caller with a platform key: `POST /agents/search` and `GET /agents/<id>`.

## How an agent is made

```
profiles.json + prompts/<agent>.md        a reviewed profile
        │  install_profiles (the profiles Job), with the deployment's tenant, models and tools
        ▼
AgentVersion  ──  AgentRegistry.save  ──>  ("agents", <agent>): v1, v2, ... and "latest"
        │  AgentBuilder.build(ref), with the capabilities in standard()
        ▼
a Deep Agents graph  ──  agent-protocol (APS_AGENT_SOURCE=agent_harness.agents.serving:source)  ──>  runs, traced to LangSmith
```

- **The record** (`agents/records.py`, [AGENTS.md](AGENTS.md#records-recordspy)) is the agent: `kind` (`deep-agent`,
  `team` or `graph`), `model` or `route`, `instructions` (the shared persona plus its role prompt), `tools` (refs
  such as `mcp.github.*`, `harness.documents`), `memory` scopes, `skill_sources`, `members` (a team's, as pinned refs),
  `middleware` (a rubric, limits, PII), `interrupt_on` and `metadata` (its tenant, project, team and knowledge base).
- **The builder** (`agents/builder.py`) folds each capability's contribution into the graph, in `standard()`'s
  order: memory mounts, context sizing, MCP tools, knowledge, documents, workflows, the to-do list, approvals, the
  rubric's grader, routing ([AGENTS.md](AGENTS.md#capabilities-capabilitiespy)). A tool ref that no capability
  provides fails the build, so a typo is loud.
- **The server** builds each agent from the registry when it serves it, so a new version is served as soon as it is
  the latest.

## Versions

- **A version never changes.** `AgentRegistry.save` writes the next version (`v<n>`) and moves `latest` to it. A
  run, a benchmark or a team pins a version: `general-omni@1`. A ref without one means the latest.
- **A team pins its members.** The installer saves the leader with `members` at the versions they get in the same
  install (`general-planner@1` → `general-lightning-1@1`, ...). A new member version reaches the team when the
  leader is saved again.
- **Agents can name each other.** In the `core` group front's members are lead and worker, lead's are worker and
  omni (its worker on Omni), and worker's is lead. The installer works out each agent's version on its own, then pins the links to those
  versions, and `AgentRegistry.save_all` writes the set at once: a member must exist or be among the versions
  written, checked before anything is written. A member runs as its own graph on the agent server, so building an
  agent never builds its members.
- **Installing is idempotent.** The profiles Job runs each time Flux recreates it: when the agent-server image moves,
  or when its profile list changes. An unchanged installer-owned record gains no version; a changed one is refreshed
  automatically when its content still matches its saved ownership digest. A human-edited or unrecognized legacy
  record is left as-is and reported as drift. `HARNESS_PROFILE_UPDATE=1` only refreshes installer-owned memory files.
- **Rolling back** points `latest` at an earlier version: `python -m agent_harness.agents.records rollback <agent> <n>`.
  If that version differs from the effective profile, startup reports drift and keeps serving it.
- **Memory outlives versions.** Memory namespaces use the agent's id, not its version, so what an agent learned
  stays with its next version. The installer seeds each group's memory files once, and later only refreshes a seed
  nobody has edited since (`refreshed`), keeping edited ones (`kept`).

## Adding an agent

1. **The profile:** an entry in a group of `profiles.json` (`agent_id`, `label`, `description`, `memory`,
   `libraries`, and `members` and `middleware` where it has them). A new group also sets its `audience`, its `team`
   (for the `team` scope) and `author_skills` (for the `user-skills` scope).
2. **The prompt:** `agent_profiles/prompts/<agent_id>.md`, in `<role>`, `<work>` and `<delivery>` blocks; the shared
   persona comes first.
3. **A new group's seeds:** `memory/<group>.md` (the project's short `AGENTS.md`), `contexts/<group>.md` (its
   context), and `memory/<group>-team.md` with the `team` scope. `organization.md` and `agent-memory.md` are shared.
4. **The tests:** `tests/profiles/test_platform_profiles.py` installs every group and runs every agent. Add the group
   to its catalog check, and test what the new agent needs.
5. **Merge,** then **deploy it:** add the group (and the agent's model or route, and tools) to `HARNESS_AGENT_PROFILES` in
   quantlay-infra. Tenants keep audiences apart: business groups share `estate-internal`; family, résumé and
   Quantlay readers each have their own.
6. **Regenerate this page's table:** `python -m agent_harness.agents.profiles --markdown`.

A team is the same, with members listed before their leader in the group, and `members` on the leader. Give an
agent the `workflows` scope to run shipped workflows ([WORKFLOWS.md](WORKFLOWS.md)), and a rubric in `middleware`
to have its answers graded.

## Changing an agent

Edit its prompt or profile in a pull request. After the merge, the profiles Job automatically installs a new version
when the current record still matches its saved ownership digest. Review and resolve any reported drift manually; the
installer never overwrites a human-edited record. A tool or model change in the deployment works the same way for an
installer-owned record: it changes the effective profile, so the agent gets a new version.
