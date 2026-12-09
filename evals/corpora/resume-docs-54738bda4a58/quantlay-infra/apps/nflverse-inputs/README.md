# NFLverse input-only locations

These overlays replace the legacy forecasting locations in the prepared cluster roots and Dagster workspace. Apply them through the phased handoff in [CUTOVER.md](CUTOVER.md); a Git diff is not evidence of live activation. They preserve raw source ingestion using the exact existing lab/prod image digests and require no new ingestion image.

Each location exports the existing `nflverse_ingest` job, ten external release assets, `nflverse_snapshot`, and its release-version check. The new schedule has the same five UTC cron expressions as the existing implementation, but starts **STOPPED** to avoid duplicate acquisitions during handoff. No forecast, week-cutover or live-model job/sensor is registered. The reused snapshot asset still reports `cutover_due` as metadata; without the omitted cutover sensor, that does not launch a model rebuild.

The code location loads `/opt/nflverse-inputs/inputs.py` from an immutable, versioned ConfigMap. Launched Dagster runs must mount that same file because their saved code origin refers to it. The overlays therefore name their environment-specific ConfigMap explicitly inside `DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT`; kustomize does not rewrite references inside that JSON string. Any definitions change requires a new `vN` ConfigMap name in the base volume **and both run contexts**.

| Environment | Code location / Service | Existing claim used only by runs |
| --- | --- | --- |
| Lab | `ml/nflverse-inputs-lab:3030` | `producer-work-s2` |
| Production | `ml/nflverse-inputs-prod:3030` | `producer-work-prod-s2` |

Code pods and runs require Spark1 or Spark2. The retained local claims additionally constrain their runs to Spark2. Code pods have no producer volume or service-account token. Runs retain only the raw-data and output-state subpaths needed by ingestion; no site checkout, profile mount, S3 credentials or reports-database writer credentials are added. The existing Dagster network policies select these code-location labels and run IDs. The existing ingestion job's resource tags and `pool=ingest` queue limit remain authoritative.

Validate locally without contacting the Kubernetes API:

```sh
python3 apps/nflverse-inputs/test/check.py
```

The checker requires Python with PyYAML and `kubectl kustomize`. It checks rendered resources and the embedded definitions syntax/registration. This is static validation, not proof that a newly launched pod or ingest has completed. See [CUTOVER.md](CUTOVER.md) for the separate activation sequence and retirement boundary.

Raw acquisitions remain distinct from publishing predictions. The legacy forecast sealer's two-minute CronJobs are to be removed; there is no replacement forecast polling schedule. Book catalogs must reach the reports database from source-acquisition completion, and TensorLens predictions from successful prediction/pipeline completion. This staged location neither publishes those database rows nor silently refreshes a frozen TensorLens input snapshot.
