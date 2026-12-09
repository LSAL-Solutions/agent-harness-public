# Opt-in live engine serving

`live-lab` and `live-prod` are alternative components for the existing
`tensorlens-engine-ml` Deployment and Service. The production overlay includes
`live-prod`; `live-lab` remains available for isolated validation and is not
included in the LAB code-location overlay. Components do not select an image,
release bundle, runtime data, or admin publication selection. Those authorities
remain explicit in the owning overlay and verified bundle/database policy.

Include exactly one component with the engine-only base in a reviewed deployment:

```yaml
resources:
  - ../../base
components:
  - ../../components/live-lab
```

These are mutually exclusive cutovers of one engine; they do not create two
concurrent environments. The explicit PROD overlay is included only in
`clusters/prod`; LAB owns the code location and shared PVCs, not an engine.
Separate names and journals would be required to serve both environments
simultaneously. See [the ownership handoff](../OWNERSHIP-HANDOFF.md) before moving
the existing Flux-owned resources.

Each component sets `TENSORLENS_EXECUTION_MODE=live`, the explicit `QUANTLAY_ENV`,
and `TENSORLENS_WORKER=ml-live-<env>`. Only the engine receives
`tensorlens-db-writer-<env>` through `envFrom`; this secret contains the scoped
`TENSORLENS_BACKEND_DSN`, the backend's inbox. Its three NATS variables reference only
`nats-live-writer-<env>`. The selected pod gains
`quantlay.world/component=tensorlens-db-publisher` and the matching environment
label. This is an explicit exception to the old publisher-Job-only deployment
pattern, confined to the qualified live completion publisher.

The Service selects the same engine name plus its environment. The Deployment's
immutable selector remains unchanged. Applying a component preserves the base's
image, staging command, Spark1/2 affinity, bounded resources, mounts, security
settings, and probes. The owning overlay selects the image and release ConfigMap;
the init container resolves its path through `TENSORLENS_RELEASE_PATH`. Components
do not include or modify Dagster or storage objects. Existing shared NATS/DNS
access remains in place. State remains
under the release and worker identity on the existing persistent state claim.

The component adds only engine/environment-selected egress to that environment's
backend database (`quantlay-backend-db`, port 5432), where the engine's login can
only hand over completions and verify an operator approval. The backend database's
ingress admits ML pods carrying the publisher label for its own environment only.
It grants nothing to the default engine, the code location, or generic jobs.

## Qualified bundle contract

The engine publishes every completed forecast to the backend's inbox
(quantmodel `backend_publisher`); the backend's forecast worker makes the forecast
the app reads. The bundle names no publication config.

The service refuses `live` mode without a trained bundle whose capabilities
include `observed_updates`. PROD requires either production qualification or an
explicit bundled operator activation authority (format version 2) that the owner
approved in the backend (`forecasting.approve_operator_release`) and that the
engine verifies before serving. The latter does not change model qualification
flags. The observed-state assembler must be present and the runtime identity must
match the bundle. Source revision zero is preserved when it is an actual observed
final state, separately from command sequence.

Before inclusion, qualify the new image and bundle, their staged paths and
hashes, NATS provisioning for the selected worker, the backend approval, and both
observation and completion delivery. The acquisition-side
`quantlay-live/components/observations` component is a separate opt-in. This
change alone does not activate either side.

## Local rendering checks

```sh
python apps/tensorlens/test/live_components.py --kustomize /path/to/kustomize
```

The test renders the separate active owners and temporary LAB/PROD inclusions
of the engine-only base without Kubernetes API calls. It verifies exact preservation outside engine/Service and the one
scoped egress policy, default lack of writer access, environment secrets and
effective variables, the backend database's matching ingress, and negative
cross-environment policy cases. Negative cases cover crossed secrets, Dagster-context credentials,
duplicate engines, changed selectors, removed prune protection and extra storage.
`--output <new-directory>` saves reviewable manifests and hashes. Rendering does
not establish observed-state model quality or perform a production activation.
