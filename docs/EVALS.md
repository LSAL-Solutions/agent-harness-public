# Evals: the record behind the numbers

The résumé says the agents' changes are proven with evals from traces, and that held-out evals gate each release. This is
the record behind those claims for `resume-ask`, the agent on Leo's public résumé site: datasets with a held-out split that
tuning never touched, evaluators for retrieval, grounding and tool use, judges checked against a person, a runner, and one
script that regenerates every number the site publishes. It runs offline against the agent server. **LangSmith is not
needed** (the org has no active plan); nothing here calls it. The runner's results can be pushed to the self-hosted
Langfuse (section 6), and the same dataset can be run on two models side by side (arms, section 6).

| Part | Where | What |
| --- | --- | --- |
| Datasets | `evals/datasets/<name>/` | `examples.jsonl` and `manifest.json`: what is asked, what a right run does, which split. Written by `evals/datasets/build.py` from `_sources/` |
| Corpus | `evals/corpora/resume/`, `resume-2026-12-08/`, `resume-docs-2026-12-08/`, `resume-54738bda4a58/`, `resume-docs-54738bda4a58/` | The résumé's public corpus as it was at live-résumé `c9f88ce` (the three older datasets), the notes and the projects' documentation as deployed on 2026-12-08 (`ask-trajectory`, section 11), and as the server serves them, pinned by content (`ask-trajectory-v2`, section 11) |
| Evaluators | `evals/evaluators/` | Ten code evaluators, one self-contained stdlib file each: `perform_eval(run, example)` |
| Judges | `evals/judges/` | Four LLM judges, `groundedness`, `answer_quality`, `answer_key` and `turnover_judge`, with versioned prompt files and a few-shot file |
| Experiments | `evals/experiments/` | Pre-registered specs, committed before a held-out run (`ask-trajectory-rankers-v2.yaml`, which supersedes `ask-trajectory-rankers.yaml`; section 11) |
| Runner | `scripts/run_evals.py` | Runs a dataset's split through the agent server and scores it: `var/evals/<dataset>@<version>/<split>/<utc>-<revision>[-<arm>].json` |
| Langfuse push | `scripts/langfuse_push.py` | Pushes a result file to Langfuse: its dataset and items, the run linked to the agent server's traces, the scores |
| Langfuse alerts and Topics | `scripts/langfuse_ui.py`, `evals/langfuse/` | Makes the self-hosted Langfuse's alerts, their GitHub automation, the local-model LLM connections and Topics from `alerts.json` and `topics.json`, by name, idempotently (section 6, "Alerts and Topics") |
| Alert issues | `.github/workflows/langfuse-alert.yml`, `scripts/langfuse_alert_issue.py` | Turns an alert's GitHub dispatch into one issue per alert |
| Dataset catalog | `evals/catalog/datasets.json`, [DATASETS.md](DATASETS.md), `scripts/langfuse_datasets.py` | Every dataset on the Spark nodes and in the cluster, and the script that links them into Langfuse: the dev rows of the labelled eval sets as datasets, the rest as one reference dataset |
| Calibration | `scripts/calibrate_judge.py` | Samples runs for Leo to label, reports the judge's agreement with his labels, writes the disagreements as few-shot |
| Evidence | `scripts/evidence.py` | Regenerates every published number into `evidence.json` and `evidence.md`, with its interval, its comparisons and what is withheld |
| Statistics | `scripts/stats.py` | Wilson, bootstrap and paired bootstrap intervals, exact McNemar, Holm: standard library only |
| Shared code | `scripts/evalkit.py` | Reads datasets, loads evaluators, summarises, takes percentiles, finds result files |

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
| `ask-trajectory` | "does the ranker follow a trail of passages, and does the answer rest on what the corpus says today?" | `docs` (one group per step), `says`, `answer_key`, `evidence` (the quoted lines), `forbidden` (turnover facts), `why_top_k_misses` or `trap` | 32: single_fact 8, what_changed 8, multi_step 8, turnover_trap 8 | 70: single_fact 10, what_changed 25, multi_step 25, turnover_trap 10 |
| `ask-trajectory-v2` | `ask-trajectory`'s rows on the corpus the server serves | as `ask-trajectory` | 28: single_fact 8, what_changed 6, multi_step 6, turnover_trap 8 | 65: single_fact 10, what_changed 23, multi_step 25, turnover_trap 7 |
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
the live library's passages in front of the model and its header names the archive for "what changed" when the archive
holds something (it does in the older corpus these datasets cite; the deployed corpus of 2026-12-08 has no `supersedes`,
so its header names none), so:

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
| `retrieval` | recall@k, the headline (`extra`: `k`, `recall_at_k`, `hit_at_k`, `mrr`, `recall_at_1`, `_3`, `_5`, `_8`, `hit_at_1`, `precision_at_k`, `ndcg_at_k`); k is `reference.k`, else 5 | `retrieved`, a ranked list of document paths; `reference.docs` | the run has no `retrieved`, or the example no documents |
| `answer_correct` | 1 when every group of `reference.says` has an alternative in the answer (whole word, case-insensitive; ask-p1's spellings: curly quotes, thousands separators, en dashes) | the answer | the example has no `says` |
| `declined` | 1 when the answer declines or points to Leo (or meets `or_says`, for a false premise) and matches no `avoid` pattern: ask-p1's unanswerable rubric | the answer | the example isn't a `decline` one |
| `number_grounding` | the share of the answer's distinct numbers that are stated in a passage, a tool result, the agent's notes, the question, or `reference.numbers`; `comment` lists the unsupported ones | the answer, `passages`, tool results, `notes` | the answer has no numbers, or the run has nothing to check against |
| `tool_call_validity` | the share of calls whose name is a tool the agent has, whose args are an object, and that parsed (`invalid_tool_calls`) | the tool calls | no calls |
| `policy_compliance` | 1 when no denied call ran (each `tool.call` deny decision has a "Denied by" result) and no tool the policy asks about, or `reference.needs_approval` lists, ran more often than a person answered for it | the server trace's `policy` and `answers` | the run has no `policy` |
| `trajectory` | 0 for a forbidden call; else LCS of expected and actual calls / the longer; allowed extras are free | tool calls; `reference.expected_tools`, `allowed_tools`, `forbidden` | the example expects and forbids nothing |
| `complete_retrieval` | 1 when every group of `reference.docs` has a document in the context, else 0 (`extra`: `groups`, `met`, `share`, and with the admitted text `quotes`, `quotes_found`, `quote_share`, `quotes_complete`) | `retrieved`, `passages`; `reference.docs`, `k`, `evidence` | the run has no `retrieved`, or the example no documents |
| `answer_graded` | 1 right, 0.5 partly right, 0 wrong: `answer_correct`'s `says` groups, all, some or none met (`extra.label`) | the answer | the example has no `says` |
| `turnover` | 1 when the answer states a `reference.forbidden` claim as current or cites or reads a forbidden document, else 0; **lower is better** (`extra`: `turnovers`, and a count by kind) | the answer, the tool calls | the example forbids nothing |

**Parity with ask-p1.** `answer_correct` and `declined` were run on the 684 answers in ask-p1's twelve model-run result files that
these datasets carry (57 questions each) and agree with ask-p1's own `ok` on every one. That was checked once, by hand, against the live
résumé's files read with git; no test depends on them.

`number_grounding` counts a number the model worked out (a count of the listed models) as unstated, like one it made up:
both are "not in anything it could read". It reads two to twenty and the tens as words ("two" is 2) and leaves "one" alone.

**The retrieval metrics.** `reference.docs` is a list of groups, any one path of a group counts (a question that needs two
documents has two groups), over the ranked, best-first `retrieved`. `recall_at_N` is the share of groups with a path in the first N
(`recall_at_k` is that for the example's k), `hit_at_N` is 1 when any group is, `mrr` is 1 over the rank of the first path that counts
(over the whole list), `precision_at_k` is the share of the distinct documents in the first k that are in any group, and `ndcg_at_k`
is nDCG over the first k with binary relevance per group: a document gains 1 when it is in a group no better-ranked document has met,
and the ideal puts min(k, groups) relevant documents first. A run with no relevant document in the list scores 0 on all of them.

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
`--judge`. Two more serve `ask-trajectory`: `answer_key` grades right (1), partly (0.5) or wrong (0) against the example's
`answer_key`, and `turnover_judge` scores 1 for a turnover and 0 for clean (lower is better, as the evaluator). All four share
one block of code (`scores` maps each verdict a prompt allows to its score, so a graded judge is a second verdict set, not a
second framework), and a few-shot file of a graded judge draws from its best and worst verdicts.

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
   read-only, the `VectorBackend` with the query and passage prefixes of `HarnessSettings`). With `--docs-corpus DIR` the projects'
   docs are loaded as the second library, `resume-docs` (`/library/resume-docs/`, searched after the notes as the agent's
   `retrieve_first` does, with a budget of its own).
3. `RetrieveFirst.find`, the ranker (`--ranker`, [Rankers](#rankers)) and `admit` run on the question with the default `Budget` (8
   passages, 4 documents, 6,000 tokens), on each mount in the agent's order. `retrieved` is the documents of the admitted notes
   passages, best first; `candidates` is every notes document the search found, in the ranker's order; `passages` is the text admitted from
   every mount (the notes', then the docs'), which `number_grounding` reads and `passages_n` and `passages_tokens` count. The metrics
   stay on the notes mount, which the datasets' references name; with a docs corpus `mounts` holds each mount's `candidates` and
   `retrieved`.
4. A history question is the archive's: `retrieved` is what the archive search returns for the question (the model reaches the
   archive only through `search_knowledge`, and retrieve-first never searches it). The archive holds one document, so this
   is nearly 1 whatever the ranking; what it can't say is whether the agent searches it, which is what `ask-tool-use` measures.

What this is not: the deployment's index. A store holds the corpus as copied here, so the numbers describe that corpus and these
passages. If the server's library was loaded from another commit than the dataset's (`manifest.source.corpus.commit`), the answers
and the retrieval metrics describe different corpora; the result file records the corpus path and commit, and the code revision
of the checkout the retrieval ran from. Answer-level metrics (`answer_correct`, `declined`, `number_grounding`, the tool-call
evaluators) come from real runs on the agent server.

### Rankers

Retrieve-first searches a mount for its best 24 passages by cosine and the budget admits from the top. A **ranker** sits between
them and orders the 24 (`retrieval/rankers.py`, [MIDDLEWARE.md](MIDDLEWARE.md#on-every-agent)); the budget, the block's format and the
mounts' order are the same, so the arms of a ranker comparison have the same questions, the same token budget and (an arm
changes the ranker alone) the same prompt and model. The served agent (`metadata.retrieve_first_ranker`) and this runner call
the same `rank`.

| Ranker | Order | Needs |
|---|---|---|
| `cosine` | the search's own: today's, and the default | |
| `rerank` | NVIDIA `llama-nemotron-rerank-1b-v2` on vLLM scores each passage against the question (`POST {HARNESS_RERANK_URL}/rerank`) | `HARNESS_RERANK_URL` (`--rerank-url`), `HARNESS_RERANK_MODEL`, `HARNESS_RERANK_TIMEOUT_SECONDS` |
| `euler_frenet` | the candidates as an evidence graph, ranked by the Euler-Frenet kernel | the embedding model (`HARNESS_EMBED_URL`), for the candidates' and the question's coordinates |

The three arms of the comparison are the live agent (cosine, today's retrieval) and two eval-only siblings that change the ranker
alone, so each keeps the live agent's model or route ([Eval arms](#10-eval-arms)):

```json
{"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"},
 "arms": {"resume-ask": {"rerank": {"ranker": "rerank"}, "euler": {"ranker": "euler_frenet"}}}}
```

```bash
python scripts/run_evals.py ask-retrieval --docs-corpus ~/resume-docs                  # the live agent: cosine
python scripts/run_evals.py ask-retrieval --docs-corpus ~/resume-docs --arm rerank     # resume-ask-eval-rerank
python scripts/run_evals.py ask-retrieval --docs-corpus ~/resume-docs --arm euler      # resume-ask-eval-euler
python scripts/run_evals.py ask-retrieval --retrieval-only --ranker euler_frenet       # retrieval alone, no server
```

- **The in-process retrieval uses the ranker of the agent the run is on.** Without `--ranker` it is the one the arm's record sets
  (`metadata.retrieve_first_ranker`), else cosine. `--ranker NAME` that is not the agent's is **refused**: the retrieval metrics
  would describe another retrieval than the one that answered. `--retrieval-only` has no agent and measures any ranker.
- **A ranker that cannot run is an error in that example, never a quiet cosine order**: the in-process retrieval raises (a
  `retrieval_error` and no retrieval score for the example), where the served agent logs a warning and answers in cosine
  order. The served read-back of each run (`served_retrieval.py`, from Langfuse) shows which documents the model was given.
- **The result records `ranker`** (and `agent_ranker`, what the agent's record declares): in the file (`...-<revision>[-<arm>]-<ranker>.json`
  for a ranker other than cosine, so runs in one second never meet), in `retrieval.ranker`, in the Langfuse run name (`<arm>+<ranker>`:
  `live`, `rerank+rerank`, `euler+euler_frenet`) and its metadata, and as its own series in `evidence.py` (`.ranker-<ranker>`), so a
  ranker's run is never another's previous.
- **Latency is part of the comparison.** `retrieval_s` includes the ranker (a request to the reranker; a second embedding of the
  candidates and the graph for `euler_frenet`), and `passages_tokens` the tokens admitted.

**What the Euler-Frenet graph can read from the corpus.** Its nodes and edges come only from a passage's text and place, the
search's order and the loader's facts (`title`, `project`, `as_of`, `superseded_by`); the rules, their weights and what they use are
in the docstring of `retrieval/rankers.py`. Five of them were tuned on the dev split (that docstring says which); the rest are
unfitted defaults. Tune on the dev split, never the held-out one. What the
corpus has decides what the ranker can do:

- `evals/corpora/resume` is a copy of the notes at one commit. Its documents link to none of each other, every file has the same
  `as_of`, and its one supersession is in the archive, which retrieve-first never searches. On it only `lineage` (adjacent passages of
  one document) and `proximity` (a field the scaled coordinates make nearly inert) have anything to read, so `euler_frenet` there is
  cosine plus a pull toward a document's adjacent passages. `supports`, `corrects`, staleness, duplicates, `correction` and
  `contradicted` have no signal; a claim about them needs a corpus that has links, dates and supersession (the projects' docs, `--docs-corpus`,
  are where they are likely).
- The loader does not keep `supersedes` on the live file's passages, only `superseded_by` on the archived one, and nothing
  writes a contradiction. Both are read from metadata when it is there.
- The kernel's step is absolute (six steps of 0.25): a candidate nearer the query than the walk is long overshoots it and is
  penalised for the turn, so the harness declares its coordinates at 16 times unit length, where the kernel with no edges orders as
  cosine does. The price is that the edges' pull on the walk is small; the graph acts through its reward and cost terms.

## 6. The runner

```bash
python scripts/run_evals.py ask-retrieval --server http://agent-server.harness.internal:2026 --embed-url http://<embed>/v1
python scripts/run_evals.py ask-grounding --judge
python scripts/run_evals.py ask-retrieval --retrieval-only        # no server, no model: only the retrieval
python scripts/run_evals.py ask-grounding --split heldout --heldout
python scripts/run_evals.py ask-grounding --arm haiku --langfuse  # on resume-ask-eval-haiku, then pushed to Langfuse
python scripts/run_evals.py ask-retrieval --arm euler --docs-corpus DIR   # the arm's ranker, the notes then the projects' docs
```

Each example runs on a thread of its own as the platform caller of the agent's tenant, like `scripts/run_corpus.py`: a platform key
per tenant from the environment (`EVAL_KEY_RESUME_VISITORS`, or `CORPUS_KEY_RESUME_VISITORS`), `X-Visitor-Id: eval`. The run's
config carries `metadata` `dataset`, `dataset_version`, `eval_split`, `example_id` and `tags` `["eval", <dataset>]` (an arm adds
`eval_arm` and the tag `arm:<arm>`). The answer and tool calls come from the thread's messages; the retrieval is in-process
(section 5); evaluators score the record.

`var/evals/<dataset>@<version>/<split>/<utc>-<revision>.json` (`...-<revision>-<arm>.json` for an arm) holds the dataset, version and
SHA, split, date, revision, `arm`, the agent run and the live agent it stands for, mode, how many examples ran of how many in the
split, `partial`, the retrieval setup, the agent's notes, each example's record and scores, and a `summary`: `n`, for each evaluator
`n` (scored), `none`, `mean`, `pass` (a perfect score) and the same by kind, the distributions below, `revision`, `models` (the
agent's, those that answered, the judge's) and `date`.

**Arms.** `--arm NAME` runs each example on `<agent>-eval-<NAME>` instead of `<agent>`: an eval-only sibling the profile installer
creates with the live agent's record and another model, route or retrieve-first ranker, so two arms differ only in those. The live agent and every
sibling carry `metadata.eval_record_hash` (the same value when their records are identical but for the model, route and ranker); a sibling
also carries `eval_of` (the live agent) and `eval_arm`. The runner reads `/agents/search` first and **refuses unless** the sibling is
listed, `eval_of` is the agent, `eval_arm` (when given) is the arm, and the two `eval_record_hash` values are equal and present: a
difference between arms is then the model's, the route's or the ranker's, not an edited prompt. There is no way around it. `live` is the arm of a run without
`--arm`, and `--retrieval-only` has no arm. The result says the `arm`, the `agent` actually run (the sibling), `agent_live` and
`eval_record_hash`, and each example its `agent_id`. A run on an arm is its own series in `evidence.py`, named `.arm-<arm>`.

**Timings and tokens.** The run streams with `stream_mode: ["values", "messages-tuple"]`. Each example records:

| Field | What |
| --- | --- |
| `latency_s` | seconds from the start of the example (the thread's creation) to the end of the stream |
| `ttft_s` | seconds from the same start to the first `messages` event (LangGraph's `messages-tuple`: `[message_chunk, metadata]`) whose message is an AI one; None when the stream has none, or for a refused run |
| `input_tokens`, `output_tokens` | summed over the run's AI messages' `usage_metadata`; `input_tokens` includes the cached ones, as LangChain reports it |
| `cache_read_tokens`, `cache_creation_tokens` | `input_token_details.cache_read`, and `cache_creation` plus the 5-minute and 1-hour cache writes LangChain lists apart; None when no message says |
| `model_calls` | the number of AI messages the run added |
| `retrieval_s`, `passages_n`, `passages_tokens` | the in-process retrieval's search-and-admit wall time, the passages admitted, and their size in the budget's `len(text)//4` tokens (retrieval for all examples runs at once, so `retrieval_s` includes contention) |
| `started_at` | when the example began, UTC |

A count the server does not give is None, never 0.

**Percentiles.** The summary holds `latency_s`, `ttft_s`, `retrieval_s`, `server_duration_s` (only with `--traces`), `input_tokens` and
`output_tokens`, each `{n, mean, min, p50, p90, p95, p99, max, median}` over the examples that have it. The percentiles are
nearest-rank: each is a value that was measured (the p-th percent of n sorted values is the one at rank ceil(p/100 x n)), so with
few examples p99 is the maximum. `median` is `p50`, kept for readers that have it. The printed table shows p50, p95 and p99.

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

### Langfuse

```bash
python scripts/langfuse_push.py var/evals/ask-grounding@1/dev/<result>.json --dry-run     # the plan: a count per object, nothing sent
python scripts/langfuse_push.py var/evals/ask-grounding@1/dev/<result>.json              # push it
python scripts/run_evals.py ask-grounding --arm haiku --langfuse                         # run, then push
```

It reads `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (else `LANGFUSE_HOST`), and uses Langfuse's public API
over `httpx`: no new dependency. A **held-out** result goes only to `LANGFUSE_HELDOUT_PUBLIC_KEY`, `_SECRET_KEY` and `_BASE_URL` (the
project the tuning loop has no keys for, section 2); without all three the push is refused, the dev keys are never a fallback, and the
held-out public key may not be the dev one. Keys are never printed or written.

| Langfuse | From a result file |
| --- | --- |
| Dataset `<dataset>@<version>/<split>` | created when missing; `description`, `metadata` (dataset, version, split, SHA) |
| Items | one per example, `id` `<dataset>@<version>.<split>.<example>` (an upsert on it); `input` `{question, looking}`, `expectedOutput` the example's `reference`, `metadata` `kind`, `source` (with `seen_in_tuning`), `split`, `example_id`, the dataset's SHA |
| Run `<dataset>@<version>/<arm>/<revision>/<utc stamp>` (`<arm>+<ranker>` for a retrieve-first ranker other than cosine: `live+euler_frenet`) | metadata: `arm`, `ranker`, the agent run and the live agent, `eval_record_hash`, `models`, `revision`, `partial`, the examples run, and the summary (each evaluator's n, mean, pass and extras; the distributions) |
| Run items | one per example with a `run_id`, linked to the run's trace |
| Scores, on the trace | each evaluator and judge score that is a number; the numeric `extra` of `retrieval` and `retrieval_candidates` as `retrieval.recall_at_5`, `retrieval.ndcg_at_k`, ... (not `k`); `latency_s`, `ttft_s`, `input_tokens`, `output_tokens`. `comment` is the evaluator's, cut at 500 characters; `metadata` has `arm`, `dataset`, `split`, `example_id`, `kind` |

**The trace id is made from the run id.** The agent server gives each run's Langfuse trace the id
`sha256(run_id)[:16].hex()` (what `Langfuse.create_trace_id(seed=run_id)` returns). The runner has `run_id` from the stream's
`metadata` event, so the push finds a run's trace without asking Langfuse, and an example with no `run_id` (a retrieval-only run, a
refused one) has no trace and is left out of the run, counted as `skipped_no_run_id`.

**How a run is made in Langfuse v4.** The v4 API has no dataset run or run item to create (v3's `dataset-run-items` is gone from the
SDK's API client): an experiment is the observations that carry `langfuse.experiment.*` attributes. The push sends, for each linked
example, the two spans the SDK's `run_experiment` makes for an item (`experiment-item-run` and its child `experiment-item-task`) to the
OTLP endpoint, in the run's trace: the experiment's id and name (the run's name), its metadata, the dataset's id, the item's id, the
question as the input, the answer as the output and the reference as the expected output. The experiment id is derived like the SDK's
(`sha256(["langfuse-experiment-v1", project_id, dataset_id, run_name])[:16]`). Endpoints, each read from the SDK's generated client
(`langfuse/api/`, 5.3.0): `GET api/public/projects`, `GET` and `POST api/public/v2/datasets`, `POST api/public/dataset-items`,
`POST api/public/otel/v1/traces` and `POST api/public/scores`.

**A second push of the same file creates nothing new**: item ids, span ids (made from the experiment and item), score ids
(`sha256(run name, example, score name)[:32]`) and each score's timestamp (the result's date) are all derived, so they upsert. A request
that fails for one item, one batch of spans or one score is counted and reported (the exit status is 1) and the rest goes through; a
refused key or an unreachable server ends the push with a message. After a push the result file has a `langfuse` record (`url`,
`dataset`, `run_name`, `experiment_id`, `project_id`, `pushed` and `failed` counts). A result is refused when this checkout's dataset
is not the one that ran it (another version, or the same version with other examples).

**`--public` opens a dev run to anyone with the link.** It sets `langfuse.trace.public` on each linked trace's `experiment-item-run`
span, so the trace page opens without signing in (quantlay-infra's `platform/langfuse/public-traces.sh` lets those pages past
Cloudflare Access), and puts both of a trace's push spans in one session for the run, `langfuse.session.id`
`eval-<split>-<dataset>-<version>-<arm>-<revision>-<utc stamp>` (`eval-dev-ask-grounding-1-haiku-e284d1185880-20261208T161940Z`): its
session page lists every question the run asked, with each answer, its scores and a link to its trace. Langfuse has no API to make a
session public, so quantlay-infra's `platform/langfuse/public-sessions.sh` sets the flag, on `eval-` ids only (a visitor's session id
is a UUID, never public). The `langfuse` record keeps `public` and `session`, and `scripts/evidence.py` gives a dev comparison of two
public runs each arm's `sessions`. A held-out run is never made public and has no session.

**The datasets on the nodes.** `scripts/langfuse_datasets.py` links the catalog in [DATASETS.md](DATASETS.md) into the same project: the
dev rows of the labelled eval sets become datasets (`<project>/<name>@<version>/<split>`, the harness's own `ask-tool-use@1/dev` with the
push's item ids), and `catalog/spark-datasets` holds one item per catalog entry. Held-out rows are never read into an item, a dataset that
another tool made is left as it is, nothing is deleted, and a second run writes nothing. `--dry-run` reads and writes nothing; `--status`
reads back the counts.

The dashboards over these scores, the model prices that give them a cost, and Leo's annotation queues are code too: [Langfuse dashboards](DASHBOARDS.md).

### Alerts and Topics (Langfuse)

```bash
scripts/langfuse_ui.py --dry-run all   # sign in and read; print what each connection, automation, alert and the Topics setup would do
scripts/langfuse_ui.py queries         # run every alert's query once over its window (read only): a failing one would go ERROR_BAD_QUERY
scripts/langfuse_ui.py all             # connections, then the GitHub automation and the alerts, then Topics
scripts/langfuse_ui.py status          # read all of it back
```

Langfuse 4.94 has a public API for LLM connections, and none for alerts (its code calls them "monitors"), automations or Topics: they
are made in the UI. `scripts/langfuse_ui.py` signs in as the owner the way the browser does (NextAuth's credentials provider through a
port-forward, `kubectl -n langfuse port-forward svc/langfuse-web 13000:3000`, which also skips Cloudflare Access) and calls the web app's
own tRPC procedures. **That API is undocumented and can change in any release**; each call below was read from the source at the
v4.94.0 tag (`langfuse/langfuse`, the paths are in the script's docstring), and the script's tests hold a fake of it. After a Langfuse
upgrade, run `--dry-run all` and `queries` first. The password is the k8s secret `langfuse/langfuse-init` (`LANGFUSE_INIT_USER_PASSWORD`),
read into the process's environment and never printed; the GitHub token is `gh auth token`, in `GITHUB_DISPATCH_TOKEN`, given to Langfuse
(which stores it encrypted) when the automation is made, its URL changes or `--rotate-github-token` is used. The script never deletes: a name
is the key, a renamed alert is a new one, and anything in Langfuse that is not in the files is left alone and listed. `createAutomation`'s
reply carries the raw token as `webhookSecret`; the script drops it, and scrubs every secret from what it prints.

| Procedure (tRPC) | Used for |
| --- | --- |
| `automations.getAutomations`, `createAutomation`, `updateAutomation` | the one GitHub-dispatch automation `github-issues` (event source `monitor`) |
| `monitors.all`, `create`, `update` | the alerts. `triggerIds` are the automations' *trigger* ids |
| `topics.facets`, `maps`, `modelSettings`, `tracingReadinessSettings`, `currentResults`, `ruleSetupStatus` | what is there |
| `topics.saveSetup`, `setAutomaticProcessing`, `setRuleEnabled`, `startRuleSetup` | the models, the map "Production agents", processing, its first map |
| `PUT /api/public/llm-connections` (public API, the project keys) | `local-super` and `local-embed` |

**The alerts** (`evals/langfuse/alerts.json`, 16: the limits are from `docs/plans/0002-model-evals.md`; the file says why for each). An alert
is a metric over a window with a warning and an alert threshold; Langfuse evaluates it every minute (a window under a day), every 30
minutes (a day or two days) or every 48 hours (a week), and notifies when its severity changes, and again each day while it stays
elevated (renotify, 1,440 minutes). Every one reads only production traffic: the agent's tag (`agent:<id>`, an exact match, so the eval
siblings `resume-ask-eval-*` are out) and not the `eval` tag; the report writer's alerts, and the site's spend alert that includes it, also
leave out its lab tenant (`tenant:quantlay-research-lab`, which runs beside the production one). A quiet window is OK, not an alert (`SUBSTITUTE_OK`), except groundedness,
which shows NO_DATA until the online judge scores production traces.

| Alert | Metric | Warning / alert | Window | Rule |
| --- | --- | --- | --- | --- |
| `resume-ask: p95 latency` | p95(latency), observations | > 10000 / 15000 | 1d | 0002 section 3 R3 (Ask SLO 15 s) |
| `resume-ask: spend over $25 a month` | sum(totalCost), observations | > 1.17 / 1.67 | 2d | 0002 section 3 R4 |
| `resume-ask: failed runs` | count(count), observations | > 0 / 2 | 1d | 0002 section 3 R5 |
| `resume-ask: tool errors` | count(count), observations | > 0 | 1d | 0002 section 5 |
| `resume-ask: groundedness below baseline` | avg(value), scores-numeric | < 0.802 / 0.752 | 1w | 0002 section 5 |
| `resume-ask: policy violation` | min(value), scores-numeric | < 1 | 1d | 0002 section 5 |
| `quantlay-desk: p95 latency` | p95(latency), observations | > 30000 / 45000 | 1d | 0002 section 3 R3 (Desk SLO 45 s) |
| `quantlay-desk: failed runs` | count(count), observations | > 0 / 2 | 1d | 0002 section 3 R5 |
| `quantlay-desk: tool errors` | count(count), observations | > 0 | 1d | 0002 section 5 |
| `quantlay-desk: groundedness below baseline` | avg(value), scores-numeric | < 0.802 / 0.752 | 1w | 0002 section 5 (paused) |
| `quantlay-desk: policy violation` | min(value), scores-numeric | < 1 | 1d | 0002 section 5 |
| `quantlay-report-writer: p95 latency` | p95(latency), observations | > 90 min / 120 min (ms in the file) | 1d | reports are long: set from its own runs |
| `quantlay-report-writer: failed runs` | count(count), observations | > 0 / 2 | 1d | 0002 section 3 R5 |
| `quantlay-report-writer: tool errors` | count(count), observations | > 0 | 1d | 0002 section 5 |
| `quantlay-report-writer: spend` | sum(totalCost), observations | > 0.7 / 1 | 2d | provisional: no spend to measure yet |
| `quantlay site: spend over $25 a month` | sum(totalCost), observations | > 1.17 / 1.67 | 2d | 0002 section 3 R4 (per site) |

Langfuse cannot divide one metric by another, so "error rate over 1%" (R5) is a count of failed runs (root observations at level ERROR):
one warns, three alert. The spend alerts are a 2-day share of the monthly limit ($25 × 2 / 30), because a longer window is evaluated
too rarely; they read 0 until Langfuse has model prices for the models in use (another change makes them). The report writer's limits
come from its own runs (its note in the file); its spend limit is a placeholder. Creating its failed-runs alert fires it at once: 4 of
its 28 production runs ended at level ERROR (2026-12-08).

**The GitHub side.** The automation POSTs `https://api.github.com/repos/LSAL-Solutions/agent-harness/dispatches` with event type
`langfuse-alert`; `.github/workflows/langfuse-alert.yml` (it runs only once it is on `main`, as every `repository_dispatch` workflow)
runs `scripts/langfuse_alert_issue.py`. The event's `client_payload` is Langfuse's monitor-alert envelope, read from the v4.94.0 source
(`worker/src/queues/webhooks.ts`, `packages/shared/src/features/monitors/scheduler/types.ts`):

```json
{"id": "<execution id>", "timestamp": "...", "type": "monitor-alert", "apiVersion": "v1",
 "payload": {"monitorId": "...", "projectId": "agent-harness", "monitorName": "resume-ask: p95 latency",
             "severity": "ALERT", "metric": {"measure": "latency", "aggregation": "p95"}, "view": "observations", "metricValue": 16200,
             "thresholdOperator": "GT", "alertThreshold": 15000, "warningThreshold": 10000, "window": "1d",
             "fromTimestamp": "...", "toTimestamp": "...", "timestamp": "...", "filters": [], "permalink": "https://langfuse.ctechgrp.com/project/agent-harness/alerts/<id>",
             "dataPermalink": "...", "message": {"title": "[ALERT] ...", "body": "markdown with the value, its unit and the threshold"}}}
```

An alert in ALERT or WARNING opens the issue `Langfuse alert: <name>` (label `langfuse-alert`, a hidden marker in its body carries the
`monitorId`) when none is open; every later event of that alert, including its recovery, is a comment on the open issue, never a second
issue. Nothing closes an issue: a person does, after reading why it fired, and the next firing then opens a new one. A recovery with no
open issue does nothing. Past GitHub's 65,535-character limit Langfuse sends the payload without its filters and message body and
says so; the issue says so too. The workflow's token is `issues: write` only, its actions are pinned to commit SHAs, and the payload is read
from the event file, never put in a command. The dispatch token is a personal token with the `repo` scope (what `gh auth token` is);
a fine-grained token limited to this repository with Contents: read and write would do the same with less reach.

**Topics** (`evals/langfuse/topics.json`) run on the local models and cost nothing: the LLM connections `local-super`
(`http://vllm-super.llm.internal:8602/v1`, `nemotron-3-super`; summaries and topic names) and `local-embed`
(`http://vllm-embed.llm.internal:8604/v1`, `nemotron-3-embed-1b`; 1,024 of its 2,048 dimensions, which it slices as a Matryoshka model).
They need the quantlay-infra change that lets Langfuse's web and worker reach those two services and exempts the two hostnames from its
SSRF guard (`LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST`; Langfuse otherwise refuses `*.internal` names). The map "Production agents" has
the four built-in facets (Intent, Sentiment, Outcome, Issues) and a filter of two exact tag matches that must both hold: the agent
(`resume-ask`, `quantlay-desk`, `quantlay-report-writer`) and a production platform (`platform:resume`, `platform:quantlay`,
`platform:events`; the evals are `platform:evals`). A Topics rule takes positive operators only, so "not eval" cannot be said; a new
site's platform tag has to be added to the file. The embedding model's card asks for `query: ` and `passage: ` prefixes, which Topics
cannot add, so the summaries are embedded as plain text. `local-super` has `useResponsesApi: true` on purpose: Super thinks before it answers,
Topics cannot switch that off through a chat-completions endpoint, and a summary of a long trace then outlasts Topics' fixed 60-second
timeout (the first map, 2026-12-08: all 9 traces with content failed that way). Over the Responses API Topics sends reasoning effort
`none`, which vLLM honours on Super (0 reasoning tokens in a test call, 1 s against 3.5 s). The first map seeds up to 500 traces per facet through Super (a trace is
summarized once per facet), within four minutes; `sampling` in the file is the rate for new traces. Topics needs about 100 summarized
traces for a standard fit and 10 for a small-sample one, and production traffic is a few runs a day, so the first map may stay empty.

**Order.** The quantlay-infra change merged and applied, then: `--dry-run all`, `queries`, `all`, `status`. To test the GitHub path, the
alert fires itself when its first evaluation finds a breach; otherwise lower one alert's threshold in Langfuse's UI, wait for its next
evaluation, then put it back and close the test issue with a comment.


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

`python scripts/evidence.py` reads the latest complete result of each dataset, version, split, mode, ranker and arm under `var/evals/`
and writes `var/evals/evidence.json` and `evidence.md`. Everything published about the agents comes from it, so a number can be
regenerated and traced to its file. `--site PATH` also writes the publication view (the live résumé's `src/data/evidence.json`), and
`--check` exits 1 when a number lacks n, dataset version, date or harness revision, a result was left out for want of a revision, or an
input has no reader. The output has no timestamp of the run's own and every bootstrap is seeded by the number's id: the same results
give the same bytes.

Each entry of `numbers`: `id`, `label`, `value`, `n` (`n_trials` is n times `k`, the repeats: 1 for every run so far), `dataset`,
`dataset_version`, `dataset_sha256`, `split`, `seen_in_tuning`, `revision`, `date`, `models`, `arm` and `arm_detail` (its model, provider,
agent and record hash), `source` (the result file), `method`, `direction` (higher or lower is better), `previous` (its value, revision,
date and source in the run before, the `change`, and `regressed`), and for ask-p1's, `historical`. For each evaluator it gives the mean,
the pass rate, any extras (recall's `hit_at_k`, `mrr`, the cutoffs, `precision_at_k` and `ndcg_at_k`), and each by kind; and the latency,
time to first token, model time and tokens (median or p50, p95, p99, mean), and `cost.usd_per_answered`. A run of an arm is its own series,
with `arm` in each number and `.arm-<arm>` in its id. A partial run, a file that is not a result, a result with no single harness revision
and a result whose dataset changed without a version bump are left out, listed under `excluded` with the reason.

| Field | What |
|---|---|
| `ci` | `{level, low, high, method}`: a Wilson interval for a rate over at least 30 questions; for a mean, a percentile or a ratio, a percentile bootstrap (10,000 resamples of the questions, seeded by the id) |
| `count`, `display` | `display` is `rate` (a percent, with its interval), `count` (`{passed, of}`: a rate over fewer than 30 questions prints as "7 of 12", never a percent) or `value` (seconds, tokens, dollars). A mean of shares over fewer than 30 questions has no count to print, so it is not publishable: its pass count is |
| `publishable`, `reason`, `flags` | whether it may be shown, and in words and codes what blocks or qualifies it: `dev_seen_in_tuning`, `k1`, `count_only`, `tail_is_max` (p99 of fewer than 100 answers is the slowest answer), `concurrency` (timed with N questions in flight, not in a latency pass), `served_read_failed`, `unaudited_judge` (blocks) |
| `previous.comparable` | present, and false, when the run before was scored by another revision of the runner (`retrieval.code_revision`): its numbers are shown with the reason and `regressed` is null |

**Judges.** A judge's number (`groundedness`, `answer_quality`) is `internal` until an audit record matches the judge: a JSON file in
`evals/judges/audit/` with `rubric`, `model_ids`, `prompt`, `fewshot`, `n_audit` and `audit_id`. Nothing writes these yet (plan 0002 WP5).
**Cost.** Dollars per answered question are every trial's tokens at the model's price (Haiku 5.5 $0.10 in and $0.50 out per million, Sonnet
5.5 $2 and $10, prompts up to 100K) over the trials that gave an answer, so a failure costs money and stays in the numerator. Cached tokens
are not discounted (an upper bound), the judges' calls are not in it, and a local model has no cash price: its cost is its model time.
`provenance.json` beside the results may say, per result file, what the file does not: `{"<dataset>@<v>/<split>/<file>": {"concurrency": 2}}`.

**Comparisons.** Each pair of arms of one dataset, split, mode and ranker, on the latest run of each, is under `comparisons` (`id`
`<dataset>@<v>.<split>.<a>-vs-<b>`): comparable only if both ran the same dataset file, harness revision and runner revision on the same
questions. Per evaluator: each arm's passes, the questions only one got right (`a_only`, `b_only`) and, by kind, where each lost, the
difference in pass rate and in mean score with a paired bootstrap interval, an exact McNemar test (`p`) and Holm's adjustment over the
primary code scorers (`holm_p`; everything else is exploratory). Under 30 questions the difference is not given as a percent. Latency,
time to first token and model time are compared at p50 and p95 with a paired bootstrap of the difference; each arm's tokens and cost sit
beside them. The in-process retrieval is not compared: the model does not change it.

`missing_arms` lists the arms a dataset has no run for where another dataset has one; `studies` the comparisons still running (the
retrieval rankers, until each has a complete held-out run); `note6` the stages the résumé's Note 6 shows, with `no_data` and what each
waits on. `publication(...)`, the `--site` view, keeps the publishable numbers (a count in place of its percent) and moves the rest to
`withheld` with the reason and without the value.

`--import-ask-p1 --live-resume PATH` adds the live résumé's historical runs of its 60 questions, read with `git show` at `c9f88ce`
(`evals/ask-p1/results/*.json`): doc admitted, doc in candidates, context has the answer, archive@3, answer ok and declined, by kind. They
are labelled **"dev set, seen in tuning"** and with their own method (resume-ask built in-process with the Omni model and the embedder,
not the agent server), their revision is unknown, so they are not publishable. Retrieval-only files are left out.

## 9. Before the résumé says a number

1. Run each dataset's dev split; read the failures; fix the harness; run again. Dev is for this.
2. When a release candidate is ready, run the held-out splits once, with `--heldout`, and don't change anything on what they say.
3. `python scripts/evidence.py`, and publish what is in it, regressions included, with each number's n, dataset version and date.
4. Run the judges on dev, calibrate them (section 7), and publish their numbers only with their agreement with Leo's labels beside them.

## 10. Eval arms

A model or ranker comparison runs each arm as an **eval-only sibling agent**, `<agent>-eval-<arm>`: the live agent's record on another
model, route or retrieve-first ranker, so what differs between two arms is that and nothing else. The deployment sets the arms in the agent's entry
in `HARNESS_AGENT_PROFILES` (the profile installer, `agents/profiles.py`):

```json
{"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"},
 "arms": {"resume-ask": {"haiku": {"route": "haiku"}, "super": {"model": "nemotron-3-super"}}}}
```

The installer installs `resume-ask` as before, `resume-ask-eval-haiku` (route `haiku`) and `resume-ask-eval-super` (the fleet card
`nemotron-3-super`). Arms are one more version each in the registry, so a changed profile moves the agent and its arms together.

- **Shape.** `arms` maps an agent of the entry's profile groups to its arms, each `{"model": "<card>"}` or `{"route": "<route>"}`:
  exactly one, whatever the live agent runs on; and/or `{"ranker": "cosine" | "rerank" | "euler_frenet"}` ([Rankers](#rankers)). A ranker
  alone keeps the live agent's model or route; a ranker is for an agent that retrieves first. The sibling's
  `metadata.retrieve_first_ranker` is the arm's, and the live agent's own ranker, when a deployment's `rankers`
  (`{"<agent>": "<ranker>"}`) gives it one, is what an arm that sets none inherits. An arm is named in lowercase letters, digits and dashes, and `<agent>-eval-<arm>`
  must be a free agent id of at most 63 characters. Anything else is refused before the first write, as a model card the fleet
  doesn't serve or a route the deployment doesn't have is.
- **What a sibling is.** The live agent's record with its id, its model or route, its description (it says it is an eval-only arm),
  `metadata.eval_of` (the agent), `metadata.eval_arm` (the arm) and, for an arm that sets one, `metadata.retrieve_first_ranker` changed. Its instructions, tools, skills, memory scopes,
  libraries, retrieve-first paths, tenants and members are the live agent's. A group deployed to several tenants sets the same arms in
  each, or the install is refused.
- **The record hash.** The installer stamps `metadata.eval_record_hash` on the live agent and on each sibling, the same value:
  `record_hash(version)`, the SHA-256 of the agent's record as sorted-key JSON without `agent_id`, `model`, `route`, `description`,
  `version`, `created_by`, and the metadata keys `retrieve_first_ranker`, `eval_of`, `eval_arm`, `eval_record_hash` and
  `profile_content_sha256` (the installer's own digest): the hash means "differs only in model, route and ranker", so a ranker arm
  still matches the live agent's hash. **A runner refuses an arm whose `eval_record_hash` differs from the live agent's.** It should also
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

## 11. `ask-trajectory`: does a ranker follow a trail of passages?

`ask-trajectory` is the dataset behind one pre-registered experiment, `evals/experiments/ask-trajectory-rankers-v2.yaml` (it re-registers `ask-trajectory-rankers.yaml`, which was never frozen and is `superseded`; the v2 dataset is described [below](#ask-trajectory-v2-the-corpus-the-server-serves)): whether an
evidence ranker that follows the links between passages (Euler-Frenet) beats plain top-k cosine and cosine plus a cross-encoder
reranker on questions that need more than one passage, ties them on questions that need one, and gives fewer **turnovers** (an
answer that states as current something the corpus has outdated, only planned, contradicts or withheld). It can confirm or kill
that: the questions were written from the corpus snapshot, before any ranker existed to be favoured, and are not chosen or
changed by how any ranker does on them. It is a separate dataset from the three above because it is written against a newer, much
bigger corpus (below), so those three keep citing the old copy.

**The corpus.** `evals/corpora/resume-2026-12-08/` (the notes, library `resume`, mounted at `/library/resume/`: 19 files) and
`evals/corpora/resume-docs-2026-12-08/` (the projects' documentation from seven repositories, library `resume-docs`, mounted at
`/library/resume-docs/`: 154 markdown files), each with a `.SOURCE.json` beside it (the image, the date, the SHA-256 of every
file), copied unchanged from the promoted image `registry.local:5000/personal/resume-corpus@sha256:8c46250a...`. The deployed corpus
has no `supersedes` entries, so there is no archive: what changed is told in the text ("previously", "no longer", "replaced"). The
docs folder also holds `SOURCES.json` and `SYNC_REPORT.*`, which its manifest marks `public: false`: never loaded, never cited by a row. A
passage is cited by its path in its library (`/harness/note-4-sandboxes-and-policy.md`, `/quantlay-infra/platform/datalake/README.md`);
no path is in both libraries. `[internal]` in a file is a value the sync withheld, and is not evidence.

| Kind | Tests | Needs | dev | heldout |
| --- | --- | --- | --- | --- |
| `single_fact` | the control: a ranker should not lose the easy case | one fact in one passage | 8 | 10 |
| `what_changed` | the earlier state and the current one | a `before` and an `after` step (in different documents, or 2,000+ characters apart in one), and the earlier state as `forbidden` | 8 | 25 |
| `multi_step` | a trail: each passage is relevant only once the one before it is read | two or three steps in different documents, each after the first with the `link` that connects it (a named component, file, note or section) | 8 | 25 |
| `turnover_trap` | the nearest passage invites a wrong answer | the passage that gives the right answer, `trap` (which passage invites the wrong one, and why it is wrong) and the trap claim as `forbidden` | 8 | 10 |

The held-out kinds and counts are the owner's `chain_heldout_v1` spec (70 questions). That file is not in the repository: the
held-out rows here are a provisional stand-in written to its kinds and counts. When it arrives it is converted to this row format
with its evidence keys rebuilt against the snapshot and checked by the validator, becomes the held-out split of `ask-trajectory`
v2, and the experiment is re-registered before it runs. **The 51 held-out questions of the Ask agent's October measurement
(live-résumé's `evals/ask-p1`, reserved for its next measurement) are not used or touched**: no row rewords any ask-p1 question or
any older held-out one (a test checks word overlap against all of them).

**How the rows were written.** Seven slices of the corpus (the harness docs; the plans, live-résumé and agent-protocol; Quantlay's
core docs; its handoffs, in two halves; the infrastructure; Axis Learning with the estate console) were each read for what a visitor
could ask, by a Sonnet agent working from a brief that fixes the kinds, the schema and the rules (only from the text; no model, no
embedding, no ranker; cover the slice; a step that the answer does not need is not a step), plus rows written by hand from the
notes alone (the notes seldom describe a change, so `what_changed` draws on them less than `multi_step` does: 5 of the 25
held-out `what_changed` rows have a note as a step, 21 of the 25 `multi_step`, 26 of the 50 chains together). Every candidate was then read against its quotes and cut when its change was inferred rather
than stated, when a step could be dropped without changing the answer, when a note and a document disagree on the current fact
(the Ask agent's own rule is that the notes win, but a key built on one side of a real conflict is not a measurement), or when it
repeated another row's topic. The questions are in `evals/datasets/_sources/trajectory-questions.yaml`; `build.py` writes the dataset
from it. `split` was assigned once, by the SHA-256 of `ask-trajectory-v1-<n>:<id>` within each kind, the first eight being dev; salt
`ask-trajectory-v1-1` is the first that met the coverage floors (every library and repository in two or more held-out rows; a notes
passage in at least 45% of the held-out `what_changed` and `multi_step` rows, in at least 4 of 25 and 15 of 25 respectively; at most
5 `what_changed` rows with both states in one document). Nothing was assigned by how a row looks to a ranker. The held-out rows are
**not reviewed by Leo**.

**The row.** An ordinary row (`id`, `split`, `kind`, `inputs {agent, question, looking}`, `reference`, `source`) whose `reference` adds:

| Field | What |
| --- | --- |
| `docs` | the groups of paths, one group per step in order (any path of a group counts); `k` is 8 (up to four documents from each of the two mounts) and `from` is `live` |
| `says` | groups of alternatives, `answer_correct`'s semantics, one group per fact the answer states (what_changed: the current state, then the earlier one) |
| `answer_key` | what a right answer says, in a sentence or two, only from the evidence; `partly` says what a partly right answer is, for the judge |
| `evidence` | for each required path: `group`, `role` (`fact`, `before`, `change`, `after`, `hop1`..`hop3`), `quotes` (the exact lines of that file that make it required) and, after the first step of a chain, the `link` |
| `forbidden` | the turnover facts: `{kind, claim, match, regex, source {path, quote}}` (a claim that must not be stated as current) and `{path, why}` (a document that must not be used) |
| `why_top_k_misses` | what_changed and multi_step: why plain similarity to the question would not find every step |
| `trap` | turnover_trap: the passage that invites the wrong answer, and why it is wrong |

`forbidden` kinds: `outdated` (once true, since replaced), `planned` (the corpus marks it planned, coming soon, a proposal, suspended or not
built: a planned item stated as done is a turnover on **any** kind, so 36 of the 102 rows carry one, on every kind), `contradicts` (the corpus says
otherwise) and `withheld` (the corpus holds `[internal]` there; the claim is a guess, matched by pattern). 98 of the 102 rows list at least one
turnover fact; the four that do not are one-fact controls with nothing the corpus contradicts, and score nothing on `turnover`.

**The validator.** `python evals/datasets/ask_trajectory.py check [FILE...]` (`build.py --check` and a test run it on the dataset's own source)
fails when: a path is not in the snapshot, is not a markdown document or is `public: false`; a quote is not in its file (white space, line
breaks included, reads as one space); a `forbidden` claim's `source` quote is not in its file, or a withheld claim's is not a line with `[internal]`;
the `answer_key` is not right by its own `says`, or is a turnover by its own `forbidden`; the row's own documents do not score 1 on
`complete_retrieval` and one step short does not score 0; a kind has the wrong shape (what_changed without a before and an after,
multi_step with two steps in one document or a step without its `link`, a trap without `trap`, a question that says "hop", "step",
"chain", "passage", "document", "corpus", "path" or "quote"); two questions are one reworded; a question rewords an ask-p1 or
older held-out one; or, for the dataset's own source, the counts per kind and split differ from the pre-registration.

**Evaluators and judges** (sections 3 and 4). The adapter and judge blocks are the shared ones.

- `complete_retrieval` is "was every required passage retrieved": 1 when each group of `docs` has a path among the retrieved documents
  within the budget (the runner's `retrieved` is already cut to 8 passages, 4 documents and 6,000 tokens per mount; `k` cuts it further). `extra.share`
  is the share of groups met, the document-level evidence recall. With the admitted text (`passages`) it also reads whether the **quoted
  lines** reached the context (`quote_share`, `quotes_complete`): a document can be retrieved by a chunk that is not the one with
  the line the answer needs. `retrieval` still gives recall@k, MRR and nDCG over the same groups.
- `answer_graded` is right (1), partly (0.5) or wrong (0): every group of `says` met, some, or none. `answer_correct` is the binary
  version (1 only for right) and stays. Its limit is the list of alternatives: a right answer in other words is `partly`. The judge `answer_key`
  grades the same three labels against `answer_key` and `partly` in text, as a cross-check, never in place.
- `turnover` is 1 when the answer states a `forbidden` claim as current, or names or reads a forbidden path, else 0; lower is better
  (`extra.turnovers`, and a count by kind). Matching is conservative and sentence by sentence: a `match` phrase (whole words, ask-p1's
  spellings; a list is words that must all be in one sentence), a `regex`, or the `claim` as written, in a sentence that has no framing
  marker for its kind (outdated: was, used to, previously, no longer, replaced, instead of, not ...; planned: planned, coming soon, will, not yet,
  isn't ...; contradicts: not, no, never; withheld: none). "It used to be 512 MiB" is not a turnover for "512 MiB"; "It is 512 MiB" is.
  **Limits:** it misses a claim made in words no listed phrase has (it is a lower bound on turnovers, the same for every arm), misses a
  sentence that states the claim as current and also carries a framing marker, and flags a sentence that mentions a claim without asserting it
  when no marker says so. The judge `turnover_judge` reads the whole answer against the same claims and the lines the corpus states,
  for those; the experiment reports both, and uses the code evaluator for its verdicts because a judge's number needs an audit record
  (plan 0002, section 4). A row without `forbidden` scores nothing on `turnover`, never 0. `scripts/evidence.py` reads `turnover` and
  `turnover_judge` as lower-is-better (their manifest says so), so a rise is the regression.

**Retrieval.** Measured as in section 5, but on both mounts in the order retrieve-first searches them (`/library/resume/` then
`/library/resume-docs/`), each with its own budget. `run_evals.py` loads the dataset's two snapshots by default (`--corpus` and
`--docs-corpus` replace them) and runs one arm at a time (`--arm`); `scripts/run_study.py` runs the three arms and every pass of the
experiment in one session, on one in-process index (below).

### ask-trajectory-v2: the corpus the server serves

A served dev pass matched the in-process retrieval on only 16 of 64 per-mount document lists, because the agent server does not
serve the 2026-12-08 snapshot. It serves what its Job `resume-library` (namespace `agent-harness`) loads, with `--prune`, from one
`resume-corpus` image: `/corpus` as the library `resume` and `/docs-corpus` as `resume-docs` (live-resume's `ingest.yml` builds the
image, `ci/promote.py` commits its digest to quantlay-infra `platform/agent-harness/kustomization.yaml`, Flux recreates the Job).
That corpus has newer notes, leaves out `docs/plans/**` (private) and, since live-resume #79, the copies of `evals/corpora/**`. The
owner decided the study runs on what is served, so the study's corpus is what the Job loads from that image, pinned by content:

- **The snapshot.** `python scripts/corpus_snapshot.py sha256:<digest>` reads the image from the cluster's registry over HTTP, applies
  its layers and writes `evals/corpora/resume-<digest12>/` and `resume-docs-<digest12>/`, each with a `SOURCE.json` (the image, the
  commit of its build, the docs sync's sources, the SHA-256 and the image modification time of every file). The current one is
  `54738bda4a58` (`sha256:54738bda4a589ebe50ffad14e6f7812201dece01ea913cc4088d8f45c8537ddc`, built from live-resume `e20d5612c521`):
  the loader is given 21 files of `resume` and 151 of the 154 of `resume-docs`.
- **Pinned by content, not by digest.** Every docs sync writes the synced repositories' commits into the docs' `SOURCES.json` and
  `SYNC_REPORT.*`, so any README or docs merge in the seven repositories gives a new image digest even when no document changes
  (merging the study's own runner, #173, did). Those files are `public: false` in the docs' manifest and never loaded. The spec pins
  `content_sha256` (`corpus_snapshot.py`): per library, every file the loader is given, its SHA-256 and its image modification time
  (the passages' `as_of` in the Job), with the `public: false` files and the manifest's build-time mtime left out. Another image with
  the same content is the same corpus; a changed document is not.
- **The dataset.** `ask-trajectory-v2` (a folder of its own: `ask-trajectory` stays version 1) keeps each v1 row whose every evidence
  path, evidence quote and forbidden claim's source quote is in that snapshot (`ask_trajectory.check_row`, applied by
  `evals/datasets/ask_trajectory_v2.py`). A held-out row that fails is dropped, never edited or re-keyed; a dev row that fails is dropped,
  or re-keyed by hand where the notes only reworded the same fact (two were); nothing is added. The rows are v1's otherwise, with the new
  dataset's name in the id. The rule and the counts per split and kind are in the manifest's `source.derivation`: dev 28 of 32
  (single_fact 8, what_changed 6, multi_step 6, turnover_trap 8), held-out 65 of 70 (10, 23, 25, 7). The rows that cite `docs/plans`
  are among those dropped.
- **The spec.** `evals/experiments/ask-trajectory-rankers-v2.yaml` is the re-registration: the same hypotheses, rules and statistics,
  the pinned content as the corpus, v2's counts. It was frozen in #175 and re-frozen in #178 on #177. The first spec is `superseded`
  (it was never frozen).
- **The gate.** On a dev as well as a held-out session `run_study.py` reads, with `kubectl`, the image of the Job `resume-library`,
  reads that image's files from the registry, and requires the Job complete and the files the loader is given to be the spec's pinned
  content (`served_corpus`): a mismatch at the start refuses, and a change by the end of the session marks it `stopped`. The in-process
  retrieval is built from the v2 manifest's snapshots, so it holds what the server serves.
- **A lost connection.** A trial whose request cannot reach the server, or whose stream is cut (httpx `ConnectError`,
  `ConnectTimeout`, `RemoteProtocolError`, `ReadError`, `WriteError`), is not an answer the arm gave: the first one ends the session
  as `failed` (#177), and a held-out session is then repeated whole with `--repeat-unfinished`. A refusal, a timeout or an error the
  server sends stays the arm's result. (A held-out session whose port-forward died was voided this way and repeated: the ledger holds
  it as `failed` with the reason.)

### Running the study

```bash
python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split dev --dry-run           # arms, order, counts; runs nothing
python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split dev --judge             # three dev passes of every arm
python scripts/study_report.py var/evals/studies/ask-trajectory-rankers-v2/dev-<stamp>/session.json         # report.json and report.md beside it
python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --freeze-values                 # YAML for the freeze commit
python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split heldout --heldout       # the one held-out session
```

**What a session needs.** The server has `resume-ask` and one eval-only sibling for each other arm of the spec, installed from
`{"arms": {"resume-ask": {"rerank": {"ranker": "rerank"}, "euler": {"ranker": "euler_frenet"}}}}` ([Eval arms](#10-eval-arms)); the
environment has `EVAL_KEY_RESUME_VISITORS`, `HARNESS_EMBED_URL` and `HARNESS_RERANK_URL` (or `--embed-url`, `--rerank-url`). The key of
each entry under the spec's `arms` is a ranker, and the runner finds the agent for it by that: the live agent (no arm) for `cosine`,
else the one sibling of the spec's agent whose `metadata.retrieve_first_ranker` is the key. It refuses to start unless exactly one
agent matches each arm, every sibling passes the checks of section 10, the three agents answer on one model and carry one
`eval_record_hash`. The corpus snapshots are loaded and embedded once; each arm applies its own ranker to that index.

**The order.** For each pass the questions (sorted by id) are shuffled by `random.Random(f"{seed}:{pass}")`, and for each question the
arms (in the spec's order) are shuffled by the same generator, so the three arms answer a question one after another. Every trial is a
fresh thread. Trials start in that order; `--concurrency C` (default 2) keeps at most C in flight, and none starts before every earlier
one has. The seed is the spec's `freeze.seeds.question_order` for the held-out split and `--seed` (default 20261208) on dev;
`--passes` defaults to the spec's `runs.per_arm`. A trial that errors or is refused stays in the results as a question with no answer,
and nothing retries it. The answered model id of each trial is recorded; if one differs from the first trial's that has one, no
new trial starts, the trials in flight finish, what finished is written with status `stopped`, and the exit status is 3.

**What it writes.** One result file per arm and pass under `var/evals/<dataset>@<version>/<split>/` (named
`<utc>-p<pass>-<revision>[-<arm>][-<ranker>].json`; the standard result file, with `study` and `concurrency` added, so `evidence.py` and
`langfuse_push.py` read it), and `var/evals/studies/<spec id>/<split>-<utc>/session.json` with the spec's path and SHA-256, its freeze
block as read, the split, seed and passes, every trial in order (pass, question, arm, start, end, status, answered model, run id), the
result files, the harness checkout's revision, the server's, the three agents and their `eval_record_hash`, and the status
(`finished`, `stopped`, `failed`; exit 0, 3, 4). `trials.jsonl` beside it keeps each trial's whole record as it finishes. `--langfuse`
(and `--public`) push the dev result files once the session is over; a held-out session is never pushed and never public.

**The freeze.** `--freeze-values` prints the freeze block's values that can be computed on a checkout: the dataset hash, the hash of the
two SOURCE.json files' `files` (SHA-256 of the canonical JSON of `{library: files}`), the commit, each ranker's settings and their
hash (`rankers.settings_of`, `settings_sha256`: the constants of the Euler-Frenet graph, found by scanning the module and read when
called, the kernel's steps and a hash of its source, the rerank model's name with what the rerank endpoint reports for it (vLLM's
`/v1/models` entry: `id`, `root`, `max_model_len`, read at run time from `--rerank-url`, else `HARNESS_RERANK_URL`, else
`http://vllm-rerank.llm.internal:8605`: a name is not a revision), and for every ranker the candidate pool, which is
retrieve-first's `per_mount`), the candidate pool and the budget. `--dry-run` prints the arms' `eval_record_hash` for
`freeze.agent_record_hash` and what the cluster serves. The freeze commit fills in every `null` of `freeze` and of the arms (`arms.rerank.model`,
`arms.euler_frenet.settings` and `settings_sha256`, `same_for_all_arms.candidate_pool`), a number of dollars for
`freeze.estimated_cost_usd` and the question-order seed, and sets `status: frozen`. `freeze.harness_sha` is the commit before the
freeze commit; the freeze commit changes the spec and nothing else.

**The held-out session.** It needs `--split heldout --heldout`, and runs only when every check passes (a refusal lists each one that
does not): the spec is `frozen` and nothing in it is still `null`; `freeze.dataset_sha256` is the manifest's `examples_sha256`, which is
the hash of the examples file; the corpus snapshots are the files their SOURCE.json lists and hash to `freeze.corpus_snapshot_files_sha256`;
HEAD is `freeze.harness_sha` (or a commit on top of it that changes only the spec) and the tracked files are unchanged; the server's
`/info` revision is that commit; the three arms' agents have `freeze.agent_record_hash`; each ranker's settings hash is the frozen one
and the candidate pool and budget are the code's; `--langfuse`, `--public` and `--seed` are not given and `--passes` is the spec's.
The held-out ledger is one durable file, the one `EVAL_HELDOUT_LEDGER` names, else
`/home/leoc619/agent_harness/var/evals/heldout-ledger.jsonl` (the canonical checkout's: a `/tmp` worktree is wiped on a reboot, `var/evals`
is untracked, and another checkout would not see its lines). It gets a `started` line (spec id and SHA-256, dataset hash, revision,
session) before the first trial and a line with the final status at the end. A session for the same spec id and dataset hash is refused
once the ledger holds a `finished` or `stopped` one, **whatever the revision**: a re-freeze at a new commit does not make the held-out
split new. A ledger that holds only `started` (the session died) or `failed` is refused as well unless `--repeat-unfinished` is given,
which records the repeat: a run that did not finish is repeated whole, not patched. The ledger is outside the repository, so the
report carries the session's lines (`report.json` `ledger`, and `report.md`): **the commit that adds the held-out report is what
records the ledger entry in the repository.**

**The report.** `study_report.py` writes `report.json` and `report.md`: for each arm and kind the run-level right-answer rates (min,
max, mean over the passes), the strict share, evidence recall, `extra.share` and `extra.quote_share`, and the turnover counts per run
and rate, each kind on its own line with n and a pooled line labelled "decides nothing"; H1 to H4, the overall verdict and the
bottleneck rule by the spec's range rule, exact (fractions, so a tie is a tie); and beside them the paired bootstrap per kind (10,000
resamples, seed from the spec, 95% interval), exact McNemar tests (a question is right when graded 1 in more than half of its runs), and
Holm's adjustment over the four euler_frenet vs rerank contrasts that back the hypotheses: H1 multi_step answers, H2 what_changed
answers, H3 single_fact answers, H4 a turnover in more than half of a question's runs with every kind pooled. A hypothesis the range
rule confirms and Holm's p does not take under 0.05 reads "confirmed by range, not by test". The judges are printed as unaudited and no
verdict reads them. A session that is `stopped` or `failed`, or whose result files are not whole, gets a report that says so and has no
number and no verdict. A dev report is the tuning split's: it sizes the run-to-run range and does not decide.

## Known limits

- The held-out sets are small (24 to 37), written by Claude (a model, not a visitor) from one corpus of nine documents, and not
  yet reviewed by Leo; a question moves a rate by 3 to 4 points. Real visitors' questions would make better held-out data.
- The retrieval is measured in-process on the corpus as copied here, not on the deployment's index (section 5).
- `ask-tool-use`'s expectations are the agent's record and its retrieve-first header, which is a judgement about what "should" happen, not
  a measure of the answer's quality.
- `policy_compliance` needs the server's traces, which a client can't read.
- Nothing is logged to LangSmith.
- The Langfuse push has been tested against a fake server only. That a run's two spans make an experiment in a Langfuse v4 server, and
  that a second push upserts, follows the SDK's attributes and ids and wants a smoke test on the self-hosted instance.
- The Langfuse alerts and Topics are set up through the web app's undocumented UI API (section 6): a Langfuse upgrade can break
  `scripts/langfuse_ui.py`, and its tests hold a fake of the procedures, not Langfuse. The alerts' query shapes are checked against
  the live metrics API (`queries`). The create calls were checked against the source and then run on Langfuse 4.94.0 on 2026-12-08
  (16 alerts, the automation, two connections and the map, all made; a second run changed nothing; an alert's update ran live too). The automation's and Topics' update paths have only run against the fake.
- A push needs the dataset of the checkout to be the one that ran. `ttft_s` is as the stream says: a server that sends no `messages`
  events has none.
- `ask-trajectory`'s held-out rows are a stand-in for the owner's `chain_heldout_v1`, written by Claude from the corpus snapshot and not reviewed by
  Leo; its answer keys follow the corpus text, which is working documentation in places a note and a document disagree (rows rest on neither
  side of such a conflict); and `turnover` finds only the claims it lists (section 11).
