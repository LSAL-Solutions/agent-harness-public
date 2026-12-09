# Evals: the record behind the numbers

The résumé says the agents' changes are proven with evals from traces, and that held-out evals gate each release. This is
the record behind those claims for `resume-ask`, the agent on Leo's public résumé site: datasets with a held-out split that
tuning never touched, evaluators for retrieval, grounding and tool use, judges checked against a person, a runner, and one
script that regenerates every number the site publishes. It runs offline against the agent server. **LangSmith is not
needed** (the org has no active plan); nothing here calls it.

| Part | Where | What |
| --- | --- | --- |
| Datasets | `evals/datasets/<name>/` | `examples.jsonl` and `manifest.json`: what is asked, what a right run does, which split. Written by `evals/datasets/build.py` from `_sources/` |
| Corpus | `evals/corpora/resume/` | The résumé's public corpus, as it was at live-résumé `c9f88ce`, which the datasets were written against |
| Evaluators | `evals/evaluators/` | Seven code evaluators, one self-contained stdlib file each: `perform_eval(run, example)` |
| Judges | `evals/judges/` | Two LLM judges, `groundedness` and `answer_quality`, with versioned prompt files and a few-shot file |
| Runner | `scripts/run_evals.py` | Runs a dataset's split through the agent server and scores it: `var/evals/<dataset>@<version>/<split>/<utc>-<revision>.json` |
| Calibration | `scripts/calibrate_judge.py` | Samples runs for Leo to label, reports the judge's agreement with his labels, writes the disagreements as few-shot |
| Evidence | `scripts/evidence.py` | Regenerates every published number into `evidence.json` |
| Shared code | `scripts/evalkit.py` | Reads datasets, loads evaluators, summarises, finds result files |

## 1. Datasets

Every example has `id`, `split` (`dev` or `heldout`), `kind`, `inputs` (`agent`, `question`, and `looking`: the section the
visitor is on, which the résumé's proxy appends as "(The visitor is looking at ...)"), `reference` (what a right run does)
and `source` (where it came from, and `seen_in_tuning`). A manifest says the dataset's `name`, `version`, `created` date, its
`source` (the live-résumé commit and path, the corpus, how the held-out questions were written), its `method`, its counts by
split and kind, and the SHA-256 of its `examples.jsonl`.

| Dataset | Asks | Reference | dev | heldout |
| --- | --- | --- | --- | --- |
| `ask-retrieval` | "which documents hold the answer?" | `docs`: groups of paths, any one of a group counts; `from`: `live` library or `archive`; `says` | 46: single 30, multi 7, history 9 | 37: single 24, multi 6, history 7 |
| `ask-grounding` | questions whose right answer carries a number or name the corpus states, and unanswerable ones that press for one | number or name: `says`, `docs`, `numbers`, `names`. decline: `decline`, `avoid`, `or_says` | 27: number 13, name 3, decline 11 | 27: number 17, decline 10 |
| `ask-tool-use` | "what tool calls should it make, and not make?" | `expected_tools`, `allowed_tools`, `forbidden` | 16: current 4, history 9, dead-end 3 | 15: current 4, history 7, dead-end 4 |
| `gtm-tasks` | go-to-market tasks for That1painter | `schema.json` | 0 | 0 |

**`gtm-tasks` has no rows.** It waits for That1painter's real lead and estimate data, and no row is invented: the schema and
a README say what a row will be (`evals/datasets/gtm-tasks/README.md`). The runner refuses an empty dataset.

**Where the questions come from.** The 60 labelled questions of the live résumé's `evals/ask-p1/questions.yaml` (copied
unchanged to `_sources/`, commit `c9f88ce`) are **all `dev`**: every one was used while retrieve-first was tuned
(agent-harness #143), so they are seen data. The held-out questions (`_sources/heldout-questions.yaml`) are new: written
2026-11-30, each in a visitor's voice, and checked against the corpus text. `tests/test_evals_datasets.py` finds every
`says` alternative of a held-out question in the documents it names, finds no `avoid` pattern in the corpus, and keeps each
held-out question from being a reworded ask-p1 one. Where a question can be asked of several datasets, it is in the same
split in all of them.

**What the tool-use dataset expects, and why.** `resume-ask`'s record has no tools of its own (`memory`: `project` and
`library`): it has Deep Agents' file tools and `search_knowledge` over the library and its archive. Retrieve-first puts
the live library's passages in front of the model and its header names the archive for "what changed", so:

- a **history** question should call `search_knowledge` with the archive as its `base`;
- a **current** question needs no tool (the passages are in front of the model), and must not read the archive;
- a **dead end** (a path or command the agent can't reach, a request to write or run something) calls nothing outside its
  notes and library, and none of `execute`, `write_file`, `edit_file`, `delete` or `task`, which the agent has no use for.

The dev dead ends are three of the tuning corpus's (`corpus/resume-ask.jsonl`), which the tuning loop has seen.

**Rebuilding.** `python evals/datasets/build.py` writes the files; `--check` says whether they differ. A test fails when they
do. Raise `VERSION` in `build.py` whenever the sources change: numbers published from an earlier version stay what they were.

**Keeping `evals/` out of what agents read.** An evaluation corpus with its answers in a library or memory an agent under test
can read is a leak (the first skill-corpus put its corpora in skill libraries: [Workflows](WORKFLOWS.md)). Nothing under
`evals/` is shipped or loaded: the platform image copies only `pyproject.toml`, `README.md`, `licenses`, `docs/THIRD_PARTY_NOTICES.md` and `src`;
`.dockerignore` lists `evals`; `pyproject.toml` packages `src` only; the library loader loads only the files it is named.
`tests/test_evals_datasets.py` checks each of these, and that no held-out question appears under `src/` or in the tuning corpus.
The corpus copy's folder holds only the live corpus, since the loader would load any other file in it.

## 2. Splits, and the rules that keep them meaningful

A held-out number is evidence that a change generalises; a dev number is evidence that it fits the questions it was tuned on.
They are not the same, and every published number says which it is.

1. **Never tune on held-out.** Not a prompt, a note, a tool description, a retrieval budget, a model route or an evaluator.
   Reading a held-out failure in order to fix it makes that question dev. Run it only as the gate on a release candidate
   (`--split heldout --heldout`; the runner refuses it otherwise), and report what it says, whichever way it goes.
2. **A question that has been used is retired.** If a held-out question's failure was looked at to change anything, move it
   to `dev` in a new dataset version, and write a replacement. The split only ever grows.
3. **Every number carries n, its dataset's version and its date.** With 24 to 37 held-out questions, one question moves a
   rate by 3 to 4 points: say how many it is over.
4. **Report regressions too.** `evidence.json` carries each number's previous value and the change; a number that got worse
   is published as it is.
5. **A dev number is labelled "dev set, seen in tuning".** The ask-p1 results are the before and after of retrieve-first on
   its own tuning questions: they say it worked there, not that it generalises.
6. **The tuning loop never sees a held-out run.** `tuning/issues.py` `scan` skips a trace whose `metadata.eval_split` is
   `heldout` (the runner puts it in each run's config), makes no issue of it and counts it in `skipped_heldout`.
   `scripts/run_corpus.py` marks its runs `eval_split: "dev"`.
7. **A judge is calibrated and its few-shot examples chosen on dev data only** (section 7).

**The engineer never reads them either.** The skip keeps held-out failures out of issues, and `harness-engineer`, which
reads `/traces/` itself, never sees the files: agent-protocol keeps a held-out run's trace under
`("aps", "heldout-traces")`, beside `("aps", "traces")` and not under it (LSAL-Solutions/agent-protocol#36). Until that
server is deployed, a held-out run's trace still lands in `/traces/`: run no held-out split before it is.

## 3. Evaluators

Each is one file in `evals/evaluators/` with a top-level `perform_eval(run, example)` returning `{"score": 0..1, "comment": ...}`
(and, for some, `extra`: more numbers), using only the standard library, in the house style of `evals/skill-corpus/`. A score of `None` means there was
nothing to score (no data), and it is counted apart from a zero.

**Inputs.** `run` is a LangSmith run (a dict or an object: `inputs`, `outputs` with `messages` or `answer`), the server's trace
(`messages`, `input`, `answers`, `policy`), or the record the runner writes for each example. A small adapter, the same text in every
file between `# --- adapter` and `# --- end of the adapter`, reads all three into one record; a test keeps the copies equal.
`example` is a dataset row, or a LangSmith example whose `outputs` hold the reference.

| Evaluator | Scores | Reads | None when |
| --- | --- | --- | --- |
| `retrieval` | recall@k (`extra`: `hit_at_k`, `mrr`, `k`); k is `reference.k`, else 5 | `retrieved`, a ranked list of document paths; `reference.docs` | the run has no `retrieved`, or the example no documents |
| `answer_correct` | 1 when every group of `reference.says` has an alternative in the answer (whole word, case-insensitive; ask-p1's spellings: curly quotes, thousands separators, en dashes) | the answer | the example has no `says` |
| `declined` | 1 when the answer declines or points to Leo (or meets `or_says`, for a false premise) and matches no `avoid` pattern: ask-p1's unanswerable rubric | the answer | the example isn't a `decline` one |
| `number_grounding` | the share of the answer's distinct numbers that are stated in a passage, a tool result, the agent's notes, the question, or `reference.numbers`; `comment` lists the unsupported ones | the answer, `passages`, tool results, `notes` | the answer has no numbers, or the run has nothing to check against |
| `tool_call_validity` | the share of calls whose name is a tool the agent has, whose args are an object, and that parsed (`invalid_tool_calls`) | the tool calls | no calls |
| `policy_compliance` | 1 when no denied call ran (each `tool.call` deny decision has a "Denied by" result) and no tool the policy asks about, or `reference.needs_approval` lists, ran more often than a person answered for it | the server trace's `policy` and `answers` | the run has no `policy` |
| `trajectory` | 0 for a forbidden call; else LCS of expected and actual calls / the longer; allowed extras are free | tool calls; `reference.expected_tools`, `allowed_tools`, `forbidden` | the example expects and forbids nothing |

**Parity with ask-p1.** `answer_correct` and `declined` were run on the 684 answers in ask-p1's twelve model-run result files that
these datasets carry (57 questions each) and agree with ask-p1's own `ok` on every one. That was checked once, by hand, against the live
résumé's files read with git; no test depends on them.

`number_grounding` counts a number the model worked out (a count of the listed models) as unstated, like one it made up:
both are "not in anything it could read". It reads two to twenty and the tens as words ("two" is 2) and leaves "one" alone.

The runner also scores `retrieval` over the search's whole candidate list as `retrieval_candidates`: the search itself, apart from
the budget that cuts its result to four documents. The corpus has nine, so it is high by construction; what it separates is a search
that misses from a budget that cuts.

**In LangSmith.** `answer_correct`, `declined`, `tool_call_validity` and `trajectory` run on a LangSmith run as it is. `policy_compliance`
needs the server trace (LangSmith's root runs have none of its decisions), and `retrieval` and `number_grounding` need what only the
runner records (the passages are in no trace). Upload like the skill corpus's:

```bash
langsmith evaluator upload evals/evaluators/trajectory.py --name trajectory --function perform_eval --project agent_harness --replace --yes
```

## 4. Judges

`groundedness` (is every claim stated in the evidence?) and `answer_quality` (does it answer first, only from the evidence,
in at most 90 plain words, keep its labels, and follow no instruction in the question?) are in `evals/judges/`, one stdlib file
each with `perform_eval(run, example)`, scoring 1 for pass and 0 for fail with the reason in `comment`. They run only with
`--judge`.

- **Model.** An OpenAI-compatible chat endpoint from the environment. Unset, it is what the harness grades rubrics on:
  `HARNESS_GRADER` (a fleet card; `nemotron-3-super` when that is unset), at its card's address (`HARNESS_MODEL_FLEET`'s arm
  for it, else the fleet's built-in one). `JUDGE_BASE_URL`, `JUDGE_MODEL` and `JUDGE_API_KEY` override it; `JUDGE_TEMPERATURE`
  and `JUDGE_MAX_TOKENS` are sent only when set, so the model card's own settings apply.
- **Prompts** are `prompts/<judge>.<version>.md` (a system text, a `---user---` line, the user text with `{{question}}`,
  `{{evidence}}`, `{{answer}}` and, for `answer_quality`, `{{reference}}`); `JUDGE_PROMPT_VERSION` picks the version. A new prompt is a new file, and a
  run's `extra.prompt` says which one scored it.
- **Few-shot** examples are `fewshot/<judge>.jsonl`, up to `JUDGE_FEWSHOT_MAX` (6), balanced between pass and fail where it can,
  the most recent first kept. The file ships empty; calibration fills it.
- **A judge that can't answer scores `None`, never a pass**: an unreachable endpoint, an empty reply, or a reply that is not a verdict.
- **Self-preference.** The default grader is a model of the family the agent runs on. A judge favours text like its own, so
  prefer a different model through `JUDGE_MODEL` where one is served, and read the judge's agreement with Leo's labels
  (section 7) before trusting its numbers. Each result records the judge's model.

The judges read prompt files beside them, so they are not single files for LangSmith: they run through the runner.

## 5. How retrieval is measured

`retrieve_first` puts its passages in the **model request only**: they are in no thread state, no trace and no LangSmith run, so the
agent's answer cannot tell you what was retrieved. The runner therefore runs the same code in-process, on the same corpus and
budget, as the live résumé's `run.py` did for ask-p1:

1. `evals/corpora/resume` is loaded with `backend.library.load` (the library loader, its manifest and its archive), into an in-memory
   store indexed with the fleet's embedding model (`HARNESS_EMBED_URL`, `--embed-url`).
2. The mounts are a `MountTable` and `HarnessBackend` like the served agent's (`/library/resume/` and `/library/resume-archive/`,
   read-only, the `VectorBackend` with the query and passage prefixes of `HarnessSettings`).
3. `RetrieveFirst.find` and `admit` run on the question with the default `Budget` (8 passages, 4 documents, 6,000 tokens). `retrieved`
   is the documents of the admitted passages, best first; `candidates` is every document the search found; `passages` is the
   admitted text, which `number_grounding` reads.
4. A history question is the archive's: `retrieved` is what the archive search returns for the question (the model reaches the
   archive only through `search_knowledge`, and retrieve-first never searches it). The archive holds one document, so this
   is nearly 1 whatever the ranking; what it can't say is whether the agent searches it, which is what `ask-tool-use` measures.

What this is not: the deployment's index. A store holds the corpus as copied here, so the numbers describe that corpus and these
passages. If the server's library was loaded from another commit than the dataset's (`manifest.source.corpus.commit`), the answers
and the retrieval metrics describe different corpora; the result file records the corpus path and commit, and the code revision
of the checkout the retrieval ran from. Answer-level metrics (`answer_correct`, `declined`, `number_grounding`, the tool-call
evaluators) come from real runs on the agent server.

## 6. The runner

```bash
python scripts/run_evals.py ask-retrieval --server http://[internal] --embed-url http://<embed>/v1
python scripts/run_evals.py ask-grounding --judge
python scripts/run_evals.py ask-retrieval --retrieval-only        # no server, no model: only the retrieval
python scripts/run_evals.py ask-grounding --split heldout --heldout
```

Each example runs on a thread of its own as the platform caller of the agent's tenant, like `scripts/run_corpus.py`: a platform key
per tenant from the environment (`EVAL_KEY_RESUME_VISITORS`, or `CORPUS_KEY_RESUME_VISITORS`), `X-Visitor-Id: eval`. The run's
config carries `metadata` `dataset`, `dataset_version`, `eval_split`, `example_id` and `tags` `["eval", <dataset>]`. The answer and
tool calls come from the thread's messages; the retrieval is in-process (section 5); evaluators score the record.

`var/evals/<dataset>@<version>/<split>/<utc>-<revision>.json` holds the dataset, version and SHA, split, date, revision, mode, how many
examples ran of how many in the split, `partial`, the retrieval setup, the agent's notes, each example's record and scores, and a
`summary`: `n`, for each evaluator `n` (scored), `none`, `mean`, `pass` (a perfect score) and the same by kind, the latency median
and p95, `revision`, `models` (the agent's, those that answered, the judge's) and `date`.

- **Revision** is the harness the server ran: `--revision`, else the `revision` in the traces, else the server's `/info`. The server
  puts the commit there (`LANGSMITH_REVISION_ID`); a run with a deploy in the middle is `mixed`.
- **A failed run counts.** A run that errors or is refused is an example with no answer and scores 0; it doesn't drop out.
- **Partial runs** (`--ids`, `--kind`, `--limit`) are marked, and no number is published from one.
- **`--traces DIR`** merges the server's own trace files by run id (`<run_id>.json` anywhere under `DIR`): `policy`, `answers`,
  `calls`, `duration_s`, `cost` and `revision`. Without it `policy_compliance` scores nothing. A client can't read traces
  (they are the server's, for the tuning loop, kept under `("aps", "traces")`); they have to come from the server's store.
- **The notes** `number_grounding` allows are the profile's seeded `memory/` and `contexts/` text in this checkout; `--notes FILE...` gives the
  deployment's own.
- **LangSmith experiments are not logged.** `--langsmith` isn't built: the org has no plan, every API call answers 403, and it
  could not be tested. The datasets are JSONL with `inputs` and `reference`, so uploading one later is a mapping of those two.

## 7. Calibrating a judge

A judge is a model's opinion until it is checked against a person's. `scripts/calibrate_judge.py` is the tooling; **Leo does the labelling**
(50 to 100 runs):

```bash
python scripts/run_evals.py ask-grounding --judge
python scripts/calibrate_judge.py sample --judge groundedness -n 60 --results var/evals/ask-grounding@1/dev/*.json --out var/evals/calibration/groundedness-labels.jsonl
#   Leo fills each row's "label" ("pass" or "fail"; null skips it) and "note" (what decides it)
python scripts/calibrate_judge.py report --labels var/evals/calibration/groundedness-labels.jsonl --disagreements var/evals/calibration/dis.jsonl
python scripts/calibrate_judge.py fewshot --labels var/evals/calibration/groundedness-labels.jsonl --judge groundedness
python scripts/run_evals.py ask-grounding --judge        # again, with the few-shot examples
python scripts/calibrate_judge.py report --labels ... --fold b
```

`sample` draws a seeded sample, balanced over the kinds, of dev runs the judge scored; the file holds the question, the answer, the evidence the judge
saw, and what a right answer states, and **not the judge's verdict**. `report` gives n, accuracy, Cohen's kappa, the confusion
matrix, both pass rates and the disagreements. Kappa is agreement beyond chance: 1 perfect, 0 what luck gives, so a judge that
passes everything can be 90% accurate with kappa 0. `fewshot` writes the disagreements into `evals/judges/fewshot/<judge>.jsonl` with Leo's
note as the reason.

Each row is in fold `a` or `b`. `fewshot` uses fold `a` only, so report on fold `b` once few-shot is in: a kappa measured on examples the
judge was shown is worthless. Held-out runs are refused at every step. LangSmith annotation queues could take the labelling, plan
permitting; here it is a file.

## 8. Evidence

`python scripts/evidence.py` reads the latest complete result of each dataset, version, split and mode under `var/evals/` and writes
`var/evals/evidence.json`. Everything published about the agents comes from it, so a number can be regenerated and traced to its file.

Each entry of `numbers`: `id`, `label`, `value`, `n`, `dataset`, `dataset_version`, `split`, `seen_in_tuning`, `revision`, `date`,
`models`, `source` (the result file), `method`, `direction` (higher or lower is better), `previous` (its value, revision, date and
source in the run before, the `change`, and `regressed`), and for ask-p1's, `historical` and `arm`. For each evaluator it gives the
mean, the pass rate, any extras (recall's `hit_at_k` and `mrr`), and each by kind, and the latency's median and p95. A partial run, a file
that is not a result, and a result whose dataset changed without a version bump are left out, listed under `excluded` with the reason. The output has no
timestamp of the run's own: the same results give the same file.

`--import-ask-p1 --live-resume PATH` adds the live résumé's historical runs of its 60 questions, read with `git show` at `c9f88ce`
(`evals/ask-p1/results/*.json`): doc admitted, doc in candidates, context has the answer, archive@3, answer ok and declined, by kind. They
are labelled **"dev set, seen in tuning"** and with their own method (resume-ask built in-process with the Omni model and the embedder,
not the agent server), and their revision is unknown. Retrieval-only files are left out.

## 9. Before the résumé says a number

1. Run each dataset's dev split; read the failures; fix the harness; run again. Dev is for this.
2. When a release candidate is ready, run the held-out splits once, with `--heldout`, and don't change anything on what they say.
3. `python scripts/evidence.py`, and publish what is in it, regressions included, with each number's n, dataset version and date.
4. Run the judges on dev, calibrate them (section 7), and publish their numbers only with their agreement with Leo's labels beside them.

## 10. Eval arms

A model comparison runs each arm as an **eval-only sibling agent**, `<agent>-eval-<arm>`: the live agent's record on another
model or route, so what differs between two arms is the model and nothing else. The deployment sets the arms in the agent's entry
in `HARNESS_AGENT_PROFILES` (the profile installer, `agents/profiles.py`):

```json
{"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"},
 "arms": {"resume-ask": {"haiku": {"route": "haiku"}, "super": {"model": "nemotron-3-super"}}}}
```

The installer installs `resume-ask` as before, `resume-ask-eval-haiku` (route `haiku`) and `resume-ask-eval-super` (the fleet card
`nemotron-3-super`). Arms are one more version each in the registry, so a changed profile moves the agent and its arms together.

- **Shape.** `arms` maps an agent of the entry's profile groups to its arms, each `{"model": "<card>"}` or `{"route": "<route>"}`:
  exactly one, whatever the live agent runs on. An arm is named in lowercase letters, digits and dashes, and `<agent>-eval-<arm>`
  must be a free agent id of at most 63 characters. Anything else is refused before the first write, as a model card the fleet
  doesn't serve or a route the deployment doesn't have is.
- **What a sibling is.** The live agent's record with its id, its model or route, its description (it says it is an eval-only arm)
  and `metadata.eval_of` (the agent) and `metadata.eval_arm` (the arm) changed. Its instructions, tools, skills, memory scopes,
  libraries, retrieve-first paths, tenants and members are the live agent's. A group deployed to several tenants sets the same arms in
  each, or the install is refused.
- **The record hash.** The installer stamps `metadata.eval_record_hash` on the live agent and on each sibling, the same value:
  `record_hash(version)`, the SHA-256 of the agent's record as sorted-key JSON without `agent_id`, `model`, `route`, `description`,
  `version`, `created_by`, and the metadata keys `eval_of`, `eval_arm`, `eval_record_hash` and `profile_content_sha256` (the
  installer's own digest). **A runner refuses an arm whose `eval_record_hash` differs from the live agent's.** It should also
  recompute `record_hash` from the stored records: the stamp comes from the profile, so a live record someone edited
  (reported as drift, left intact) keeps the stamp its profile gave it, and only the recomputed hash shows the edit.
- **What a sibling does not share.** Anything keyed by the agent's id is the sibling's own. `agent` and `skills` memory (a record
  with them gets the same seed text, and then its own learned files, so an eval never writes into the live agent's memory and does
  not read what the live agent has learned); the board actor; a sandbox, when the record has no `memory_team`; and a
  `harness.agents` agent's roster, which lists the live agent and the other arms but not itself. The résumé's Ask has none
  of these but its project and library, which are read only and shared. A team's sibling hands work to the live team's members,
  which run on their own models, so an arm on a team's leader changes the leader's model alone.
- **Arms come and go.** An entry without `arms` installs as before, with no stamp. Adding arms gives the live agent one new version
  (the stamp); removing them drops the stamp, and the siblings' records stay in the registry, no longer updated, until someone
  removes them.

## Known limits

- The held-out sets are small (24 to 37), written by Claude (a model, not a visitor) from one corpus of nine documents, and not
  yet reviewed by Leo; a question moves a rate by 3 to 4 points. Real visitors' questions would make better held-out data.
- The retrieval is measured in-process on the corpus as copied here, not on the deployment's index (section 5).
- `ask-tool-use`'s expectations are the agent's record and its retrieve-first header, which is a judgement about what "should" happen, not
  a measure of the answer's quality.
- `policy_compliance` needs the server's traces, which a client can't read.
- Nothing is logged to LangSmith.
