# Platform agent profile validation

Validated locally on October 7, 2026. The package contains 13 registry profiles, 16 new portable skills,
seven project contexts, five product campaign drafts plus the marketing sequence, and an expanded Quantlay
draft campaign exercise. It is local source integration; deployment and account/tool activation were not run.

The October 8 [skill-authoring extension](SKILL_AUTHORING.md#validation-on-october-8-2026) adds a seventeenth
platform/authoring skill and ten focused cases, with 80 distinct passing cases across the relevant suites.
The results below describe the original platform package.

The requested `git pull --ff-only` completed on harness `main` at `1b67be2` (`profiles`): `origin/main`
was already current. Existing local edits were preserved.

Before the subsequent main push, the companion protocol integration was rebased onto upstream `e1a29b5`.
Its expanded suite, including the new approval-answer validation, passed in both runtime environments.

## Observed checks

| Check | Result | What it establishes |
| --- | --- | --- |
| Harness focused suite | 36 passed | Actual Deep Agents graph/prompt/skill behavior, memory mounts, tenant/domain/person isolation, read-only sources, shared campaign reads, bootstrap, version pinning and replay. |
| Protocol profile/source/tenancy suite | 21 passed | HTTP runs on actual profile graphs, server caller identity, thread ownership, foreign-tenant memory refusal and existing protocol source/tenancy behavior. |
| Updated protocol main, including approvals | 34 passed in both environments | The integration remains compatible with the latest protocol run/resume validation. |
| Exact runtime pins | Both suites passed again | `deepagents==0.7.23`, `langchain==1.4.3`, `langgraph==1.2.14`, loaded from an isolated temporary package path. |
| Existing environment | Both suites passed | Compatibility with the workspace's existing Deep Agents 0.7.14 environment. |
| Skill format validator | All 16 new skills valid | Required frontmatter/name/format and completed skill structure. |
| Ruff | All changed Python source/tests passed | Static lint checks; the temporary linter was Ruff 0.9.10. |
| Clean wheel build and inspection | Passed | 39 profile assets, 17 total skills including existing `knowledge`, and three linked skill resources are shipped. |
| Local links | Resolved | Architecture, integration, campaign and skill resource targets exist. |
| Campaign artifacts | Passed structural/visual checks | Two SVG storyboards parse and render legibly; CSV has 12 unfilled slots and 23 consistent columns. No observations are fabricated. |

The initial suites contain **57 distinct passing cases**. Adding the 13 approval cases for updated protocol
main brings the combined focused coverage to **70 distinct passing cases**. Running these cases in both
environments is compatibility verification, not additional distinct behaviors. Tests use scripted models and synthetic identities with
in-memory stores. Protocol HTTP calls use an in-process ASGI transport; no live server/model/account is used.
Extra protocol/lint dependencies were installed under `/tmp`, without upgrading the project environments.

## Privacy regression checked

StoreBackend searches namespace prefixes. Nesting a person's files under shared project memory allowed a
project search to expose that person's synthetic note. The layout was corrected before activation:
project context uses `(tenant, "project", project)`, while domain/person memory uses
`(tenant, "project-user", domain, label(person))`. A regression checks another person's `grep`, `glob` and
`ls`, alongside direct startup reads. The foreign-tenant HTTP test also confirms that a visitor cannot gain
household memory by supplying a household-shaped invocation context.

This verifies model file routes. The current raw protocol store API remains tenant-wide administrative
access and does not enforce model filesystem read-only or private-person rules. See the
[integration guide](PLATFORM_AGENT_INTEGRATION.md#important-api-boundary) before exposing a new direct client.

## Skill exercise

An independent agent used the campaign-planning skill with the supplied Quantlay context and a no-budget,
no-publishing/no-analytics request. Its [durable campaign pack](campaigns/quantlay-first-awareness/README.md)
contains the brief/claim inventory, proof handoff, draft content, editable storyboards and manual pilot guide.
It correctly retained the missing admitted-view/destination proof as a release dependency. Observed handoff
gaps led to the planning reference and clearer creative/offline-measurement instructions. The
[exercise notes](campaigns/quantlay-first-awareness/skill-use-notes.md) distinguish that run from followup checks.

This is a workflow exercise. It does not establish measured campaign performance or compliance of a deployed
served model with every system-prompt instruction. The draft storyboard still needs actual product capture
and final source/brand review.

## Reproduction

From the harness checkout, use its normal environment or the exact pinned runtime dependencies:

```bash
.venv/bin/python -m pytest --noconftest -q \
  tests/profiles/test_platform_profiles.py tests/test_memory.py tests/test_agents.py
```

From the protocol's `server` directory, with the harness and protocol dev dependencies importable:

```bash
python -m pytest -q \
  tests/test_harness_profiles.py tests/test_agent_source.py tests/test_tenancy.py tests/test_approvals.py
```

The optional protocol integration tests skip when the harness is not installed/importable; they ran without
skips in this validation. Build packaging from a clean source stage or clean CI checkout. An initial build
using the workspace's existing `build/` included stale deleted legacy files; the clean-source check excludes
those files and verifies the resources against current source.

## Existing suite and activation limits

At this validation the full test entrypoint failed during collection: the root `tests/conftest.py` loaded the
removed legacy `agent_harness.ports` module, so the focused tests ran with `--noconftest`. The legacy modules,
their tests and that conftest have since been removed, and the full suite runs with `pytest`.

Cross-thread restart durability still requires the configured persistent store/checkpointer. This pack does
not add automatic consolidation, retention jobs, memory-edit concurrency controls, source freshness jobs,
child-role authorization, analytics instrumentation or account connectors. New profiles have no custom
tool grants by default. Source/claim maintenance and actual publication, calendar, scientific or operational
execution retain their application owners and authorization paths.
