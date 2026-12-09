---
name: skill-corpus
description: Evaluate every skill the harness ships, in the harness, and write its eval corpus. For each skill the team researches what it expects, what a good outcome is, how it fails, which tools it calls and what the harness lacks for it; the planner then writes LangSmith datasets, evaluators and judge prompts for each library, runs each library's examples through the agents that load it as a LangSmith experiment, and, when the whole skills directory is done, the harness gaps, an evaluator skill and a summary. A run continues where the last one stopped, until every skill is done.
agent: general-planner
todos:
  - Read /memories/team/skill-evals/INDEX.md, or make it with a row for every skill under /skills/
  - Keep the researchers busy with the next skills in the index, several tasks at once
  - Check each research note as it lands and mark its row
  - Write each researched library's examples with skill_eval_examples, then its judge prompts, and upload them
  - Run each uploaded corpus through its agents with langsmith_run_experiment until none is left, and note the results
  - When no row is left to research, write GAPS.md, the evaluator skill and SUMMARY.md
  - Update INDEX.md and end with what is done, what is next and the gaps found so far
rubric: |
  - /memories/team/skill-evals/INDEX.md exists, and every row this run changed has the status its files show
  - Every skill this run marked researched has a note at /knowledge/skill-evals/<library>/<skill>.md with the sections Expectation, Outcome quality, Errors, Tool calls, Harness gaps, Verdict and Evidence
  - Every note's Evidence names the files read and the commands run in the sandbox, with their exit codes, or says why nothing could run
  - Every library this run marked corpus has dataset.json written by skill_eval_examples for each of its skills (none left in skills_without_examples), evaluators/ with the stock skill_used.py and at least one judge prompt, and its rows name the LangSmith dataset and evaluators it was uploaded as, or why an upload failed
  - Every library this run marked evaluated names its experiment in its rows, and each of its skills' notes gives the experiment's result in Evidence (the scores, the errors, or why its examples couldn't run)
  - The answer gives the count of skills done and left, the library next, and the harness gaps found so far, by kind
---

# Skill evaluations

The harness ships its skills in `/skills/`: every library, every skill, the estate's own and the imported ones. This
workflow tests each of them **in this harness**: whether the agents that load it can do what it says, with the tools
they have, on the models they run, and how well. It writes what it finds as an evaluation corpus in LangSmith
(datasets, code evaluators and judge prompts, uploaded with the `harness.langsmith` tools), runs each library's
examples through the agents that load it as a LangSmith experiment, and writes a list of the harness's gaps. The
person then decides which skills to keep, and the harness is changed so the kept ones work. Nothing here edits a skill
or the harness.

It covers the whole skills directory, a run at a time. Each run reads the index, takes the next skills, and writes
everything down as it goes; a schedule starts the next run when one ends, so a run that stops loses nothing but the
task in flight. Keep going until the run has researched about 60 skills (a light row counts a quarter), then write the
corpora that are ready, run the written ones, update the index and end.

**How it runs**, in the orchestration patterns your prompt describes: the whole directory is a *loop until done*
over the index, across runs, until no row is left; each wave is *classify and act* (each skill to the researcher for
its kind) and *fan-out* (several tasks in flight); the verdicts that decide keep or drop get *adversarial
verification*; each library's corpus is a *synthesis* of its notes, its judge prompts *generated and filtered*;
each library's experiment is a *loop until done* over its examples, a call at a time; and the gaps are a *loop until
done* over the notes.

The notes and the corpus go under `/knowledge/skill-evals/`, the team's own knowledge base; the index, which changes
after every task, is the team's working state at `/memories/team/skill-evals/INDEX.md`. Never write to `/library/`:
the agents under test read their libraries there, and must not see their own expected answers.

## 1. The index

`/memories/team/skill-evals/INDEX.md` is the loop's state, one row per skill:

| Library | Skill | Path | Agents | Weight | Status | Verdict | Note |
|---|---|---|---|---|---|---|---|

If it doesn't exist, make it: `glob` for `**/SKILL.md` under `/skills/`, and add a row for each (a skill is the
directory its `SKILL.md` is in: `/skills/<library>/<skill>/`, `/skills/nvidia/skills/<skill>/` for NVIDIA's, and
`/skills/knowledge/` and `/skills/tensors/` for the two the harness's own capabilities bring). Agents are the ones that
load the library, as `skill_eval_library` lists them (with no library: every library's agents at once), never the team
context's agent table, which lists only this team; `none` where no agent does. Weight is `full`, or `light` for a
library no agent loads (`design`, `pytorch`, `nvidia`). Every row starts `todo`. Order the rows so the skills the
estate's agents use come first:

1. `shared`, `quantlay`, `quantmodel`, `data`, `resume`, `estate`, `family`, `axis-learning`
2. `marketing`, `engineering`, `productivity`, `project-management`, `flux`
3. `langsmith`, `authoring`, `knowledge`, `tensors`
4. `design`, `pytorch`
5. `nvidia`

Statuses: `todo`, `researching` (sent, with the task id in Note), `researched`, `corpus` (its library's corpus is
written and uploaded), `evaluated` (its library's experiment has run every example it can), `blocked` (the reason in
Note). Use `check_async_task` for tasks started in the current run (`check_async_task(wait_seconds=300)` waits on a
running one); it only knows those tasks. For a `researching` row from an earlier run, use `researcher_status` with its
task id: leave `running` tasks alone; read the notes and collect `success`; resend only `error` or confirmed `missing`
tasks. Leave `interrupted` unresolved for follow-up, and do not resend when status is `unavailable` or the task is
absent from current-run tracking. A task `incomplete` ended with a blank reply or an announced step still unfinished
after its retry: one of this run's (`check_async_task`) goes on with `update_async_task`, asking it to finish its
brief; an earlier run's (`researcher_status`) is sent again, since `update_async_task` doesn't reach it.

## 2. Research the skills

Send the next `todo` rows to the researchers with `start_async_task`, several tasks at once: up to two at a time each on
`general-omni`, `general-lightning-1` and `general-lightning-2`. A task is 3 to 5 skills of
one library (15 to 20 light rows); mark them `researching`. Researchers commonly need 5–15 minutes, so wait with
`check_async_task(wait_seconds=300)` while doing other work. Never nudge a running task: only update it when new brief
content warrants an explicit interruption (`interrupt=true`), and only cancel when it is no longer needed
(`interrupt=true`). While tasks run, check notes that have landed, write the corpora that are ready (step 4) and run
them (step 5); wait on running tasks between those, not in a loop.

Who gets what:

- **general-omni**: skills with scripts, code or tools to run (a `scripts/` directory, commands in the text), the
  engineering and data skills, and skills about images, video, slides, design or screenshots.
- **general-lightning-1** and **-2**: skills that are mostly instructions: marketing, writing, planning and practice
  skills, and checking an imported skill against its upstream's documentation.

Each task's brief names its skills by path and the agents that load their library (from `skill_eval_library`: the
researchers can't read the other teams' agents), and asks for this, per skill, written to
`/knowledge/skill-evals/<library>/<skill>.md`:

```markdown
# <library>/<skill>

Path: /skills/... · Agents: <the agents that load it, or none> · Researched: <date> by <researcher>

## Expectation
When it should be used (two or three requests a person would really make), when it should not (one or two near
misses), what it tells the agent to do, step by step, and what it should produce.

## Outcome quality
What a good result contains, what separates it from a mediocre one, and how to judge it: the checks a reviewer would
make, from the skill's own text, its references, and (for an imported skill) its upstream's examples and docs.

## Errors
How it fails: what broke when its scripts ran, where its instructions are ambiguous or contradict themselves, steps
too long or exact for a local model to follow, and wrong assumptions about where it runs.

## Tool calls
Every tool, script, command, binary, package, MCP server, API, environment variable, path and network host it calls
or assumes, and for each: whether the agents that load it have it in this harness (the brief names them and their
tools; the team context's table lists only this team).
Name tools from other agent hosts (Bash, Read, Write, Edit, WebFetch, WebSearch, Task, TodoWrite, AskUserQuestion,
`~/.claude/`, `.claude/skills/`, `$CLAUDE_*`) as gaps.

## Harness gaps
Each thing the harness lacks for this skill, and the change that would close it: a tool to grant, a package or
binary for the sandbox image, a host to allow, a credential, an MCP server, an agent to load the library, or the
skill's text to adapt to this harness's tools.

## Verdict
One of `works`, `works with changes`, `broken`, `not for this harness`, and a one-line keep-or-drop recommendation
with its reason.

## Evidence
The files read, and each command run in the sandbox with its exit code and the line of output that matters.
```

How to research one skill:

1. Read its `SKILL.md` and every file it links (`references/`, `scripts/`, `assets/`) with `read_file` and `glob`.
2. `inspect_skill` on its directory: the structure, links and Python syntax checks.
3. When it has scripts or commands: `stage_skill_resources` on its directory, which copies it into the team sandbox
   and returns the directory, then run each script there with `execute` the way the skill says, with `--help` first
   and then a small sample input. Check what it imports (`python3 -c "import x"`) and calls (`command -v x`). The
   sandbox has no network: a skill that needs a host fails there, and that is a gap, not an error to retry.
4. For an imported skill, read its upstream (`metadata.source`) where the skill alone doesn't settle what a good
   outcome is: `fetch_repository` at the pinned commit for code, the web for its public docs.
5. A light row (no agent loads its library) needs only Expectation, Tool calls, Harness gaps and Verdict, in a few
   lines each, from the files.

Each researcher returns one line per skill: `<library>/<skill>: <verdict>; <its main gap, or none>`. Never search the
web for the estate's own projects; their skills' truth is their files and their repositories.

## 3. Check

When a task ends, read its notes. A note missing a section, or claiming a tool works without having run it, goes back
once with `update_async_task`, saying what is missing.

Then verify the verdicts that decide keep or drop (*adversarial verification*): for each `broken` or
`not for this harness` verdict on a skill an agent loads, send the note to a different researcher than the one who
wrote it, to check its evidence independently (re-run the command that failed, re-read the file it cites). Keep the
verdict when both agree; when they don't, read the evidence yourself, decide, and say why in the note. Then mark the
rows `researched` with their verdicts.

## 4. Write each library's corpus

When every row of a library is `researched` (or `blocked`), write its corpus from the notes. Read the
`langsmith-dataset` and `langsmith-evaluator` skills (`/skills/langsmith/`) first, and follow them. Where they run
the `langsmith` CLI or the SDK with an API key, use the `harness.langsmith` tools instead: they act with the server's
own key, which you never see and never need:

| The skills say | Here |
|---|---|
| Inspect real traces before writing an evaluator (their golden rule) | `langsmith_traces`, filtered to the agent the library's examples run on, such as `eq(name, "marketing-team")`: the real inputs, outputs and tool calls |
| Write the dataset file | `skill_eval_examples`, once per skill: it writes `dataset.json` for you |
| `langsmith dataset upload <file> --name <name>` | `langsmith_upload_dataset` on the file `skill_eval_examples` wrote |
| Upload a code evaluator | write the file (or take the stock one), then `langsmith_code_evaluator` |
| `langsmith evaluator create-llm --prompt --schema` | write the prompt and schema files; a person creates the judge in LangSmith, where its model is |

The dataset, `/knowledge/skill-evals/<library>/dataset.json`: never write it yourself. For each skill of the
library, call `skill_eval_examples` with the skill, the verdict from its note, the gaps its examples meet, and its
examples, each one typed (`kind`, `request`, `expected`, `must`, `must_not`, and `expected_trajectory` on a
trajectory):

- two or three `task` examples a person would really ask that should use the skill, one `near_miss` that should not,
  and one `edge` from its Errors;
- a `trajectory` example when the skill's tool calls come in a fixed order, in this harness's tool names.

It writes the examples as the JSON array LangSmith takes, in place of the skill's earlier ones, and answers with the
skills that have none yet (`skills_without_examples`): the library's corpus is written when that list is empty. When
it refuses, its answer says what to fix; fix that and call it again.

Each example runs on an agent that loads the library (`skill_eval_library` lists them, with their roles and tenants).
Leave `agent` out for the library's default, an agent that loads it in this run's tenant; name another of the listed
agents where its role fits the skill better (a copywriting skill on `marketing-copy`, an analytics skill on
`marketing-analytics`). The experiment (step 5) runs the examples as this run's person, so an agent of another tenant
(`quantlay-desk`, `resume-ask`, `family-assistant`) comes back `cannot_run`; a library no agent loads gets `agent`
null, and its examples wait for the person to give the library to an agent.

`/knowledge/skill-evals/<library>/evaluators/`, following `langsmith-evaluator` (one metric per evaluator):

- `skill_used.py` and `trajectory.py`, the stock evaluators: `skill_eval_examples` writes them, and you never edit
  them (whether the run read the skill's `SKILL.md`, against `should_use_skill`; whether its tool calls follow
  `expected_trajectory`, where an example has one);
- `must_not.py`, yours: whether the answer avoids each `must_not`, by pattern where a pattern can tell. Every code
  evaluator keeps the stock ones' contract (read `/workflows/skill-corpus/evaluators/skill_used.py`, and start from
  it): one top-level `def perform_eval(run, example):`, the standard library only, `run` and `example` read either as
  dicts or as objects, and one feedback value returned, `{"score": <0 to 1>, "comment": "<why>"}`;
- `<name>.prompt.json` and `<name>.schema.json` for each LLM judge (the `langsmith evaluator create-llm` files): one
  quality per judge, a narrow rubric from the notes' Outcome quality, reasoning before the score. At least one judge
  per library: outcome quality against `expected` and `must`. For a library's outcome-quality judge, ask two
  researchers for independent drafts and keep the narrower, more checkable one (*generate and filter*).

What a run returns, for the evaluators: a run of an example is a run on the agent server for `inputs.agent` with
`inputs.messages`, and its outputs are `{"answer": <the last AI message's text>, "tool_calls": [<each tool call's
name, in order>], "skills_read": [<each SKILL.md path read with read_file>], "errors": [<each tool message with
status error>]}`. Check those against `langsmith_traces` for one of the library's agents before you write the
evaluators, and say in the library's `evaluators/README.md` what you found.

Then upload: `langsmith_upload_dataset` with the library's `dataset.json` as the dataset `Skills: <library>`, and
`langsmith_code_evaluator` for each code evaluator, named `<library>-<evaluator>` (such as `marketing-skill_used`).
Note each upload's result in the library's rows (the dataset's link, the evaluators' ids), and mark them `corpus`. An
upload or an evaluator that is refused says what to fix: fix it and call again. One that still fails leaves the files
where they are; say why in the rows, and the next run tries again.

## 5. Run each corpus through its agents

A corpus tests the skills only once its examples run on the agents that load them. `langsmith_run_experiment` does
that, for each library marked `corpus`:

```
langsmith_run_experiment(dataset="Skills: <library>", evaluators="/knowledge/skill-evals/<library>/evaluators/")
```

Each example becomes a real run of `inputs.agent` on its messages, on this agent server, acting for this run's person
and traced like any run; the experiment `Skills: <library> @ <the harness revision>` in LangSmith keeps each run's
outputs (`answer`, `tool_calls`, `skills_read`, `errors`) against its example, and your code evaluators score each
run in the team sandbox, as feedback named after their files. A call waits for its runs, some minutes for 20 examples
(its `limit`), so start the researchers' next tasks before you call it. Call it again until `left` is 0: each call
runs only the examples the experiment hasn't. A new harness revision is a new experiment, so a library is evaluated
again once the harness changes.

Its answer gives each example's status, the start of its answer, its tool calls, the skills it read, its errors and
its scores, and what didn't run:

- `waiting_for_an_agent`: the examples whose `agent` is null (no agent loads the library). Nothing runs them.
- `cannot_run`, with why: the server refused them, for an agent this tenant doesn't have (`quantlay-desk`,
  `resume-ask` and `family-assistant` each live in their own tenant, by design) or its policy. They aren't tried
  again, and they don't count in `left`: say so in the rows and in the notes' Harness gaps.
- `not_run`, with why: lost on the way. They stay in `left`, and the next call tries them again.
- `evaluator_problems`: an evaluator that didn't load or ran too long. Fix the file, then call again with
  `rescore=True`: it runs nothing, and scores the experiment's runs again.

Then, for each skill, add the experiment's result to its note's Evidence: the experiment, its examples' statuses and
scores, and each error the runs hit. Where the runs contradict the note (the agent never read the skill, a tool the
note says works failed), say so in its Verdict and Harness gaps. Name the experiment and its link in the library's
rows, and mark them `evaluated`.

## 6. When the whole directory is done

When no row is `todo`, `researching`, `researched` or `corpus`, write:

- `/knowledge/skill-evals/GAPS.md`: every harness gap the notes name, grouped by kind (a tool not granted, another
  host's tool names, a package or binary, network, a credential, an MCP server, hardware, no agent loads the
  library), each with the skills it blocks and the change that would close it, the changes that unblock the most
  skills first. Build it as a *loop until done*: send researchers slices of the notes with the gaps found so far,
  ask only for new ones, and stop when a round adds none.
- `/knowledge/skill-evals/skill-evaluator/SKILL.md`: an Agent Skill for evaluating a run of any shipped skill in this
  harness, written from the notes and the `langsmith-evaluator` and `langsmith-online-eval-engineering` skills: when
  to use it, what to read in a run (the messages, tool calls and errors above), the checks in order (was the skill
  used when it should be, were its steps followed, were its tool calls ones the agent has, did the outcome meet the
  library's judge rubric, which errors appeared), and how to report them. Name the per-library judge prompts it
  uses.
- `/knowledge/skill-evals/SUMMARY.md`: per library, the counts by verdict; the skills recommended to keep and to
  drop, each with its reason; and the five gaps that matter most.

## Tools

- `ls`, `glob`, `grep` and `read_file` read the skills at `/skills/`, read-only, and the notes at
  `/knowledge/skill-evals/`; `write_file` and `edit_file` write the notes, the index, the judge prompts and your own
  evaluators there, never `dataset.json` or the stock evaluators.
- `inspect_skill` and `stage_skill_resources` check a skill's directory and copy it into the team sandbox;
  `execute` runs commands there (no network). `fetch_repository` puts an upstream repository in the sandbox.
- `read_documents` reads PDFs and web pages; the search and browser tools, for public sources only.
- `skill_eval_library` (a library's skills and the agents that load it) and `skill_eval_examples` (a skill's typed
  examples, written into its library's dataset with the stock evaluators beside it).
- `langsmith_traces`, `langsmith_upload_dataset`, `langsmith_code_evaluator` and `langsmith_run_experiment`
  (`harness.langsmith`, the planner's): LangSmith with the server's key, and the experiments that run each corpus
  through this server's agents.
- The async task tools reach the researchers, and `write_todos` keeps the to-do list.
