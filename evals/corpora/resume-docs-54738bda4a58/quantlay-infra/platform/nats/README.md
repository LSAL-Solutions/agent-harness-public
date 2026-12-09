# platform/nats — JetStream, the backbone (reinstalled 2026-10-01)

Owner decisions 2026-10-01 (relayed by the app session): reinstall NATS/JetStream with one server
per node and **spark2 voter-only** (the etcd exception: it holds its R3 replicas and votes but takes
no clients), and **live tracking on prod goes through NATS** — the live pipeline writes game state
to JetStream KV and quantlay-data serves `/live/` from it. The 7-day soak starts with the install;
spark2's capture chain (memlog/netconsole to spark1) stays armed.

| File | What |
|---|---|
| `values.yaml` | the chart values: host network (routes on the fabric node IPs), toleration for spark2's taint, one per node, JetStream on local-path, memory store off, 2 Gi cap + `GOMEMLIMIT`, exporter, auth include, images from [internal] |
| `20-client-service.yaml` | the `nats` client Service: no selector, endpoints spark1 + spark3 only, ClusterIP [internal] |
| `30-consumers.yaml` | infra's OpenBao store and the `nats-auth` Secret (the bcrypt include) |
| `credentials.sh` | makes the per-service passwords in OpenBao and renders the include; idempotent |
| `IMAGES.md` | the mirrored images |

## Accounts and users

| Account | Users | Who |
|---|---|---|
| SYS | `sys-sys` | the system account (monitoring, `nats server` commands) |
| PROD | `prod-live-writer`, `prod-data`, `prod-publisher`, `prod-mirror` | the live pipeline, quantlay-data, the publisher and the cells' mirrors in `quantlay` |
| LAB | `lab-live-writer`, `lab-data`, `lab-publisher` | the same roles in `quantlay-lab` |
| SOURCES | `sources-ingest`, `sources-reader` | odds and feed ingest in `quantlay-sources` |
| AXIS | `axis-web` | Axis Learning's web app in `axis-learning` (live updates, stream `AXIS_EVENTS`) |
| AXISLAB | `axislab-web` | the same in `axis-learning-lab` |
| HARNESS | `harness-agent-server` | the agent server's events (agent-protocol `events.py`): it makes its own stream `hx-prod-events` on `hx.prod.>` (R3, 14 days) at start (`platform/agent-harness/12-agent-server.yaml`) |

JetStream is enabled per account (PROD, LAB, SOURCES, AXIS, AXISLAB), so each env's streams and buckets are
invisible to the others. Passwords live only in OpenBao: `[internal]`
(platform admins) with copies at `[internal]`, `[internal]`,
`[internal]`, `[internal]` — each a `{user, password, account, url}` object a namespace
projects with an ExternalSecret (`platform/shared-services/consumer.template.yaml`). The server never
sees plaintext: the include carries bcrypt hashes. Rotate: delete the key in OpenBao, run
`credentials.sh`, and roll the StatefulSet.

Client URL inside the cluster: `nats://[internal]` (spark1 and spark3 only).

## Objects (created at install; declare them with NACK later)

PROD: KV `ql-prod-live` (history 10, R3) and stream `ql-prod-live-events` on `ql.prod.live.>` (file,
R3, 7 days). LAB: `ql-lab-live` and `ql-lab-live-events` on `ql.lab.live.>` likewise.

## Install / verify

```
sudo -n k3s kubectl apply -f 30-consumers.yaml && ./credentials.sh
helm upgrade --install nats nats/nats --version 2.15.0 -n infra -f values.yaml
sudo -n k3s kubectl apply -f 20-client-service.yaml
sudo -n k3s kubectl -n infra get pods -o wide                               # nats-{0,1,2}, one per node
sudo -n k3s kubectl -n infra exec deploy/nats-box -- nats --server nats://nats:4222 --user sys-sys --password … server list
curl -s http://[internal]/jsz | python3 -m json.tool | head              # the console maps this
```

## Memory and the resets

The two spark2 hard resets (09-30, 10-01) happened with NATS absent as often as present and never
showed memory exhaustion; the caps stay anyway: 2 Gi cgroup limit, `GOMEMLIMIT` 1.5 Gi, no
memory store, 18 Gi file store ceiling on a 20 Gi volume.
