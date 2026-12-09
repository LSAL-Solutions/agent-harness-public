# apps/quantlay-pipeline — the producer pipeline

One Dagster code location in `ml` for lab and prod (quantlay `backend/src/quantlay/pipeline`, the `pipeline` image). It
puts the league and the markets into each env's backend database in a chain started by that env's nflverse ingest, so
the books are read for data the store already holds. It replaced the shared odds poller (`apps/sources`, the books read
once for both envs: the owner's 2026-10-14 "one key, one poll", kept) and the reference worker's reloads.

```
nflverse_snapshot ─▶ <env>/league ─▶ odds_reads ─▶ <env>/markets
(quantmodel, per env)  the snapshot's    every event in     the stored reads applied;
                       games, players,   full, once for     a blocking check per step
                       rosters, ESPN     both envs (lake)
```

| Piece | Where |
|---|---|
| the code location: Service + Deployment, image by digest, `DAGSTER_CURRENT_IMAGE` follows it | `base/code-location.yaml`, `overlays/shared` |
| its place in the Dagster workspace; the `chain` pool (one run at a time) | `platform/ml/40-dagster.yaml` |
| runs' secrets: `pipeline-db-writer-<env>`, `pipeline-sources`, `pipeline-lake` | `platform/ml/26-pipeline-secrets.yaml` |
| runs' network: the env's backend database for pods labelled `pipeline-db-publisher`; the location's HTTPS | `platform/ml/27-pipeline-network.yaml`, `apps/quantlay-backend/base/networkpolicies.yaml` |
| the Flux Kustomization `quantlay-pipeline` | `platform/flux/gotk-sync.yaml` |

**Jobs.** `chain_lab` and `chain_prod` (the sensor `chain_when_nflverse_changes` starts each for its env's newest snapshot;
the run key is job + snapshot), `refresh_lab` and `refresh_prod` (`refresh_when_due`: the schedule's checkpoint, hourly and
probe reads, once a chain has applied the books to the env and while none is waiting or running for it: chains follow the data, refreshes the clock). Each run mounts its env's producer volume read-only
(`producer-work-s2` / `producer-work-prod-s2`) and holds its env's two logins only.

**Secrets (owner-run, once).**

| Secret | From | Made by |
|---|---|---|
| `pipeline-db-writer-<env>` | `[internal]` (the backend's `reference_worker` and `odds_worker` passwords) | `apps/quantlay-backend/credentials.sh` |
| `pipeline-sources` | `[internal]` `ODDS_API_KEY` (the shared poller's key) | the owner, already there |
| `pipeline-lake` | `[internal]` (a bronze read/write key) | `platform/datalake/bootstrap.py` (`ml-pipeline`) |

The policy `platform-ml-read` (`platform/shared-services/policies`) gains the three exact paths; the owner applies it as for
the others.

**Image.** `[internal]/quantlay/pipeline`, built by quantlay's `backend.yml` (target `pipeline`). Its digest is
bumped here by pull request until quantlay's CI proposes it.
