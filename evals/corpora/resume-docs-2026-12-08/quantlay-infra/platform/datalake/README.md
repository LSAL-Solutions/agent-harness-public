# datalake — the shared data lake (Garage S3)

Owner direction 2026-10-02 (relayed by the app session): one namespace that is the home for data, raw
and curated, read by ml, lab and prod; it replaces the planned quantlay-sources. Rulings from the same
exchange: the single odds poller moves into the cluster with one credit budget, the host pipeline reads
its catalogs from here until it retires, and every host producer retires as soon as its cluster slice works.

## Store

Garage v2.4.1 (dxflrs/garage, AGPL-3.0, run unmodified; MinIO's repository was archived 2026-04-24),
two nodes — `garage-0`/`garage-1`, one on spark1 and one on spark3, each its own zone — replication
factor 2 in consistent mode: every object is on both disks; **reads need one node, writes need both**,
so while either node is down reads keep working and writes fail until it returns (clients retry).
Metadata in LMDB (5 Gi per node, snapshots every 6 h); data on local-path. Garage's layout gives each node 500G
(`CAPACITY` in bootstrap.py, reconciled on every run). local-path does not enforce a volume's size, so the data
PVC's 50 Gi is only its label: the real bound is the node's disk (about 2 TiB free on spark1 and spark3).

Endpoints (S3, path-style, region `garage`):

| Who | Endpoint |
|---|---|
| in the cluster | `http://[internal]` (port 80) |
| local development and the host pipeline (LAN) | `http://[internal]` or `http://[internal]` (NodePort `s3-lan`, client IP kept): `dev-reader` (read-only: bronze, silver-lab, gold-lab → `~/.env/datalake-dev.env`) and, until it retires, `host-transitional` |
| console + Prometheus | `http://[internal]` (admin API v2, `/metrics`) |

## Buckets, keys, grants

| Bucket | Holds | Written by | Read by |
|---|---|---|---|
| `bronze` | raw source drops (`odds/2026/W<week>/…`, nflverse snapshots, …) | `sources-poller`, `ml-pipeline` | `ml-lab`, `ml-prod`, `host-transitional`, `console-reader` |
| `silver-lab` / `gold-lab` | curated, lab | `ml-lab` | `console-reader` |
| `silver-prod` / `gold-prod` | curated, prod | `ml-prod`; `nemo-gym` (gold-prod `models/`: trained adapters) | `console-reader`; `nemo-gym` (silver, as training data) |
| `datasets-raw` | training datasets exactly as published: `<name>/<revision>/…` plus `SOURCE.json` (repo, revision, licence, use, sha256 per file), written last | `dataset-fetch` (nemo-gym's fetch job) | `nemo-gym`, `console-reader` |
| `datasets` | curated training versions: `<name>/<version>/{train,val,test}.jsonl` plus `manifest.json`, never rewritten | `nemo-gym` | `nemo-gym`, `console-reader` |
| `langfuse` | self-hosted Langfuse's raw trace events (`events/`) and media (`media/`): the harness's prompts and tool outputs | `langfuse` (platform/langfuse) | `langfuse`; never `console-reader` (`NOT_FOR_THE_CONSOLE`) |

Garage grants per bucket (not per prefix), so lab and prod curated data are separate buckets — a lab run
can never write prod's — and `host-transitional` reads all of `bronze`, not only `odds/`.
`console-reader` reads every bucket but those in `NOT_FOR_THE_CONSOLE` (`bootstrap.py`).

Keys live in OpenBao and reach workloads through ExternalSecrets:
`[internal]` → Secret `s3-sources-poller` (datalake) ·
`[internal]` / `s3-prod` → Secrets `s3-lab` / `s3-prod` (ml) ·
`[internal]` → `~/.env/datalake-dev.env` on spark2 (mode 600) ·
`[internal]` + `[internal]` (scoped admin token:
ListBuckets, GetBucketInfo, GetClusterHealth, GetClusterStatus) → quantlay-ops ·
`[internal]` → `~/.env/datalake-host.env` on spark2 (mode 600) ·
`[internal]` → Secret `langfuse-s3` (langfuse; role `langfuse` reads that tree and nothing else in platform/ops).
Each object carries `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_REGION`, `S3_ENDPOINT` and the bucket names.
The odds API key: `[internal]` (`ODDS_API_KEY`, the owner writes it) → Secret `odds-api`.

## Operating it

- `python3 platform/datalake/bootstrap.py` — idempotent: peering, layout (zones = node names), buckets,
  keys, grants, OpenBao copies, the console's admin token. Add a bucket or key there and re-run.
- `kubectl -n datalake exec garage-0 -- /garage status` · `… bucket list` · `… bucket info bronze` · `… key list`.
- A new garage.toml: edit `30-garage.yaml` and bump `quantlay.world/config-rev` to roll the nodes.
- Pollers: label `app.kubernetes.io/component: source-poller` (the network policy allows them the internet
  on 443 and the lake); the odds poller pins `nodeSelector kubernetes.io/hostname: spark1` (PVC `odds-state`).
