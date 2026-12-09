# nemo-gym: RL and fine-tuning for the served models

Owner direction 2026-10-05: "a nemo environment for training rl and finetuning", "create under nemo-gym",
fine-tune Super as well, Nano Omni with NeMo Gym, "idk cadence yet but set it up in a way that supports that",
runs in a **night window on spark3**.

| Where | What |
|---|---|
| `platform/nemo-gym/` (Flux `platform`, prune off) | the namespace (privileged PSA: the HF hub by hostPath; no mesh), priority class `training-batch`, network policies, quota, the runs' volume `nemo-gym-work` (600Gi, spark3), the lake key from OpenBao |
| `apps/nemo-gym/` (Flux `nemo-gym`, prune on) | the runner (`run.sh`), one recipe per ConfigMap, one CronJob per recipe, all **suspended** |
| `prefetch.job.template.yaml` | owner-run: a bf16 base checkpoint into `/work/base/<name>` with its sha256 manifest |

**The image** is NeMo RL v0.7.0's arm64 build by digest (`nvcr.io/nvidia/nemo-rl@sha256:b0732799…`, 21 GB,
anonymous pull). It carries NeMo Gym, AutoModel (SFT/LoRA) and Megatron-Bridge; Ray runs inside the pod.

## Where a run sits on spark3

`default 0` (the weekly refit, every service) > `training-batch −10` > `llm-yields −100` (Super). A run moves
Super aside for its night and gives way to the refit and to everything else. It saves a checkpoint before the
window closes (`checkpoint_must_save_by`, 20 minutes early) and resumes from `/work/runs/<recipe>/<run>` the next
night. The same `RUN` name resumes; a new name starts afresh.

## Cadence (decided later)

- **Nightly**: set `suspend: false` on the recipe's CronJob (and its `schedule`), in a PR.
- **Once**: `kubectl -n nemo-gym create job --from=cronjob/<recipe> <recipe>-$(date +%s)`. It still keeps the window;
  `ALLOW_OUTSIDE_WINDOW=1` in the Job overrides that.
- **After an event** (for example after the weekly refit): a Dagster sensor in `ml` creates the Job. That needs a
  Role and RoleBinding here for `ml/dagster` (the pattern of `platform/quantlay-ops/11-operator-rbac.yaml`), added
  when that cadence is wanted.

## Recipes

| Recipe | What | Base |
|---|---|---|
| `gym-sanity` | NeMo RL's single-node NeMo Gym sanity tests: vLLM generation, the Gym environment, a rollout | small models from the hub |
| `lightning-lora-sft` | LoRA SFT of Lightning (the brain's fallback); a public stand-in set until Super's traces are in the lake | `lightning-30b-a3b-bf16` |
| `omni-vlm-lora-sft` | LoRA SFT of Nano Omni on images and text, the language model only; a public image set until the slip photos are in the lake | `omni-30b-a3b-bf16` |
| next: `lightning-distill-super`, `omni-gym-grpo`, `super-lora-sft-1node` | see the plan in the PR | |

**The 30B recipes train on NeMo RL's Megatron backend, not DTensor.** DTensor loads every policy in float32 for
its master weights, a frozen LoRA base included: about 130 GB for a 30B model, past the GB10. Megatron keeps the
frozen base in bf16 (about 66 GB) and float32 only for the adapters. The first run converts the HF checkpoint to
Megatron under `/work/cache/hf/nemo_rl` (about the size of the base again) and later runs reuse it.

**Super** fine-tunes as LoRA adapters only. Full RL on Super or Nano is NVIDIA's 20–32-node recipe, out of reach
here. The one-node route keeps the NVFP4 base frozen (about 93 GB, merge-then-serve); the two-node route
(spark2+spark3, FP8 base, expert parallel) is the fallback.

## Datasets

Training data lives in the data lake, apart from the apps' data, in two buckets (platform/datalake):

| Bucket | Holds | Written by |
|---|---|---|
| `datasets-raw` | each dataset exactly as published, `<name>/<revision>/…` plus `SOURCE.json` (repo, revision, licence, use, sha256 per file) | the `dataset-fetch` job (key `dataset-fetch`: this bucket only) |
| `datasets` | curated training versions, `<name>/<version>/{train,val,test}.jsonl` plus `manifest.json` (`files: {name: {sha256, bytes}}`, `use`, the raw source), never rewritten | a prep step (key `nemo-gym`) |

- **The catalog** (`apps/nemo-gym/base/datasets/catalog.json`): every dataset at a pinned revision, with its licence and its `use`:
  - `train`: curate it into training versions;
  - `rl`: prompts with verifiable answers, for a NeMo Gym environment (RL from verifiable reward);
  - `replay`: mix a slice into a LoRA run so the model keeps its general behaviour;
  - `eval`: held out, never trained on;
  - `hold`: no licence declared; kept, not used.
- **Adding one** is a PR to the catalog, then `kubectl -n nemo-gym create job --from=cronjob/dataset-fetch dataset-fetch-$(date +%s)`. It fetches what the lake lacks.
- **A run** names its curated versions in its recipe, `DATA="name@version …"` in `recipe.env`. The runner stages them onto the work volume (`$DATA_DIR/<name>/<version>/`, each file checked against its manifest) and records them in the run's manifest. The recipe's `config.yaml` points NeMo RL at those paths, so a run trains from local disk, never from S3.
- **Rules:**
  - Data the owner owns or is licensed to use, public data, or synthetic data only; never users' data (the house rule).
  - A share-alike licence (CC-BY-SA) travels with what is made from it.
  - A benchmark is `eval` only.
- **Space:** Garage gives each node 500G. Adapters belong in the lake (`gold-prod/models/`); a merged 30B checkpoint (about 60 GB) belongs on the work volume.

## Owner steps after merge

1. `platform/shared-services/bootstrap.sh`: re-run it. That adds role `nemo-gym` and policies `platform-nemo-gym-{read,write}`.
2. `platform/datalake/bootstrap.py`: re-run it. It mints the keys `nemo-gym` (`[internal]`) and
   `dataset-fetch` (`[internal]`), creates `datasets-raw` and `datasets`, and raises Garage's
   layout to 500G per node.
3. Prefetch a recipe's base before its first run (`prefetch.job.template.yaml`, the header has the command):
   `lightning-30b-a3b-bf16` for Lightning, `omni-30b-a3b-bf16` for Omni.
