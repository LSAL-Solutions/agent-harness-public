# Datasets on the Spark nodes

A catalog of every dataset on spark1, spark2 and spark3 and in the cluster, as of 2026-12-08: 129 entries, one per dataset (a directory family, not a file). The machine-readable copy is [evals/catalog/datasets.json](../evals/catalog/datasets.json); this page is generated from it (`python scripts/datasets_catalog.py`), and `scripts/langfuse_datasets.py` links it into Langfuse.

It was made by a read-only census: file counts, sizes and modification times from directory listings, field names from parquet footers, the first line of a jsonl, json keys and csv headers, and a hash only for the small eval sets. No data was moved, copied or modified; nothing sealed was opened.

## At a glance

Entries by kind and node (an entry on two nodes counts under both):

| Kind | spark1 | spark2 | spark3 | cluster | entries |
|---|---:|---:|---:|---:|---:|
| llm-eval | 1 | 10 | 1 | 14 | 26 |
| llm-train | 3 | 0 | 2 | 44 | 48 |
| corpus | 6 | 1 | 0 | 0 | 7 |
| domain-data | 9 | 27 | 6 | 1 | 33 |
| model-artifact | 2 | 3 | 2 | 0 | 6 |
| other | 5 | 4 | 1 | 2 | 9 |
| **all** | **26** | **45** | **12** | **61** | **129** |

`cluster` is ConfigMaps, volumes, Garage S3, Dagster and the nemo-gym catalog: things that are not a directory on a node. The 56 nemo-gym entries are *declared* there, with no proof they were fetched.

Langfuse: **6** imported, **21** not-imported, **102** reference-only.

The largest entries (sizes are the sum over the listed paths, copies included):

| Entry | Size | Nodes | Kind |
|---|---:|---|---|
| `trtllm-artifacts` | 571.0 GiB | spark1, spark3 | model-artifact |
| `hf-model-cache-spark3` | 433.0 GiB | spark3 | model-artifact |
| `tl-qualification` | 338.9 GiB | spark2 | domain-data |
| `hf-model-cache-spark1` | 190.0 GiB | spark1 | model-artifact |
| `tl-studies` | 138.5 GiB | spark2 | domain-data |
| `hf-model-cache-spark2` | 112.1 GiB | spark2 | model-artifact |
| `nyse-protected-sealed-evidence` | 95.9 GiB | spark2 | domain-data |
| `qm-exp-physicsnemo-tensorstore` | 83.0 GiB | spark2 | domain-data |
| `quantlay-releases` | 57.8 GiB | spark1, spark2 | other |
| `stateblock-stagea-controller-capture` | 50.8 GiB | spark1, spark3 | llm-train |

## What is in Langfuse

Project `agent-harness` at https://langfuse.ctechgrp.com. Only the **dev** rows of labelled LLM eval sets are imported (question or conversation in, expected output beside it); every other dataset is reference only.

| Langfuse dataset | Dev rows | Catalog entry | Made by |
|---|---:|---|---|
| `ask-retrieval@1/dev` | 46 | `harness-ask-retrieval` | scripts/langfuse_push.py |
| `ask-grounding@1/dev` | 27 | `harness-ask-grounding` | scripts/langfuse_push.py |
| `ask-tool-use@1/dev` | 16 | `harness-ask-tool-use` | scripts/langfuse_datasets.py |
| `harness/tuning-corpus@2026-10-09/dev` | 106 | `harness-tuning-corpus` | scripts/langfuse_datasets.py |
| `axis/helper-eval@1/dev` | 15 | `axis-helper-eval` | scripts/langfuse_datasets.py |
| `nemoclaw/router-intent@1/dev` | 104 | `nemoclaw-router-eval` | scripts/langfuse_datasets.py |
| `catalog/spark-datasets` | 129 | all entries | scripts/langfuse_datasets.py |

`catalog/spark-datasets` holds one item per catalog entry above: its input is the name and description, its metadata is the catalog record. It can be browsed in Langfuse and linked to experiments later; it holds no rows of any dataset.

**Held-out, not imported** (reserved for the separate held-out project, which does not exist yet):

- `harness-ask-retrieval`: heldout, 37 rows
- `harness-ask-grounding`: heldout, 27 rows
- `harness-ask-tool-use`: heldout, 15 rows
- `harness-heldout-questions`: heldout, 51 rows
- `harness-ask-trajectory`: heldout
- `axis-helper-eval`: heldout, 30 rows
- `stateblock-phase9i-task-graph`: heldout, 552 rows
- `stateblock-phase9i-task-graph`: lockbox v1, v2, v3, 1656 rows
- `qm-p3v4-worker`: LOCKBOX_W7_PLUS
- `nyse-protected-sealed-evidence`: sealed

**Ids and names.** `<project>/<name>@<version>/<split>` for what this script imports (`harness/tuning-corpus@2026-10-09/dev`, `nemoclaw/router-intent@1/dev`, `axis/helper-eval@1/dev`); the harness's own sets keep the bare `<name>@<version>/<split>` that `scripts/langfuse_push.py` uses, with the same item ids, so a later push upserts the same items. `ask-retrieval@1/dev` and `ask-grounding@1/dev` were pushed by that script and are left as they are. Item metadata: source path, node, commit, sha256 of the source file, the row's own id.

## Findings

- quantmodel-data on spark2 is 629 GiB in 473,921 files (tensorlens-ml 490 GiB, of which qualification 339 GiB and studies 138 GiB), plus nyse_latent at 149 GiB: together about 780 GiB of the 2.1 TiB in use there.
- The cluster does not add copies of it: the tensorlens-ml-artifacts volume (500 Gi RWX) is NFS from /srv/nfs/tensorlens/artifacts on spark2, whose listing matches ~/quantmodel-data/tensorlens-ml, and tensorlens-ml-sources (500 Gi ROX) is ~/quantmodel-data itself.
- The biggest things on spark1 and spark3 are not datasets: builds/trtllm artifacts (spark1 260 GiB, spark3 205 + 105 GiB) are mostly .pt captures and checkpoints, and spark3's two trees share hardlinked files, so their sizes overlap; Hugging Face caches hold 112 GiB (spark2), 190 GiB (spark1) and 433 GiB (spark3) of model weights.
- The labelled LLM eval sets are few and small: the harness's ask-retrieval (83 rows), ask-grounding (54) and ask-tool-use (31), the 106-row tuning corpus, nemoclaw's 104-query router eval and the Axis helper's 45 conversations. Only the harness sets and the Axis helper decide a dev/held-out split in their source; the 51 held-out questions behind the ask-* sets and the 30 held-out Axis helper conversations stay out of the dev Langfuse project.
- Another 393 evals.json files (1,658 evals) sit in ~/.agents/skills: third-party skills' own evals, not the owner's, left out of the import.
- The nemo-gym catalog declares 56 Hugging Face datasets (30 train, 13 eval, 7 hold, 5 rl, 1 replay) for the datalake's datasets-raw bucket, but the dataset-fetch cronjob is suspended with no last run and no Job exists, so nothing confirms the lake holds any of them; the S3 bucket needs credentials and was not read.
- allenai/tutormoments-preview has a hub cache entry on spark2 with no snapshot (12 KB: refs only); HuggingFaceH4/ultrachat_200k is the only Hugging Face dataset actually on a node (spark3, 1.6 GiB parquet plus a 2.9 GiB arrow cache). spark1's Nemotron-3-Nano-Omni download has an unfinished .incomplete blob (5.5 GB).
- Held-out and lockbox partitions exist outside the harness too (StateBlock phase9i lockboxes v1-v3, p3v4 LOCKBOX_W7_PLUS season partitions, nyse sealed_evidence): all are listed as held-out, not imported.
- Provider-licensed and restricted data sits in several places: PFF (the API export json is marked restricted), FTN, NGS, The Rundown, ThetaData option chains (nyse source and sealed evidence), The Odds API pulls. They are catalogued by path and schema only.
- The ~/agent_harness checkout on spark2 is at b5a60b6 (2026-10-13) and has none of evals/datasets: the harness datasets live in git (origin/main) and in temporary worktrees under /tmp, which a reboot wipes.
- The same data is repeated across nodes: quantmodel-data/canonical/nfl subsets (spark1, spark3), p3v4_worker (spark1, spark3), quantlay-cell (spark1, spark3), the mm_* and nodec bundles (all three), patent reports (spark1, spark3), OLMoE hf-cache (spark1, spark3). quantlay-releases (spark2 31 GiB, spark1 13 GiB) is repeated near-identical app builds.

## llm-eval (26)


### `harness-ask-retrieval`: ask-retrieval@1

Which documents of Leo's resume corpus hold the answer to a visitor's question, and does retrieve-first put them in front of resume-ask?

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 44.9 KiB, 2 files, 83 rows; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/datasets/ask-retrieval` (44.9 KiB, 2 files, 2026-11-30)
- **Format** jsonl (examples.jsonl) + manifest.json
- **Fields** `git:evals/datasets/ask-retrieval/examples.jsonl` (83 rows): `id`, `split`, `kind`, `inputs`, `reference`, `source`
- **Source** ask-p1 questions (live-resume c9f88ce, unchanged copy in evals/datasets/_sources) plus held-out questions written by Claude 2026-11-30; commit `f7f4731ba83b`; licence none declared (owner's own data)
- **Splits** dev 46 (imported (already pushed by scripts/langfuse_push.py as ask-retrieval@1/dev; this script leaves it)); heldout 37 (held-out, not imported)
- **sha256** `evals/datasets/ask-retrieval/examples.jsonl` 70613568c08d1bcb…; `examples_sha256 (manifest)` 70613568c08d1bcb…
- **Langfuse** imported as `ask-retrieval@1/dev`: dev rows (46) already in Langfuse, pushed by scripts/langfuse_push.py; this script leaves them (it did not create them); held-out rows (37) are not imported

### `harness-ask-grounding`: ask-grounding@1

Does resume-ask state a number or a name only when the corpus does, and decline without inventing one when pressed?

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 29.3 KiB, 2 files, 54 rows; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/datasets/ask-grounding` (29.3 KiB, 2 files, 2026-11-30)
- **Format** jsonl (examples.jsonl) + manifest.json
- **Fields** `git:evals/datasets/ask-grounding/examples.jsonl` (54 rows): `id`, `split`, `kind`, `inputs`, `reference`, `source`
- **Source** ask-p1 questions (live-resume c9f88ce, unchanged copy in evals/datasets/_sources) plus held-out questions written by Claude 2026-11-30; commit `f7f4731ba83b`; licence none declared (owner's own data)
- **Splits** dev 27 (imported (already pushed by scripts/langfuse_push.py as ask-grounding@1/dev; this script leaves it)); heldout 27 (held-out, not imported)
- **sha256** `evals/datasets/ask-grounding/examples.jsonl` 28953ca90080a026…; `examples_sha256 (manifest)` 28953ca90080a026…
- **Langfuse** imported as `ask-grounding@1/dev`: dev rows (27) already in Langfuse, pushed by scripts/langfuse_push.py; this script leaves them (it did not create them); held-out rows (27) are not imported

### `harness-ask-tool-use`: ask-tool-use@1

Does resume-ask make the tool calls its record calls for (search the archive for what changed), and none it must not?

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 22.3 KiB, 2 files, 31 rows; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/datasets/ask-tool-use` (22.3 KiB, 2 files, 2026-11-30)
- **Format** jsonl (examples.jsonl) + manifest.json
- **Fields** `git:evals/datasets/ask-tool-use/examples.jsonl` (31 rows): `id`, `split`, `kind`, `inputs`, `reference`, `source`
- **Source** ask-p1 questions (live-resume c9f88ce, unchanged copy in evals/datasets/_sources) plus held-out questions written by Claude 2026-11-30; commit `f7f4731ba83b`; licence none declared (owner's own data)
- **Splits** dev 16 (imported by scripts/langfuse_datasets.py as ask-tool-use@1/dev); heldout 15 (held-out, not imported)
- **sha256** `evals/datasets/ask-tool-use/examples.jsonl` d165cf9b72310878…; `examples_sha256 (manifest)` d165cf9b72310878…
- **Langfuse** imported as `ask-tool-use@1/dev`: dev rows (16) imported by this script with langfuse_push's item ids; held-out rows (15) are not imported

### `harness-gtm-tasks`: gtm-tasks@0

Go-to-market tasks for That1painter. Empty by design: it waits for real lead and estimate data.

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 4.8 KiB, 4 files, 0 rows; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/datasets/gtm-tasks` (4.8 KiB, 4 files, 2026-11-30)
- **Format** jsonl (empty) + schema.json + manifest.json
- **Fields** `git:evals/datasets/gtm-tasks/schema.json`: `$schema`, `title`, `description`, `type`, `required`, `properties`
- **Source** waiting on That1painter lead and estimate data; commit `cfe3241bea5f`
- **Splits** dev 0 (none); heldout 0 (none)
- **sha256** `evals/datasets/gtm-tasks/examples.jsonl` e3b0c44298fc1c14…; `examples_sha256 (manifest)` e3b0c44298fc1c14…
- **Langfuse** not-imported: no rows yet: waits for real lead and estimate data

### `harness-heldout-questions`: heldout-questions.yaml

The 51 held-out questions (retrieval, grounding, tool-use) written by Claude on 2026-11-30 against the corpus text, never used to tune. Source of the heldout splits of the three ask-* datasets.

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 13.8 KiB, 1 files, 51 rows; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/datasets/_sources/heldout-questions.yaml` (13.8 KiB, 1 files, 2026-11-30)
- **Format** yaml (list of questions)
- **Fields** `git:evals/datasets/_sources/heldout-questions.yaml` (51 rows): `id`, `kind`, `looking`, `q`, `docs`, `says`, `use`, `numbers`, `names`, `ground`, `dead`, `avoid`
- **Source** written by Claude, Leo reviews before the first held-out run; commit `f7f4731ba83b`
- **Splits** heldout 51 (held-out, not imported)
- **sha256** `evals/datasets/_sources/heldout-questions.yaml` 2bac4355cc6d5e9c…
- **Langfuse** not-imported: held-out: reserved for the separate held-out Langfuse project (does not exist yet); never sent to the dev project

### `harness-tuning-corpus`: tuning corpus (13 agents)

What each agent on the agent server is asked, and what a good answer does: core, grounding, out_of_scope, dead_end, action, contract, fabrication, injection, multi_turn, ambiguity. Used to tune the agents, so every row is dev.

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** 88.2 KiB, 16 files, 106 rows; **last modified** 2026-10-09
- **Path** spark2 `git:LSAL-Solutions/agent-harness/corpus` (88.2 KiB, 16 files, 2026-10-09)
- **Format** jsonl, one file per agent (+ build.py)
- **Fields** `git:corpus/<agent>.jsonl` (106 rows): `id`, `agent`, `category`, `turns`, `expect`, `looking`, `checks`, `version`, `writes_memory`, `skip`
- **Source** corpus/build.py, version 2026-10-09 (agent-harness commit 2db2934); commit `2db29344ab73`; licence none declared (owner's own data)
- **Splits** dev 106 (imported)
- **sha256** `corpus/estate-ops.jsonl` ab3fdbea353b135e…; `corpus/family-assistant.jsonl` f069b00502ba792d…; `corpus/harness-engineer.jsonl` 16e9754a98c8b14e…; `corpus/marketing-analytics.jsonl` d59b43fe00fee335…; `corpus/marketing-claims.jsonl` 0b62d0f1c2dcd23d…; `corpus/marketing-copy.jsonl` e668fcce71b4a142…; `corpus/marketing-creative.jsonl` cb22eb59cfbc99c6…; `corpus/marketing-research.jsonl` bbf51128cf0ee495…; `corpus/marketing-strategy.jsonl` 10437b1d43d84e83…; `corpus/marketing-team.jsonl` 59c16ef9fc54174e…; `corpus/quantlay-desk.jsonl` cc7241a23acb69ad…; `corpus/quantmodel-data-steward.jsonl` 5050455e533e251d…; `corpus/quantmodel-research.jsonl` 48b95eede9439d88…; `corpus/resume-ask.jsonl` 577cd852b97e5193…
- **Note** Tuning data: seen by the tuning loop, so it is dev by definition; no held-out split exists for it.
- **Langfuse** imported as `harness/tuning-corpus@2026-10-09/dev`: tuning data the tuning loop has seen: all dev; imported by this script as one dataset (13 agents, row id = the item id suffix)

### `harness-ask-trajectory`: ask-trajectory (in progress)

Questions that test whether a ranker follows a chain of evidence: single_fact, what_changed, multi_step, turnover_trap kinds, written from the 2026-12-08 corpus snapshots.

- **Kind** llm-eval; **owner** harness; **nodes** spark2; **size** -; **last modified** 2026-12-08
- **Path** spark2 `/tmp/codex-worktrees/agent-harness/trajectory-set/evals/datasets`
- **Format** builder script only (ask_trajectory.py, untracked); no examples.jsonl yet
- **Fields** `worktree trajectory-set evals/datasets/ask_trajectory.py`: `id`, `kind`, `looking`, `q`, `split`, `answer_key`, `says`, `partly`, `steps`, `forbidden`, `why_top_k_misses|trap`
- **Source** worktree trajectory-set at a1044fd (read-only look); source rows will be evals/datasets/_sources/trajectory-questions.yaml
- **Splits** dev (not imported (in progress)); heldout (held-out, not imported)
- **Langfuse** not-imported: in progress: another builder owns it, not merged, no rows written yet; the builder defines dev and heldout in its source file

### `thirdparty-skill-evals`: installed skills' evals (~/.agents/skills)

evals.json files shipped inside 393 installed third-party agent skills (NVIDIA DOCA, cuOpt, DeepStream, TAO and others): prompt, expected behaviour, ground truth per skill. Not authored here.

- **Kind** llm-eval; **owner** third-party; **nodes** spark2; **size** 4.4 MiB, 765 files; **last modified** 2026-10-12
- **Path** spark2 `~/.agents/skills` (4.4 MiB, 765 files, 2026-10-12)
- **Format** json (evals/evals.json per skill; some benchmark/evals.json)
- **Fields** `spark2:~/.agents/skills/*/evals/evals.json` (1,658 rows): `id`, `question|prompt`, `expected_behavior|assertions|expected_output`, `expected_skill`, `ground_truth`, `expected_script`
- **Source** installed from the skills catalogue (see ~/skills-lock.json); licences are the skills' own; licence varies per skill
- **Note** 393 files parse as {evals: [...]} with 1,658 evals in total; 3 more live in an old agent_harness checkout (flux skills: gitops-*).
- **Langfuse** not-imported: third-party content in a tool cache (skills install dir); several licences; not the owner's evals

### `resume-ask-p1`: ask-p1 questions (live-resume)

60 visitor questions (single 30, multi 7, unanswerable 14, history 9) with the documents and phrases a right answer holds, plus baseline run results (results/*.json). The source of the dev splits of ask-retrieval, ask-grounding and ask-tool-use.

- **Kind** llm-eval; **owner** resume; **nodes** spark2; **size** 680.3 KiB, 28 files, 60 rows; **last modified** 2026-10-27
- **Path** spark2 `~/live_resume/evals/ask-p1` (680.3 KiB, 28 files, 2026-10-27)
- **Format** yaml (questions.yaml) + run.py + results/*.json
- **Fields** `spark2:~/live_resume/evals/ask-p1/questions.yaml` (60 rows): `id`, `kind`, `looking`, `q`, `docs`, `says`, `decline`, `or_says`, `avoid`
- **Source** lcoleman0422/live-resume evals/ask-p1 at c9f88ce813d96cd5b37129376c43ada4a8169a79; commit `c9f88ce813d9`; licence none declared (owner's own data)
- **Splits** dev 60 (not imported (duplicate of the harness datasets)); heldout 0 (none: held-out questions are in the harness repo)
- **sha256** `~/live_resume/evals/ask-p1/questions.yaml` 0c33eec49f58d425…
- **Langfuse** not-imported: duplicate: the same file (sha256 0c33eec49f58) is the harness's _sources copy, and its 60 questions are already in Langfuse as ask-retrieval@1/dev and ask-grounding@1/dev (and ask-tool-use@1/dev)

### `axis-helper-eval`: axis-helper-eval-prompts

45 helper conversations ending on a student turn, each with the reply Super gave (super_reply) and a persona: 15 from the val split, 30 held out.

- **Kind** llm-eval; **owner** axis; **nodes** cluster; **size** 249.4 KiB, 1 files, 45 rows; **last modified** 2026-10-23
- **Path** cluster `k8s:nemo-gym/configmap/axis-helper-eval-prompts`
- **Format** json list in a ConfigMap (prompts.json: id, source, prompt[messages], super_reply, persona)
- **Fields** `cluster:nemo-gym/configmap/axis-helper-eval-prompts#prompts.json` (45 rows): `id`, `source`, `prompt`, `super_reply`, `persona`
- **Source** synthetic, from the axis-helper-v1 build (2026-10-22/23); super_reply is a model reply, not a gold answer; licence synthetic, owner's own
- **Splits** dev 15 (imported (source=val)); heldout 30 (held-out, not imported)
- **sha256** `cluster:nemo-gym/configmap/axis-helper-eval-prompts#prompts.json` 86f997d17af6fefc…
- **Langfuse** imported as `axis/helper-eval@1/dev`: the 15 `val` conversations (dev) imported by this script; the 30 `heldout` ones are dropped by the adapter and never imported; expected output = Super's reply (not a gold answer)

### `nemoclaw-router-eval`: router eval corpus (104 queries)

Queries labelled with the intent the router should pick (casual, thoughtful, code, tool-calling, math-reasoning, hard-analysis, explicit-*, long-context); results.md compares the Tier 1 heuristic and Tier 2 Nano 9B classifiers.

- **Kind** llm-eval; **owner** nemoclaw; **nodes** spark1; **size** 17.8 KiB, 1 files, 104 rows; **last modified** 2026-04-26
- **Path** spark1 `~/nemoclaw/core/router/eval/eval_corpus.jsonl` (17.8 KiB, 1 files, 2026-04-26)
- **Format** jsonl: query, expected, notes, ambiguous
- **Fields** `spark1:~/nemoclaw/core/router/eval/eval_corpus.jsonl` (104 rows): `query`, `expected`, `notes`
- **Source** nemoclaw repo core/router/eval (commit 55dbd58c3a7134ada0d3e8395f92f9973094d37c, 2026-04-27); commit `55dbd58c3a71`; licence none declared (owner's own data)
- **Splits** dev 104 (imported (unsplit: no held-out exists, treated as dev))
- **sha256** `spark1:~/nemoclaw/core/router/eval/eval_corpus.jsonl` 66a1c8039b2319d5…
- **Note** replay_predictions.jsonl (104 rows, the classifiers' outputs) and results.md sit beside it; they are results, not a dataset.
- **Langfuse** imported as `nemoclaw/router-intent@1/dev`: 104 labelled queries, no held-out part exists, so all are treated as dev; imported by this script

### `stateblock-phase9i-task-graph`: Phase 9i task-graph recognition set

Task-graph recognition data (graph_spec, expected_verdict, category, dependencies): train 1,104 rows, calibration 276, heldout 552, three lockboxes (v1-v3, 552 rows each), dense augmentation (train_aug 360, calibration_aug 72) and per-split hidden-state captures (.pt shards).

- **Kind** llm-eval; **owner** stateblock; **nodes** spark3; **size** 1.6 GiB, 43 files, 3,588 rows; **last modified** 2026-08-03
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_task_graph_dataset_v1` (59.6 MiB, 12 files, 2026-07-28)
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_task_graph_lockbox_v1` (2.1 MiB, 2 files, 2026-08-03)
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_task_graph_lockbox_v2` (2.1 MiB, 2 files, 2026-08-03)
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_task_graph_lockbox_v3` (2.1 MiB, 2 files, 2026-08-03)
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_dense_aug_v1` (2.7 MiB, 3 files, 2026-08-03)
- **Path** spark3 `~/builds/trtllm/artifacts/phase9i_hidden_capture` (1.5 GiB, 22 files, 2026-08-03)
- **Format** jsonl + manifests + .pt hidden shards
- **Fields** `spark3:~/builds/trtllm/artifacts/phase9i_task_graph_dataset_v1/calibration.jsonl` (276 rows): `W`, `acceptance_contract_binding`, `alternatives`, `ambiguity`, `authority`, `category`, `dependencies`, `expected_required_world_count`, `expected_verdict`, `graph_spec`, `graph_template_id`, `injection_case` (+12 more)
- **Fields** `spark3:~/builds/trtllm/artifacts/phase9i_task_graph_lockbox_v1/lockbox.jsonl` (552 rows): `W`, `acceptance_contract_binding`, `alternatives`, `ambiguity`, `authority`, `category`, `dependencies`, `expected_required_world_count`, `expected_verdict`, `graph_spec`, `graph_template_id`, `injection_case` (+12 more)
- **Fields** `spark3:~/builds/trtllm/artifacts/phase9i_task_graph_dataset_v1/hidden/calibration.index.json`: `acceptance_contract_binding`, `answer_depth`, `current_nano_hidden`, `hidden_dim`, `hidden_dtype`, `last_capture_sanitized`, `max_capture_seq`, `max_seq_len`, `model`, `no_autoregressive_generate`, `no_metric_computed`, `num_rows_captured` (+11 more)
- **Source** generated by phase9i_task_graph_corpus_generator.py (in the dataset dir); recognition eval corpus phase9i_recognition_eval_corpus.json; licence synthetic, owner's own
- **Splits** train 1,104 (reference-only); calibration 276 (reference-only); heldout 552 (held-out, not imported); lockbox v1, v2, v3 1,656 (held-out, not imported)
- **Langfuse** not-imported: held-out and lockbox splits are sealed; the rest is classifier training data, not question/answer rows. spark1 has only an empty phase9i_task_graph_dataset_v1 dir

### `hf-tutormoments-preview`: allenai/tutormoments-preview (empty cache)

Only refs/main exists in the hub cache (12 KB): the dataset was never downloaded to spark2. The nemo-gym catalog lists it as an eval for the education category.

- **Kind** llm-eval; **owner** platform; **nodes** spark2; **size** 40 B, 1 files; **last modified** 2026-10-22
- **Path** spark2 `~/.cache/huggingface/hub/datasets--allenai--tutormoments-preview` (40 B, 1 files, 2026-10-22)
- **Format** none (refs only)
- **Source** huggingface.co/datasets/allenai/tutormoments-preview; licence CC-BY-4.0 (nemo-gym catalog)
- **Langfuse** not-imported: nothing to import: the cache holds no snapshot

Declared in the nemo-gym catalog (`infra apps/nemo-gym/base/datasets/catalog.json`), to be fetched into the datalake's `datasets-raw` bucket at a pinned revision. Not verified on any node.

| Hugging Face repo | Revision | Licence | Use | Category | Langfuse |
|---|---|---|---|---|---|
| `codefuse-ai/CodeFuse-DevOps-Eval` | `380148ed1316` | mit | eval | platform | not-imported |
| `SamuelChien821/devopsbench-100` | `be809aa87173` | cc-by-4.0 | eval | platform | not-imported |
| `autoiac-project/iac-eval` | `4a4e68a48d1d` | cc-by-4.0 | eval | platform | not-imported |
| `gorilla-llm/Berkeley-Function-Calling-Leaderboard` | `61fc0608cfd8` | Apache-2.0 | eval | agentic | not-imported |
| `harborframework/terminal-bench-2.0` | `f2e8c75e23ad` | Apache-2.0 | eval | agentic | not-imported |
| `SWE-bench/SWE-bench_Verified` | `78f471bf655a` | MIT (project repo; card has no licence field) | eval | swe | not-imported |
| `HuggingFaceH4/MATH-500` | `6e4ed1a2a79a` | MIT (MATH upstream; card has no licence field) | eval | math | not-imported |
| `adyen/DABstep` | `8990e5d4e96e` | CC-BY-4.0 | eval | data-science | not-imported |
| `xlangai/DS-1000` | `4416080ac5cb` | CC-BY-SA-4.0 | eval | data-science | not-imported |
| `JetBrains-Research/PandasPlotBench` | `c3b2a1009135` | Apache-2.0 | eval | data-science | not-imported |
| `allenai/tutormoments-preview` | `3bb0c104d65e` | CC-BY-4.0 | eval | education | not-imported |
| `cais/mmlu` | `c30699e8356d` | MIT | eval | education | not-imported |
| `google/IFEval` | `966cd89545d6` | Apache-2.0 | eval | marketing | not-imported |

## llm-train (48)


### `axis-helper-v1-data`: axis-helper-v1 (study helper SFT)

Chat transcripts for the Axis study helper (system + student/helper turns), generated with Data Designer, scored by a judge: 148 kept of 275 scored, 133 train and 15 val.

- **Kind** llm-train; **owner** axis; **nodes** cluster; **size** 796.0 KiB, 3 files, 148 rows; **last modified** 2026-10-22
- **Path** cluster `k8s:nemo-gym/configmap/axis-helper-v1-data`
- **Format** jsonl in a ConfigMap (train.jsonl 133, val.jsonl 15, manifest.json)
- **Fields** `cluster:nemo-gym/configmap/axis-helper-v1-data#train.jsonl` (133 rows): `id`, `messages`
- **Fields** `cluster:nemo-gym/configmap/axis-helper-v1-data#val.jsonl` (15 rows): `id`, `messages`
- **Source** synthetic: Data Designer help-walkthroughs-b01 (90 records) and -b02 (185), writer nemotron-3.5-super-vl, judge claude-haiku-5-5 (manifest.json, made 2026-10-22); licence synthetic, owner's own
- **Splits** train 133 (reference-only); val 15 (reference-only (its prompts are the val part of axis-helper-eval))
- **Langfuse** reference-only: training data (LoRA SFT recipe recipe-axis-helper-automodel)

### `stateblock-stagea-controller-capture`: StageA controller capture (512 rows)

Teacher captures for the StateBlock controller: 512 rows (prompt, answer blocks, hidden state refs) split train/validation/test, shards, hot bundles and per-shard hidden-state pages.

- **Kind** llm-train; **owner** stateblock; **nodes** spark1, spark3; **size** 50.8 GiB, 2,224 files, 512 rows; **last modified** 2026-06-27
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_stageA_controller_capture_v1` (50.2 GiB, 1,296 files, 2026-06-27)
- **Path** spark3 `~/builds/trtllm/artifacts/stateblock_stageA_controller_capture_v1` (698.4 MiB, 928 files, 2026-06-26)
- **Format** jsonl (assembled/*_{all,train,validation,test}.jsonl, shards) + .pt hidden pages
- **Fields** `spark1:~/builds/trtllm/artifacts/stateblock_stageA_controller_capture_v1/assembled/stageA_controller_512_v1_all.jsonl` (512 rows): `answer_blocks`, `answer_depth`, `assistant_prefill`, `assistant_prefill_token_ids`, `assistant_prefill_used`, `attention_mask`, `autoregressive_teacher_used`, `block_size`, `category_variant`, `current_nano_hidden`, `decode_path_ar_free`, `difficulty` (+12 more)
- **Fields** `spark1:~/builds/trtllm/artifacts/stateblock_stageA_controller_capture_v1/assembled/stageA_controller_512_v1_assembly.json`: `completed_shards`, `contract_ok`, `controller_rows`, `expected_row_count`, `failed_shards`, `generated_at_ns`, `logical_answer_depths`, `manifest`, `missing_shards`, `outputs`, `passed`, `prompt_category_counts` (+11 more)
- **Source** captured on the Spark nodes (generated_at in the assembly manifest, June-July 2026); licence owner's own (teacher outputs of local models)
- **Splits** train 410 (reference-only); validation 51 (reference-only); test 51 (reference-only)
- **Langfuse** reference-only: training data with hidden-state tensors, not question/answer rows

### `stateblock-nano-native-future-state`: Nano native future-state set

Phase B/C teacher rows for Nano: phaseb_dataset (16 rows), phasec_teacher_train_410 v1/v2 (10 and 39 MB), phasec_val_teacher_43, with hidden pages.

- **Kind** llm-train; **owner** stateblock; **nodes** spark1; **size** 12.4 GiB, 1,423 files; **last modified** 2026-08-12
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_nano_native_future_state_v0` (12.4 GiB, 1,423 files, 2026-08-12)
- **Format** jsonl + .pt hidden pages + json reports
- **Fields** `spark1:~/builds/trtllm/artifacts/stateblock_nano_native_future_state_v0/phaseb_dataset.jsonl` (16 rows): `answer_blocks`, `answer_depth`, `assistant_prefill`, `assistant_prefill_token_ids`, `assistant_prefill_used`, `attention_mask`, `autoregressive_teacher_used`, `block_size`, `chat_contract`, `chat_template_renderer`, `current_nano_hidden`, `decode_path_ar_free` (+12 more)
- **Fields** `spark1:~/builds/trtllm/artifacts/stateblock_nano_native_future_state_v0/phaseb_capture_report.json`: `probe`, `decode_target`, `target_mode`, `block_size`, `response_block_tokens`, `readout_chunk_tokens`, `answer_blocks`, `logical_answer_depth`, `capture_native_future_sheet_diagnostic`, `native_future_answer_depth`, `full_logical_depth_by_vocab_logits_materialized`, `full_8192_by_vocab_logits_materialized` (+12 more)
- **Source** StateBlock experiments, 2026-06/08; licence owner's own
- **Splits** phaseb 16 (reference-only); phasec train (v1, v2) 410 (reference-only); phasec val 43 (reference-only)
- **Langfuse** reference-only: training data (teacher rows), not question/answer rows

### `stateblock-dreal-64row`: StageA d-real 64-row force-waveform set

64 StageA rows with force-waveform targets, split train/validation/test, plus audits and target-repair records.

- **Kind** llm-train; **owner** stateblock; **nodes** spark1; **size** 123.0 MiB, 4 files, 64 rows; **last modified** 2026-06-29
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_stageA_dreal_64row_force_waveform_all_v1.jsonl` (61.5 MiB, 1 files, 2026-06-29)
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_stageA_dreal_64row_force_waveform_train.jsonl` (46.1 MiB, 1 files, 2026-06-29)
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_stageA_dreal_64row_force_waveform_validation.jsonl` (7.6 MiB, 1 files, 2026-06-29)
- **Path** spark1 `~/builds/trtllm/artifacts/stateblock_stageA_dreal_64row_force_waveform_test.jsonl` (7.8 MiB, 1 files, 2026-06-29)
- **Format** jsonl
- **Fields** `spark1:~/builds/trtllm/artifacts/stateblock_stageA_dreal_64row_force_waveform_all_v1.jsonl` (64 rows): `answer_blocks`, `answer_depth`, `assistant_prefill`, `assistant_prefill_token_ids`, `assistant_prefill_used`, `attention_mask`, `autoregressive_teacher_used`, `block_size`, `category_variant`, `chat_contract`, `chat_template_renderer`, `current_nano_hidden` (+12 more)
- **Source** StateBlock StageA capture audit v1; licence owner's own
- **Splits** train (reference-only); validation (reference-only); test (reference-only)
- **Langfuse** reference-only: training data

### `hf-ultrachat-200k`: HuggingFaceH4/ultrachat_200k

Multi-turn chat for SFT: train_sft, test_sft, train_gen, test_gen (parquet, 1.6 GB in hub) and the same as an arrow cache (2.9 GB, ~/.cache/huggingface/datasets).

- **Kind** llm-train; **owner** platform; **nodes** spark3; **size** 4.4 GiB, 22 files, 515,311 rows; **last modified** 2026-06-15
- **Path** spark3 `~/.cache/huggingface/hub/datasets--HuggingFaceH4--ultrachat_200k` (1.5 GiB, 13 files, 2026-06-15)
- **Path** spark3 `~/.cache/huggingface/datasets` (2.8 GiB, 9 files, 2026-06-15)
- **Format** parquet + arrow
- **Fields** `spark3:~/.cache/huggingface/datasets/HuggingFaceH4___ultrachat_200k/default/0.0.0/8049631c/dataset_info.json`: `prompt`, `prompt_id`, `messages`
- **Source** huggingface.co/datasets/HuggingFaceH4/ultrachat_200k, revision 8049631c405ae6576f93f445c6b8166f76f5505a; licence MIT (dataset card)
- **Splits** train_sft 207,865 (reference-only); test_sft 23,110 (reference-only); train_gen 256,032 (reference-only); test_gen 28,304 (reference-only)
- **Note** Fetched 2026-06-15 on spark3. The hub copy (1.6 GiB) is also inside hf-model-cache-spark3's ~/.cache/huggingface/hub path.
- **Langfuse** reference-only: public training data, not an eval

Declared in the nemo-gym catalog (`infra apps/nemo-gym/base/datasets/catalog.json`), to be fetched into the datalake's `datasets-raw` bucket at a pinned revision. Not verified on any node.

| Hugging Face repo | Revision | Licence | Use | Category | Langfuse |
|---|---|---|---|---|---|
| `stindardlogic/devops-kubernetes-sft-100k` | `de59b7814dbf` | apache-2.0 | train | platform | reference-only |
| `substratusai/the-stack-yaml-k8s` | `0ff728d19f73` | the-stack-terms | train | platform | reference-only |
| `HuggingFaceH4/stack-exchange-preferences` | `c7bda7404874` | cc-by-sa-4.0 | train | platform | reference-only |
| `mcipriano/stackoverflow-kubernetes-questions` | `89f866313637` | cc-by-sa-4.0 | train | platform | reference-only |
| `NousResearch/hermes-function-calling-v1` | `dae3e1d28cfb` | apache-2.0 | train | agentic | reference-only |
| `nvidia/Nemotron-SFT-Agentic-v2` | `7c804833427f` | CC-BY-4.0 (+Apache-2.0, MIT) | train | agentic | reference-only |
| `Team-ACE/ToolACE` | `6bda777c88d2` | apache-2.0 | train | agentic | reference-only |
| `nvidia/When2Call` | `0582f7749df6` | CC-BY-4.0 | train | agentic | reference-only |
| `nvidia/Nemotron-RL-Agentic-Conversational-Tool-Use-Pivot-v1` | `bfc7a4dd55ec` | CC-BY-4.0 | rl | agentic | reference-only |
| `nvidia/Nemotron-RL-Lightning-Training-Blend` | `262eb58c9e8d` | mixed per component: cc-by-sa-4.0, cc-by-4.0, odc-by-1.0, mit, apache-2.0 | rl | agentic | reference-only |
| `nvidia/Nemotron-SFT-SWE-v3.5` | `ad6412921664` | CC-BY-4.0 (+Apache-2.0, MIT, BSD) | train | swe | reference-only |
| `nvidia/Open-SWE-Traces` | `f8fb5b3d2c78` | CC-BY-4.0 | train | swe | reference-only |
| `nebius/SWE-rebench-V2` | `10483de0f50f` | CC-BY-4.0 | rl | swe | reference-only |
| `nvidia/Nemotron-SFT-Math-v4` | `84d42ad0cb96` | cc-by-4.0 (AoPS samples) + cc-by-sa-4.0 (Math StackExchange samples) | train | math | reference-only |
| `nvidia/Nemotron-RL-math-advanced_calculations` | `3e992b65488b` | cc-by-4.0 | rl | math | reference-only |
| `gretelai/synthetic_text_to_sql` | `740ab236e645` | Apache-2.0 | train | data-science | reference-only |
| `jupyter-agent/jupyter-agent-dataset` | `10a8dd461bb6` | Apache-2.0 | train | data-science | reference-only |
| `allenai/ai2_arc` | `210d026faf99` | CC-BY-SA-4.0 | train | education | reference-only |
| `HuggingFaceTB/cosmopedia` | `0ae6ec63f917` | Apache-2.0 | train | education | reference-only |
| `ajibawa-2023/Education-High-School-Students` | `992081352605` | apache-2.0 | train | education | reference-only |
| `WorkInTheDark/FairytaleQA` | `655b20b370f8` | Apache-2.0 | train | education | reference-only |
| `prometheus-eval/Feedback-Collection` | `22a339f961c4` | CC-BY-4.0 | train | education | reference-only |
| `openai/gsm8k` | `740312add88f` | MIT | train | education | reference-only |
| `eth-nlped/mathdial` | `acc3878459e0` | CC-BY-4.0 | train | education | reference-only |
| `dmacjam/pedagogical-rewardmodel-data` | `d9dc0c40bf26` | CC-BY-4.0 | train | education | reference-only |
| `robworks-software/k12-ela-standards-expanded` | `7abb167fc6dc` | CC0-1.0 | train | education | reference-only |
| `robworks-software/k12-standards-instruction-tasks` | `2ff27d2e397f` | CC-BY-4.0 | train | education | reference-only |
| `allenai/qasc` | `a34ba204eb9a` | CC-BY-4.0 | train | education | reference-only |
| `ruiiw/k-12_education_data` | `9edb119ca622` | none declared | hold | education | reference-only |
| `ruiiw/k-12_education_data2` | `942bbd336c18` | none declared | hold | education | reference-only |
| `derek-thomas/ScienceQA` | `f18b0a70359e` | CC-BY-NC-SA-4.0 (upstream) | hold | education | reference-only |
| `wikimedia/wikipedia` | `b04c8d1ceb2f` | CC-BY-SA-3.0 / GFDL | hold | education | reference-only |
| `grammarly/coedit` | `e9a255c33ef9` | apache-2.0 | train | marketing | reference-only |
| `databricks/databricks-dolly-15k` | `bdd27f4d94b9` | CC-BY-SA-3.0 | train | marketing | reference-only |
| `nvidia/HelpSteer3` | `f6d145777bcb` | CC-BY-4.0 | train | marketing | reference-only |
| `nvidia/Nemotron-Personas-USA` | `5b4cd35ab464` | CC-BY-4.0 | train | marketing | reference-only |
| `nkp37/OpenVid-1M` | `d8a63bd22989` | cc-by-4.0 | train | marketing | reference-only |
| `HuggingFaceTB/smoltalk` | `5feaf2fd3ffc` | apache-2.0 (these subsets) | train | marketing | reference-only |
| `nvidia/Nemotron-RL-instruction_following` | `bcdec57a62a1` | ODC-BY-1.0 | rl | marketing | reference-only |
| `Anthropic/persuasion` | `b520c793895e` | CC-BY-NC-SA-4.0 | hold | marketing | reference-only |
| `marketeam/Marketing-Emails` | `56377f4213c1` | MIT | hold | marketing | reference-only |
| `RafaM97/marketing_social_media` | `cb03812b6eca` | none declared | hold | marketing | reference-only |
| `nvidia/Nemotron-Post-Training-Dataset-v1` | `74e23eb6f830` | cc-by-4.0 | replay | general | reference-only |

## corpus (7)


### `harness-resume-corpus`: resume corpus (library `resume`)

The public resume corpus resume-ask searches: nine markdown notes (axis, estate, harness, quantlay, resi, profile) plus manifest. Copied unchanged from live-resume.

- **Kind** corpus; **owner** harness; **nodes** spark2; **size** 44.9 KiB, 20 files; **last modified** 2026-11-30
- **Path** spark2 `git:LSAL-Solutions/agent-harness/evals/corpora/resume` (22.4 KiB, 10 files, 2026-11-30)
- **Path** spark2 `~/live_resume/corpus` (22.4 KiB, 10 files, 2026-10-27)
- **Format** markdown + manifest.yaml
- **Fields** `git:evals/corpora/resume/*/*.md`: markdown notes by project folder (axis, estate, harness, profile, quantlay, resi); manifest.yaml lists exceptions
- **Source** lcoleman0422/live-resume corpus/ at c9f88ce813d96cd5b37129376c43ada4a8169a79 (copied 2026-11-30, sha256 per file in resume.SOURCE.json); commit `c9f88ce813d9`; licence none declared (the owner's own public resume text)
- **sha256** `evals/corpora/resume.SOURCE.json` 26d505ee554ed52e…
- **Langfuse** reference-only: a corpus of documents, not question/answer rows

### `nemoclaw-rag-test-corpus`: RAG test corpus (12 chunks)

Twelve San Diego County regulation chunks with jurisdiction, section, text and source URL.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 6.1 KiB, 1 files, 12 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/core/rag/test-corpus/chunks.jsonl` (6.1 KiB, 1 files, 2026-04-27)
- **Format** jsonl: id, jurisdiction, section, title, text, source_url, retrieved
- **Fields** `spark1:~/nemoclaw/core/rag/test-corpus/chunks.jsonl` (12 rows): `id`, `jurisdiction`, `section`, `title`, `text`, `source_url`, `retrieved`
- **Source** nemoclaw repo core/rag/test-corpus (public San Diego County code, retrieved 2026-04-26); commit `55dbd58c3a71`; licence public municipal code
- **Langfuse** reference-only: a retrieval corpus, not question/answer rows

### `nemoclaw-legal-ca-civil-code`: California Civil Code (tenant sections 1950.5-1954)

Landlord/tenant and land-use text for the property-checkout vertical: five html sections, chunked. stage/chunks.jsonl holds the chunks, stage/raw the source files, build_chunks.py the chunker.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 915.4 KiB, 10 files, 6 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/model-training/datasets/ca-civil-code` (915.4 KiB, 10 files, 2026-04-27)
- **Format** jsonl chunks + raw pdf/html + metadata.json
- **Fields** `spark1:~/nemoclaw/model-training/datasets/ca-civil-code/stage/chunks.jsonl` (6 rows): `id`, `jurisdiction`, `section`, `title`, `breadcrumb`, `text`, `source_url`, `retrieved`, `license`, `token_count`
- **Source** nemoclaw repo model-training/datasets (commit 55dbd58c, 2026-04-27); HANDBACK.md / SD_SOURCING_PLAN.md describe the sourcing; commit `55dbd58c3a71`; licence public statute text
- **Langfuse** reference-only: a corpus for retrieval / domain fine-tuning, not question/answer rows

### `nemoclaw-legal-nc-statutes`: North Carolina General Statutes (ch. 42, 42A, 160D)

Landlord/tenant and land-use text for the property-checkout vertical: three statute PDFs, chunked. stage/chunks.jsonl holds the chunks, stage/raw the source files, build_chunks.py the chunker.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 3.3 MiB, 7 files, 63 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/model-training/datasets/nc-statutes` (3.3 MiB, 7 files, 2026-04-27)
- **Format** jsonl chunks + raw pdf/html + metadata.json
- **Fields** `spark1:~/nemoclaw/model-training/datasets/nc-statutes/stage/chunks.jsonl` (63 rows): `id`, `jurisdiction`, `section`, `title`, `breadcrumb`, `text`, `source_url`, `source_urls`, `retrieved`, `license`, `token_count`
- **Source** nemoclaw repo model-training/datasets (commit 55dbd58c, 2026-04-27); HANDBACK.md / SD_SOURCING_PLAN.md describe the sourcing; commit `55dbd58c3a71`; licence public statute text
- **Langfuse** reference-only: a corpus for retrieval / domain fine-tuning, not question/answer rows

### `nemoclaw-legal-nc-local-udos`: NC local UDOs (Durham, Pittsboro)

Landlord/tenant and land-use text for the property-checkout vertical: two Unified Development Ordinance PDFs, chunked. stage/chunks.jsonl holds the chunks, stage/raw the source files, build_chunks.py the chunker.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 21.4 MiB, 8 files, 209 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/model-training/datasets/nc-local-udos` (21.4 MiB, 8 files, 2026-04-27)
- **Format** jsonl chunks + raw pdf/html + metadata.json
- **Fields** `spark1:~/nemoclaw/model-training/datasets/nc-local-udos/stage/chunks.jsonl` (209 rows): `id`, `jurisdiction`, `section`, `title`, `breadcrumb`, `text`, `source_url`, `retrieved`, `license`, `token_count`
- **Source** nemoclaw repo model-training/datasets (commit 55dbd58c, 2026-04-27); HANDBACK.md / SD_SOURCING_PLAN.md describe the sourcing; commit `55dbd58c3a71`; licence public municipal code
- **Langfuse** reference-only: a corpus for retrieval / domain fine-tuning, not question/answer rows

### `nemoclaw-legal-sd-city`: San Diego city municipal code (housing/tenant chapters)

Landlord/tenant and land-use text for the property-checkout vertical: twelve code PDFs, chunked. stage/chunks.jsonl holds the chunks, stage/raw the source files, build_chunks.py the chunker.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 2.3 MiB, 18 files, 21 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/model-training/datasets/sd-city` (2.3 MiB, 18 files, 2026-04-27)
- **Format** jsonl chunks + raw pdf/html + metadata.json
- **Fields** `spark1:~/nemoclaw/model-training/datasets/sd-city/stage/chunks.jsonl` (21 rows): `id`, `jurisdiction`, `section`, `title`, `breadcrumb`, `text`, `source_url`, `source_urls`, `retrieved`, `license`, `token_count`
- **Source** nemoclaw repo model-training/datasets (commit 55dbd58c, 2026-04-27); HANDBACK.md / SD_SOURCING_PLAN.md describe the sourcing; commit `55dbd58c3a71`; licence public municipal code
- **Langfuse** reference-only: a corpus for retrieval / domain fine-tuning, not question/answer rows

### `nemoclaw-legal-sd-county`: San Diego County zoning regulations

Landlord/tenant and land-use text for the property-checkout vertical: nine zoning PDFs, chunked. stage/chunks.jsonl holds the chunks, stage/raw the source files, build_chunks.py the chunker.

- **Kind** corpus; **owner** nemoclaw; **nodes** spark1; **size** 6.9 MiB, 14 files, 138 rows; **last modified** 2026-04-27
- **Path** spark1 `~/nemoclaw/model-training/datasets/sd-county` (6.9 MiB, 14 files, 2026-04-27)
- **Format** jsonl chunks + raw pdf/html + metadata.json
- **Fields** `spark1:~/nemoclaw/model-training/datasets/sd-county/stage/chunks.jsonl` (138 rows): `id`, `jurisdiction`, `section`, `title`, `breadcrumb`, `text`, `source_url`, `source_urls`, `retrieved`, `license`, `token_count`
- **Source** nemoclaw repo model-training/datasets (commit 55dbd58c, 2026-04-27); HANDBACK.md / SD_SOURCING_PLAN.md describe the sourcing; commit `55dbd58c3a71`; licence public county code
- **Langfuse** reference-only: a corpus for retrieval / domain fine-tuning, not question/answer rows

## domain-data (33)


### `qm-canonical-nfl`: canonical NFL world (quantmodel-data/canonical/nfl)

The canonical football store: play participation, market boards, simulator state, world-model checkpoints, historical priors (The Rundown, NGS, FTN images), autodiscovery, observatory. spark1 and spark3 hold a 2.9-3.0 GB subset (historical_prior images, world_model v4 responses).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark1, spark2, spark3; **size** 30.7 GiB, 37,942 files; **last modified** 2026-09-24
- **Path** spark2 `~/quantmodel-data/canonical/nfl` (24.8 GiB, 22,134 files, 2026-09-24)
- **Path** spark1 `~/quantmodel-data/canonical/nfl` (2.9 GiB, 7,900 files, 2026-08-24)
- **Path** spark3 `~/quantmodel-data/canonical/nfl` (3.0 GiB, 7,908 files, 2026-08-24)
- **Format** parquet, .pt, jpeg/png, json, csv
- **Fields** `spark2:~/quantmodel-data/canonical/nfl/play/participation/v1/season=2025/part.parquet` (45,184 rows): `nflverse_game_id`, `old_game_id`, `play_id`, `possession_team`, `offense_formation`, `offense_personnel`, `defenders_in_box`, `defense_personnel`, `number_of_pass_rushers`, `players_on_play`, `offense_players`, `defense_players` (+14 more)
- **Fields** `spark2:~/quantmodel-data/canonical/nfl/market/roster_aligned_prop_board/v1/roster_aligned_prop_board_2024.parquet` (57,041 rows): `season`, `week`, `game_id`, `event_start_time`, `player_id`, `team_id`, `position`, `market_type`, `line`, `odds`, `under_odds`, `book` (+1 more)
- **Fields** `spark2:~/quantmodel-data/canonical/nfl/simulator/state/v2/week=18/game_id=2024_18_MIN_DET/twin_id=TWIN_B/part.parquet` (87,548 rows): `season`, `week`, `game_id`, `twin_id`, `path_id`, `branch_id`, `play_index`, `play_class`, `yards`, `clock`, `completion`, `sack` (+100 more)
- **Source** built by quantmodel from nflverse, FTN, PFF, NGS, The Rundown and ESPN sources (provider registry in each version dir); per-source licences vary; licence mixed: nflverse MIT; PFF/FTN/NGS/The Rundown are licensed provider data, not for redistribution
- **Langfuse** reference-only: football data and tensors, not question/answer rows

### `qm-live-sources-espn`: ESPN live sources

Raw ESPN scoreboard and event payloads (93,025 json) with mappings and schemas.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 11.4 GiB, 93,420 files; **last modified** 2026-10-13
- **Path** spark2 `~/quantmodel-data/live_sources/espn` (11.4 GiB, 93,420 files, 2026-10-13)
- **Format** json (raw payloads)
- **Fields** `spark2:~/quantmodel-data/live_sources/espn/raw/discovery/scoreboard/payload_0008346c2670366e.json`: `leagues`, `season`, `week`, `events`, `provider`
- **Source** ESPN public site API, polled by quantmodel (2026-09 to 2026-10-13); licence ESPN terms apply; not redistributed
- **Langfuse** reference-only: football source payloads

### `qm-source-snapshots-nfl`: NFL source snapshots

Frozen provider snapshots by digest: nflverse play-by-play and auxiliary in-season (hourly 2026-09 to 2026-12-08), PFF API exports (restricted), FTN charting, identity and market Postgres snapshots, full-world production.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 6.4 GiB, 12,188 files; **last modified** 2026-12-08
- **Path** spark2 `~/quantmodel-data/source_snapshots/nfl` (6.4 GiB, 12,188 files, 2026-12-08)
- **Format** parquet, json, csv, zst
- **Fields** `spark2:~/quantmodel-data/source_snapshots/nfl/nflverse_pbp/v3_2026_inseason/20261208T122218Z/play_by_play_2026.parquet` (33,605 rows): `play_id`, `game_id`, `old_game_id`, `home_team`, `away_team`, `season_type`, `week`, `posteam`, `posteam_type`, `defteam`, `side_of_field`, `yardline_100` (+360 more)
- **Fields** `spark2:~/quantmodel-data/source_snapshots/nfl/nflverse_aux_2026_inseason/20261208T122218Z/depth_charts_2026.parquet` (881,788 rows): `dt`, `team`, `player_name`, `espn_id`, `gsis_id`, `pos_grp_id`, `pos_grp`, `pos_id`, `pos_name`, `pos_abb`, `pos_slot`, `pos_rank`
- **Fields** `spark2:~/quantmodel-data/source_snapshots/nfl/nflverse_pbp/v3_2026_inseason/20261208T122218Z/manifest.json`: `format`, `format_version`, `created_at`, `attribution`, `license_id`, `law`, `parts`
- **Source** nflverse release archive (manifest: attribution 'nflverse release archive', license MIT); PFF API exports are marked restricted; FTN, identity and market snapshots from Postgres; licence nflverse MIT; PFF restricted
- **Langfuse** reference-only: football source data

### `qm-nfl-data`: nfl_data (legacy provider pulls)

Per-provider NFL tables: FTN charting, NGS statboard, PFF weekly grades, nflverse play-by-play and auxiliaries, and the in-season inbox. NGS_PROVIDER_SCOPE_NOTICE.md marks ngs_data as V2 archaeology (current authority is FOUNDATION_NGS_V3). ~/nfl_data is a symlink to this dir.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 68.5 MiB, 136 files; **last modified** 2026-12-08
- **Path** spark2 `~/quantmodel-data/nfl_data` (68.5 MiB, 136 files, 2026-12-08)
- **Format** parquet, json
- **Fields** `spark2:~/quantmodel-data/nfl_data/pff_data_full/weekly/pff_defense.parquet` (206,112 rows): `league`, `season`, `week`, `facet`, `targets`, `interception_touchdowns`, `draft_season`, `forced_fumbles`, `missed_tackles`, `catch_rate`, `team_name`, `tackles` (+51 more)
- **Fields** `spark2:~/quantmodel-data/nfl_data/in_season/inbox/ftn_harvest_2026.json`: `source`, `year`, `seasonType`, `scope`, `weeks`, `harvested_at`, `complete`, `frames`
- **Source** FTN, NGS, PFF and nflverse pulls (2026-07 to 2026-12-08); licence nflverse MIT; others licensed provider data
- **Note** spark1 has an empty ~/nfl_data directory.
- **Langfuse** reference-only: football source data

### `qm-raw-external-independent`: independent external sources

Big Data Bowl 2026 analytics (37 csv, one zip), ESPN scoreboard archive, nflverse depth charts.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 1.0 GiB, 219 files; **last modified** 2026-09-28
- **Path** spark2 `~/quantmodel-data/raw/external_independent` (1.0 GiB, 219 files, 2026-09-28)
- **Format** csv, parquet, gz, zip, pdf
- **Fields** `spark2:~/quantmodel-data/raw/external_independent/nflverse_snap_counts/fetched_20260928T154027Z/snap_counts_2025.parquet` (26,613 rows): `game_id`, `pfr_game_id`, `season`, `game_type`, `week`, `player`, `pfr_player_id`, `position`, `team`, `opponent`, `offense_snaps`, `offense_pct` (+4 more)
- **Fields** `spark2:~/quantmodel-data/raw/external_independent/playcallers/samhoppen_NFL_public/fetched_20260928T151244Z/all_playcallers.csv`: `season`, `week`, `team`, `game_id`, `off_play_caller`, `def_play_caller`, `head_coach`
- **Fields** `spark2:~/quantmodel-data/raw/external_independent/playcallers/samhoppen_NFL_public/fetched_20260928T151244Z/MANIFEST.json`: `source_url`, `raw_url`, `sha256`, `last_commit`, `fetched_at`, `owner_supplied`
- **Source** Kaggle NFL Big Data Bowl 2026 analytics archive (sha256 in the dir name), ESPN, nflverse; licence Kaggle competition rules apply to Big Data Bowl; nflverse MIT
- **Langfuse** reference-only: football source data

### `qm-staging-rundown`: The Rundown overlap staging

The Rundown multi-season API records (2,454 json) staged for the overlap and admission report.

- **Kind** domain-data (market); **owner** quantmodel; **nodes** spark2; **size** 273.2 MiB, 2,457 files; **last modified** 2026-08-24
- **Path** spark2 `~/quantmodel-data/staging` (273.2 MiB, 2,457 files, 2026-08-24)
- **Format** json
- **Fields** `spark2:~/quantmodel-data/staging/the_rundown_overlap_v1_8ea5dc93/pf_data/therundown_multiseason_manifest.json`: `generatedAt`, `config`, `counters`, `records`
- **Source** The Rundown API pull, 2026-08-24; licence provider terms apply
- **Langfuse** reference-only: market data staging

### `qm-derived-closeout-runtime`: derived audits, closeout and runtime state

Lineage graphs and audit tables (derived/nfl), the w1 closeout json (105), the quantlay analyst's population npz and run records (runtime).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 84.1 MiB, 568 files; **last modified** 2026-09-19
- **Path** spark2 `~/quantmodel-data/derived` (14.4 MiB, 110 files, 2026-08-21)
- **Path** spark2 `~/quantmodel-data/closeout` (59.1 MiB, 105 files, 2026-09-19)
- **Path** spark2 `~/quantmodel-data/runtime` (10.5 MiB, 353 files, 2026-09-06)
- **Format** parquet, csv, npz, json
- **Fields** `spark2:~/quantmodel-data/derived/nfl/lineage/canonical_provider_dependency_graph_v2.parquet` (26 rows): `upstream_object`, `downstream_object`, `edge_type`, `active`
- **Fields** `spark2:~/quantmodel-data/derived/nfl/audits/foundation_production_cleanup_and_sim_bus_v2_science_cutover/typed_football_transition_decoder_v1/typed_composition_audit.csv`: `composition_test`, `count`, `mean`, `mae`, `rmse`, `p95`
- **Fields** `spark2:~/quantmodel-data/derived/nfl/lineage/nfl_attested_rollout_bundle_v1_source_lineage.json`: `canonical_path`, `central_snapshot_path`, `dataset_id`, `migration_source_path_provenance_only`, `migration_source_read_count`, `post_admission_legacy_scientific_read_count`, `sha256`, `source_dataset_ids`, `version`, `worker_local_source_read_count`
- **Source** produced by quantmodel runs, 2026-08 to 2026-09; licence owner's own
- **Langfuse** reference-only: football derived data

### `qm-exp-physicsnemo-tensorstore`: experiments/physicsnemo_tensorstore

Tensor store for the PhysicsNeMo training runs: training sets, team mesh-graph and o-line mesh-graph tensors, Kumo predictions, book-as-of-2026 offers, training audits.

- **Kind** domain-data (tensors); **owner** quantmodel; **nodes** spark2; **size** 83.0 GiB, 38,419 files; **last modified** 2026-10-11
- **Path** spark2 `~/quantmodel-data/experiments/physicsnemo_tensorstore` (83.0 GiB, 38,419 files, 2026-10-11)
- **Format** npy, .pt, npz, json, parquet
- **Fields** `spark2:~/quantmodel-data/experiments/physicsnemo_tensorstore/team_meshgraphnet/20261010T213823Z-08ed7a55-coaching-evidence-v2/book_offer_bindings.parquet` (417,171 rows): `offerId`, `game_id`, `entity`, `subject`, `species`, `horizon`, `target_scope_id`, `entity_kind`, `player_node_id`, `entity_node_id`, `context_node_ids`, `in_source_roster` (+2 more)
- **Fields** `spark2:~/quantmodel-data/experiments/physicsnemo_tensorstore/training/20261010-touchdown-diagnostics-v1/actual_player_team_game_reconciliation.parquet` (455 rows): `game_id`, `period`, `split`, `player_roster_total`, `team_total`, `game_total`, `unrepresented_scorer_touchdowns`, `team_game_difference`
- **Fields** `spark2:~/quantmodel-data/experiments/physicsnemo_tensorstore/team_meshgraphnet/20261010T213823Z-08ed7a55-coaching-evidence-v2/coaching_flag_changes.csv`: `row_index`, `node_id`, `game_id`, `team`, `name`, `domain`, `column`, `column_index`, `previous`, `corrected`, `preseason_games`, `inseason_games` (+1 more)
- **Source** built by the tensorlens/quantmodel training pipeline, 2026-10-10 to 2026-10-11; licence owner's own; contains licensed provider rows
- **Langfuse** reference-only: tensors for training and evaluation, not question/answer rows

### `qm-exp-foundation-play-data-seam`: experiments/foundation_play_data_seam_v0

The foundation play spine (play-by-play + FTN, 484,254 rows x 401 columns) and the player inner-relational overnight run. Copies of parts sit on spark1 and spark3 (mm_stage, 55-58 MB) and in spark1's quantlay-production/authority.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark1, spark2, spark3; **size** 8.1 GiB, 2,803 files; **last modified** 2026-12-08
- **Path** spark2 `~/quantmodel-data/experiments/foundation_play_data_seam_v0` (8.0 GiB, 2,771 files, 2026-12-08)
- **Path** spark1 `~/mm_stage` (57.5 MiB, 17 files, 2026-08-31)
- **Path** spark3 `~/mm_stage` (55.0 MiB, 15 files, 2026-08-31)
- **Format** parquet, .pt, npz, npy, csv, json
- **Fields** `spark2:~/quantmodel-data/experiments/foundation_play_data_seam_v0/foundation_play_spine_pbp_part_ftn_v0.parquet` (484,254 rows): `play_id`, `game_id`, `old_game_id`, `home_team`, `away_team`, `season_type`, `week`, `posteam`, `posteam_type`, `defteam`, `side_of_field`, `yardline_100` (+389 more)
- **Fields** `spark2:~/quantmodel-data/experiments/foundation_play_data_seam_v0/player_inner_relational/overnight_20260829_p4m0/CONFIGURATION_SPACE_V1/UPSET_RULES_PROSPECTIVE_2026/tracking.csv`: `OFF`, `DEF`, `KO`, `E`, `sg`, `offp`, `defp`, `kop`, `comp`, `L`, `p`, `q` (+12 more)
- **Fields** `spark2:~/quantmodel-data/experiments/foundation_play_data_seam_v0/player_inner_relational/overnight_20260829_p4m0/00_RUN_MANIFEST.json`: `contract`, `run_root`, `stamp`, `status`, `parent_doctrine`, `precedence_order`, `environment`, `source_authority`, `split_definition`, `input_state`, `phases`, `gpu_authority` (+12 more)
- **Source** quantmodel foundation seam, 2026-08-29 onward (still being written: newest file 2026-12-08); licence owner's own; contains licensed provider rows
- **Langfuse** reference-only: football tensors

### `qm-exp-small-studies`: TWO_POINT_ASOF_V1, KEY_NUMBER_LATTICE_V1, KUMO_TABULAR_CHALLENGER_V1

Three pre-declared studies with their outputs: two-point as-of stack, key-number lattice PMFs, Kumo tabular challenger grid.

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 147.8 MiB, 99 files; **last modified** 2026-10-02
- **Path** spark2 `~/quantmodel-data/experiments/TWO_POINT_ASOF_V1` (114.3 MiB, 44 files, 2026-10-02)
- **Path** spark2 `~/quantmodel-data/experiments/KEY_NUMBER_LATTICE_V1` (6.9 MiB, 22 files, 2026-10-02)
- **Path** spark2 `~/quantmodel-data/experiments/KUMO_TABULAR_CHALLENGER_V1` (26.6 MiB, 33 files, 2026-10-02)
- **Format** parquet, npz, json, csv
- **Fields** `spark2:~/quantmodel-data/experiments/TWO_POINT_ASOF_V1/output/SCORING_COMPOSITION_V1/games.parquet` (1,135 rows): `game_id`, `season`, `week`, `home`, `away`, `H`, `A`, `home_r:td`, `home_r:fga`, `home_r:safety`, `home_r:opp_td`, `home_drives` (+14 more)
- **Fields** `spark2:~/quantmodel-data/experiments/KEY_NUMBER_LATTICE_V1/per_game_2026.parquet` (288 rows): `phase`, `arm`, `exploratory`, `game_id`, `season`, `week`, `y`, `logscore`, `crps`, `pit`, `mean`, `sd` (+12 more)
- **Fields** `spark2:~/quantmodel-data/experiments/KUMO_TABULAR_CHALLENGER_V1/discovery_grid_per_game.parquet` (14,496 rows): `crps`, `pin05`, `pin25`, `pin50`, `pin75`, `pin95`, `pit`, `cov50`, `cov80`, `cov95`, `median`, `ae_median` (+12 more)
- **Source** quantmodel studies, 2026-10-02; licence owner's own
- **Langfuse** reference-only: study outputs

### `tl-qualification`: tensorlens-ml/qualification

Qualification runs (hierarchical loss, objective monitors, deployed-service checks, additive infra, Dagster): npz tensors (321 GB), json reports and sqlite capture stores.

- **Kind** domain-data (tensors); **owner** tensorlens; **nodes** spark2; **size** 338.9 GiB, 175,848 files; **last modified** 2026-10-17
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/qualification` (338.9 GiB, 175,848 files, 2026-10-17)
- **Format** npz, json, .pt, sqlite3, parquet
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/qualification/hierarchical-loss-20261012-v1/operator-audit-v1/operator_inventory.csv`: `operation_id`, `module_source_location`, `entity_level`, `processor_layer`, `relation_type`, `input_shape`, `output_shape`, `dtype`, `operation`, `parameter_sharing`, `feature_identity_or_latent_basis`, `normalization` (+5 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/qualification/hierarchical-loss-20261012-v1/baseline-benchmark.json`: `object`, `schema_version`, `measured_at`, `device`, `repeats`, `cases`, `optimizer_updates`, `normal_backward_performed`, `shared_parameters_unchanged`, `shared_parameter_gradients_unchanged`, `rng_restored`, `full_model_buffers_checked` (+12 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/qualification/hierarchical-loss-20261012-v1/local-gradient-diagnostic-v1/attempt-v2/result/shadow-update-vectors.npz`: `u0000.npy`, `u0001.npy`, `u0002.npy`, `u0003.npy`, `u0004.npy`, `u0005.npy`, `u0006.npy`, `u0007.npy`, `u0008.npy`, `u0009.npy`, `u0010.npy`, `u0011.npy` (+8 more)
- **Source** tensorlens-ml qualification, 2026-10-11 to 2026-10-17; licence owner's own
- **Note** tensorlens-ml is also the cluster's tensorlens-ml-artifacts volume (NFS from /srv/nfs/tensorlens/artifacts on spark2, whose listing matches this dir) and quantmodel-data is the read-only tensorlens-ml-sources volume: the same bytes, not extra copies.
- **Langfuse** reference-only: qualification artifacts

### `tl-studies`: tensorlens-ml/studies

Training studies: source-history-20261012-v1 (80 GB; source ledger of 564,967 player-game rows, prepared graphs), historical v3-v7 openers/participation studies, hierarchical-distribution-20261012-v1.

- **Kind** domain-data (tensors); **owner** tensorlens; **nodes** spark2; **size** 138.5 GiB, 60,252 files; **last modified** 2026-10-19
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/studies` (138.5 GiB, 60,252 files, 2026-10-19)
- **Format** npz, npy, .pt, parquet, sqlite3, json
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/studies/source-history-20261012-v1/source_ledger/rows.parquet` (564,967 rows): `game_id`, `player_id`, `team`, `position`, `name`, `role`, `sources`, `season`, `week`, `season_type`, `game_date`, `completed` (+12 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/studies/historical-20261018-v4-openers/prepared_graphs/coach_evidence_1999.parquet` (0 rows): 
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/studies/historical-20261018-v4-openers/historical_preprocessing/coverage_by_season_field.csv`: `season`, `split`, `field`, `domain`, `candidate_player_rows`, `model_eligible`, `source_known_rows`, `source_known_fraction`, `known_rows`, `known_fraction`, `niche_supported_rows`, `earlier_fit_count` (+2 more)
- **Source** tensorlens-ml studies, 2026-10-10 to 2026-10-19; licence owner's own; contains licensed provider rows
- **Note** tensorlens-ml is also the cluster's tensorlens-ml-artifacts volume (NFS from /srv/nfs/tensorlens/artifacts on spark2, whose listing matches this dir) and quantmodel-data is the read-only tensorlens-ml-sources volume: the same bytes, not extra copies.
- **Langfuse** reference-only: training study data

### `tl-prospective`: tensorlens-ml/prospective

Prospective week-7 2026 freeze (wed-recheck): per-game population npz (1,596), availability depth charts, quotes, receipts, plus the prospective tools tree (code).

- **Kind** domain-data (football); **owner** tensorlens; **nodes** spark2; **size** 5.1 GiB, 19,904 files; **last modified** 2026-10-26
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/prospective` (5.1 GiB, 19,904 files, 2026-10-26)
- **Format** npz, parquet, gz, json, py
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/prospective/2026-w07/wed-recheck-20261021T185950Z/availability/depth_charts_2026.parquet` (680,140 rows): `dt`, `team`, `player_name`, `espn_id`, `gsis_id`, `pos_grp_id`, `pos_grp`, `pos_id`, `pos_name`, `pos_abb`, `pos_slot`, `pos_rank`
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/prospective/2026-w07/wed-recheck-20261021T185950Z/receipt.json`: `object`, `week`, `label`, `started_utc`, `rule`, `source`, `freeze_tool`, `games`, `availability_snapshot`, `quotes`, `files`, `completed_utc`
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/prospective/2026-w07/wed-recheck-20261021T185950Z/populations/2026_07_CIN_BAL.6cc3f7b38f367e3ca0412b2f8d35ed8b6faf73a23f2fa882ff260f840884c829.npz`: `q.npy`, `ot.npy`, `unresolved.npy`, `slot_ids.npy`, `box.npy`, `long.npy`, `dslot_ids.npy`, `dbox.npy`, `first_score.npy`, `last_score.npy`, `first_td.npy`, `last_td.npy` (+1 more)
- **Source** tensorlens-ml prospective run 2026-10-21; licence owner's own
- **Langfuse** reference-only: forecast populations for a held-forward week

### `tl-readouts-conditioning`: tensorlens-ml readouts and conditioning-repair-v1

v1 offer audit (65,968 offers graded), SGP coupling readouts, frozen embeddings; conditioning repair v1 (frozen diagnostics, prepared candidates, source-time policy).

- **Kind** domain-data (football); **owner** tensorlens; **nodes** spark2; **size** 871.7 MiB, 784 files; **last modified** 2026-10-21
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/readouts` (482.9 MiB, 172 files, 2026-10-21)
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/conditioning-repair-v1` (388.8 MiB, 612 files, 2026-10-12)
- **Format** parquet, npz, npy, csv, json
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/readouts/v1-offer-audit-20261020/v1_offers_2026.parquet` (65,968 rows): `game_id`, `entity`, `species`, `kind`, `comparator`, `line`, `period`, `books`, `main`, `p`, `p_push`, `realized` (+4 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/conditioning-repair-v1/source-time-policy-v1/prepared-history-v3/graph_nodes.parquet` (872 rows): `game_id`, `season`, `week`, `gameday`, `as_of_cutoff`, `forecast_time`, `home`, `away`, `graph_team`, `publication_time_verified`, `physical_player`, `role_known` (+29 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/conditioning-repair-v1/source-time-policy-v1/source-audit/selected_model_field_season_support.csv`: `season`, `name`, `domain`, `source`, `model_eligible`, `known_occurrences`
- **Source** tensorlens-ml, 2026-10-12 to 2026-10-21; licence owner's own
- **Langfuse** reference-only: football readouts

### `tl-misc`: tensorlens-ml runs, role inputs, captures

Small dirs: runs (release run manifests), v1-role-inputs (2016-2026 roster injuries), training captures and diagnostics, resource leases, storage validation.

- **Kind** domain-data (football); **owner** tensorlens; **nodes** spark2; **size** 114.5 MiB, 112 files; **last modified** 2026-10-19
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/runs` (86.1 MiB, 86 files, 2026-10-12)
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/v1-role-inputs` (28.3 MiB, 14 files, 2026-10-19)
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/training-captures-v2` (2.3 KiB, 6 files, 2026-10-12)
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/training-diagnostics-v1` (59.6 KiB, 3 files, 2026-10-12)
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/resource-leases` (454 B, 3 files, 2026-10-17)
- **Format** json, parquet
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/v1-role-inputs/2016-2026-roster/injured.parquet` (12,140 rows): `season`, `week`, `team`, `gsis`
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/v1-role-inputs/2016-2026-roster/receipt.json`: `status`, `availability`, `seasons`, `fit`, `files`, `v1_code`, `source_tree`, `starter_rule`
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/runs/20261011-week5-same-weights-v2/manifest.json`: `artifact_root`, `device`, `evaluation`, `format_version`, `inputs`, `model_id`, `publication`, `release_directory`, `requests`, `run_id`, `source`, `workspace`
- **Source** tensorlens-ml, 2026-10; licence owner's own
- **Langfuse** reference-only: small support data

### `qm-output`: quantmodel/output

Run outputs in the quantmodel repo: site_population npz per game and week, WEEK_RUN_V1 offers, SGP_NICHE_V1, PLAYER_NICHE_HYPERVOLUME_V1, pipeline/runs.jsonl (1,981 pipeline runs).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 997.6 MiB, 9,327 files; **last modified** 2026-12-08
- **Path** spark2 `~/quantmodel/output` (997.6 MiB, 9,327 files, 2026-12-08)
- **Format** npz, npy, parquet, json, csv
- **Fields** `spark2:~/quantmodel/output/WEEK_RUN_V1/offers_p_win.parquet` (6,361 rows): `game_id`, `offer_id`, `source`, `species`, `period`, `entity`, `subject`, `comparator`, `line`, `p_win`
- **Fields** `spark2:~/quantmodel/output/pipeline/runs.jsonl` (1,981 rows): `kind`, `at`, `games`, `unchanged`, `failed`, `ok`, `dry_run`
- **Fields** `spark2:~/quantmodel/output/SGP_NICHE_V1/pair_feature_readings.csv`: `pair`, `feature`, `pairs`, `lift_all`, `lor_all`, `lift_top`, `lift_bottom`, `lor_top`, `lor_bottom`, `lor_diff`, `lor_diff_95`, `p` (+2 more)
- **Source** quantmodel pipeline runs (newest 2026-12-08); licence owner's own
- **Langfuse** reference-only: football run outputs

### `qm-nflverse-pbp-cache`: nflverse play-by-play cache

play_by_play_2016 to play_by_play_2024 parquet (9 files; 2016 has 47,651 plays x 372 columns).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark2; **size** 169.5 MiB, 9 files; **last modified** 2026-05-19
- **Path** spark2 `~/.cache/nflverse_pbp` (169.5 MiB, 9 files, 2026-05-19)
- **Format** parquet
- **Fields** `spark2:~/.cache/nflverse_pbp/play_by_play_2016.parquet` (47,651 rows): `play_id`, `game_id`, `old_game_id`, `home_team`, `away_team`, `season_type`, `week`, `posteam`, `posteam_type`, `defteam`, `side_of_field`, `yardline_100` (+360 more)
- **Source** nflverse-data release assets (github.com/nflverse/nflverse-data), pulled 2026-05-19; licence MIT (nflverse; matches the manifest license_id in the source snapshots)
- **Langfuse** reference-only: football source data

### `qm-p3v4-worker`: p3v4_worker data (recognition and response-field)

Phase 3 v2/v4 worker data: recognition_phase2_longitudinal_v1 (season partitions DEVELOPMENT_PRE2025, VALIDATION_W1_W6, LOCKBOX_W7_PLUS), response_field_phase3_v2, audits. A similar tree on spark1 (2.5 GB) and spark3 (2.0 GB).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark1, spark3; **size** 4.5 GiB, 2,939 files; **last modified** 2026-08-23
- **Path** spark1 `~/p3v4_worker` (2.5 GiB, 1,556 files, 2026-08-23)
- **Path** spark3 `~/p3v4_worker` (2.0 GiB, 1,383 files, 2026-08-23)
- **Format** parquet, json, .pt, csv
- **Fields** `spark1:~/p3v4_worker/output/phase3_v4_game_sequence_manifest.parquet` (854 rows): `season`, `week`, `game_id`, `source_row_count`, `prediction_row_count`, `committed_eventframe_count`, `noncommitted_row_count`, `first_play_sequence`, `last_play_sequence`, `first_committed_play_sequence`, `last_committed_play_sequence`, `drive_count` (+12 more)
- **Fields** `spark1:~/p3v4_worker/data/recognition_phase2_longitudinal_v1/source_lineage.parquet` (10 rows): `dataset_id`, `version`, `manifest_digest`, `materialization_role`, `legacy_path_read`, `worker_local_read`
- **Fields** `spark1:~/p3v4_worker/output/P3_V4_TEMPORAL_TRAINING_AUDIT.json`: `CURRENT_RESPONSE_FIELD_TEMPORAL_CLASS`, `clock_contract`, `created_at`, `development_clock_audit`, `format`, `hard_gate_pass`, `hard_gates`, `market_training_signal_count`, `permutation_probe`, `phase3_v4_read_count_w1_w6`, `phase3_v4_read_count_w7_plus`, `source_evidence` (+4 more)
- **Source** quantmodel phase 3 worker, 2026-08-21/22; licence owner's own; contains licensed provider rows
- **Splits** DEVELOPMENT_PRE2025 (reference-only); VALIDATION_W1_W6 (reference-only); LOCKBOX_W7_PLUS (held-out, not imported)
- **Langfuse** reference-only: football data; the lockbox partition is held out by design

### `qm-runtime-cache`: quantmodel-runtime-cache

Two rollout runtime caches (inputs: attested rollout bundle .pt, outputs: game market outcomes, temporal event tape npz, device audits).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark1; **size** 366.5 MiB, 66 files; **last modified** 2026-08-20
- **Path** spark1 `~/quantmodel-runtime-cache` (366.5 MiB, 66 files, 2026-08-20)
- **Format** .pt, npz, parquet, csv, json
- **Fields** `spark1:~/quantmodel-runtime-cache/960a66c29eb16fe2dd2e54ed9415764ef3917264b088b48abbefaddaa20f06f6/outputs/game_market_outcomes_2024.parquet` (540 rows): `rollout_run_id`, `season`, `week`, `game_id`, `path_id`, `scramble_id`, `canonical_path_id`, `market_family`, `side`, `team_id`, `opponent_team_id`, `line` (+8 more)
- **Fields** `spark1:~/quantmodel-runtime-cache/960a66c29eb16fe2dd2e54ed9415764ef3917264b088b48abbefaddaa20f06f6/outputs/tensor_rollout_block_timing.csv`: `week`, `block_id`, `games`, `slab_paths`, `active_paths_start`, `active_paths_end`, `plays_in_block`, `model_forward_ms`, `feature_build_ms`, `pregame_gather_ms`, `model_input_pack_ms`, `temporal_step_ms` (+12 more)
- **Fields** `spark1:~/quantmodel-runtime-cache/960a66c29eb16fe2dd2e54ed9415764ef3917264b088b48abbefaddaa20f06f6/outputs/tensor_rollout_device_audit.json`: `audit_pass`, `block_id`, `canonical_logical_lane_order_enforced`, `cpu_tensor_in_forward_count`, `cublas_workspace_config`, `cuda_tensor_in_forward_count`, `deterministic_algorithms_enabled`, `device`, `execution_max_plays`, `input_tensor_device_summary`, `model_param_device_summary`, `other_tensor_in_forward_count` (+12 more)
- **Source** quantmodel rollout runs, 2026-07-22 to 2026-08-20; licence owner's own
- **Langfuse** reference-only: football run cache

### `qm-moving-metric-and-bundles`: mm_* adjudications and nodec/body-kernel bundles

Small moving-metric adjudication dirs (mm_b127, mm_merged, mm_org63, mm_proof*; 127-256 json each) and the nodec/body-kernel csv bundles (active_22p_chart_keys 1.8 MB, coaching regime, team pregame records, with MANIFEST.sha256).

- **Kind** domain-data (football); **owner** quantmodel; **nodes** spark1, spark2, spark3; **size** 12.9 MiB, 612 files; **last modified** 2026-08-31
- **Path** spark1 `~/mm_b127` (338.1 KiB, 129 files, 2026-08-31)
- **Path** spark1 `~/mm_merged` (670.6 KiB, 256 files, 2026-08-31)
- **Path** spark1 `~/mm_org63` (7.8 KiB, 3 files, 2026-08-31)
- **Path** spark1 `~/mm_proof_check` (20.1 KiB, 8 files, 2026-08-30)
- **Path** spark1 `~/nodec_bundle` (2.6 MiB, 10 files, 2026-08-30)
- **Path** spark1 `~/body_kernel_bundle` (1.4 MiB, 10 files, 2026-08-30)
- **Path** spark3 `~/mm_b127` (332.8 KiB, 127 files, 2026-08-31)
- **Path** spark3 `~/mm_org63` (7.8 KiB, 3 files, 2026-08-31)
- **Path** spark3 `~/mm_proof` (20.1 KiB, 8 files, 2026-08-30)
- **Path** spark3 `~/nodec_bundle` (2.6 MiB, 10 files, 2026-08-30)
- **Path** spark3 `~/body_kernel_bundle` (1.6 MiB, 28 files, 2026-08-30)
- **Path** spark2 `~/quantmodel-data/nodec_bundle` (3.3 MiB, 20 files, 2026-08-30)
- **Format** json, csv
- **Fields** `spark1:~/nodec_bundle/active_22p_chart_keys.csv`: `world_row_index`, `original_event_index`, `game_id`, `season`, `week`, `play_id`, `drive_id`, `offense_team`, `defense_team`, `h22_key`, `h22_atlas_row`
- **Fields** `spark1:~/mm_b127/real_claims.json`: `kind`, `claims`, `authority_manifest_sha256`, `parent`, `structural`, `TSCALE`, `core_events`, `final_nll`
- **Fields** `spark1:~/nodec_bundle/authority_manifest.json`: `contract`, `architecture_change_authorized`, `h22_parent_fingerprint`, `metric0_parent_fingerprint`, `active_world_parent_fingerprint`, `team_history_parent`, `intrinsic_body_parent`, `coaching_parent`, `payload_policy`, `scope`
- **Source** quantmodel, 2026-08-30/31 (same files on spark1 and spark3); licence owner's own
- **Langfuse** reference-only: small football support data

### `tensorlens-repo-artifacts`: tensorLens repo artifacts

The tensorLens workspace: artifacts/runs (54 events.jsonl, 40 MB), axis-audit (8,694 json, 125 MB), sources (kubernetes catalog.json, 16 MB), datasets, web evidence.

- **Kind** domain-data (tensors); **owner** tensorlens; **nodes** spark2; **size** 349.0 MiB, 35,532 files; **last modified** 2026-10-12
- **Path** spark2 `~/tensorLens` (349.0 MiB, 35,532 files, 2026-10-12)
- **Format** json, jsonl, html, png, pdf
- **Fields** `spark2:~/tensorLens/artifacts/runs/run-fde223cd08fa/events.jsonl` (60 rows): `run_id`, `step`, `loss`, `components`, `applied_update`, `metrics`, `sequence`, `revision`, `timestamp`, `type`, `observations`, `capture`
- **Fields** `spark2:~/tensorLens/artifacts/runs/run-fde223cd08fa/artifact-manifest.json`: `schema_version`, `run_id`, `step`, `framework_checkpoint`, `history`, `dataset`, `published_at`
- **Fields** `spark2:~/tensorLens/artifacts/axis-audit/browser-verification.json`: `checkedAt`, `checks`, `errors`, `passed`
- **Source** tensorLens repo workspace (2026-10-09 to 2026-10-12); licence owner's own
- **Langfuse** reference-only: tool and run artifacts

### `quantlay-odds`: Quantlay odds pulls (2026)

Weekly sportsbook odds JSON (The Odds API) plus _refresh.jsonl (1,569 refresh decisions) and _credits.json. Copies: spark2 ~/quantlay/data/odds (168 files), spark1 quantlay-cell/published/odds (72), quantlay-production/odds (117) and odds.before-20260929 (99). In the cluster: bronze bucket `odds/2026/W<week>` and the datalake odds-state volume.

- **Kind** domain-data (market); **owner** quantlay; **nodes** spark1, spark2; **size** 635.5 MiB, 456 files; **last modified** 2026-10-12
- **Path** spark2 `~/quantlay/data/odds` (239.0 MiB, 168 files, 2026-10-12)
- **Path** spark1 `~/quantlay-cell/published/odds` (140.1 MiB, 72 files, 2026-10-02)
- **Path** spark1 `~/quantlay-production/odds` (149.9 MiB, 117 files, 2026-09-30)
- **Path** spark1 `~/quantlay-production/odds.before-20260929` (106.6 MiB, 99 files, 2026-09-24)
- **Format** json, jsonl
- **Fields** `spark2:~/quantlay/data/odds/_refresh.jsonl` (1,569 rows): `at`, `status`, `season`, `week`, `open`, `closedOrWithinLead`, `near`, `fullDue`, `linesDue`, `creditsKnown`, `fullCost`, `runs` (+3 more)
- **Fields** `spark2:~/quantlay/data/odds/_credits.json`: `remaining`, `used`, `at`
- **Source** The Odds API (key in OpenBao kv/datalake/sources/odds-api), polled by Quantlay 2026-09 to 2026-10-12; licence The Odds API terms: data is the provider's; not redistributed
- **Langfuse** reference-only: market data

### `quantlay-cell-published`: quantlay-cell published

Published current-week bindings and forecasts (9,073 json + 181 bin in current_week), current_forecasts, receipts and run-completion records. Same on spark1 and spark3 (1.3 GB each).

- **Kind** domain-data (football); **owner** quantlay; **nodes** spark1, spark3; **size** 2.7 GiB, 18,334 files; **last modified** 2026-10-11
- **Path** spark1 `~/quantlay-cell` (1.3 GiB, 9,167 files, 2026-10-11)
- **Path** spark3 `~/quantlay-cell` (1.3 GiB, 9,167 files, 2026-10-11)
- **Format** json, bin
- **Fields** `spark1:~/quantlay-cell/published/current_week/binding.json`: `object`, `snapshot`
- **Source** quantlay cell publication, 2026-09-30 to 2026-10-11; licence owner's own
- **Langfuse** reference-only: published forecast bundles

### `quantlay-production-authority`: quantlay-production authority (quantmodel-data subset)

The data the production Quantlay image runs from: authority/quantmodel-data (67 npz, 10 parquet, 18.6 GB; includes nflverse games.csv and the foundation seam), backend wheels, offline state, runtime-expanded.

- **Kind** domain-data (football); **owner** quantlay; **nodes** spark1; **size** 20.0 GiB, 16,339 files; **last modified** 2026-09-15
- **Path** spark1 `~/quantlay-production/authority` (18.6 GiB, 180 files, 2026-09-08)
- **Path** spark1 `~/quantlay-production/offline-state` (23.5 MiB, 1,712 files, 2026-09-15)
- **Path** spark1 `~/quantlay-production/runtime-expanded` (755.4 MiB, 7,248 files, 2026-09-14)
- **Path** spark1 `~/quantlay-production/fixtures` (682.6 MiB, 7,199 files, 2026-09-07)
- **Format** npz, parquet, json, png
- **Fields** `spark1:~/quantlay-production/authority/quantmodel-data/experiments/foundation_play_data_seam_v0/foundation_play_spine_pbp_part_ftn_v0.parquet` (484,254 rows): `play_id`, `game_id`, `old_game_id`, `home_team`, `away_team`, `season_type`, `week`, `posteam`, `posteam_type`, `defteam`, `side_of_field`, `yardline_100` (+389 more)
- **Fields** `spark1:~/quantlay-production/authority/quantmodel-data/source_snapshots/nfl/nflverse_games/v1/games.csv`: `game_id`, `season`, `game_type`, `week`, `gameday`, `weekday`, `gametime`, `away_team`, `away_score`, `home_team`, `home_score`, `location` (+12 more)
- **Fields** `spark1:~/quantlay-production/authority/quantmodel-data/experiments/foundation_play_data_seam_v0/player_inner_relational/overnight_20260829_p4m0/TRAINED_AUTHORITY_T1/trained_kernels.json`: `hazard`, `terminal_kappa`, `terminal_cells`, `td_hazard`, `fg_curve`, `coverage_man`, `yards_kappa`, `pace`
- **Source** copied from quantmodel-data for the production cell, 2026-09-07 to 2026-09-15; licence owner's own; contains licensed provider rows
- **Langfuse** reference-only: production data

### `quantlay-bus`: quantlay_bus (populations and niche profiles)

Population bin handles with meta.json (47 of each) and 6,344 niche-profile json (QuantlayNicheProfileV1) with RECEIPT.json.

- **Kind** domain-data (football); **owner** quantlay; **nodes** spark2; **size** 148.4 MiB, 6,439 files; **last modified** 2026-12-08
- **Path** spark2 `~/quantlay_bus` (148.4 MiB, 6,439 files, 2026-12-08)
- **Format** bin, json
- **Fields** `spark2:~/quantlay_bus/profiles/RECEIPT.json`: `object`, `status`, `asOf`, `entities`, `kinds`, `files`, `bytes`, `index_sha256`, `parents`, `device`, `seconds`
- **Source** Quantlay bus build, 2026-09-29 and 2026-12-08; licence owner's own
- **Langfuse** reference-only: forecast bus data

### `nyse-source-external`: NYSE external sources (SEC and instrument authority)

SEC EDGAR filings (23,557 htm, 13.3 GB), SEC DERA/N-PORT/insider gap repairs, Federal Register, CBOE directory, issuer IR documents, instrument authority acquisition by CIK.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 21.6 GiB, 51,401 files; **last modified** 2026-09-03
- **Path** spark2 `~/nyse_latent/source/external` (21.6 GiB, 51,401 files, 2026-09-03)
- **Format** htm, json, parquet, zip, gz, pdf
- **Fields** `spark2:~/nyse_latent/source/external/corporate_sec_authoritative_source_pack_v1/unified_gap_repaired_source_pack_v1/source_pack/detector_field_registry.parquet` (251 rows): `field_id`, `detector_body`, `semantic_role`, `source_authority`, `source_endpoint`, `clock`, `units`, `availability_rule`, `independence_group`, `source_available`, `source_disposition`, `source_resolution_quality` (+6 more)
- **Fields** `spark2:~/nyse_latent/source/external/instrument_authority_acquisition_v1/CIK0001722608/issuer_ir/request_ledger.jsonl` (4 rows): `url`, `file`, `http_status`, `bytes`, `sha256`, `fetched_at`, `authority_role`, `issuer_site`
- **Fields** `spark2:~/nyse_latent/source/external/instrument_authority_acquisition_v1/CIK0001722608/cboe/cboe_equity_index_options_symbol_directory.csv`: `Company Name`, ` Stock Symbol`, ` DPM Name`, ` Post/Station`, ` Global Trading Hours DPM`
- **Source** SEC EDGAR, Federal Register, CBOE and issuer sites (request ledgers with sha256 per file); licence US public filings and public notices; issuer documents under their own terms
- **Note** nyse_latent is a research repo (AGENTS.md: architecture frozen, W0-W10B). Data is vendor and filing data: keep it local.
- **Langfuse** reference-only: market source data

### `nyse-source-market`: NYSE underlying market data (YTD 2026)

Underlying bars for a 2,758-ticker universe, 2026-01-01 to 2026-07-23: reacquisition r4 ledger (131 windows), hydration universe, multiscale coverage.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 3.4 GiB, 8,298 files; **last modified** 2026-09-03
- **Path** spark2 `~/nyse_latent/source/market` (3.4 GiB, 8,298 files, 2026-09-03)
- **Format** parquet (8,288 files), csv, jsonl
- **Fields** `spark2:~/nyse_latent/source/market/ytd_underlying_hydration_20260101_20260723/runtime/hydration_universe.parquet` (2,758 rows): `permanent_security_id`, `ticker`, `exchange`, `security_type`, `active_status`, `source_timestamp`, `official_current_member`, `observable_supported`, `acquisition_roster_authority`, `historical_membership_imputed`, `historical_replay_eligible_before_observation`, `historical_eligibility_rule`
- **Fields** `spark2:~/nyse_latent/source/market/underlying_reacquisition_r4_20260101_20260723/r4_request_ledger.jsonl` (131 rows): `window_id`, `symbol`, `method`, `requested_start_date`, `requested_end_date`, `attempts`, `status`, `row_count`, `terminal_error`, `output_path`, `started_at`, `finished_at` (+2 more)
- **Fields** `spark2:~/nyse_latent/source/market/ytd_underlying_hydration_20260101_20260723/market/multiscale_bar_coverage.csv`: `timescale`, `attempted_member_count`, `available_member_count`, `missing_member_count`, `source`, `live_quote_claimed`
- **Source** market-data vendor via the hydration plan (read_only_market_data_only, no orders); the vendor is not named in the sampled manifests; licence vendor data; licence not stated in the sampled files
- **Note** nyse_latent is a research repo (AGENTS.md: architecture frozen, W0-W10B). Data is vendor and filing data: keep it local.
- **Langfuse** reference-only: market data

### `nyse-source-options`: NYSE options chains (ThetaData)

Option quote data by underlying for 2026-07-24 to 2026-08-26 (dte15) and optionable symbol list (15,644), with a 44,481-row request ledger.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 4.7 GiB, 51,221 files; **last modified** 2026-08-27
- **Path** spark2 `~/nyse_latent/source/options` (4.7 GiB, 51,221 files, 2026-08-27)
- **Format** parquet (51,212 files), jsonl
- **Fields** `spark2:~/nyse_latent/source/options/thetadata_optionable_symbols_20260721.parquet` (15,644 rows): `symbol`
- **Fields** `spark2:~/nyse_latent/source/options/thetadata_option_20260724_20260826_dte15/request_ledger.jsonl` (44,481 rows): `key`, `rows`, `at`
- **Source** ThetaData (thetadata_* dir names); licence ThetaData vendor licence
- **Note** nyse_latent is a research repo (AGENTS.md: architecture frozen, W0-W10B). Data is vendor and filing data: keep it local.
- **Langfuse** reference-only: market data

### `nyse-protected-sealed-evidence`: NYSE sealed evidence (protected)

Sealed option evidence thetadata_option_20260101_20260723 plus internal_later: 194,523 parquet and 27,056 json, 95 GB. Sealed by the repo's rules: only counted here, never opened.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 95.9 GiB, 225,685 files; **last modified** 2026-08-20
- **Path** spark2 `~/nyse_latent/protected` (95.9 GiB, 225,685 files, 2026-08-20)
- **Format** parquet, json, jsonl
- **Source** ThetaData (sealed evidence dir name); licence ThetaData vendor licence
- **Splits** sealed (held-out, not imported)
- **Note** nyse_latent is a research repo (AGENTS.md: architecture frozen, W0-W10B). Data is vendor and filing data: keep it local.
- **Langfuse** not-imported: sealed evidence: its repo forbids reading it; never opened for this catalog

### `nyse-audit-manifold-expansion`: NYSE manifold expansion audits

Stock pre-discovery masters and M2 option lattice: four duckdb files (18.5 GB), 49 parquet (4.6 GB), json reports, a sqlite lattice.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 23.4 GiB, 97 files; **last modified** 2026-09-09
- **Path** spark2 `~/nyse_latent/audit/nyse_manifold_expansion` (23.4 GiB, 97 files, 2026-09-09)
- **Format** duckdb, parquet, json, sqlite
- **Fields** `spark2:~/nyse_latent/audit/nyse_manifold_expansion/stock_pre_discovery_master_v2/s4_carrier_support_mask_v1.parquet` (2,771 rows): `ticker`, `market_state_count`, `missing_market_state_count`, `shard_rows`, `in_registered_population`, `support_status`
- **Fields** `spark2:~/nyse_latent/audit/nyse_manifold_expansion/stock_pre_discovery_master_v1_r1/s3_stock_carrier_index.parquet` (2,771 rows): `carrier_id`, `ticker`, `alias_count`, `raw_row_count`, `market_applicable_state_count`, `raw_nonmarket_state_count`, `raw_shard_path`, `raw_attestation_status`
- **Fields** `spark2:~/nyse_latent/audit/nyse_manifold_expansion/stock_pre_discovery_master_v1_r1/s3_raw_attested_stock_carrier_index.jsonl` (2,771 rows): `carrier_id`, `market_applicable_state_count`, `raw_nonmarket_state_count`, `raw_shard_path`, `ticker`
- **Source** built by nyse_world runs (git: nyse-quant), 2026-09; licence owner's own; derived from vendor data
- **Note** nyse_latent is a research repo (AGENTS.md: architecture frozen, W0-W10B). Data is vendor and filing data: keep it local.
- **Langfuse** reference-only: derived market data

### `nyse-audit-world`: NYSE world audits (w2 pilot)

W2 pilot registers and manifests (57 parquet, 178 json) with sha256 sidecars.

- **Kind** domain-data (market); **owner** nyse; **nodes** spark2; **size** 756.6 MiB, 245 files; **last modified** 2026-09-10
- **Path** spark2 `~/nyse_latent/audit/nyse_world` (756.6 MiB, 245 files, 2026-09-10)
- **Format** parquet, json
- **Fields** `spark2:~/nyse_latent/audit/nyse_world/w2_pilot/IQ/w2_absence_register.parquet` (0 rows): `frame_index`, `stamp`, `side`, `strike`, `expiration_date`, `session_date`, `absence_species`
- **Fields** `spark2:~/nyse_latent/audit/nyse_world/w2_pilot/IQ/w2_absence_register.manifest.json`: `columns`, `file_sha256`, `manifest_sha256`, `parents`, `path`, `registry`, `row_count`
- **Source** nyse_world, 2026-09-10; licence owner's own
- **Langfuse** reference-only: derived market data

### `patent-market-models`: patent/p_harmonic_market_models reports

Shadow-trade evaluation reports (json + md per ticker, e.g. AAPL 2026-06-26): forecast, baselines, counterfactual replays. The same 74 files on spark1 and spark3.

- **Kind** domain-data (market); **owner** patent; **nodes** spark1, spark3; **size** 20.0 MiB, 148 files; **last modified** 2026-07-06
- **Path** spark1 `~/patent/p_harmonic_market_models` (10.0 MiB, 74 files, 2026-07-06)
- **Path** spark3 `~/patent/p_harmonic_market_models` (10.0 MiB, 74 files, 2026-07-06)
- **Format** json, md, py
- **Fields** `spark1:~/patent/p_harmonic_market_models/reports/shadow_trade_validation/AAPL_2026_06_26_evaluation.json`: `baselines`, `best_expression_family`, `counterfactual_replays`, `data_cutoff_timestamp`, `defined_risk_proxy_readiness`, `defined_risk_proxy_readiness_score`, `defined_risk_proxy_replay`, `evaluation_horizon_bars`, `evaluation_notes`, `expression_comparison`, `field_forecast_score`, `forecast` (+12 more)
- **Source** patent workspace, 2026-07-06; licence owner's own
- **Langfuse** reference-only: backtest reports

### `cluster-dagster-assets`: Dagster assets (namespace ml)

25 asset nodes in four groups: forecasts (hypervolume_forecasts), store (lab/prod league and markets, odds_reads), nflverse (12: play_by_play_2026, rosters, depth charts, snap counts, officials, players, ...), tensorlens (7: model_bundle, model_candidate, prepared_graphs, published_predictions, ...). Backing volumes: producer-work x4 (150 Gi each), tensorlens-ml-artifacts (500 Gi RWX NFS), tensorlens-ml-sources (500 Gi ROX).

- **Kind** domain-data; **owner** platform; **nodes** cluster; **size** -
- **Path** cluster `k8s:ml/dagster`
- **Format** Dagster asset graph over S3, Postgres and NFS
- **Source** Dagster webserver GraphQL assetNodes (read-only); licence owner's own
- **Langfuse** reference-only: pipeline assets; contents are in S3 and the tensorstore

## model-artifact (6)


### `trtllm-artifacts`: TRT-LLM build artifacts (checkpoints, captures, engines)

The artifacts dir of the TensorRT-LLM / StateBlock builds: thousands of .pt files (hidden captures, checkpoints, lm_head weights), .plan engines, jsonl captures, logs. spark3 holds two trees (trtllm, trtllm-trajectory-v1) that share hardlinked files, so their sizes do not add up to disk use.

- **Kind** model-artifact; **owner** stateblock; **nodes** spark1, spark3; **size** 571.0 GiB, 10,636 files; **last modified** 2026-08-19
- **Path** spark1 `~/builds/trtllm/artifacts` (260.2 GiB, 5,756 files, 2026-08-19)
- **Path** spark3 `~/builds/trtllm/artifacts` (205.4 GiB, 3,097 files, 2026-08-11)
- **Path** spark3 `~/builds/trtllm-trajectory-v1/artifacts` (105.5 GiB, 1,783 files, 2026-08-04)
- **Format** .pt, .plan, jsonl, json, log
- **Source** builds on the Spark nodes, 2026-05 to 2026-08; licence owner's own
- **Note** Sizes are apparent sizes: spark3's two trees overlap through hardlinks (link count 2 on shared files).
- **Langfuse** reference-only: model and capture artifacts

### `qm-models-nfl`: trained football models

Sim bus multi-objective multi-horizon v2 checkpoints (25 .pt, 4.2 GB) and the typed football transition decoder v1.

- **Kind** model-artifact (football); **owner** quantmodel; **nodes** spark2; **size** 4.2 GiB, 36 files; **last modified** 2026-08-21
- **Path** spark2 `~/quantmodel-data/models` (4.2 GiB, 36 files, 2026-08-21)
- **Format** .pt, parquet, json
- **Fields** `spark2:~/quantmodel-data/models/nfl/typed_football_transition_decoder_v1/typed_decoder_epoch_metrics.parquet` (53 rows): `epoch`, `train_game_balanced_loss`, `validation_game_balanced_loss`, `learning_rate`, `improved`, `stale_epochs`
- **Fields** `spark2:~/quantmodel-data/models/nfl/typed_football_transition_decoder_v1/typed_decoder_training_summary.json`: `best_epoch`, `best_validation_loss`, `cache_row_count`, `clv_claim`, `coordinate_wise_coverage_used`, `created_at`, `cuda_peak_memory_bytes`, `decoder_block_clip_used`, `decoder_checkpoint`, `decoder_checkpoint_sha256`, `epochs_completed`, `evaluation_game_balanced_loss` (+12 more)
- **Source** trained by quantmodel, 2026-08; licence owner's own
- **Langfuse** reference-only: model artifacts

### `tl-releases`: tensorlens-ml/releases

Eight model release bundles (candidate v1/v2, week5 active/same-weights, live candidate; ~290 MB each: dependency inventory, evidence parquet, model.pt, graph tensors) and the web release web-38e1aa8 (4,756 files).

- **Kind** model-artifact (tensors); **owner** tensorlens; **nodes** spark2; **size** 3.0 GiB, 4,986 files; **last modified** 2026-10-11
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/releases` (3.0 GiB, 4,986 files, 2026-10-11)
- **Format** .pt, tar, npz, png, bin, json
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/releases/20261010-candidate-v1/evidence/39189dd8c9de95c27c424bcbcd65cbe5257e121da26b1f415ca40f3027a822f1/graph_baseline_metrics_all_available.parquet` (316 rows): `model`, `target`, `period`, `task`, `units`, `support`, `games`, `status`, `mae`, `pinball`, `normalized_pinball`, `interval_90_coverage` (+8 more)
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/releases/20261010-candidate-v1/dependency_inventory.json`: `format_version`, `image_code_root`, `image_source_sha256`, `missing_runtime_dependencies`, `query_label_tables_required`, `runtime_data`
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/releases/20261010-candidate-v1/data/experiments/physicsnemo_tensorstore/team_meshgraphnet/20261010T213823Z-08ed7a55-coaching-evidence-v2/graph_tensors.npz`: `node_features.npy`, `node_values.npy`, `node_mask.npy`, `niche_membership.npy`, `edge_index.npy`, `edge_features.npy`, `edge_values.npy`, `edge_mask.npy`, `node_offsets.npy`, `edge_offsets.npy`
- **Source** tensorlens-ml releases, 2026-10-10 to 2026-10-11; licence owner's own
- **Langfuse** reference-only: release bundles

### `hf-model-cache-spark2`: Hugging Face model cache (spark2)

Model weights: nvidia Nemotron-3.5 Lightning-30B-A3B NVFP4, Super-VL-120B-A12B NVFP4, Qwen3.8-27B NVFP4, Kumo-Tabular, MIT ast-finetuned-audioset, all-MiniLM-L6-v2, tiny-gpt2.

- **Kind** model-artifact; **owner** platform; **nodes** spark2; **size** 112.1 GiB, 313 files; **last modified** 2026-11-06
- **Path** spark2 `~/.cache/huggingface/hub` (112.1 GiB, 313 files, 2026-11-06)
- **Format** safetensors, engines, blobs
- **Source** huggingface.co model repos (per-repo licences); licence per model card (NVIDIA Open Model, Apache-2.0, FLUX non-commercial and others)
- **Langfuse** reference-only: model weights, not data

### `hf-model-cache-spark1`: Hugging Face model cache (spark1)

Model weights: Nemotron-3.5 Super-VL-120B NVFP4, Nemotron-3-Nano-Omni-30B NVFP4, Lightning-30B NVFP4, Lightricks LTX-2.5, Comfy-Org gemma-4, llama-nemotron embed/rerank, Nemotron-3-Embed-1B, OLMoE-1B-7B (hf-cache), MiniLM.

- **Kind** model-artifact; **owner** platform; **nodes** spark1; **size** 190.0 GiB, 658 files; **last modified** 2026-12-08
- **Path** spark1 `~/.cache/huggingface` (177.1 GiB, 640 files, 2026-12-08)
- **Path** spark1 `~/hf-cache` (12.9 GiB, 18 files, 2026-06-04)
- **Format** safetensors, engines, blobs
- **Source** huggingface.co model repos (per-repo licences); licence per model card (NVIDIA Open Model, Apache-2.0, FLUX non-commercial and others)
- **Langfuse** reference-only: model weights, not data

### `hf-model-cache-spark3`: Hugging Face model cache (spark3)

Model weights: Nemotron-3 Super-120B NVFP4, Super-VL-120B NVFP4, C-RADIOv2-H, Qwen-Image-Edit (2509, 2511 FP8), FLUX.1-Kontext-dev (+NVFP4), OLMoE (hf-cache), Qwen3-30B-A3B FP4 TRT engines (phase5h_engines, 126 GB).

- **Kind** model-artifact; **owner** platform; **nodes** spark3; **size** 433.0 GiB, 962 files; **last modified** 2026-10-16
- **Path** spark3 `~/.cache/huggingface/hub` (146.3 GiB, 723 files, 2026-10-16)
- **Path** spark3 `~/.cache/huggingface/phase5h_engines` (126.3 GiB, 129 files, 2026-06-19)
- **Path** spark3 `~/.cache/huggingface/models--Qwen--Qwen-Image-Edit` (53.8 GiB, 34 files, 2026-04-30)
- **Path** spark3 `~/.cache/huggingface/models--Qwen--Qwen-Image-Edit-2509` (53.8 GiB, 30 files, 2026-04-30)
- **Path** spark3 `~/.cache/huggingface/models--black-forest-labs--FLUX.1-Kontext-dev` (31.4 GiB, 24 files, 2026-05-01)
- **Path** spark3 `~/.cache/huggingface/models--black-forest-labs--FLUX.1-Kontext-dev-NVFP4` (8.6 GiB, 3 files, 2026-05-01)
- **Path** spark3 `~/.cache/huggingface/models--1038lab--Qwen-Image-Edit-2511-FP8` (40 B, 2 files, 2026-04-30)
- **Path** spark3 `~/hf-cache` (12.9 GiB, 17 files, 2026-05-25)
- **Format** safetensors, engines, blobs
- **Source** huggingface.co model repos (per-repo licences); licence per model card (NVIDIA Open Model, Apache-2.0, FLUX non-commercial and others)
- **Langfuse** reference-only: model weights, not data

## other (9)


### `axis-geography-guide`: geography-correction study guide

One Axis study guide (axis.study-guide/v1): directions, questions and map images for States, countries, continents.

- **Kind** other; **owner** axis; **nodes** spark2; **size** 1.7 MiB, 8 files; **last modified** 2026-10-12
- **Path** spark2 `~/axis/data/guides/geography-correction` (1.7 MiB, 8 files, 2026-10-12)
- **Format** json (guide.json) + png images
- **Fields** `spark2:~/axis/data/guides/geography-correction/guide.json`: `schema`, `id`, `title`, `subtitle`, `subject`, `week`, `createdAt`, `author`, `source`, `directions`, `images`, `sections`
- **Source** Geography_Correction_Study_Guide.md in the axis repo (guide dated 2026-W40); commit `e57c7e3212e9`
- **Langfuse** reference-only: one app content file, not an eval or training set

### `nemoclaw-demo-memory-nodes`: demo sessions (3 x 1,000 memory nodes)

Three demo sessions of 1,000 JSON memory nodes each: node_id, topic, content, h_segment, vector, timestamp.

- **Kind** other; **owner** nemoclaw; **nodes** spark1; **size** 31.2 MiB, 3,000 files; **last modified** 2026-05-22
- **Path** spark1 `~/demo` (31.2 MiB, 3,000 files, 2026-05-22)
- **Format** json, one file per node
- **Fields** `spark1:~/demo/session_6ff6edaf/nodes/node_play_1000_chiefs_kelce.json`: `node_id`, `topic`, `content`, `h_segment`, `vector`, `timestamp`
- **Source** files dated 2026-05-22, beside spark1's infinite-context demo scripts (deploy_infinite_context.py); licence synthetic
- **Langfuse** reference-only: demo state, not a dataset anyone evaluates against

### `router-calibration-results`: router calibration / observability sweeps

Per-prompt model outputs from router calibration (spark1) and the observability master sweep (spark3): prompt, task, output, label, windows. Result files, kept with their dashboards.

- **Kind** other; **owner** nemoclaw; **nodes** spark1, spark3; **size** 187.0 KiB, 10 files, 37 rows; **last modified** 2026-06-13
- **Path** spark1 `~/artifacts/router_calibration` (50.7 KiB, 4 files, 2026-06-13)
- **Path** spark3 `~/artifacts/router_observability_master_sweep` (136.3 KiB, 6 files, 2026-06-08)
- **Format** jsonl + json + html + md
- **Fields** `spark1:~/artifacts/router_calibration/calibration_results.jsonl` (37 rows): `task`, `id`, `type`, `output`, `label`, `windows`
- **Source** router calibration runs 2026-06-08 and 2026-06-13; licence owner's own run output
- **Langfuse** reference-only: run results, not input data

### `stateblock-section35-experiments`: Nano native-state section 35-50 experiments

Experiment records: prompt suite (8 prompts), oracle-compatibility rows (48), section 49 and 50 rows, probe .pt tensors, reports.

- **Kind** other; **owner** stateblock; **nodes** spark1; **size** 4.0 GiB, 98 files; **last modified** 2026-08-14
- **Path** spark1 `~/artifacts/nano_native_state_compat_section35_spark1_v1` (4.0 GiB, 98 files, 2026-08-14)
- **Format** jsonl + json + md + .pt
- **Fields** `spark1:~/artifacts/nano_native_state_compat_section35_spark1_v1/section35_prompt_suite.json`: a list of 8 items: id, origin, category, prompt
- **Source** run on spark1, 2026-08-14; licence owner's own
- **Langfuse** reference-only: experiment results

### `tl-migrations`: tensorlens-ml/migrations

published-postgres-20261011: the Postgres tensorstore published dump as 39,459 extension-less chunk files plus json manifests.

- **Kind** other; **owner** tensorlens; **nodes** spark2; **size** 3.4 GiB, 39,488 files; **last modified** 2026-10-11
- **Path** spark2 `~/quantmodel-data/tensorlens-ml/migrations` (3.4 GiB, 39,488 files, 2026-10-11)
- **Format** binary chunks + json
- **Fields** `spark2:~/quantmodel-data/tensorlens-ml/migrations/published-postgres-20261011/current-week.json`: `season`, `week`, `revision`, `effective_at`
- **Source** tensorstore migration, 2026-10-11; licence owner's own
- **Langfuse** reference-only: database dump chunks

### `quantlay-releases`: Quantlay app release bundles and build output

Flutter web release bundles (spark2 quantlay-releases: 54 dirs, 31 GB; spark1 quantlay-production/releases: 13 GB) with their data json and wasm, spark2 ~/quantlay/build (11 GB) and web (2.5 GB).

- **Kind** other; **owner** quantlay; **nodes** spark1, spark2; **size** 57.8 GiB, 223,538 files; **last modified** 2026-10-15
- **Path** spark2 `~/quantlay-releases` (31.0 GiB, 129,893 files, 2026-10-03)
- **Path** spark2 `~/quantlay/build` (11.1 GiB, 45,592 files, 2026-10-15)
- **Path** spark2 `~/quantlay/web` (2.5 GiB, 18,931 files, 2026-10-15)
- **Path** spark1 `~/quantlay-production/releases` (13.2 GiB, 29,122 files, 2026-10-01)
- **Format** tar, json, bin, wasm, png
- **Source** Quantlay Flutter builds, 2026-09-21 to 2026-10-15; licence owner's own
- **Note** Mostly repeated near-identical builds; candidates for cleanup, not for evaluation.
- **Langfuse** reference-only: app build output (repeated builds of one app), not a dataset

### `quantlay-boot-sessions`: Quantlay app boot sessions

Client boot diagnostics from the Quantlay app: version, origin, userAgent, url, trail, beat, gauge, watchdog. 43 sessions on spark2 (137 KB), 20 on spark1.

- **Kind** other; **owner** quantlay; **nodes** spark1, spark2; **size** 225.8 KiB, 2 files, 43 rows; **last modified** 2026-10-11
- **Path** spark2 `~/quantlay/data/diagnostics/boot_sessions.jsonl` (134.2 KiB, 1 files, 2026-10-03)
- **Path** spark1 `~/quantlay-cell/diagnostics` (91.5 KiB, 1 files, 2026-10-11)
- **Format** jsonl
- **Fields** `spark2:~/quantlay/data/diagnostics/boot_sessions.jsonl` (43 rows): `version`, `origin`, `ended`, `userAgent`, `url`, `trail`, `beat`, `gauge`, `watchdog`
- **Source** the Quantlay app's boot watchdog, 2026-09-24 to 2026-10-03; licence owner's own
- **Langfuse** reference-only: app diagnostics from real client sessions (user agents, urls): kept out of Langfuse

### `cluster-garage-s3`: datalake Garage S3 buckets (not readable here)

Buckets: bronze (raw drops: odds, nflverse), silver/gold lab and prod, datasets-raw (training sets as published), datasets (curated versions), axis-pictures. Two Garage nodes, 500 G capacity each.

- **Kind** other; **owner** platform; **nodes** cluster; **size** -
- **Path** cluster `k8s:datalake/garage`
- **Format** S3 objects
- **Source** platform/datalake/bootstrap.py and README (infra c2bec4c5, 2026-11-21); commit `c2bec4c5493d`
- **Langfuse** reference-only: Garage S3 (datalake) needs credentials; not read: object counts and sizes are unknown

### `cluster-nemo-gym-work`: nemo-gym-work volume (600 Gi)

Work volume for NeMo Gym and LoRA recipe runs: staged curated datasets, base checkpoints, run outputs. Contents not listed (no pod mounts it now).

- **Kind** other; **owner** platform; **nodes** cluster; **size** -
- **Path** cluster `k8s:nemo-gym/pvc/nemo-gym-work`
- **Format** local-path volume
- **Source** infra apps/nemo-gym
- **Langfuse** reference-only: run scratch, contents unknown

## Cluster volumes

Persistent volume claims (`kubectl get pvc -A`); sizes are the claims, not use.

| Namespace | Volume | Size | Class | Role |
|---|---|---:|---|---|
| agent-harness | `browser-state` | 100Mi | local-path | application state |
| agent-harness | `data-postgres-0` | 5Gi | local-path | application database or its dumps |
| arc-runners | `buildkitd-cache` | 60Gi | local-path | application state |
| arc-runners | `buildkitd-cache-v2` | 60Gi | local-path | application state |
| axis-learning-lab | `axis-postgres-dumps` | 2Gi | longhorn | application database or its dumps |
| axis-learning-lab | `axis-web-data` | 2Gi | local-path | application state |
| axis-learning-lab | `data-axis-db-0` | 5Gi | longhorn | application database or its dumps |
| axis-learning-lab | `data-axis-postgres-0` | 5Gi | local-path | application database or its dumps |
| axis-learning | `axis-postgres-dumps` | 5Gi | local-path | application database or its dumps |
| axis-learning | `axis-web-data` | 5Gi | local-path | application state |
| axis-learning | `data-axis-db-0` | 10Gi | longhorn | application database or its dumps |
| axis-learning | `data-axis-postgres-0` | 10Gi | local-path | application database or its dumps |
| datalake | `data-garage-0` | 50Gi | local-path | Garage S3 object storage (the lake's buckets) |
| datalake | `data-garage-1` | 50Gi | local-path | Garage S3 object storage (the lake's buckets) |
| datalake | `meta-garage-0` | 5Gi | local-path | Garage S3 object storage (the lake's buckets) |
| datalake | `meta-garage-1` | 5Gi | local-path | Garage S3 object storage (the lake's buckets) |
| datalake | `odds-state` | 5Gi | local-path | odds poller state |
| infra | `nats-js-nats-0` | 20Gi | local-path | NATS JetStream |
| infra | `nats-js-nats-1` | 20Gi | local-path | NATS JetStream |
| infra | `nats-js-nats-2` | 20Gi | local-path | NATS JetStream |
| infra | `registry-data` | 100Gi | local-path | container registry |
| langfuse | `data-langfuse-clickhouse-0` | 20Gi | longhorn | Langfuse ClickHouse / Redis / Postgres |
| langfuse | `langfuse-redis` | 1Gi | longhorn | Langfuse ClickHouse / Redis / Postgres |
| langfuse | `postgres-data-langfuse-postgresql-0` | 5Gi | longhorn | Langfuse ClickHouse / Redis / Postgres |
| llm | `video-ltx-data` | 50Gi | longhorn | LTX video model data |
| ml | `dagster-postgres-dumps` | 10Gi | local-path | application database or its dumps |
| ml | `data-dagster-postgresql-0` | 20Gi | local-path | application database or its dumps |
| ml | `producer-work` | 150Gi | local-path | Dagster producer scratch (lab/prod, per node) |
| ml | `producer-work-prod` | 150Gi | local-path | Dagster producer scratch (lab/prod, per node) |
| ml | `producer-work-prod-s2` | 150Gi | local-path | Dagster producer scratch (lab/prod, per node) |
| ml | `producer-work-s2` | 150Gi | local-path | Dagster producer scratch (lab/prod, per node) |
| ml | `tensorlens-ml-artifacts` | 500Gi | - | NFS from spark2 /srv/nfs/tensorlens/artifacts (same bytes as ~/quantmodel-data/tensorlens-ml) |
| ml | `tensorlens-ml-sources` | 500Gi | - | NFS from spark2 ~/quantmodel-data, read-only |
| ml | `tensorlens-ml-state` | 5Gi | longhorn | application state |
| nemo-gym | `nemo-gym-work` | 600Gi | local-path | NeMo Gym / LoRA run work volume |
| quantlay-lab | `data-quantlay-backend-db-0` | 20Gi | longhorn | application database or its dumps |
| quantlay-ops | `prometheus-tsdb` | 20Gi | local-path | application state |
| quantlay-ops | `quantlay-ops-state` | 2Gi | local-path | application state |
| quantlay | `data-quantlay-backend-db-0` | 20Gi | longhorn | application database or its dumps |
| shared-services | `audit-openbao-0` | 5Gi | local-path | OpenBao secrets storage (never read) |
| shared-services | `data-openbao-0` | 10Gi | local-path | OpenBao secrets storage (never read) |
| shared-services | `openbao-snapshots` | 5Gi | local-path | OpenBao secrets storage (never read) |

## Looked at and not a dataset

| Where | What |
|---|---|
| spark2 `~/quantmodel.wt` | 14 git worktrees of quantmodel (code, notebooks, a few png): 43,653 files, 1.3 GiB |
| spark2 `~/builds/trtllm-stateblock-quantlay-residency` | a TRT-LLM build tree (code, headers): 13,026 files, 216 MiB |
| spark2 `~/estate-dashboard, ~/axis (except data/guides), ~/agent-protocol, ~/infra (except apps/nemo-gym/base/datasets/catalog.json)` | application repos and their build output: code, Flutter builds, design media |
| spark2 `~/quantlay-workspaces` | live-reservoir-v1 workspace (dill, png, json): 186 MiB of app build state |
| spark2 `~/.vscode-server (copilot-chat transcripts), ~/.codex, ~/.claude, ~/.kimi, ~/.kimi-code, ~/.gemini, ~/.antigravity-server, ~/.cache (vllm, torch, flashinfer, uv, ...)` | tool caches and chat transcripts: skipped on purpose |
| spark1 `~/builds (everything except trtllm/artifacts)` | TRT-LLM and StateBlock source and build trees (stateblock-native-dev-image-v18-*, sb-dev-instance-spark1, trtllm/cpp, trtllm/build) |
| spark1 `~/quantlay-production/backend and repo.git` | 35 wheels (2.8 GiB) and a bare git repo |
| spark1 `~/nemoclaw (except core/router/eval, core/rag/test-corpus, model-training/datasets)` | nemoclaw code, docs and handoffs; model-training/nightly-trainer/tests/fixture_traces.jsonl is a 5-row test fixture |
| spark1 `~/pfbus, ~/daytrader-agent, ~/infra-fw, ~/quantlay-bootstrap, ~/quantlay-live-deployment-v1, ~/axis-learning-home-20261005T164311Z.tgz` | code, deployment scripts and a 1.8 MB home archive |
| spark3 `~/builds (everything except trtllm/artifacts and trtllm-trajectory-v1/artifacts)` | TRT-LLM source and build trees (cpp 12 GiB x2, tensorrt_llm, build wheels), StateBlock native dev images |
| spark3 `~/trt-offline-image, ~/.venv-hf, ~/.venvs, ~/quantlay-whisper, ~/qwen_state` | images, virtualenvs, a whisper install |

## Could not reach

- **Garage S3 buckets (bronze, silver/gold lab and prod, datasets-raw, datasets, axis-pictures)**: S3 needs credentials (kept in OpenBao); counted from platform/datalake/bootstrap.py only, no object listed.
- **the 56 datasets of the nemo-gym catalog: whether the dataset-fetch job ever filled datasets-raw**: the cronjob is suspended with no last-schedule time and no Job exists now; the bucket is unreadable.
- **Postgres databases (agent-harness, axis, quantlay, dagster, langfuse) and NATS JetStream streams**: application state, not read; volumes listed in docs/DATASETS.md.
- **contents of the nemo-gym-work (600 Gi), producer-work x4 (150 Gi each) and video-ltx-data (50 Gi) volumes**: no pod mounts them to read through; sizes are the claims, not use.
- **nyse_latent/protected/sealed_evidence**: sealed by the repo's own rules: counted by stat only, no file opened.

## Refreshing

Run the census again (`python scripts/dataset_scan.py census` and `peek` over ssh, read-only, niced), update the entries, and bump `catalog_version` in the JSON. `python scripts/datasets_catalog.py` rewrites this page; `python scripts/langfuse_datasets.py --dry-run` shows what would change in Langfuse. An import pins the sha256 of its source: when a source changes the script refuses it until the catalog and the dataset version are raised.
