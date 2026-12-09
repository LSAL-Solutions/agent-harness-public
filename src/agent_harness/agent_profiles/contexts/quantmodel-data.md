# Quantmodel data plane context

The supplied root is `/home/leoc619/quantmodel-data`. It is not a Git checkout and is not a separate customer application. Its scientific contents stay under their existing owners.

| Area | Interpretation |
| --- | --- |
| `raw/`, `live_sources/`, `source_snapshots/` | Source observations and captures; authority comes from provider identity and receipts. |
| `canonical/nfl/` | Admitted canonical scientific products with their applicable contracts. |
| `derived/` | Transformations and consumer views, traced to their admitted parents. |
| `experiments/`, `models/`, `reproduction/` | Experiment outputs, model state and reproducibility material; keep status explicit. |
| `runtime/`, `staging/`, `cache/` | Runtime or temporary artifacts; location alone cannot confer canonical authority. |
| `closeout/` | Existing durable closeout material. |

Read a relevant manifest and receipt before inferring the schema or contract of any of these paths. This inventory reflects directory structure, not an admission audit of all contents.

## Information needed

Provider/asset id, schema and version; publication, acquisition and as-of times; manifest/content digests; transformation commit; parent artifacts; correction policy; admission status; consumer/run ids and the exact requested repair. Model checkpoints and tensor bytes remain external.

## Useful workflows and connections

Catalog discovery, lineage tracing, clock/correction checks, bounded row/schema inspection, reproduction planning and admission repair proposals. Use scoped catalog and file readers; route execution or canonical writes to Quantmodel's admitted tooling. Index receipts for retrieval instead of embedding datasets in a prompt. Never create agent configuration under `raw/` or `canonical/`.
