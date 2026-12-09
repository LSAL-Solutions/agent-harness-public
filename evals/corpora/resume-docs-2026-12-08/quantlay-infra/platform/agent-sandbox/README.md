# agent-sandbox

[kubernetes-sigs/agent-sandbox](https://github.com/kubernetes-sigs/agent-sandbox) v1.0.5 (Apache-2.0): the
controller behind the harness's code sandboxes. The harness claims a sandbox from a warm pool with
`k8s-agent-sandbox` 1.x and runs commands through `sandboxd` in the sandbox pod, by pod IP. No router or gateway is
installed; nothing outside the cluster reaches a sandbox.

| Piece | Where |
|---|---|
| Controller, CRDs, RBAC (namespace `agent-harness`, beside the harness; the release's own `agent-sandbox-system` is not used) | `upstream/sandbox-with-extensions-v1.0.5.yaml`, this directory |
| The harness's `SandboxTemplate` and `SandboxWarmPool` (namespace `harness-sandboxes`) | `platform/agent-harness/05-agent-sandbox.yaml` |
| The sandbox image: Python plus `sandboxd` built from v1.0.5 | `images/harness-sandbox` |
| The harness's grants on claims and sandboxes (`agent-server`) | `platform/agent-harness/00-sandbox.yaml`, `12-agent-server.yaml` |

## The vendored manifest

`upstream/sandbox-with-extensions-v1.0.5.yaml` is the release asset
`https://github.com/kubernetes-sigs/agent-sandbox/releases/download/v1.0.5/sandbox-with-extensions.yaml`,
unchanged (sha256 `b150cb058c577c59c42b060ff7f22e31b5311ca80430db98129f1280a0e85970`). It is the release's
collision-free rendering of `k8s/kustomization.yaml`: the controller once, with `--extensions` on. `kustomization.yaml`
changes it in three ways and leaves the file itself alone:
- the image moves to the [internal] mirror, pinned by digest (`IMAGES.md`);
- the controller runs in `agent-harness` (owner 2026-10-08): the release's `Namespace` is dropped, its namespaced
  objects take `agent-harness`, and both ClusterRoleBindings name the moved ServiceAccount;
- that namespace enforces the restricted Pod Security profile and a quota, so the controller gets the security
  context, limits and probes the release leaves out.

To upgrade: download the new release's `sandbox-with-extensions.yaml` into `upstream/` under its version, point
`kustomization.yaml` at it, mirror the new controller image, and rebuild `images/harness-sandbox` at the same tag.
Keep the controller and `k8s-agent-sandbox` (the harness's client) on the same minor version.

## Network policy: always explicit

A `SandboxTemplate` with no `networkPolicy` gets the controller's default, which allows egress to the public
internet. NetworkPolicies add up, so that default would open what `harness-default-deny` closes. Every template
here states its rules: ingress from the harness's agent server (`agent-server`) on `sandboxd`'s ports,
and no egress.

## Check

```sh
kubectl -n agent-harness rollout status deploy/agent-sandbox-controller
kubectl -n harness-sandboxes get sandboxwarmpools,sandboxtemplates,sandboxes,networkpolicies
```
