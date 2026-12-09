# Agent-created skills and supporting resources

Estate, Quantlay, Quantmodel, the data steward, all seven marketing seats, the family assistant and the engineering
manager can now save reusable workflows with supporting files. This is thirteen profiles. Public résumé Ask keeps its approved
visitor-answering sources. The implementation uses the existing Deep Agents filesystem, skill discovery and
LangGraph store, following [supporting resources](https://docs.langchain.com/oss/python/deepagents/skills#add-supporting-resources).

Ask an enabled agent, for example: “Turn the campaign brief process we just used into a reusable skill. Include
the claim-review reference, a brief template and a script for the supplied observation CSV. Validate it and
tell me which parts actually ran.” The shipped [skill-authoring workflow](../src/agent_harness/skills/authoring/skill-authoring/SKILL.md)
guides the work; its reference, template and runnable local validator are included in the package.

## Storage and visibility

`memory=(..., "user-skills")` enables authoring and requires `metadata.memory_domain`. It mounts
`/skills/learned/` at `(tenant, "skill-user", domain, label(person))`. The trusted runtime supplies tenant/person;
it is not selected by the model or a path argument. Profiles also enforce their configured tenant binding.
The namespace is disjoint from project, team and agent memory, so their prefix searches cannot find private
skill resources.

The current person can reuse a skill across threads and agents in the same domain. Marketing members inherit
the leader's person identity through existing run tokens. Other people/domains/tenants have separate libraries.
Profiles with `org` memory also read `/skills/org/`; an operator may place a reviewed bundle there to share it
with that tenant. Creating a personal skill does not promote it to that library. The protocol's raw store API
still has tenant-wide administrative access; its boundary is described in the
[integration guide](PLATFORM_AGENT_INTEGRATION.md#important-api-boundary).

The legacy `skills` scope retains its existing agent-shared learned library. Select either `skills` or
`user-skills`, since both use `/skills/learned/` with different audiences. Shipped sources are read-only and
take precedence when a learned skill reuses a curated name. Choose a distinct name for a personal variant.

## Creation and use

```text
/skills/learned/campaign-weekly-brief/
  SKILL.md
  references/measurement.md
  scripts/summarize.py
  assets/brief-template.md
```

Agents create and edit these files with their existing `write_file` and `edit_file` tools. `SKILL.md` has YAML
`name` and `description`, concise instructions, and explicit links saying when to use each resource. Supporting
files are written before the entrypoint. Multiple file writes are not transactional; avoid concurrent writers
to one bundle and inspect after changes. This does not add a background skill-mining job.

At each new run, including another message on a checkpointed thread, `RefreshSkillCatalog` clears the skill
catalog, and Deep Agents' `SkillsMiddleware` reloads every configured source. It also picks up edits made by
another team member/thread and removed entrypoints. During an ongoing run, read a just-created skill by its exact path. Discovery exposes only the
name/description; full instructions and resources are read on demand. This matches the documented
[progressive loading](https://docs.langchain.com/oss/python/deepagents/skills#how-skills-work) and addresses
[checkpointed skill caches](https://docs.langchain.com/oss/python/deepagents/skills#reload-skills).

| Resource | How an agent uses it |
| --- | --- |
| `references/` | `read_file` on the relevant full virtual path when the skill calls for it. |
| Text assets/templates | Read and adapt into the deliverable; originals remain reusable. |
| Binary assets | Keep file bytes in the backend/artifact system; transfer them into the configured sandbox or through the application's file API. |
| `scripts/` | Stage the bundle in an execution sandbox, then run the declared interpreter with `execute`. |

## Inspection and execution

`inspect_skill(skill_path)` checks the entrypoint frontmatter/name, instruction body, explicit inline resource
links and Python syntax. It returns errors, warnings and a SHA-256 file manifest. It never executes authored
code and does not certify behavioral correctness, scientific acceptance, claim validity or every Markdown
dialect. Inspection/staging is bounded to 128 files and 8 MiB; large media/data/models stay in their artifact
systems. Binary files are copied as bytes, not embedded into instructions.

`stage_skill_resources(skill_path)` inspects and copies the exact bundle bytes into a fresh directory under
the **configured execution sandbox's workspace**. It returns `execution_ready`, that directory and the manifest.
The returned directory contains the complete relative layout, including reference and asset dependencies.
The next `execute` call uses the existing sandbox command gate and tool policy. The staging tool has policy
effect `edit`; inspection has effect `read`.

Store mounts are virtual paths; a stored `/skills/.../scripts/x.py` does not automatically exist in a shell.
Staging bridges that gap. It does not execute the code or copy changes back into durable storage. Stage again
after editing a resource. An incomplete transfer is reported as not ready.

The shipped libraries' tools run the same way, and their skills are models for one that runs code. Their scripts
are stdlib Python or, in the marketing library's `make-video`, Node 22 ES modules. A skill that needs more installs
it in the sandbox at run time and says so in its `compatibility` field (`make-video` fetches HyperFrames 0.8.143 with
npx, `ig-viral` installs yt-dlp), so nothing becomes a harness dependency. A tool that reads another skill's files
takes that skill's staged directory as well (`ig-viral` runs with `ig-reel`'s), since each staging gets its own.
Files a tool writes stay in the sandbox: save what should last to memory with the file tools.

The standard served profile source still uses a state backend for scratch files and does not allocate a
sandbox. Without one, reference/template use and authoring work, while staging reports the missing execution
runtime. Supply an `AgentSandbox` as the builder's backend through an existing per-person/run-isolated sandbox
lifecycle when execution is required. Keep each sandbox and its working copies within that authorized scope;
do not reuse a private workspace across unrelated callers. Nothing runs on the agent server's host, and no package
is installed automatically.

For exported bundles in a harness development environment:

```bash
python src/agent_harness/skills/authoring/skill-authoring/scripts/validate.py /path/to/my-skill
```

This helper requires `agent-harness[deepagents]` and provides the same inspection checks. Representative script
inputs still need an actual execution check; a syntax pass is recorded separately from a successful run.

## Updating registered profiles

Install the new harness package, then run the existing administrative profile installer against the server's
store using the existing real deployment list (or the documented one-writer `HARNESS_AGENT_PROFILES` bootstrap).
Installer-owned changed records gain new versions automatically and repin team members; human-edited or unrecognized
legacy records are reported as drift and remain unchanged. `update=True` / `HARNESS_PROFILE_UPDATE=1` only refreshes
installer-owned memory files. Already pinned threads continue to use their earlier record; start a thread on the
updated version to get authoring. No deployed registry, account, frontend or sandbox pool is changed by adding this
source package.

The scripted tests in `tests/profiles/test_skill_authoring.py` exercise creation through actual model file
tools, progressive resource reads, same-thread refresh, cross-person/domain isolation, curated precedence,
validation failures and store-to-sandbox transfer. A small script actually runs against its staged relative
reference/template files in a local test adapter. This is runtime integration validation, not an evaluation
of a live model's ability to design an arbitrary successful skill.

## Validation on October 8, 2026

- Harness: 46 focused cases passed (10 authoring cases plus the 36 profile/memory/agent cases), both with the
  workspace's Deep Agents 0.7.14 and isolated project pins (`deepagents==0.7.23`, `langchain==1.4.3`,
  `langgraph==1.2.14`). Sync and async runs reuse newly created and externally edited skills on the same thread.
- Agent Protocol: 34 profile/source/tenancy/approval cases passed with the updated harness and pinned runtime.
  Together these are 80 distinct cases; compatibility reruns are not additional distinct behaviors.
- The sandbox adapter test runs the actual small Python helper against its staged reference/input files,
  preserves a binary asset byte-for-byte, checks policy refusal before transfer, and refuses readiness after
  an incomplete transfer. It uses a local test adapter; no production sandbox, server or model was invoked.
- Ruff, the skill-creator validator and the shipped local bundle validator passed.
- A clean wheel contains all 24 skill/resource files byte-for-byte, including 18 total skill entrypoints,
  the authoring template, reference and executable helper. Wheel SHA-256:
  `93f1404ee4ec1868ad2cf6544a306ee11c40b59eaa73dec899ca8704dca34fe9`.

The known legacy root-fixture collection failure is documented in
[the platform validation record](AGENT_PROFILE_VALIDATION.md#existing-suite-and-activation-limits). The focused
harness command uses `--noconftest`; existing unrelated fixtures were not changed.

```bash
.venv/bin/python -m pytest --noconftest -q \
  tests/profiles/test_skill_authoring.py tests/profiles/test_platform_profiles.py \
  tests/test_memory.py tests/test_agents.py
```
