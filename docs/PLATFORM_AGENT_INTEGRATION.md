# Deep Agents platform profile integration

The platform pack uses the existing `AgentRegistry`, `Memory` capability, `AgentBuilder` and `RegistrySource`. Agent Protocol already supports that source. No second agent service or filesystem database is introduced. [Full operating map](AGENT_MEMORY_AND_SKILLS.md).

## Runtime changes

| Change | Behavior |
| --- | --- |
| `AgentVersion.memory` adds `project` and `team` | Project input is read-only; team files are writable shared task memory. |
| `AgentVersion.memory` adds `user-skills` | Person/domain skill authoring, supporting resources, validation and discovery refresh per run. |
| `AgentVersion.skill_sources` | Explicit filesystem libraries, separate from A2A card `skills`. |
| `metadata.memory_project`, `memory_team` | Stable ids required for those mounts. |
| `metadata.memory_domain` | Optional person-memory domain. Old records keep their original person namespace. |
| `metadata.memory_tenant` | Optional fixed tenant binding checked before reading scoped memory. Pack profiles set it. |
| `metadata.memory_tenants` | The tenants a pack agent serves when its profile group is deployed to more than one (a lab and a production tenant): each caller's tenant must be one of them, and each reads its own memory. The installer sets it. |
| `agents.profiles.install_profiles` | Registers the selected groups' profiles (15 in 9 groups), seeds absent files, preserves existing memory and pins team member versions. |
| `HARNESS_AGENT_PROFILES` in `serving.source` | Explicit optional bootstrap using the server's own store in a worker thread. No setting means no bootstrap. |
| `HARNESS_PROFILE_ADOPT` | A JSON list of drifted records an operator reviewed: the installer takes them over (the profile replaces them as a new version; they keep their digest from then on). |

Profile JSON, prompts, seeds, contexts, campaign drafts and nested skill resources are package data. Profile-defined skills are read-only and project context cannot be rewritten with model file tools.

## Store paths and namespaces

`T` is the authenticated tenant; `P` the profile project/domain; `A` the stable agent id; `G` the configured team id; `U` the person label. IDs are configuration, not model/user text.

| Mount | Store namespace | Read/write from model file tools |
| --- | --- | --- |
| `/policies/` | `(T, "org", "policies")` | Read only |
| `/memories/project/` | `(T, "project", P)` | Read only |
| `/memories/team/` | `(T, "team", G)` | Read/write |
| `/memories/agent/` | `(T, "agent", A)` | Read/write |
| `/memories/user/`, with a domain | `(T, "project-user", P, label(U))` | Read/write for the current person |
| `/memories/user/`, legacy records | `(T, "user", label(U))` | Existing behavior |
| `/skills/<library>/` | Reviewed packaged files through the existing confined shipped-skill backend | Read only |
| `/skills/learned/`, `user-skills` scope | `(T, "skill-user", P, label(U))` | Read/write for the current person/domain |
| `/skills/org/`, with `user-skills` and `org` | `(T, "org", "skills")` | Operator-maintained, read only |
| Other working paths | Default `StateBackend` | Current thread state |

Store keys under a mounted route start at its root: virtual `/memories/project/AGENTS.md` is key `/AGENTS.md` in `(T, "project", P)`. `AGENTS.md` files are loaded into the prompt; project `context.md` and `launch-campaign.md` are on-demand inputs. Prefixes do not imply parent/child inheritance between organization, project, team and user records.

`StoreBackend` search operations use namespace prefixes, so person-domain files deliberately use a separate
`project-user` namespace rather than a child of shared `project` memory. A regression test checks project
`grep`, `glob` and `ls` as another person, in addition to ordinary prompt reads.

The existing optional `skills` memory scope retains its shared agent library. The thirteen working profiles now
use `user-skills` alongside curated libraries; public résumé Ask remains curated. Agents can write reusable
procedures and supporting files for the current person/domain, inspect the result and discover it on the next
run in the same or a new thread. Marketing members acting for that same person share the domain library.
See [skill authoring and resources](SKILL_AUTHORING.md) for usage, migration and sandbox requirements.

## Register with an existing store

This code is for an administrative bootstrap against the **same store the server uses**. It does not connect to a new database or copy live credentials into memory.

```python
from agent_harness.agents.profiles import install_profiles
from agent_harness.context import fleet

report = install_profiles(
    store,
    [
        {"tenant": "estate-internal", "profiles": ["estate", "quantmodel", "quantmodel-data", "marketing", "engineering", "general"]},
        {"tenant": "quantlay-readers", "profiles": ["quantlay"]},
        {"tenant": "resume-visitors", "profiles": ["resume"]},
        {"tenant": "household-private", "profiles": ["family"]},
    ],
    cards=fleet(),
)
```

These tenant names are examples; bind the real identities/platform keys to the matching configured tenant. The installer rejects a mixed audience tenant, unknown group/model override or conflicting agent id before its first write. It leaves learned/existing files intact. Installer-owned changed records refresh automatically; human-edited and unrecognized legacy records are reported as drift and retained. A prompt/version update does not overwrite seeded project memory. Refresh a reviewed seed using the administrative store API as a separate source-maintenance action.

The global registry keeps one record per pack agent id. A profile group deployed to several tenants (quantlay-infra deploys `quantlay-research` to `quantlay-research-lab` and `quantlay-research-prod`) is one record bound to each of them (`metadata.memory_tenants`), seeded in each; every memory scope's namespace starts with the caller's tenant, so each tenant reads only its own. Those deployments must agree on everything else (models, routes, tools): the installer refuses one that differs, before any write. Bootstrap is a single-writer operation because the existing registry's multi-record writes are not transactional. Run it once, verify, then leave bootstrap disabled on normal replicas. A failed bootstrap can be inspected and replayed; unchanged records do not gain versions.

## Optional server startup bootstrap

Agent Protocol configuration already uses:

```text
APS_AGENT_SOURCE=agent_harness.agents.serving:source
HARNESS_AGENT_SERVER=<agent server URL reachable by team members>
```

For a controlled bootstrap, `HARNESS_AGENT_PROFILES` contains the JSON deployment list from the example above. Installer-owned records refresh automatically when their effective profile changes; edited or unrecognized legacy records stay intact and are reported as drift. A drifted record an operator has reviewed is named in `HARNESS_PROFILE_ADOPT` (a JSON list of agent ids), and the installer takes it over: records an installer wrote before it kept digests (`profile_content_sha256`) are drift until then, whatever grants the deployment adds. `HARNESS_PROFILE_UPDATE=1` only refreshes installer-owned memory files. The source reads the model fleet and configured MCP servers as before, then builds existing and pack agents from the registry. No local or deployment environment has been changed by adding this guide.

Use `APS_DATABASE` for the deployment's existing durable store and saver. An in-memory store is appropriate for isolated tests, not cross-process/restart memory. Set identity/tenant mapping with the server's existing `APS_TENANTS`, platform keys with `APS_PLATFORM_KEYS`, run-token secret with `APS_TOKEN_SECRET`, and reviewed tool policy through `APS_POLICY`. Keep secret values in the existing secret owner. [Local protocol implementation](/home/leoc619/agent-protocol/server/README.md).

## Bind tools and models explicitly

General research profiles include reviewed document, sandbox, and MCP tool grants, with deployment grants merged additively. Other pack profiles start with **no custom application/MCP tool grants**. They can use their configured Deep Agents file/context mechanisms; the marketing leader also has its configured async member tools. A research skill is not a web connection, and the scientist is not granted a cluster job merely by its title.

The marketing library's video and Instagram skills need more than files, and the pack configures neither. `make-video` and `edit-video` render in the seat's sandbox: Node 22, ffmpeg, a Chromium and network access for npx (HyperFrames 0.8.143) and the asset providers, whose optional keys come from the sandbox's environment. `ig-viral` reads public pages through the `playwright` MCP tools when a seat is granted them. Supply the sandbox and grant the tools per seat.

Example bootstrap override, after the named tool exists in `HARNESS_MCP`:

```json
{
  "tenant": "estate-internal",
  "profiles": ["marketing"],
  "tools": {
    "marketing-research": ["mcp.searxng.searxng_web_search"]
  },
  "models": {
    "marketing-team": "nemotron-3-super"
  }
}
```

Choose tool refs from the actual loaded catalog, with the operation/effect appropriate to that seat. `AgentBuilder` rejects an unprovided ref; tool metadata and application policy own effects and authorization. Grant readers for research, receipts and analytics independently from publishing, account writes, messages or scientific execution. The default model is the existing `nemotron-3-nano-omni` card; overrides must exist in the supplied fleet. No provider/version from a prompting example is assumed installed.

**A route in place of a model.** A deployment's `routes` gives an agent a route (`{"<agent id>": "<route name>"}`) and no model: the record has `route` and no `model`. It is for the agents behind a public site that run on a provider's model through the harness's own API key, with nothing on the fleet. The route is one of `HARNESS_ROUTES`, here a route of the frontier model alone ([MODEL_ROUTING.md](MODEL_ROUTING.md#the-frontier-model-alone)). Claude Haiku 5.5 for the résumé's Ask and Quantlay's desk:

```
HARNESS_FRONTIER = {"model": "anthropic:claude-haiku-5-5", "window": 200000, "output": 16384,
                    "modalities": ["text", "image"], "settings": {"output_config": {"effort": "low"}}}
HARNESS_ROUTES   = {"routes": {"haiku": {"groups": {"main": ["frontier"]}}}}
ANTHROPIC_API_KEY  (from a secret)
HARNESS_AGENT_PROFILES = [
  {"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"}},
  {"tenant": "quantlay-readers", "profiles": ["quantlay"], "routes": {"quantlay-desk": "haiku"}}
]
```

Routes follow the rules models do: the agent is in a selected group, the route name is lowercase letters, digits and dashes, and an agent in both `models` and `routes` is refused. The installer skips its served-card check for an agent on a route and checks instead that the route exists and is served: a route of the frontier alone with no `HARNESS_FRONTIER` fails the install, before any write. The agent's prompt, memory, libraries and retrieve-first search are the profile's, as on a model.

**Eval arms.** A deployment's `arms` installs eval-only siblings of an agent for model and ranker A/B evals: `{"<agent id>": {"<arm>": {"model": "<served card>"} or {"route": "<route>"}}}`, exactly one of the two per arm, the arm named in lowercase letters, digits and dashes. The installer installs the agent as it does without `arms`, and also `<agent id>-eval-<arm>` for each arm: the agent's record but for its model or route, a description that says it is an eval-only arm, and `metadata` `eval_of` and `eval_arm`. The agent and its siblings carry the same `metadata.eval_record_hash` (`agents.profiles.record_hash`), which an eval checks before it runs an arm. The résumé's Ask on Claude Haiku, with an arm on Haiku and one on the fleet's Super:

```
HARNESS_AGENT_PROFILES = [
  {"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"},
   "arms": {"resume-ask": {"haiku": {"route": "haiku"}, "super": {"model": "nemotron-3-super"}}}}
]
```

An arm may also set a retrieve-first ranker, `{"ranker": "cosine" | "rerank" | "euler_frenet"}`, alone (the sibling keeps the agent's model or route) or with a model or a route, for an agent whose profile retrieves first; the sibling's `metadata.retrieve_first_ranker` is it. A deployment's `rankers` (`{"<agent id>": "<ranker>"}`) gives the live agent one. `record_hash` leaves `retrieve_first_ranker` out, so the hash means "differs only in model, route and ranker" ([EVALS.md](EVALS.md#rankers)).

A sibling's model or route is checked as an agent's is, a group deployed to several tenants sets the same arms in each, and a second install changes nothing. What a sibling copies and what it does not share: [EVALS.md](EVALS.md#10-eval-arms).

## Connect each platform

| Platform | Agent and integration seam | Required application context |
| --- | --- | --- |
| Estate console | `estate-ops`; operator thread/run on the existing server | Service/view, scope, time window, ticket and read/action tools. |
| Quantlay | `quantlay-desk`; reader endpoint/adapter alongside the existing typed engine gate | Game/player/view/bank ids, source clocks, conditions and admitted results. The existing gate stays authoritative. |
| Quantmodel | `quantmodel-research`; internal research thread/worker | Exact source/provider/runtime identities, acceptance level and scoped tools. |
| Data plane | `quantmodel-data-steward`; internal catalog/provenance tools | Requested artifact, manifest/receipt, clocks, schema, parents and consumers. |
| Live résumé | `resume-ask`; existing `AGENT_SERVER_URL`, `AGENT_SERVER_KEY`, optional `AGENT_ASK_ID` | The proxy's visitor identity and current section; maintain approved public notes (`resume`) and the projects' synced documentation (`resume-docs`) on the server. |
| Marketing | `marketing-team`; members run on `HARNESS_AGENT_SERVER` | Campaign/product/audience ids, shared packet, source/asset references and measured outcome definitions. |
| Family | `family-assistant`; authenticated adult household interface | Household tenant, current person, confirmed calendar/routines and authorized connectors. |
| Engineering | `engineering-manager`; internal engineering thread | Repository, pull request, ticket or sprint ids, the team's recorded decisions and granted GitHub/CI/Jira readers. |

`RunContext` is server/host-supplied runtime configuration. The model sees safe selected values only when a tool/middleware adds them. Agent Protocol replaces caller-provided authentication metadata, and team run tokens carry the leader's tenant/person into member calls. Never trust a browser-supplied tenant or use a remembered identity as authentication.

## Important API boundary

The current protocol isolates threads/runs by caller and the raw store by **tenant**. Its store routes do not enforce per-person private-memory access, nor the model's read-only filesystem rules. Consequently, raw store writes can change organization/project data for an authorized tenant caller. Keep store administration behind the intended operator interface; a reader/family proxy must not pass arbitrary store routes. Agent listing is also a shared registry listing, not private persona isolation. Use the existing `agent.run` policy and frontend/proxy selection to control which role a caller may invoke; profile tenant checks additionally refuse foreign scoped memory before a model turn.

The résumé's existing proxy already restricts its routes and agent, and does not forward store or approval operations. This pack does not alter API authentication, the owner's default-allow Cedar policy, route schemas, household roles or tenant-wide store semantics. Those are separate application access-control work if new direct clients need private-memory administration.

## Validation and activation criteria

Run the new mechanism tests together with the existing focused tests:

```bash
.venv/bin/python -m pytest -q tests/profiles/test_platform_profiles.py tests/test_memory.py tests/test_agents.py
```

The focused cases exercise all 14 graphs with scripted models, tenant/domain/person isolation, approved file-write refusals, shared team reads, skill discovery/resource loading, idempotent registration, member pinning, bootstrap on the actual source interface and public visitor persistence boundaries. The original 16 skills and the added authoring skill use the skill-creator validator. `tests/test_skill_libraries.py` checks every shipped skill and script, the 86 imported skills and `make-video`'s six Node scripts among them. Recursive wheel package data includes scripts, references, assets and their subdirectories. The authoring tests also exercise checkpoint refresh and actual script/resource use through a test sandbox adapter.

Agent Protocol also has optional cross-package tests in
`server/tests/test_harness_profiles.py`: actual HTTP runs, pinned public profile/context, authenticated visitor
preferences, thread ownership and rejection of household memory from a visitor tenant. See the
[validation record](AGENT_PROFILE_VALIDATION.md) for observed results and environment limits.

Before deployment activation, use the reviewed registry version, real tenant mapping and actual tool catalog; keep the store surface administrative; verify source freshness and the final system message; run a bounded behavioral sample on the selected served model; and enable only the desired platform adapter. Scripted tests establish runtime mechanics, not live model behavior, marketing performance or scientific certification. Deployment and UI connection are not claimed by local validation.
