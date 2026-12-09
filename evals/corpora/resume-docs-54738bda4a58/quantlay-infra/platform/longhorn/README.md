# longhorn — pooled NVMe storage across the Sparks

Every volume in the cluster was `local-path`: a directory on one node's disk, gone or stuck when that node is.
Longhorn pools the three Sparks' NVMe into replicated block storage. Each volume keeps two copies on two
different nodes, so a workload can restart on another node with its data, and losing one node loses nothing.

Owner decisions, 2026-10-07:

| Decision | Choice |
|---|---|
| Release | the latest (v1.13.0), unless a known issue affects this cluster: its notes' known issues are all in the v2 engine |
| Where replicas live | Longhorn's v1 data engine, in `/var/lib/longhorn` on each node's existing NVMe root filesystem: no repartitioning |
| Copies per volume | 2, always on two different nodes (`replicaSoftAntiAffinity: false`) |
| Nodes | all three (spark2 runs workloads again) |
| What moves | databases and app state, one workload at a time (below) |

The faster v2 engine (SPDK, NVMe over TCP) needs a raw block device per node, 2 GiB of hugepages and a
pinned CPU core; it stays off until a node has a disk to give it.

## Files

| File | What |
|---|---|
| `10-longhorn.yaml` | the Flux HelmRepository and HelmRelease (chart 1.13.0) with the settings above |
| `00-namespace.yaml` | `longhorn-system`, not meshed |
| `IMAGES.md` | the 13 images to mirror into [internal] first |
| `node-prep.sh` | host packages: open-iscsi (iscsid), nfs-common, the multipathd blacklist, `/var/lib/longhorn` |
| `migrate-pvc.sh` | copies a stopped workload's local-path volume into a new Longhorn claim |

The StorageClass is `longhorn`: 2 replicas, `dataLocality: best-effort` (one copy stays on the pod's node),
ext4, `reclaimPolicy: Retain` (a deleted claim leaves its volume, to delete in the UI), expandable. It is not
the default: `local-path` stays the default, and a volume moves by naming `longhorn`.

## Install (owner, in order)

1. **Remove spark2's old taint**, if it is still there (`k3s-ha/spark2-no-workloads/README.md`):
   `sudo k3s kubectl taint nodes spark2 quantlay.world/no-workloads-`. Longhorn tolerates the taint anyway.
2. **Prepare each node:** `sudo sh platform/longhorn/node-prep.sh` on spark1, spark2 and spark3. It ends by
   printing `active` for iscsid and the free space under `/var/lib/longhorn`.
3. **Mirror the images** (`IMAGES.md`).
4. **Merge.** Flux installs the chart into `longhorn-system`.
5. **Check:**
   ```sh
   kubectl -n longhorn-system get pods                      # managers, instance managers, CSI: Running
   kubectl -n longhorn-system get nodes.longhorn.io         # spark1-3: Ready, schedulable
   kubectl -n longhorn-system port-forward svc/longhorn-frontend 8080:80   # the UI on localhost:8080
   ```
   Then a test claim: a 1 Gi PVC on `longhorn` and a pod that writes to it. The UI shows the volume healthy
   with two replicas on two nodes. Delete the pod, cordon its node, start it again: it comes up on another node
   with the file.

## Capacity

Each node offers its root filesystem's free space down to the 25% Longhorn keeps free
(`storageMinimalAvailablePercentage`), because the same disk holds the OS, etcd and the model caches. Every
gibibyte of volume costs two of raw space. The moves below add up to about 100 Gi of volumes, about 200 Gi raw.

Measured 2026-10-07 (3.6 TB disks):

| Node | Used | Free | Replicas |
|---|---|---|---|
| spark1 | 38% | 2.2 TB | yes |
| spark2 | 80% | 720 GB | none: under the 25% floor, Longhorn won't place replicas there |
| spark3 | 45% | 2.0 TB | yes |

So today every volume's two copies are on spark1 and spark3. Losing one of them leaves one copy until it comes
back, with no third node to rebuild on. Freeing space on spark2, to more than 25% free plus what its replicas
need, makes it a third home without any change here.

## What moves, and what stays

Moves, one PR each, in this order (smallest blast radius first):

| Workload | Claim | Size |
|---|---|---|
| datalake odds-state | `odds-state` | 5 Gi |
| shared-services OpenBao snapshots | `openbao-snapshots` | 5 Gi |
| quantlay-ops | `26-pvc.yaml` claim, Prometheus | 2 Gi, 20 Gi |
| quantlay-agent | `desk-data`, `session-data` (lab, then prod) | 1 Gi each |
| axis-learning | `axis-web-data` (lab, prod); Postgres and its dump (lab, then prod) | 2 Gi, 5 Gi; 5 Gi, 10 Gi, 5 Gi |
| agent-harness | Postgres (`data`) | 5 Gi |
| ml | Postgres (`data`) and its dump | 20 Gi, 10 Gi |

Stays on local-path:

| Workload | Why |
|---|---|
| Garage (datalake) | stores every object twice across spark1 and spark3 itself |
| NATS JetStream | R3 streams: three copies already, one per node |
| OpenBao's Raft data | Raft replicates across its own pods |
| buildkit cache (60 Gi), nemo-gym (600 Gi), ml producer work (4 × 150 Gi) | large, rebuildable scratch; two copies would cost 1.5 TB raw |
| model weights (`[internal]/.cache/huggingface/hub`) | hostPath, not a volume; a shared model cache is a separate decision |

## Moving a workload

The copy needs the workload stopped, and Flux would scale it back up, so each move is an owner window:

1. `flux suspend kustomization platform` (or the app's Kustomization, for `apps/`).
2. Scale the workload to 0: `kubectl -n NS scale statefulset/NAME --replicas=0` (or the Deployment).
3. Copy: `platform/longhorn/migrate-pvc.sh NS OLD_CLAIM NEW_CLAIM`. In a namespace that enforces the restricted
   pod security level (agent-harness, personal), add `--uid 999` for the Postgres images (the files' owner).
   It refuses while a pod still mounts the old claim, and never changes the old claim.
4. Merge the workload's PR, which points it at `NEW_CLAIM`:
   - **Deployment or plain claim:** the new claim name in `claimName`, and the new claim's manifest
     (`storageClassName: longhorn`) in place of the old one.
   - **StatefulSet:** a new `volumeClaimTemplates` name with `storageClassName: longhorn`, so the claim the
     StatefulSet looks for is the one step 3 made: template `pgdata` on StatefulSet `postgres` is claim
     `pgdata-postgres-0`. A StatefulSet's templates can't be changed in place, so the PR also carries the
     annotation `kustomize.toolkit.fluxcd.io/force: enabled`, which lets Flux recreate it.
5. `flux resume kustomization platform`. Check the workload reads its data (for Postgres: connect and count a
   known table's rows).
6. After a few days: delete the old local-path claim (its directory goes with it).

## Not here yet

- **Backups.** A backup target on Garage (a bucket, a key from the datalake bootstrap, a Secret), with a
  recurring backup job for the database volumes.
- **Monitoring.** A Prometheus scrape of `longhorn-backend:9500/metrics` (volume health, replica rebuilds,
  disk space) and alerts on a degraded volume.
- **The moves themselves**, as PRs per the table above.
