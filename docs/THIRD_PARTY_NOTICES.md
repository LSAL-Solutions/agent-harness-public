# StateBlock source attribution

Source project attribution: Copyright (c) 2011–2025 NVIDIA CORPORATION & AFFILIATES.
All rights reserved. The source project identifies modifications and additions
as Apache License 2.0 unless individually specified. The complete source license
and its third-party notices are preserved in
[STATEBLOCK_SOURCE_LICENSE.txt](licenses/STATEBLOCK_SOURCE_LICENSE.txt).

## Typed responses

`typed/cells.py` ports the declared/full-head mass and margin law from the canonical
consumer publication runtime's `read_cells`, together with the direct/machine response
separation in its routed `sb_session/output_contract.py`. The port omits native runtime
owners and digest chains, and imports nothing from StateBlock. The same preserved
Apache-2.0 license applies. The inspected sources and what each became:

| Source | Adapted subset | Harness code |
| --- | --- | --- |
| [rubric_sheet and read_cells](/home/leoc619/builds/trtllm-stateblock-canonical/stateblock/consumer_adapters/before/publication_runtime.py:76) | Literal scaffold plus carrier slots; predicting-row head logits; candidate distribution, full-head declared/residual mass and margin checks. | [response contracts](../src/agent_harness/typed/contract.py), [cells](../src/agent_harness/typed/cells.py), read from vLLM logprobs ([logprobs](../src/agent_harness/typed/logprobs.py)). |
| [DIRECT/SLOT realization](/home/leoc619/builds/sb-dev-instance/sb_session/output_contract.py:351) and [MACHINE rendering](/home/leoc619/builds/sb-dev-instance/sb_session/output_contract.py:531) | Selected typed cells and exact facts become direct sections or a machine body. Free prose has a separate realization path. | Trusted body/text/tool templates over admitted cells and caller-owned exact bindings. |
| [decode_mode field](/home/leoc619/builds/trtllm-stateblock-canonical/tensorrt_llm/serve/openai_protocol.py:879) and [serving branch](/home/leoc619/builds/trtllm-stateblock-canonical/tensorrt_llm/serve/openai_server.py:1341) | Explicit StateBlock functional mode with capability gating and no AR fallback. | A per-agent typed contract and [LogprobHead](../src/agent_harness/typed/logprobs.py), independently implemented. |

The `sb-dev-instance` publication modules are reached through the canonical
consumer adapter's imports and serving binding. Those source observations are
separate from StateBlock's accepted native trial receipts.

## Evidence ranking

`retrieval/euler_frenet.py` is the small independent port of StateBlock's optional trajectory
retriever that the harness's removed kernel held (`kernel/euler_frenet.py`, before commit
`1b67be2`), restored unchanged but for its imports and keeping its NVIDIA SPDX header. It is a port of
[EulerFrenetTensorRetriever::retrieve](/home/leoc619/builds/trtllm-stateblock-canonical/cpp/tensorrt_llm/batch_manager/stateBlockTensorNativeSessionMemory.cpp:2418)
and imports nothing from StateBlock. The same preserved Apache-2.0 license applies. The harness calls it from
`retrieval/rankers.py` as the `euler_frenet` retrieve-first ranker.

# alirezarezvani/claude-skills attribution

Source project attribution: Copyright (c) 2025 Alireza Rezvani. MIT License, preserved in
[ALIREZAREZVANI_CLAUDE_SKILLS_LICENSE.txt](../licenses/ALIREZAREZVANI_CLAUDE_SKILLS_LICENSE.txt).
Imported from https://github.com/alirezarezvani/claude-skills at commit `19392f7`. Every imported `SKILL.md`
carries `license: MIT`, `metadata.source` (its upstream directory at that commit) and `metadata.author`.

## Skill libraries and checks

| Source | Imported subset | Harness code |
| --- | --- | --- |
| `marketing-skill/skills/*` (48), `marketing-skill/video-content-strategist/skills/video-content-strategist`, `research-ops/skills/market-research` | Each `SKILL.md` with the references, scripts, assets and templates it uses | [marketing library](../src/agent_harness/skills/marketing/), beside the harness's six campaign skills |
| `project-management/skills/*` (9), `project-management/references/atlassian-mcp-tools.md` | The nine skills; the shared Atlassian tool list is copied into the five skills that cite it | [project-management library](../src/agent_harness/skills/project-management/) |
| `productivity/email/skills/*` (`inbox-setup`, `inbox-triage`), `productivity/fable-goal/skills/fable-goal`, `productivity/reflect/skills/reflect` | As above | [productivity library](../src/agent_harness/skills/productivity/) |
| `scripts/check_frontmatter.py`, `check_skill_names.py`, `check_paths.py`, `check_model_freshness.py`, `smoke_scripts.py`, `audit_skills.py` | The frontmatter, name, link and path, model-identifier and `--help` gates and the advisory audit, reimplemented for this layout and `validate_bundle` | [skill_libraries.py](../scripts/skill_libraries.py), [test_skill_libraries.py](../tests/test_skill_libraries.py) |

Left out: platform packaging (`.claude-plugin/`, `plugin.json`, READMEs and `HOW_TO_USE.md` files no `SKILL.md`
links, example and eval fixtures), the upstream agents and commands, and its installers and sync scripts for other
agent hosts. Three imported skills are themselves ports and say so in their text: `aeo` from alirezarezvani/aeo-box
(MIT, the same author), and `youtube-full` from ZeroPointRepo/youtube-skills (MIT), ported by therohitdas.
`fable-goal` is derived from duncan-buildroom/freeskills, whose only grant is "Free to use and modify. Made for
builders."; the upstream's MIT license covers its rewrite, not that original. `local-seo-manager` names its own
author, Stan Varashilov (Steffonet).

Adaptations are limited to what would mislead an agent here:

- Frontmatter holds the Agent Skills fields only: upstream `version`, `author`, `tags` and `triggers` moved into
  `metadata` as strings; `agents`, `compatible_tools` and `context: fork` (settings of other hosts) were dropped.
- The marketing context file `.claude/product-marketing-context.md` became the shared team-memory file
  `/memories/team/product-marketing-context.md`; the email knowledge base's `${WORKSPACE}` is the person's memory,
  `/memories/user/`; a brand profile under `~/.claude/` is looked for in `/memories/user/`.
- Upstream repository paths to imported skills became `/skills/<library>/<name>/`; links that left a bundle became
  plain text; three pointers in `email-sequence` to reference files that do not exist upstream were removed.
- Claude Code commands and tools became plain triggers and this harness's tools: `/goal` and `/fable-goal`, the
  `/cs:` and `/ar:` commands, `AskUserQuestion` (ask once, all questions together), and running scripts with
  `execute` on a copy staged by `stage_skill_resources`. `fable-goal`'s self-check accepts "is your goal".
- Atlassian MCP tools are named `atlassian_<tool>`, as the harness prefixes MCP tools with their server's configured
  name, instead of `mcp__atlassian__<tool>`; the application, not a bundled `.mcp.json`, configures the server.
  `pm-skills` says that the upstream `engineering/agent-harness` loop engine is not part of this library, and its
  router reports `/skills/project-management/<skill>`.
- Host notes ("Claude Code CLI", "Claude.ai web", "normal Claude behavior") describe this harness instead; the
  TranscriptAPI key belongs in runtime configuration; upstream citations of "this repo" name the upstream repository.

# Jeffallan/claude-skills attribution

Source project attribution: MIT License, "Copyright (c) 2025" (the license names no holder; the skills name
https://github.com/Jeffallan as their author), preserved in
[JEFFALLAN_CLAUDE_SKILLS_LICENSE.txt](../licenses/JEFFALLAN_CLAUDE_SKILLS_LICENSE.txt). Imported from
https://github.com/Jeffallan/claude-skills at commit `1be15d8`, with the same frontmatter fields as above.

| Source | Imported subset | Harness code |
| --- | --- | --- |
| `skills/kubernetes-specialist`, `devops-engineer`, `python-pro`, `playwright-expert`, `flutter-expert`, `ml-pipeline`, `fine-tuning-expert`, `prompt-engineer` | Each `SKILL.md` and its references | [engineering library](../src/agent_harness/skills/engineering/) |

The `prompt-engineer` references named a specific model in five code examples; those became `<model-id>` placeholders.

# pytorch/pytorch attribution

Copyright (c) 2016- Facebook, Inc. and the PyTorch contributors. BSD-style license (BSD-3-Clause), preserved in
[PYTORCH_LICENSE.txt](../licenses/PYTORCH_LICENSE.txt). Imported from https://github.com/pytorch/pytorch at commit
`707d9a4d9831`: 18 of the skills under `.agents/skills/`, whole, into the [pytorch library](../src/agent_harness/skills/pytorch/).
Each `SKILL.md` carries `license: BSD-3-Clause`, `metadata.source` and `metadata.author`. Adapted, nothing else:
- frontmatter the Agent Skills spec lacks became metadata strings: `disable-model-invocation` (pt2-bug-basher,
  scrub-issue) and the Claude Code `hooks` of triaging-issues and distributed-triage (`metadata.claude-code-hooks`).
  The hooks validate GitHub issue writes before they happen; the harness runs no hooks, so their scripts ship but do
  not guard anything here. Give no profile the pytorch library together with GitHub issue-write tools without a guard.
- ghstack-ci's links to PyTorch's own CONTRIBUTING.md, CLAUDE.md and AI_POLICY.md point at those files at the commit.
- pr-review-readiness names pr-review's files by their harness paths (`/skills/pytorch/pr-review/...`).
- skill-writer is not imported: the harness ships its own `skill-authoring`, and skill-writer's example layouts (links
  to files a reader would create) fail the harness's link check.

# anthropics/skills attribution

Copyright Anthropic, PBC. Apache License 2.0, preserved in the skill's own `LICENSE.txt` and in
[ANTHROPICS_SKILLS_FRONTEND_DESIGN_LICENSE.txt](../licenses/ANTHROPICS_SKILLS_FRONTEND_DESIGN_LICENSE.txt). Imported from
https://github.com/anthropics/skills at commit `9d630808e4ad`: `skills/frontend-design`, whole, into the
[design library](../src/agent_harness/skills/design/). Its `license` reads `Apache-2.0` (upstream: "Complete terms in
LICENSE.txt", kept as `metadata.upstream-license-note`).

# obra/superpowers attribution

Copyright (c) 2025 Jesse Vincent. MIT License, preserved in
[OBRA_SUPERPOWERS_LICENSE.txt](../licenses/OBRA_SUPERPOWERS_LICENSE.txt). Imported from
https://github.com/obra/superpowers at commit `8ca22dba9a94`: `skills/brainstorming`, whole (with its visual-companion
scripts: a local Node server it offers to start), into the [design library](../src/agent_harness/skills/design/), as
published apart from the provenance frontmatter.

# langchain-ai/langsmith-skills attribution

Copyright (c) LangChain, Inc. MIT License, preserved in
[LANGSMITH_SKILLS_LICENSE.txt](../licenses/LANGSMITH_SKILLS_LICENSE.txt). Imported from
https://github.com/langchain-ai/langsmith-skills at commit `1fb52e836f2d`: `config/skills/langsmith-dataset`,
`config/skills/langsmith-evaluator` and `config/skills/langsmith-online-eval-engineering`, whole, into the
[langsmith library](../src/agent_harness/skills/langsmith/), as published apart from the provenance frontmatter
(`license`, `metadata.source`, `metadata.author`). The general planner loads them to write the skill evaluations
(`workflows/skill-corpus`).

# jasonhanna/claude-personas attribution

Source project attribution: Copyright (c) 2025 Jason Hanna. MIT License, preserved in
[JASONHANNA_CLAUDE_PERSONAS_LICENSE.txt](../licenses/JASONHANNA_CLAUDE_PERSONAS_LICENSE.txt). From
https://github.com/jasonhanna/claude-personas at commit `e074129`.

| Source | Adapted subset | Harness code |
| --- | --- | --- |
| `personas/engineering-manager.md` | Responsibilities, decision framework, communication style and the all-projects standards | [engineering-manager prompt](../src/agent_harness/agent_profiles/prompts/engineering-manager.md), [engineering context](../src/agent_harness/agent_profiles/contexts/engineering.md) |

Written in the harness's role-prompt structure: the shared persona carries the voice, so the character's name and
biography were left out; its own project contexts (Crosswalks, Claude Personas) are not this estate's and were left
out; its standards became defaults to propose until the team records its own; and architecture approval stays with
the accountable person.

# GoldLegendW80/llm-video-maker attribution

Source project attribution: Copyright (c) 2026 Harald Thorvald Hautin. MIT License, preserved in
[LLM_VIDEO_MAKER_LICENSE.txt](../licenses/LLM_VIDEO_MAKER_LICENSE.txt). Imported from
https://github.com/GoldLegendW80/llm-video-maker at commit `cee12add24317c50f8a9f9de93749089a59d9f99`, with the
same frontmatter fields as above.

| Source | Imported subset | Harness code |
| --- | --- | --- |
| `skills/make-video` (`SKILL.md`, `schema.json`, `scripts/*.mjs`), `examples/*/brief.json` | The skill, its brief schema and its six Node pipeline scripts; the three example briefs as reference briefs in `assets/examples/` | [make-video](../src/agent_harness/skills/marketing/make-video/) |
| `skills/edit-video` | Its `SKILL.md` | [edit-video](../src/agent_harness/skills/marketing/edit-video/) |

Left out: the README, `media/`, and the examples' rendered videos and posters.

Adaptations:

- Everything runs in the agent's sandbox with `execute`. `$SKILL_DIR` and `$MAKE_VIDEO_SKILL` are the copy
  `stage_skill_resources` makes of `/skills/marketing/make-video/`; `briefs/`, `projects/` and the Kokoro venv
  (upstream `~/.video-maker/runtime`) are in the sandbox workspace, which persists per agent, and so is HyperFrames'
  model cache. `/make-video` and `/edit-video` became plain triggers, WebSearch and WebFetch the search tools a
  deployment grants, and `capture` drives Chrome in the sandbox instead of the person's own.
- The HyperFrames pin moved from 0.6.91 to 0.8.143, the latest release, and the commands with it:
  `init --non-interactive` (0.8 rejects unknown flags such as `--yes`) into a scratch directory, since `init` refuses
  the project's non-empty one; one `add` per block; `check` (lint, runtime, layout, motion and contrast in one browser
  pass) in place of `lint`, `validate` and the deprecated `inspect`; a `*.motion.json` sidecar where 0.6's
  animation-map script no longer ships; `HYPERFRAMES_PYTHON` for the Kokoro venv; and the authoring skills by their
  0.8 names (`hyperframes-creative`, `hyperframes-animation`, `hyperframes-core`, `media-use`, `product-launch-video`).
- API keys stay optional, read from the sandbox's environment; none is stored.
- Script comments and messages that named upstream's `pipeline/` folder or `.claude/skills/` name `scripts/`.

## HyperFrames

`make-video` drives HyperFrames (heygen-com/hyperframes, Apache-2.0) and leans on its authoring skills. None of it is
in this repository: `npx hyperframes@0.8.143` fetches the engine into the sandbox at run time, and
`npx hyperframes@0.8.143 skills` installs the authoring skills there from the HyperFrames repository. The 0.8.143
package ships only the `hyperframes` entry skill, `hyperframes-cli` and `media-use` (190 files, over the 128-file
staging limit), not the design, typography, motion and palette references or the animation-map script that
`make-video` used with 0.6.91, so no HyperFrames skill was imported.

# Jakeschincariol/instagram-agent-skill attribution

Source project attribution: Copyright (c) 2026 Jake Schincariol. MIT License, preserved in
[INSTAGRAM_AGENT_SKILL_LICENSE.txt](../licenses/INSTAGRAM_AGENT_SKILL_LICENSE.txt). Imported from
https://github.com/Jakeschincariol/instagram-agent-skill at commit `d03c56bb598be770c60b201f94237e5d1a4268a6`, with
the same frontmatter fields as above.

| Source | Imported subset | Harness code |
| --- | --- | --- |
| `skills/ig-*` (13) | Each `SKILL.md`, its Python tools in `scripts/` and their data (`slop.json`, `hooks.json`, `rubric.json`) in `assets/` | [marketing library](../src/agent_harness/skills/marketing/), `ig-audit` to `ig-viral` |
| `templates/voice.md` | The voice profile template | [ig-plan/assets/voice-template.md](../src/agent_harness/skills/marketing/ig-plan/assets/voice-template.md) |

Left out: `.claude-plugin/` and the README.

Adaptations:

- The pack's files under `~/.claude/instagram/` (`voice.md`, `swipe.md`, `log.md`, `plan.md`) are team memory,
  `/memories/team/instagram/`. `/ig-*` commands became skill names, and a skill names another's data by its harness
  path (`/skills/marketing/ig-reel/assets/hooks.json`).
- Tools moved to `scripts/` and their data to `assets/`; the only code changes are the data paths in `detect.py`,
  `humanize.py` and `swipe.py`. They run with `execute` on staged copies: `swipe.py` takes `ig-reel`'s formulas and
  scorer from that skill's staged copy (`--hooks`, `PYTHONPATH`) and its swipe file is saved to team memory with
  the file tools, and `ig-human`'s lexicon is copied before it is edited.
- `ig-viral` names this harness's browsers (the headless, isolated `playwright` and `chrome-devtools` MCP tools:
  public pages, no login) and keeps its rule never to log in, ask for or type the person's password. yt-dlp is
  installed in the sandbox when missing. The voice template says "the assistant".

# openai/skills attribution

`engineering/gh-fix-ci` is imported from https://github.com/openai/skills (`skills/.curated/gh-fix-ci`, commit
`7796342`), under the Apache License 2.0 kept beside it as `LICENSE.txt`. Its `SKILL.md` is adapted for the harness:
it reads the pull request and its checks through the harness's GitHub tools and reproduces and fixes the failure in
the sandbox, from a `fetch_repository` checkout, never through GitHub's API. `scripts/inspect_pr_checks.py` is the
upstream script, unchanged.

# fluxcd/agent-skills attribution

The `flux` skill library is https://github.com/fluxcd/agent-skills, vendored whole as a git submodule at
`src/agent_harness/skills/flux` (branch `main`; the commit is the one this repository records). Copyright The Flux
authors, under the Apache License 2.0, preserved in the submodule as `LICENSE` and shipped with the image. Its skills
(`gitops-knowledge`, `gitops-repo-audit`, `gitops-cluster-debug`) are used as Flux publishes them: profiles read
`/skills/flux/skills/`, and the harness edits none of them. Update with
`git submodule update --remote src/agent_harness/skills/flux` and commit the new pointer.

# NVIDIA/skills attribution

The `nvidia` skill library is https://github.com/NVIDIA/skills, vendored whole as a git submodule at
`src/agent_harness/skills/nvidia` (branch `main`; the commit is the one this repository records). Copyright NVIDIA
Corporation. Code under the Apache License 2.0 and documentation under Creative Commons Attribution 4.0
International, preserved in the submodule as `LICENSE-APACHE` and `LICENSE-CC-BY-4.0` and shipped with the image.
The skills are used as NVIDIA publishes them: profiles read `/skills/nvidia/skills/`, and the harness edits none of
them. Update with `git submodule update --remote src/agent_harness/skills/nvidia` and commit the new pointer.
