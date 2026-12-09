# quantlay-infra layout (Flux-ready, 2026-10-02)

```
platform/            cluster-wide components, one directory each, Flux Kustomization `platform`
  flux/              Flux itself (vendored v2.9.6 components, sync objects, App secret) — manages itself
  llm/               model arms (vLLM) + runbook arm.sh
  shared-services/   OpenBao + External Secrets objects, policies, bootstrap.sh (Helm values beside them)
  quantlay-ops/      the estate console, ops service, Prometheus, exporters
  nats/              NATS objects around the Helm release (client Service, consumers, credentials.sh)
  buildkit/          rootless buildkitd for the CI runners
  arc/               ARC controller + runner scale set values, App secret projection
  nmstate/           the spark1↔spark3 link as NodeNetworkConfigurationPolicies (applies after the cable)
  kube-system/       CoreDNS and its custom zones (owner-protected scope: applied by hand)
  linkerd/           CLI-installed control plane: facts and the upgrade flag
  axis-learning/     Axis Learning's namespaces (prod + lab): data volumes, Postgres, secrets, LAN-only policies, LAN DNS
  longhorn/          Longhorn v1.13.0: the Sparks' NVMe pooled into replicated volumes (StorageClass `longhorn`, 2 copies)
  agent-sandbox/      kubernetes-sigs agent-sandbox v1.0.5 (vendored release manifest): the controller behind the harness's sandboxes
  langfuse/          self-hosted Langfuse 4.94.0 for the harness's evals (langfuse.ctechgrp.com, behind Access): web, worker, Postgres, ClickHouse, Valkey; Garage for S3
apps/quantlay/       the product: base/ (web cell), overlays/{lab,prod}; scenario tier retired
apps/axis-web/       Axis Learning's web app: base/, overlays/{lab,prod} (Flux axis-web-lab, axis-web-prod)
clusters/lab, prod   what each environment deploys (Flux Kustomizations quantlay-lab, quantlay-prod)
k3s-ha/              host-side config (netplan superseded by nmstate, firewall, dns, taint runbook)
k8s/                 legacy nemoclaw-era manifests (not in Flux's scope)
```

Git flow: feature → PR to `development` (CI builds, commits the digest into `apps/<app>/overlays/lab`)
→ PR to `main` (same digest into `overlays/prod`); Flux applies what is merged. CI never pushes
images without a commit; Flux image automation is off on purpose.

**Managed how (today):**
| What | Mechanism | Who applies |
|---|---|---|
| platform/{llm,shared-services,quantlay-ops,nats,buildkit,arc} objects | Flux `platform` (prune off until trusted) | Flux after the owner's bootstrap; by hand before |
| apps/quantlay via clusters/prod | Flux `quantlay-prod` — **created suspended**: first reconcile must be a no-op diff (today's diff: live web image 813c4046… vs git 283acf9b…, and the /live-readout removal) | owner un-suspends |
| apps/quantlay via clusters/lab | Flux `quantlay-lab` — **created suspended** until the in-cluster publisher exists (rule: nothing local feeds the cluster) | owner un-suspends |
| OpenBao, External Secrets, NATS servers, ARC controller + scale sets, Linkerd | Helm (values in the component dir) / CLI | owner / platform agent per namespace |
| platform/nmstate, platform/kube-system | by hand | owner |

**Bootstrap (owner, one shot):** `platform/automation.sh` runs the ARC controller + scale sets, BuildKit
and Flux installs in order with checks; each step is also runnable alone.
