# TensorLens ML deployment

`overlays/lab` owns the `tensorlens-ml` Dagster code location and existing shared
storage in namespace `ml`. `overlays/prod`, included only by `clusters/prod`,
owns the single `tensorlens-engine-ml` Deployment and Service. The engine-only
`base` receives production credentials through `components/live-prod`; the LAB
code server and its generated run context retain only LAB credentials. Both
locations use the same pinned code image. Model/engine code and the full
operating contract live in `quantmodel/docs/tensorlens-ml.md`.

The ownership move requires the ordered protection/reconciliation steps in
[OWNERSHIP-HANDOFF.md](OWNERSHIP-HANDOFF.md) before merging the final overlay
change. The manifests retain the old Deployment's immutable selector and
Service identity; they do not create a second engine or move the PVCs.

Compute is allowed on **Spark1 or Spark2**, never Spark3. Required affinity is
present in both Deployments, the NATS provisioning Job and Dagster's generated
run configuration. `platform/ml/40-dagster.yaml` also contains that requirement.
Existing producer local volumes continue to bind their own runs to Spark2.
`ci/check_tensorlens.py` and the infrastructure validate workflow protect this
placement and the image pin. Kubernetes uses requested CPU/memory capacity; it
does not currently have an NVIDIA GPU device plugin to allocate GPUs exclusively.

The artifact claim uses NFS 4.1 to isolate its client/session from legacy NFS 4.2
readout mounts. Deleted legacy export handles were returning `NFS4ERR_DELAY` and
occupying Spark1's shared NFS 4.2 session during release staging. A temporary
read-only NFS 4.1 mount on Spark1 read the exact selected release manifest in
2.29 ms and was then unmounted. The artifact export, existing PV/PVC identities,
required Spark1/Spark2 affinity, and other workloads remain unchanged.

The dedicated image builder is the `tensorlens-buildkit` Deployment and
Service in the existing `arc-runners` namespace, defined in
`platform/arc/tensorlens-buildkit.yaml`. It was activated after explicit approval
on 2026-10-11 and is included in `platform/arc/kustomization.yaml`. The healthy
rootless ARM64 worker was verified on Spark2. Automated image CI is configured
for this endpoint; repository authentication is a separate requirement.
Its required affinity permits only
Spark1/Spark2, including CPU model checks executed during a Dockerfile build.
The endpoint is `tcp://[internal]`.
The shared estate builder and ARC runner placement remain unchanged; runners
submit build contexts to this dedicated daemon rather than executing TensorLens
model build steps themselves.

The builder reuses the estate's exact ARM64 rootless BuildKit image digest and
security settings. It stays in the existing CI namespace because ML's baseline
Pod Security policy rejects the required unconfined AppArmor/seccomp profiles.
ML policy is unchanged. A 96 Gi disk `emptyDir` uses the allowed Sparks' existing
NVMe root filesystem, with a 128 Gi Pod ephemeral-storage limit. Both BuildKit
`reservedSpace` and `maxUsedSpace` are explicitly `40000000000` bytes (40 GB).
The inherited integer `gckeepstorage = 40000` meant only 40 kB in this version;
the correction follows the [v0.25.1 size rules](https://github.com/moby/buildkit/blob/v0.25.1/docs/buildkitd.toml.md)
and the effective worker policy was checked. Cache loss only causes rebuilding;
there is no new PVC, PV, host mount or storage platform.

Builder network policy allows TCP1234 from the existing ARC namespace and from
explicit ML build clients labelled `quantlay.world/tensorlens-build-client=true`.
Its outbound traffic is DNS, the existing registry on TCP5000, and public HTTPS
for pinned build dependencies. A matching, narrowly selected ML egress policy
allows labelled clients to reach this daemon. The service has no public ingress.
Manage it through `platform/arc`; it is CI infrastructure and is not part of the
ML application overlay. The daemon's no-TLS and no-process-sandbox startup
warnings match the approved rootless CI configuration. This endpoint is for
trusted build clients; it does not provide mutual TLS or isolation between
untrusted build submissions.

Activation exercised a real Dockerfile `RUN` as UID 1000, a registry push and
digest readback, then a cache hit through a temporary ARC client on Spark2.
The small first build took 2.23 s and its cached repeat 0.40 s; those are probe
timings, not a model-image build benchmark. The client was removed afterward.
The final registry artifact is
`[internal]/quantmodel/tensorlens-buildkit-check@sha256:f08cb3f554567140267fb448dcb1db27a3604ec910f1346eecd6ced37f696a21`.
Evidence is under
`quantmodel-data/tensorlens-ml/qualification/20261011-builder-activation-v1`.

Storage reuses the existing estate:

- Static NFS volumes use Spark2's existing NVMe filesystem and ConnectX-7 path.
  Original data is read-only; only `quantmodel-data/tensorlens-ml` is writable.
- A UID 1000 init container reads the whole artifact export read-only and stages
  only the selected release into a 1 Gi pod-local disk `emptyDir`. It verifies
  the expected release ID and every file hash before atomically publishing the
  local copy. The engine mounts that release and its data tree read-only at the
  existing canonical paths. Startup enforces a 768 Mi copy bound and uses a
  512 Mi memory limit; each selected bundle must fit that unchanged bound.
- The 5 Gi journal claim uses the existing Longhorn NVMe class. This change keeps
  the existing claim and its bound volume untouched under the LAB owner.
  It is a single block writer, not a SQLite WAL database on NFS.
- NATS brokers and storage replicas retain their existing estate placement.
  The Spark3 prohibition applies to TensorLens compute pods, including model jobs.

On Spark2, run `sh apps/tensorlens/install-nfs-exports.sh` once. It installs the
dedicated artifact bind-mount unit and `/etc/exports.d/tensorlens-ml.exports`,
then registers only its four client/path entries. It does not restart NFS or
reload unrelated exports. Both allowed Spark hosts are explicit clients.
Source mounts retain TCP/NFS 4.2. The artifact mount uses TCP/NFS 4.1 for client
isolation; the same server export supports both minor versions.

The artifact export `/srv/nfs/tensorlens/artifacts` is a bind mount of the existing
`quantmodel-data/tensorlens-ml` directory. This gives NFS a writable export outside
the read-only source parent, without copying data. The mount unit is enabled for
boot and ordered before `nfs-server.service`. The installer verifies the bind
with `mountpoint -q`; the nfs-utils export `mountpoint` option rejects this
same-filesystem bind and must not be added. A missing bind exposes an empty
directory and fails release validation. Reserve fsids 7101 (sources) and 7102 (artifacts).
The initial nested export was rejected by the server as read-only even with
different fsids. Keep these exports separate.

Exported candidates retain their private permissions. A root-squashed kubelet
cannot traverse their NFS `subPath` as root, even though the owning UID 1000 can
read them. The init container therefore mounts the NFS volume root with no
`subPath`; only the local `emptyDir` uses subpaths. Staging rejects symbolic links,
escaping paths, altered release metadata, and mismatched file hashes. An init
retry verifies and reuses a complete local copy or discards only its own partial
copy. It never loads model weights into a runtime or changes the exported files.

`provision-job.template.yaml` remains a LAB-only example. Production command
stream/consumer provisioning is a separate reviewed operator action using the
production identity; do not apply that LAB template to production. The selected
PROD engine uses `ml-live-prod`, the scoped PROD NATS and database writer secrets,
and `TENSORLENS_NODE_NAME` from the downward API. Serving startup never creates
broker resources.

Release the pinned image and bundle together. The ConfigMap changes roll the
worker; `Recreate` and a persistent state directory enforce one owner. A new
model for new games needs a new worker identity. Keep active games on the
original worker until they close. For rollback, restore the prior
image/bundle/worker tuple and retain its journal; never delete a live owner or
force a second writer onto its state.

Validation:

```sh
python3 ci/check_tensorlens.py
python3 apps/tensorlens/test/live_components.py
kubectl kustomize apps/tensorlens/overlays/lab > /tmp/tensorlens-lab.yaml
kubectl kustomize apps/tensorlens/overlays/prod > /tmp/tensorlens-prod.yaml
kubectl apply --dry-run=server -f /tmp/tensorlens-lab.yaml
kubectl apply --dry-run=server -f /tmp/tensorlens-prod.yaml
kubectl -n ml get pods -l app.kubernetes.io/part-of=tensorlens -o wide
```

The service exposes port 8080 inside the cluster, with `/readyz`, `/v1/release`,
durable command submission, forecast reads, and `/metrics`. Network policy
permits ML/ops callers and Spark1/Spark2; it does not create a public ingress.
Dagster's existing UI is `https://ml.quantlay.world`.

The Week5 activation pins lifecycle bundle
`tl-3c6fe9f819e5a4088a6c1f8c03c6a2c06e6e963a0baff2761db42b86f3ebc140`
at `releases/20261011-week5-active-v2`. It reuses trained weights and retains the
explicit unvalidated live-conditioning limitation. It is an operator-authorized
release, not a new training run or a declaration of calibrated production
qualification. Its bundled activation authority and independently selected
database policy must match before the runtime can publish. The code pin is
`sha256:67fc45f6c5d8fe130df1c4104754ed32e55090113d6b4dd44c8f5cce331e6e84`.
Original training artifacts, the existing journal and the legacy live source
overlay remain unchanged by this infrastructure move.
