# Bundle contract

```text
weekly-campaign-brief/
  SKILL.md
  references/measurement.md
  scripts/summarize.py
  assets/brief-template.md
```

Create only the files the workflow needs. `references/` holds conditional instructions or maintained schemas.
`scripts/` holds deterministic helpers with stated inputs, outputs, dependencies and failure behavior.
`assets/` holds templates or source files adapted into a deliverable. Other relative subdirectories also work.

Keep YAML `name` identical to the directory: at most 64 lowercase letters/digits/hyphens, with no repeated,
leading or trailing hyphen. `description` states what the skill does and when to use it, in at most 1,024
characters. Put instructions after the frontmatter. Aim for fewer than 500 lines and move conditional detail
to a linked reference. Extra metadata may describe provenance or compatibility; it never grants permissions.

Link resources explicitly, for example `[measurement conventions](references/measurement.md)`. Tell the reader
when to load each one. Markdown links are portable; runtime file tools need the full path, such as
`/skills/learned/weekly-campaign-brief/references/measurement.md`. Keep bundle links inside the bundle and use
URLs or explicit source/artifact identifiers for external evidence. Name dates and source scope where they matter.

Write supporting files before the entrypoint, so discovery does not advertise an incomplete new skill. Updating
several files is not transactional: avoid parallel writers to the same skill, inspect after changes, and keep a
separate name for a materially different procedure. Curated names take precedence over learned names; use a
distinct learned name rather than attempting to replace a shipped workflow.

`inspect_skill` checks YAML name/description, the instruction body, explicit inline resource links in `SKILL.md`,
and Python syntax. It reports hashes for the exact bytes inspected. It does not execute scripts, resolve every
Markdown dialect/bare path, install dependencies, audit licenses or prove behavioral correctness. Run relevant
sample/edge inputs through a configured sandbox when execution matters. Test output should say exactly what ran.

Inspection/staging supports at most 128 files and 8 MiB per bundle. Keep large media, datasets and models in their
artifact systems and reference their identities. A script should accept supplied paths/arguments and produce a
bounded, inspectable result. An authoring session does not acquire network access, credentials or additional tools.

`stage_skill_resources` copies a complete inspected snapshot into a fresh directory under the configured
sandbox's workspace. It returns that directory and a manifest, never a completed-execution claim. Run scripts
there with `execute`, which retains the sandbox's command checks and tool policy. Stage again to pick up any
changed/deleted resource. No sandbox copy is promoted back to durable memory automatically.

Discovery loads name/description at each run. The full skill and its resources are read on demand. A team member
running for the same person/domain can discover the saved workflow on its next run; another person, domain or
tenant has a separate library. The public résumé profile remains a curated visitor-answering role.
