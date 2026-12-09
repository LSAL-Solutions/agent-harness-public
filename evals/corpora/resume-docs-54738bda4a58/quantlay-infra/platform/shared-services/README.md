# shared-services — the estate's secrets manager

Owner direction 2026-10-01: "create a ns shared services, add a secret management thing in there
that allows policy per object/group etc … mimic like KV or Secrets Manager from AWS".

**What it is.** [OpenBao](https://openbao.org) (the open-licence fork of HashiCorp Vault, same
API and CLI) with a KV v2 engine: every secret is a versioned object at a path, every policy is a
set of path rules (per object or per tree), humans sit in identity groups that carry policies, and
each Kubernetes namespace authenticates as itself and can read exactly its tree. The
[External Secrets Operator](https://external-secrets.io) projects objects into namespaces as
ordinary Secrets, the way AWS Secrets Manager + ESO does. Every request lands in the audit log.

| File | What |
|---|---|
| `00-namespace.yaml`, `10-networkpolicy.yaml` | the namespace; ingress from the cluster and the fabric only (never the WiFi LAN) |
| `openbao-values.yaml` | one server, Raft storage (10 Gi), audit volume (5 Gi), UI + API on NodePort 31820, metrics |
| `eso-values.yaml` | the operator, webhook and cert controller (images mirrored, `IMAGES.md`) |
| `policies/*.hcl` | `platform-admin`, and `<team>-<env>-read` / `-write` per tree |
| `bootstrap.sh` | init once (keys → `~/.env/openbao-init.json`), unseal, configure everything above |
| `30-consumers.yaml`, `consumer.template.yaml` | per-namespace ServiceAccount + SecretStore (+ example ExternalSecret) |

## The model

```
[internal]            one object = one secret with versions (kv put / kv get / kv rollback)
  quantlay/prod/*   quantlay/lab/*   quantlay/sources/*   platform/ops/*   models/shared/*   social/shared/*   axis/prod/*   axis/lab/*
policy  <team>-<env>-read         read + list the tree           → the namespace's workloads (via ESO)
policy  <team>-<env>-write        create/update/patch/soft-delete, never destroy
policy  platform-admin            everything + auth/policy/audit administration
group   platform-admins, quantlay-prod-writers, quantlay-prod-readers, quantlay-lab-writers, …
k8s role <namespace>               bound to ServiceAccount secrets-reader in that namespace → its read policy
         quantlay→quantlay/prod  quantlay-lab→quantlay/lab  quantlay-sources→quantlay/sources  quantlay-ops→platform/ops  llm→models/shared
         axis-learning→axis/prod  axis-learning-lab→axis/lab  personal→personal/prod
         agent-harness→two platform/ops objects by exact path (policies/agent-harness-read.hcl)
         langfuse→platform/ops/langfuse/* only (policies/langfuse-read.hcl; platform/langfuse)
```

A new tree = one `-read.hcl` + one `-write.hcl` in `policies/`, a role line in `bootstrap.sh`, run
`bootstrap.sh`. A new person = a userpass user put in a group (UI: Access → Groups).

## Using it

- **UI / CLI from a node, over the fabric:** `http://[internal]` (user `owner`, password in
  `~/.env/openbao-admin.env`). CLI: `export BAO_ADDR=http://[internal]` then `bao login -method=userpass username=owner`.
- **Write a secret:** `bao kv put -mount=kv [internal] api_key=… price_id=…`
  (`bao kv get`, `bao kv metadata get` for versions, `bao kv rollback -version=N`).
- **Consume in a namespace:** apply `consumer.template.yaml` for the namespace once, then an
  `ExternalSecret` naming the object (`dataFrom.extract.key: quantlay/prod/stripe`) → a Secret
  `stripe` appears and refreshes on the interval; the workload mounts it or reads it as env.
  Verified: `quantlay-ops` projects `platform/ops/bootstrap`; a read of `quantlay/prod/*` from
  there is refused (`permission denied`).
- **Humans in other groups:** `bao write auth/userpass/users/<name> password=… token_policies=quantlay-prod-write`
  then add the entity to the group; the group's policy is what counts.

## Operations

- **Sealed after any restart** (Shamir, 3 of 5 keys, no cloud KMS): `bootstrap.sh unseal`. The
  keys and the initial root token are in `~/.env/openbao-init.json` (owner's; mode 600). Keep a
  copy off the box. The root token is break-glass; day-to-day administration is the `owner` user.
- **Backup:** `kubectl -n shared-services exec openbao-0 -- bao operator raft snapshot save /tmp/bao.snap`
  then copy it out; restore with `raft snapshot restore`. Add a CronJob when the NFS/object store exists.
- **Audit:** `/openbao/audit/audit.log` on the audit volume (`kubectl exec openbao-0 -- tail /openbao/audit/audit.log`).
- **Metrics:** Prometheus job `openbao` (seal state, requests, tokens) → the console.
- **Next:** TLS on the listener once cert-manager exists (today plaintext inside the cluster and on the
  NodePort on the fabric), a raft snapshot CronJob, and `all-authenticated` for the mesh when consumers are meshed.

## Backups

`40-snapshots.yaml` takes a Raft snapshot every day at 03:17 UTC (CronJob `openbao-raft-snapshot`,
its own ServiceAccount and auth role, policy `raft-snapshot` = snapshot read only) into PVC
`openbao-snapshots` on spark1, away from the Raft data on spark3; 14 days are kept. A snapshot is
sealed data: restoring it needs the unseal keys in `~/.env/openbao-init.json`. Restore =
`bao operator raft snapshot restore -force <file>` as the root token, then `bootstrap.sh unseal`.
Take one now with `kubectl -n shared-services create job --from=cronjob/openbao-raft-snapshot snapshot-now`.
