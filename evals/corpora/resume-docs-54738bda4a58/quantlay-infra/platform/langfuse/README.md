# langfuse — self-hosted Langfuse for the agent harness's evals

Owner decision 2026-12-07: self-host [Langfuse](https://langfuse.com) (open source, MIT, v4) for the harness's evals:
datasets and experiments, LLM-as-judge and code evaluators on production traces, annotation queues, scores. It runs
beside LangSmith (whose cloud plan has lapsed), not in place of it yet. The agent server sends traces to it in a separate
change; this directory only stands the service up.

## What runs

Chart `langfuse/langfuse-k8s` **2.3.3** (Langfuse **4.94.0**) as a Flux HelmRelease, plus one plain StatefulSet.
Everything is pinned by the multi-arch index digest of its tag, and every digest lists `linux/arm64` (`IMAGES.md`).
Namespace `langfuse`, no mesh, pods on spark1 or spark3 only (where Longhorn keeps its copies and Garage runs).

| Component | Image | Volume | Requests (cpu / mem) | Limit (mem) |
|---|---|---|---|---|
| `langfuse-web` (UI, API, ingestion) | `langfuse/langfuse:4.94.0` | none | 200m / 512Mi | 2Gi |
| `langfuse-worker` (queues, evaluators, ClickHouse writes) | `langfuse/langfuse-worker:4.94.0` | none | 200m / 512Mi | 2Gi |
| `langfuse-clickhouse` (traces, observations, scores) | `clickhouse/clickhouse-server:26.8.36.3` | 20Gi Longhorn, 1Gi scratch for logs | 250m / 1Gi | 3Gi (the server holds itself to 75% of it) |
| `langfuse-postgresql` (the chart's sub-chart) | `[internal]/postgres:17` (the cluster's mirror) | 5Gi Longhorn | 100m / 256Mi (init 10m / 32Mi) | 1Gi (init 128Mi) |
| `langfuse-redis` (Valkey, the chart's sub-chart) | `valkey/valkey:8.0.13` | 1Gi Longhorn | 50m / 128Mi (init 10m / 32Mi) | 768Mi (`maxmemory 512mb`, `noeviction`) |

Steady state: 0.8 CPU and about 2.4 GiB requested, **8.75 GiB of memory limits** (these are DGX Sparks: unified memory,
and a node that runs out resets), 26 Gi of volumes (52 Gi raw: Longhorn keeps two copies). No CPU limits, as elsewhere in
the repo. A `ResourceQuota` (`00-namespace.yaml`: limits 12Gi, requests 5Gi, 12 pods, 40Gi of claims) leaves room for a
rolling web or worker and refuses any container without a memory limit.

Three choices differ from the chart's defaults:

- **ClickHouse is not the chart's.** Chart v2's ClickHouse is the ClickHouse operator's `ClickHouseCluster` +
  `KeeperCluster`, which needs the operator and cert-manager installed first (neither is in this cluster) and three Keeper
  pods beside the server. This repo made the same call for Postgres (`ml/30-postgres.yaml`): one small database does not
  earn an operator. `30-clickhouse.yaml` is a single node, no Keeper, no replication; the chart points at it
  (`clickhouse.deploy: false`, `cluster.enabled: false`, so migrations run unclustered). 26.8.36.3 is the tag the chart
  pins for Langfuse v4 (v4 needs 25.12 or later).
- **S3 is Garage, not the chart's SeaweedFS** (MinIO is archived). Bucket `langfuse`, key `langfuse` (read/write on that
  bucket only), endpoint `http://[internal]`, path style, region `garage`, prefixes `events/` and
  `media/`. The console's reader is kept off the bucket: it holds raw trace content.
- **Postgres is 17**, the cluster's already-mirrored arm64 image, not the chart's default 18.

Also set: `TELEMETRY_ENABLED=false`, sign-up off (the owner's account is made at the first start); every pod runs
non-root (uid 1001 web and worker, 999 Postgres, 1000 Valkey, 101 ClickHouse) with no privilege escalation and no
capabilities, and the chart's service-account tokens are not mounted.
Images are public (Docker Hub), pulled by digest like the agent-harness's MCP images: no mirror step. Postgres comes from
`[internal]` as it does for ml and agent-harness.

## Files

| File | What |
|---|---|
| `00-namespace.yaml` | the namespace and its memory budget |
| `10-networkpolicies.yaml` | default deny; the rules below |
| `20-secrets.yaml` | OpenBao consumer (ServiceAccount, SecretStore, role `langfuse`) and one ExternalSecret per Secret |
| `25-agent-harness-keys.yaml` | `agent-server-langfuse` in agent-harness: the project's two API keys |
| `30-clickhouse.yaml` | ClickHouse: config, Service, StatefulSet |
| `40-langfuse.yaml` | HelmRepository + HelmRelease (every value; no secret in it) |
| `credentials.sh` | makes every secret in OpenBao (below) |
| `IMAGES.md` | every image, its pin, its arm64 check, how to bump one |

Outside this directory: `shared-services/policies/langfuse-read.hcl` and the role line in `shared-services/bootstrap.sh`;
one exact path in `shared-services/policies/agent-harness-read.hcl`; the bucket, key and network rule in `datalake/`
(`bootstrap.py`, `10-networkpolicies.yaml`); one egress rule for the tunnel connectors in `quantlay-ops/27-cloudflared.yaml`.

## Network

Default deny, then (`10-networkpolicies.yaml`):

- **in:** the `agent-harness` namespace (the agent server, any eval runner there) and the Cloudflare tunnel's connectors in
  quantlay-ops, to web `:3000`; web and worker to Postgres `:5432`, Valkey `:6379`, ClickHouse `:8123` and `:9000`;
  kubelet probes from the nodes' cni0.
- **out:** web and worker to those three stores, Garage `:3900` (the datalake side admits only Langfuse's pods),
  `160.79.104.0/23` on 443, GitHub's API on 443 (below), and the llm namespace's Super `:8602` and embeddings `:8604`;
  kube-dns for everything. Nothing else: no LAN, no kube API, no other namespace than datalake and llm.
- **`api.anthropic.com`:** the LLM-as-judge evaluators run in the worker and the playground in web (the owner's models are
  Claude now). A NetworkPolicy can't name a host, so the rule is Anthropic's published inbound range, `160.79.104.0/23`
  (<https://platform.claude.com/docs/en/api/ip-addresses>: "will not change without notice"; `api.anthropic.com` resolved
  to 160.79.104.10 on 2026-12-07). If a judge run ever fails on a connect timeout, check that page first. The wider rule
  other namespaces here use is the fallback: `0.0.0.0/0` except 10/8, 172.16/12 and 192.168/16, port 443.
- **`api.github.com`:** an alert's automation sends a GitHub repository dispatch (the worker; web for a test send) that
  opens or updates an issue in `LSAL-Solutions/agent-harness` (`.github/workflows/langfuse-alert.yml` there). The rule is
  the "api" list of <https://api.github.com/meta>, IPv4 only, fetched 2026-12-08 (24 blocks: four /20-/22 ranges and
  twenty /32 addresses). GitHub changes it without notice: if a dispatch fails on a connect timeout, refresh the list
  (`curl -s https://api.github.com/meta | jq -r '.api[] | select(contains(":") | not)'`) and compare it with the rule.
- **The llm namespace (Topics):** Langfuse's Topics summarize traces and embed the summaries with the local arms, through
  two project LLM connections (`local-super`: `http://[internal]/v1`, `nemotron-3-super`; `local-embed`:
  `http://[internal]/v1`, `nemotron-3-embed-1b`; made by the agent-harness's `scripts/langfuse_ui.py`,
  no cost). Two rules let web and worker reach those pods, and `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST`
  (`40-langfuse.yaml`, both Deployments) exempts exactly those two hostnames from Langfuse's SSRF guard, which refuses
  `*.internal` names and private addresses. Do not use `LANGFUSE_LLM_CONNECTION_ALLOWED_HOSTS` for this: it turns the
  list into the only hosts Langfuse may call, Anthropic's included. The embedding model's card wants `query: ` and
  `passage: ` prefixes on its text; Topics sends the summaries as plain text and Langfuse has no setting to add them, so the
  vectors are made without the prefixes (noted for a later look at how well the topics separate).
- The agent server has no egress policy (its NetworkPolicy is ingress-only), so nothing in agent-harness needs a rule to
  reach Langfuse. The harness's sandboxes keep their own default-deny egress and can't.

## Secrets: all from OpenBao, none in git

Role `langfuse` (ServiceAccount `secrets-reader` in the namespace) has policy `langfuse-read`:
`[internal]` and nothing else in `platform/ops`. Values are made at random by `credentials.sh` and
go from the process to OpenBao on stdin; nothing is printed, typed or kept in a file.

| OpenBao object (`kv/…`) | Fields | Becomes |
|---|---|---|
| `platform/ops/langfuse/app` | `NEXTAUTH_SECRET`, `SALT`, `ENCRYPTION_KEY` (64 hex) | Secret `langfuse-keys` |
| `platform/ops/langfuse/init` | `LANGFUSE_INIT_ORG_ID` (`quantlay`), `_ORG_NAME` (`Quantlay`), `_PROJECT_ID` and `_PROJECT_NAME` (`agent-harness`), `_PROJECT_PUBLIC_KEY` (`pk-lf-…`), `_PROJECT_SECRET_KEY` (`sk-lf-…`), `_USER_EMAIL`, `_USER_NAME`, `_USER_PASSWORD` | Secret `langfuse-init` (web only) |
| `platform/ops/langfuse/postgres` | `admin_password`, `password` | Secret `langfuse-postgresql-auth` |
| `platform/ops/langfuse/clickhouse` | `password` | Secret `langfuse-clickhouse-auth` |
| `platform/ops/langfuse/redis` | `password` | Secret `langfuse-redis-auth` (key `default`: the Valkey ACL user) |
| `platform/ops/langfuse/s3` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_*` (written by `datalake/bootstrap.py`) | Secret `langfuse-s3` |
| `platform/ops/langfuse/agent-harness` | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (a copy of the project's keys) | Secret `agent-server-langfuse` in **agent-harness** |

The agent-harness namespace reads only the last object, by exact path (`agent-harness-read.hcl`): never the owner's
password, never a store's. **Losing `SALT` or `ENCRYPTION_KEY` is unrecoverable** (hashed API keys; the LLM key you add in
the UI is encrypted with the latter): `credentials.sh` never replaces an existing object, and the OpenBao Raft snapshots
(`shared-services/40-snapshots.yaml`) are what protect them.

## First run, in order

You (the owner), on the machine that runs the other credential scripts (the root token in `~/.env/openbao-init.json`,
`sudo -n k3s kubectl`), from a checkout of this branch or of main after the merge. Steps 1 and 2 come before the merge so
the pods find their Secrets when they first start. Each step can be rerun.

1. **Secrets and the Garage bucket and key:**
   `platform/langfuse/credentials.sh all YOUR_EMAIL "Your Name"`.
   This runs `platform/datalake/bootstrap.py` (bucket `langfuse`, key `langfuse`, its grant, and
   `[internal]`), makes `app`, the three store passwords, `init` (your first login is `YOUR_EMAIL` with a
   random password) and the agent-harness copy of the project keys. It prints "made" / "kept" lines, no values.
   Read your first password later in the OpenBao UI (`owner`): `[internal]`, field
   `LANGFUSE_INIT_USER_PASSWORD`. The org and project names above are defaults; to change them, set
   `LANGFUSE_INIT_ORG_ID` / `_ORG_NAME` / `_PROJECT_ID` / `_PROJECT_NAME` in the environment of this one run.
2. **The OpenBao policy and role:** `platform/shared-services/bootstrap.sh` (the full run). It writes the new policy
   `langfuse-read`, rewrites `agent-harness-read` (one new exact path) and creates the role `langfuse`; it is idempotent
   and needs the same `openbao-init.json`. `bootstrap.sh policy NAME` is not enough: it writes only one policy, never a role.
3. **Merge.** Flux's `platform` Kustomization applies within its 10 minutes (`flux reconcile kustomization platform
   --with-source` to hurry). Watch it come up:
   ```sh
   kubectl -n langfuse get externalsecret                  # all SecretSynced / Ready
   kubectl -n agent-harness get externalsecret agent-server-langfuse
   kubectl -n langfuse get helmrelease,pods,pvc            # Postgres, Valkey, ClickHouse, then web and worker
   kubectl -n langfuse logs deploy/langfuse-web            # the first start runs the Postgres and ClickHouse migrations (minutes)
   ```
   The first pull takes the four Docker Hub images. Once web is Ready, `kubectl -n langfuse port-forward svc/langfuse-web 3000:3000`
   and `curl -s localhost:3000/api/public/health` answer `{"status":"OK",…}`.
4. **The UI hostname `langfuse.ctechgrp.com`** (the pattern of `ml.quantlay.world`: the platform tunnel's connectors in
   quantlay-ops, behind Cloudflare Access, owner only; one tunnel for the platform's tools, owner 2026-12-07). Created in
   Cloudflare, not in git: `CF_TOKEN=<token> platform/langfuse/cloudflare.sh` does the three steps below in that order,
   skipping what exists. **Access first, then the route**, so the sign-in page is never reachable without it:
   1. Zero Trust → Access → Applications → Add → Self-hosted. Name `Langfuse`; domain `langfuse.ctechgrp.com`; attach the
      owner-only Allow policy `estate.quantlay.world` uses (your email); no Bypass and no service token on this one (the
      public trace pages get their own path-scoped application, step 4 below). Save.
   2. Zero Trust → Networks → Tunnels → `quantlay-platform` (id `6c1e4f9b…`, the one the quantlay-ops connectors run) → Public
      hostname → Add: subdomain `langfuse`, domain `ctechgrp.com`, service type HTTP, URL
      `[internal]`. Put it above the catch-all 404. Cloudflare creates the proxied DNS
      CNAME `langfuse.ctechgrp.com` → `<tunnel id>.cfargotunnel.com` with it.
   3. Check: `curl -sI https://langfuse.ctechgrp.com` answers a redirect to your Access team's login; after signing in you
      get Langfuse's own login, where `YOUR_EMAIL` and the password from step 1 work. (The Langfuse login is the second
      gate; sign-up is off.) If you pick another hostname, change `langfuse.nextauth.url` in `40-langfuse.yaml` to match.
   4. **Public traces** (owner 2026-12-08): `CF_TOKEN=<token with Access: Apps and Policies edit> platform/langfuse/public-traces.sh`
      adds a second Access application, `Langfuse public traces`, with a Bypass policy on only what a public trace's page
      needs. That is `/project/agent-harness/traces/*`, `/_next/*`, `/api/trpc/*`, `/api/auth/session` and four icons. Langfuse
      itself answers a public trace's data and refuses every other tRPC call without its own sign-in. Everything else stays
      owner-only: the sign-in page and its endpoints, `/api/public/*` and the rest of the UI. A trace is public only when its
      run says so: a visitor's own Ask answer (`APS_LANGFUSE_PUBLIC_AGENTS`), or a dev eval run pushed with
      agent-harness `langfuse_push.py --public`. Held-out runs never are. `public-traces.sh --remove` takes the bypass away.
      The bypass also covers `/project/agent-harness/sessions/*`: a session page opens only when Langfuse marks the session
      public, otherwise its data calls get a 401.
   5. **Public eval sessions** (owner 2026-12-08, "limit what they read by session id"): `langfuse_push.py --public` puts all
      of a dev eval run's questions in one session, `eval-<split>-<dataset>-<version>-<arm>-<revision>-<utc stamp>`.
      Langfuse can make a session public only from its UI, so `platform/langfuse/public-sessions.sh <id> [...]` sets
      `trace_sessions.public` in Langfuse's Postgres (kubectl exec). It sets this only for ids that start with `eval-`, never
      for `eval-heldout-*`, and only in project `agent-harness`. A visitor's conversation is a session with a UUID id, which
      this script can't name. `--remove <id>` makes a session private again; `--list` shows the public ones.
5. **Add the judge's model key:** Project `agent-harness` → Settings → LLM Connections → Add → Anthropic, with the
   API key you type there (stored encrypted in Postgres; it never touches git or OpenBao). Evaluators, the playground and
   experiments from the UI use it.

## How the agent server connects

In-cluster, plain HTTP, no Cloudflare: **`http://[internal]`**. The project is
`agent-harness`; its public and secret key are the Secret `agent-server-langfuse` in the agent-harness namespace
(`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`), already projected by `25-agent-harness-keys.yaml`. The Python and JS SDKs
read `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (`LANGFUSE_HOST` on older SDKs); OpenTelemetry
exporters send to `<base url>/api/public/otel`. Python SDK v5 and JS/TS SDK v6 need Langfuse 4.59 or later: 4.94.0 is fine.

Not done here, on purpose (another change wires the server): `secretRef: agent-server-langfuse` (optional) in the agent
server's `envFrom`, and the base URL in its settings. Nothing in agent-harness needs a network rule.

## Backups: what is stateful

Nothing is backed up automatically yet. Longhorn keeps two copies of each volume on two nodes (a node can be lost; a
deleted claim, a bad migration or a bad upgrade can not be undone: the StorageClass keeps the volume after a claim is
deleted, `Retain`, but nothing restores it for you).

| State | Holds | Where | If it is lost |
|---|---|---|---|
| Postgres | orgs, projects, users, hashed API keys, prompts, datasets, evaluator and annotation-queue configuration, the encrypted LLM connections | 5Gi Longhorn | the setup is gone: **back this up** |
| ClickHouse | traces, observations, scores (the data the evals read), and on v4 more of the experiment data | 20Gi Longhorn | the history is gone |
| Garage bucket `langfuse` | raw ingestion events (`events/`), media (`media/`) | Garage, two copies | events are Langfuse's retry and replay source; no bulk restore of ClickHouse from them is documented |
| Valkey | the job queue and caches | 1Gi Longhorn | only jobs in flight are dropped |
| OpenBao | `SALT`, `ENCRYPTION_KEY`, every password | its Raft snapshots (daily) | `SALT` / `ENCRYPTION_KEY` lost = API keys and stored LLM keys unusable |

A Postgres dump by hand now:
`kubectl -n langfuse exec sts/langfuse-postgresql -- sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h localhost -U postgres -Fc langfuse' > langfuse-$(date +%F).dump`.
The owner's next step (the Longhorn README lists it too) is a backup target on Garage with recurring volume backups for the
Postgres and ClickHouse volumes; a dump CronJob like `ml/31-postgres-dump.yaml` is the other. Two things to schedule with
that: a lifecycle expiration (30 days is Langfuse's own) on the bucket's `events/` prefix, which Garage's CLI can't set
(its S3 API takes expiration rules; check the installed version), with a matching `ALTER TABLE blob_storage_file_log MODIFY TTL created_at + INTERVAL 30 DAY DELETE`
in ClickHouse, or the bucket grows with every trace.

## Upgrading

- **A Langfuse release inside v4** (patch or minor; migrations run by themselves at start): pick the tag, read its
  index digest and confirm `linux/arm64` (`IMAGES.md` has the commands), and change `langfuse.web.image.tag` and
  `langfuse.worker.image.tag` in `40-langfuse.yaml` together. Merge; Flux rolls web and worker.
- **The chart:** change `version` in the HelmRelease. Pull the new chart (`helm pull langfuse/langfuse --version X --untar`),
  diff its `values.yaml` against the old one's for renamed keys, render it with this file's `spec.values` (`helm template`),
  and move ClickHouse to the tag the new chart pins (`clickhouse.cluster.image.tag`) when Langfuse's minimum ClickHouse
  version moved (<https://langfuse.com/self-hosting/deployment/infrastructure/clickhouse#supported-versions>). A major chart
  version has its own upgrade guide.
- **A Langfuse major (v5):** follow Langfuse's migration guide first; ClickHouse and the SDKs have minimums of their own.
- **The stores:** Valkey and ClickHouse by their tag in `40-langfuse.yaml` / `30-clickhouse.yaml` (bump the
  `config-revision` annotation in the latter with any ConfigMap change); Postgres's major only with a dump and restore.
- **Rotating a secret:** delete its OpenBao object, rerun `credentials.sh`, wait for the ExternalSecret (or annotate it
  `force-sync`), then `kubectl -n langfuse rollout restart deploy/langfuse-web deploy/langfuse-worker`. A database's own
  password also needs `ALTER USER` inside it, and a new `SALT` or `ENCRYPTION_KEY` invalidates what they protected.

## Known limits

- **Media and exports can't be opened from a browser.** Presigned URLs name the in-cluster Garage endpoint
  (`[internal]`); the SDK clients in the cluster use them fine, the owner's browser can't. Batch export is
  off for that reason (`LANGFUSE_S3_BATCH_EXPORT_ENABLED=false`). A browser-reachable Garage endpoint and
  `LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT` / `LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT` would fix both.
- **Initialization runs once.** The `LANGFUSE_INIT_*` values create the org, project, keys and your login only if they
  don't exist; changing them later changes nothing for what exists.
- **One replica of everything**, as the load calls for. A node loss is a restart on the other node with the same volumes.
- **Never exercised on the cluster.** It was written and checked offline (`kustomize build`, kubeconform and `ci/validate.py`
  as `validate.yml` runs them, `helm template` and lint of the chart with these values, every image's arm64 entry); nothing
  was applied. The first start is the first test of ClickHouse starting as uid 101 on a Longhorn volume, of Garage taking
  Langfuse's S3 calls, of the Valkey ACL secret, and of the Anthropic range.
