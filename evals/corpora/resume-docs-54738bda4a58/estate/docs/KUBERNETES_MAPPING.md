# The Sparks estate on the console: mapping, sources, gaps

The console was ported from a board that draws an Azure estate. This is the same drawing grammar
applied to what actually runs: the three DGX Sparks, k3s, the host services, the Cloudflare edge,
the model arms. Inventory taken 2026-09-30 (read-only). Values in the console today are fixtures;
this document says where each real reading comes from and what has to exist before the console can
read it.

## 1. Boundaries, by rank (§4.6 of the spec, the MotionBounds key)

| Console boundary | The estate | Drawn as |
|---|---|---|
| ORGANIZATION | the estate: spark1 · spark2 · spark3 (GB10, 121 GB unified each) | INK 3 solid, the outer frame |
| SUBSCRIPTION · ACCOUNT | three planes that bill and isolate separately: **k3s** (the cluster), the **host plane** (systemd user units, docker on each node), the **Cloudflare edge** (zone quantlay.world, one token tunnel shared with 7 other hostnames) | INK 2, dash 10 3 2 3 |
| RESOURCE GROUP | namespaces: `quantlay` (live), `infra` (registry only), `kube-system`, `linkerd` (unused), later `quantlay-dev`, `quantlay-ops`; dead groups: `apps`, `models`, `business`, `media`, `dashboards`, `training`, `stateblock-*` (Services and PVCs, no pods) | grey 1, dash 1 3 |
| VNET · VPC | the **fabric** [internal] (spark1–spark2), [internal] (spark2–spark3), [internal] (spark1–spark3, when the DAC arrives); the **pod network** [internal] (flannel VXLAN over the fabric); the **service network** [internal]; the **LAN** [internal] (WiFi, the internet egress) | rrect, land fill |
| SUBNET | one pod CIDR per node: [internal] (spark1), [internal] (spark2), [internal] (spark3) | PAPER rect, 0.8 |
| NSG · SECURITY GROUP | **none inside** (no NetworkPolicies, ufw inactive, Linkerd policy unused). The only lines that stop anything: the Cloudflare edge (WAF, Access on lab.quantlay.world), the session server's origin allow-list, bind addresses (:8795 on [internal] + loopback) | hatched with gaps; today one hatched wall at the edge |
| AVAILABILITY ZONE | a node. spark2 is also the producer and the fabric hub until the third DAC | INK 0.7, dash 12 4 |
| PEERING | the two (three) DAC links; `cx7-src-pin` on spark2 | double line |
| PRIVATE ENDPOINT | the publisher [internal] reached by IP from the cells; the session server [internal] the same way; the vLLM arms [internal] / [internal] | diamond + 1 3 line |
| ROUTE TABLE · UDR | the /32 fabric routes at metric 100/200, WiFi backups at 500 | arrow line |
| NAT GATEWAY | each node's WiFi uplink (`ip_forward` on spark2 carries spark1↔spark3) | line + filled triangle |

Scope select on this estate: ORG = everything · K3S · CLUSTER = the cluster · NS · <namespace> = the
selection's namespace (the choices follow the selection; the dimmed rect is the boundary's own).
Region select: hidden on the live estate (the board's eastus2/westeurope play stays in the fixtures).

## 2. Services as symbols (§4.2) and their readings (§4.3)

| id | name | TYPE (symbol) | where | owner | throughput | p99 | errors | saturation | fleet |
|---|---|---|---|---|---|---|---|---|---|
| edge | quantlay.world | DNS + API GATEWAY (the tunnel is the gate; Access/WAF the token bucket) | Cloudflare | platform | Cloudflare Analytics API (zone requests) | Analytics API (paid tiers) | 4xx/5xx by edge | — | 1 zone, 8 hostnames |
| cf | cloudflared | LOAD BALANCER (4 HA connections per cell split the edge's stream) | in each cell pod, `--metrics 0.0.0.0:2000` | platform | `cloudflared_tunnel_total_requests` rate | not exposed | `cloudflared_tunnel_request_errors`, `response_by_code` | `concurrent_requests_per_tunnel` | ×2 cells × 4 connections |
| web | quantlay-web | CONTAINERS (2 pods: mirror → nginx → feed → cloudflared) | k3s `quantlay`, spark1 + spark3 | product | nginx access log (off today except errors) | nginx `$request_time` (needs a JSON log_format) | 5xx from the log | metrics-server CPU/mem vs limits | ×2 |
| feed | feed | CONTAINERS (sidecar, :8788) | inside each cell | product | from nginx `/feed/` upstream log | same | same | same | ×2 |
| mirror | mirror | OBJECT STORAGE inflow (the tree settling into layers on hostPath) | sidecar | platform | `/mirror/status` files, bytes, lastSuccess | round time | `lastError` | — | ×2 |
| pub | quantlay-publisher-v1 | OBJECT STORAGE (5,8xx files, 1 GB, the source of truth) | spark2 user unit :8791 | product | manifest builds/min (journal) | — | journal errors | MemoryMax 512M vs RSS | 1 |
| scenario | quantlay-scenario | DATABASE-like (PVC `quantlay-state` 10 Gi + authority hostPath; accept.py only) | k3s `quantlay`, spark1 | product | none (no public traffic) | — | pod restarts | metrics-server | 1 |
| dns | CoreDNS | DNS | k3s `kube-system` ×3 | platform | `coredns_dns_requests_total` (:9153, scrape) | `coredns_dns_request_duration_seconds` | `coredns_dns_responses_total{rcode}` | 512Mi limit | ×3 |
| reg | registry | OBJECT STORAGE (100 Gi PVC, 258 GB used, GC owed) | k3s `infra`, spark3 | platform | registry logs | — | — | PVC bytes | 1 |
| etcd | etcd | DATABASE (3 members, snapshots every 6 h) | k3s servers | platform | apiserver `/metrics` | etcd request latency | `/readyz/etcd` | db size | ×3 |
| session | quantlay-session | API GATEWAY (Auth0 sessions = tokens; the throat to the gateway) | spark2 user unit :8795 | product | its own counters (peer) | — | 4xx/5xx | — | 1 |
| gateway | quantlay-gateway | CONTAINERS (the chat harness, :8700) | spark2 user unit | product | turns/min (gateway log) | turn latency | refusal codes | — | 1 |
| omni | vllm-omni | **MODELS map** (arm A, image input) | docker on spark1 :8600 | model | vLLM `/metrics` `vllm:request_success_total` | `vllm:time_to_first_token_seconds` histogram, `e2e_request_latency` | `vllm:request_failure_total` | `vllm:gpu_cache_usage_perc`, `num_requests_waiting` | 1 |
| lightning | vllm-lightning | MODELS map (arm B) | docker on spark3 :8601 | model | same | same | same | same | 1 |
| super | stateblock-super-1 | MODELS map (SELF-HOSTED, exited; the ops arm) | docker on spark3 | ops | StateBlock day service :8792 `/traffic/health` | — | refusals | driver memory | 0/1 |
| whisper | whisper | SERVERLESS (a job when a link arrives) | spark3 user space (CUDA torch) | product | jobs/h | minutes per episode | failures | GPU | 0 |
| pipeline | hypervolume cycle · odds refresh · watcher seal | DATA PLATFORM (stage 1 → shuffle → stage 2, ending in the publisher) | spark2 user timers (`quantlay-hypervolume-cycle-dev-v1`, `quantlay-odds-refresh-dev-v1`, `quantlay-world-production`, `quantlay-health`) | model | runs/day (journal) | run duration | failed runs | MemoryMax 56G / 32G | ×4 timers + 9 running units |
| searx | searxng | CACHE-like lookup (the composer's related links) | docker on spark2 127.0.0.1:8888 | product | — | — | — | `--memory 1g` | 1 |
| nats | NATS JetStream | QUEUE (absent; 3 × 20 Gi PVCs kept) | k3s `infra` | platform | — | — | — | — | 0/3 |
| mesh | Linkerd | (no symbol: 9 pods, nothing injected; owner may uninstall) | k3s `linkerd` | platform | — | — | — | — | ×9 |

**Edges** (upstream → downstream, the Traffic layer): edge→cf, cf→web, web→feed, web→mirror(static), mirror→pub, feed→pub (via nginx `/current_week/`), web→session (staged `/api/`), session→gateway, gateway→omni, gateway→lightning, gateway→searx, pipeline→pub, scenario←(accept.py only), everything→dns, k3s→etcd, k3s→reg (pulls, Spegel), super←(ops agents, future), whisper←gateway (future).

**Fleet badges**: web ×2, dns ×3, mesh ×9 (idle), timers ×4, user units ×9 (spark2), containers ×5 (docker across nodes), PVCs ×21 (**14 bound to nothing**: librechat 70 Gi, parlay/proptech postgres 50, minio 100, nats 60, prometheus 20, qdrant 30, grafana 2, redis 2, postgres 20, hf-cache-nano 60, whisper-cache 10, training 400), Services ×60 (**~50 with no pods**: `apps` ×31, `models` ×12, `infra` grafana/prometheus/minio/qdrant/redis, `business`, `media`, `dashboards` ×2). The dead Services and PVCs are what the board draws as "no golden path" and "changed by hand": a cleanup list, not a fault.

**Alert rules** (the accent): a cell not Ready · `/mirror/status` lastSuccess older than 2 min or `lastError` set · served `current_week/binding.json` ≠ the producer's · publisher down · `cloudflared_tunnel_ha_connections` < 4 on a cell · node MemAvailable < 40 GB (a UMA exhaustion resets the node silently) · `/readyz/etcd` not ok · a vLLM arm not answering `/v1/health` · a timer whose last run failed · the sealed week older than the schedule expects (today: W3 sealed while W4 is live — the board's "different from yesterday").

## 3. The other views

- **Platform (orbits)**: the PLATFORM core = `quantlay-infra` (Flux source, manifests, k3s-ha) + the release capsule (`deploy/web/capsule`). Golden paths = the capsule (web cells), the publisher unit, the vLLM launch scripts (`NEED_GB` gate), the user-unit pattern on spark2. Teams = **product** (quantlay app + feed + session/gateway), **model** (quantmodel, hypervolume, publisher), **agent** (quantlay_agent, the ops team), **platform** (infra, k3s-ha, cells), **edge** (Cloudflare, Auth0, Stripe). Drift ("changed by hand", accent ticks): the staged `/api` ConfigMap not yet applied, the Cloudflare tunnel rules (dashboard, not code), the legacy `cloudflared` Deployment at 0, the ARC helm releases with no controller pods, orphan Services/PVCs, `~/quantlay-production/bin/release.py` still targeting `deployment/quantlay`. Policies as code = the house laws (writes only through PRs, production needs the owner's go, win-only/no price, fill existing components, never format shared files, phone-memory loaders, never both vLLM arms restarted at once) — today prose in memory, tomorrow OPA/Kyverno in `quantlay-infra/policies/` (neither is installed).
- **Agents (phase portraits)**: none running yet. When the ops team lands (`GITOPS_AND_INFRA_TEAM.md`): Reviewer, Releaser, Watcher, Data steward, Triage as the six rows; tools = gh, kubectl, flux, publisher reads, SearXNG (MCP), the memlog on spark1; models = Lightning (day), Super (night, StateBlock). The peer's task runner and inbox on the gateway are the first "workload" agents. "NEEDS YOU" = the owner gates: production apply, Cloudflare rules, repo pushes when the classifier refuses.
- **Models (router)**: CALLERS = quantlay readers (arm by `hash(owner_ref) % 2`), the peer's background jobs (related links), the ops agents; ROUTER = the gateway's arm table (`deploy/endpoints.json`); DEPLOYMENTS = omni (spark1, 0.50), lightning (spark3, 0.25), super (StateBlock, down), whisper (spark3), and the orphan `models` namespace Services (nano-30b, coder, embedder…) as "retiring". Readings straight from vLLM `/metrics`; quota/GPU = `gpu_cache_usage_perc` and the node's MemAvailable.
- **Since you left**: needs-you = the owner items list (apply `/api`, Cloudflare rules, DAC, reboot for kdump, Linkerd, PVC cleanup); overnight = k8s Events (warnings), journald errors on the three nodes, memlog dips, cell restarts; what changed · by who = `quantlay-infra` commits (`releases/`), rollout history, the peer's unit changes (journal), Cloudflare audit log (API); different from yesterday = the mirror's file count, the sealed week, node MemAvailable, PVC bytes; coming today = the timers' next runs (`systemctl --user list-timers`), the etcd snapshot, cert expiries (Cloudflare handles the edge; Linkerd's issuer 2028-09-29).
- **Changes tray**: PRs on `quantlay`, `quantlay-infra`, `estate-dashboard` (GitHub REST), with stages = the capsule's steps (build → image → apply → accept → verify) and, under Flux, dev → prod.
- **Sources**: k3s API (READ), metrics-server (READ), cloudflared `:2000` (READ), vLLM `/metrics` (READ), publisher `/manifest.json` + cells `/mirror/status` (READ), systemd/journald on the nodes (READ), memlog/udplog on spark1 (READ), GitHub (WRITES VIA PR), Cloudflare API (READ; the owner's token), Auth0 (READ), Stripe (LINK ONLY), Flux (READ, later), NATS (later).

## 4. What has to exist to make the console live

1. **An estate reader** (`estate-reader`, Python, one process; in `quantlay_agent/deploy/` or this repo's `reader/`): polls the sources above every 10 s and serves the console's shape — `GET /estate` (nodes, edges, readings, fleets, boundaries, alerts, changes, agents, models, sources, since-you-left) and `GET /estate/stream` (SSE deltas). Reads only: a read-only ServiceAccount (`view` ClusterRole) for k3s, the metrics API, the pod IPs' `:2000` and the arms' `/metrics`, the publisher manifest, `ssh <node> systemctl --user …` for the host plane (or a 30-line host agent on 127.0.0.1 per node), the udplog file on spark1, `gh api` with a read token, the Cloudflare API with a scoped token. Nothing here needs the admin kubeconfig.
2. **A source seam in the console**: `EstateSource` with `FixtureEstate` (today's `estate_data.dart`) and `LiveEstate` (HTTP + SSE); the clock switches from the simulated day (240 steps) to wall time (T+ = minutes since 00:00, the timeline = the last 24 h from the reader's ring buffer); node positions and boundaries come from a layout file for this estate (§1), not from the board; kinds map to symbols as in §2 (Deployment → CONTAINERS, DaemonSet → VIRTUAL MACHINES, Job/CronJob/timer → SERVERLESS, PVC → OBJECT STORAGE, vLLM → MODELS, systemd timer chain → DATA PLATFORM, absent NATS → QUEUE dashed).
3. **The missing readings**: p99 needs nginx JSON access logs with `$request_time` in the cells (a ConfigMap change, then the reader tails `kubectl logs` or a shipper) — cloudflared has no latency histogram; errors and throughput come free from cloudflared `:2000`; CoreDNS `:9153` and vLLM `/metrics` are ready to scrape. A small **Prometheus** (the 20 Gi PVC still exists) with node-exporter and kube-state-metrics on spark3 (~1.5 GB) turns all of this into PromQL for the reader and gives the SLO tab its 30-day error budget; without it the reader keeps its own 24 h ring buffer.
4. **Writes only through pull requests**: a `pr_open` endpoint in the reader (or the Releaser agent) that makes a branch + commit + PR on `quantlay-infra` via `gh` (the token needs the **workflow** permission). Quick changes on this estate: "Scale a service" → `replicas` in `20-web-cell.yaml`; "New network rule" → a Cloudflare WAF/Access rule (owner) or a NetworkPolicy (none installed yet); "Add a user to a group" → Cloudflare Access group / Auth0 role; "Grant a role" → a k3s RoleBinding. Dry run = `kubectl diff` as a workflow step (blocked for the assistant here, fine in CI). Actions = `kubectl rollout restart / undo`, scale — executed by the Releaser with the PR number as the change ticket; "Fail over" = the cell on the other node (already HA), "Reload rules" = the publisher unit restart.
5. **Hosting and access**: serve `build/web` from a cell path (`/estate/`, nginx `location ^~ /estate/`) or a small Deployment in `quantlay-ops`; the reader beside it on spark3; behind Cloudflare Access on `lab.quantlay.world` (owner-only) — never on the public hostname without Access. Today it is on the LAN at http://[internal]/.
6. **Cleanup the map will show on day one**: ~50 orphan Services and 14 orphan PVCs (≈ 900 Gi allocated), 9 idle Linkerd pods, two ARC helm releases without a controller, the legacy `cloudflared` Deployment at 0 — each an accent tick on the platform orbits until removed or adopted.

## 5. Order

Reader with k3s + metrics-server + cloudflared + publisher/mirror + systemd (Estate view live) → vLLM `/metrics` (Models view) → GitHub PRs/commits + k8s Events (Changes tray, Since you left) → nginx p99 + Prometheus (readings complete, SLO tab) → `pr_open` and the Releaser (quick changes, actions) → the ops agents (Agents view).

## Discovery (2026-10-01)

The map no longer has fixed places. The ops service's estate mapping (`quantlay_agent/ops/estate.py`)
builds every node from the inventory on each tick and lays the board out itself:

- **Curated nodes** keep their ids and readings (edge, cf, web, feed, mirror, scenario, dns, etcd, reg,
  nats, pub, pipeline, session, gateway, live, omni, lightning) but carry a `group` instead of a place.
- **Discovered nodes**: every Deployment / StatefulSet / DaemonSet in a managed namespace (the fixed
  set plus any namespace labelled `quantlay.world/tier` or `app.kubernetes.io/part-of=quantlay`)
  becomes `k8s:<ns>/<name>` with readiness, restarts and a symbol guessed from its name; other
  namespaces show one node per workload until they pass 4, then one node per namespace. Units and
  containers the spark2 host agent reports become `unit:spark2/<name>` and `docker:spark2/<name>`.
- **Arms** follow their metrics URL: a `vllm-<arm>` workload in the cluster puts the arm in that
  namespace's box; otherwise the URL's node puts it in the HOST PLANE.
- **Layout**: edge top-left, host plane under it (only when a `host:*` group exists), `K3S · CLUSTER`
  in the middle with one land box per namespace shelf-packed. Boundaries and edges come down in the
  JSON (`boundaries`, `edges`, plus a `map` block); the client draws what it is given, so a new
  namespace or workload appears on the next tick with no client change.

## The pitch contract and the viewport (2026-10-02)

- **Pitch**: every node owns a fixed cell, `map.pitch = [120, 108]`; the service never shrinks cells,
  the board grows instead (`map.board = [W, H]`, computed per tick). A node's drawing (glyph,
  the four readings, the gauge, name, type, cost, fleet badge, outer ring) fits that cell;
  `nodeFootprint` in `lib/console/maps/map_paint.dart` says where it paints and
  `test/map_footprint_test.dart` holds it inside the cell. Names and types longer than the pitch
  are cut with an ellipsis by the client (`MapLabels`, one `TextPainter` per distinct label,
  2000 cached), so the cut follows the zoom and the service keeps one source of truth. The hit
  target is the cell (`n.x − 60, n.y − 40, 120 × 108`). The fixtures keep the board's 60×80.
- **Edges**: `edges: [{from, to, kind}]` with `kind` ∈ traffic (solid), lookup (grey, dash 1 5),
  settle (dash 1 3), async (dash 6 2 1 2); the older `[from, to]` pair reads as traffic. A flow
  takes the accent when either end is DOWN, DEGRADED or STALE; nothing is styled by a node's id.
- **Readings**: a reading the service did not measure is JSON `null`, shown as `—`, never an
  alert, no weight in the lens contours. `alerts: [{node, chip, sentence}]` is the alert list
  when present (the chip counts distinct nodes, the summary leads with the first); the client
  derives alerts from status and readings only when the key is absent. `map.legend` is the
  caption.
- **Viewport**: the map sits in `MapViewport` (`lib/console/maps/map_viewport.dart`): fitted to
  its slot whole on first sight and whenever the board changes while untouched; wheel zoom
  about the pointer and trackpad pinch are `InteractiveViewer`'s own; `+` `−` `0` zoom in, out
  and refit; three M3 tonal icon buttons bottom-right with the scale in percent. Scale limits
  min(0.25, fit) to 3×. The Platform, Agents, Crews and Models boards share the viewport and grow
  with what they hold.
- **Live mode hides what it cannot read yet**: Region, What-if, the board's pull requests, deltas,
  the SLO chart and budgets it has not measured, Reach, Access principals (the lab list stays on
  the edge), runbook buttons, Assign / Declare incident / Page / Postmortem, dry-run actions,
  "Show all" fleet rows, the timeline's day, the brief's night, the composer's writes, the
  models catalog and figures, fix / cap / require buttons, Share, + New, and every SIMULATED
  caption. Each returns with the connection that makes it true (pods, store, operator).

## Node health, the grid and tiers, orthogonal flows, semantic zoom (2026-10-02)

The owner's reading of the live map (41 workloads in 11 namespaces at 46%): node health was
nowhere, and the layout looked disjointed. The service lays the board out on a column grid
inside tier bands and sends the cluster's nodes; the client draws what it is given. Every key
below is optional in `Estate.fromJson` (`lib/console/model/estate_data.dart`): absent → the
feature stays hidden and the older drawing stays, never a crash. The fixture that pins the
shape is `liveEstateJson()` in `test/helpers.dart`.

**Contract keys the client reads**

| Key | Read as | Absent |
|---|---|---|
| `k8s.nodeOrder: ["spark1", …]` | the strip's order (`Estate.nodeOrder`); a name without a record is a bare card | the record keys' order |
| `k8s.nodes[name]` → `ready`, `ip`, `version`, `net: {policy: state}`, `roles[]` (`control-plane`, `etcd`, `voter-only`), `taints: [{key, effect}]`, `conditions: {memoryPressure, diskPressure, pidPressure}`, `cpuAllocatable`, `memTotalGb`, `memAvailableGb`, `memRequestsGb`, `diskFreeGb`, `diskTotalGb` (null = not read), `pods`, `arm` (`omni` / `lightning` / null), `localPathGb`, `color` | `K8sNode`; its map id is `node:<name>`; `readyWords` says `not read` for a null `ready` | no strip; nothing selects a node |
| `nodes[].kind` (`Deployment`, `StatefulSet`, `DaemonSet`, `CronJob`, `Job`, null) | `ServiceNode.kind`; the caption under the glyph is the kind in small caps, else the type word | the type word |
| `nodes[].pods: [{name, node, ready, restarts}]` | `ServiceNode.pods` (`MapPod`): one dot per pod on the glyph, the node's table, the dimming | the `×N` fleet badge |
| `nodes[].tier` (`edge`, `app`, `platform`, `control`) | `ServiceNode.tier`, for the record | — |
| `nodes[].reading.headline: {label, value} \| null` | `Reading.headline`; `headlineKnown` says the key came at all. With the key, only the headline draws under the name (nothing for null, never `—`); a numeric value reads as words | the four station readings around the glyph as before |
| `map.grid: {cols, cellW, cellH, gutter}`, `map.tiers: [...]` | `Estate.grid`, `Estate.tiers`, for the record | — |
| `boundaries[]` with `kind: "tier"` and labels `APPS` / `PLATFORM` / `CONTROL PLANE` | tier bands under everything: a 3% ink wash, dashed 4 4, the label at the left in the caption style | no bands |
| `nodes[]` with id `tunnel:<name>` (type LOAD BALANCER, vendor "Cloudflare Tunnel", detail = hostnames) | an ordinary node in the edge box | — |
| `edges[].kind` ∈ traffic / lookup / settle / async | as before: solid, dotted, dashed, dot-dash | traffic |
| `alerts[].node = "node:<name>"` | the cluster node's own alerts: the chip counts it, the summary can lead with it, `jumpAlert` selects the card | — |

**What the client does with them** (`lib/console/maps/estate_map.dart`, `node_strip.dart`,
`map_paint.dart`, `map_viewport.dart`, `panels/estate_panel.dart`, `overlays/table_view.dart`)

1. **Node strip** (`NodeStrip`, 80 px, between the summary row and the viewport, client chrome
   so it reads at any zoom): one outlined card per node — colour swatch, name, VOTER ONLY /
   CONTROL PLANE, the Ready dot and word, the GPU arm chip, a MEM bar (available of total,
   `36/121 GiB`), a DISK bar (free of total, `disk not read` when null), `N pods`, pressure
   flags in the error colour, `NET POLICY <STATE>` (error colour unless ok/ready/active).
   Tapping a card sets `sel = 'node:<name>'`: the identity card becomes the node's (every field,
   local path, conditions, taints, network, its alerts with Acknowledge / Silence), `Show pods ·
   N` opens the fleet table with every workload's pods on that node (a row opens the workload on
   the map), and the map dims every workload without a pod on the node (host-plane groups
   `host:<name>` stay lit). `estate:node:<name>` in a brief row reaches the card.
2. **Pod dots**: with `pods`, one dot per pod under the glyph (eight per row, two rows, up to
   sixteen; past that the badge), in the pod's node colour (`EstateColors.nodes[color]`), filled
   when ready, hollow when not, an accent tick for restarts; hovering a dot shows a tooltip
   `pod · node · not ready · N restarts`. Without `pods` the `×N` badge stays.
3. **Grid and tiers**: tier bands from the boundaries; namespace boxes as before (the server
   aligns them); captions use the kind.
4. **Flows**: orthogonal routes (`elbowPoints` / `elbowPath` / `arrowHead` in `map_paint.dart`):
   out of the source's route rect (its cell narrowed by 12 a side, 38 above the node, 6 above the
   cell's bottom), a horizontal leg, an elbow rounded by 10, a vertical leg into the target's top
   or bottom, an arrowhead there; a straight run when the cells share a row or column.
   Neighbourhood mode: flows touching the selected or hovered node (or joining two lit workloads
   while a cluster node is selected) at full strength, every other at 15%. The fixtures keep the
   board's drawn polylines.
5. **Readings**: never `—` or a null; with a headline key only `LABEL value` under the name,
   then the caption. A breach shows on the alert chip and the alert ring, not as red numbers.
6. **Rings** (`ringRadius`: the circle clearing the glyph by 3, 17–30): a thin status ring in
   ok → outline, degraded (DEGRADED, STALE) → tertiary, failing (DOWN) → error, unknown → outline
   variant, live only; the pulsing alert ring 4 outside it; selection a 2.4 ring in the primary
   colour 8 outside it with the faint halo, hover a 1.4 one. The dashed selection is gone.
7. **Semantic zoom** (`detailFor(scale)`, live only; the fixtures are the board at every zoom):
   under 0.35 the namespace boxes carry `quantlay · 6 workloads · all healthy` / `· 2 alerts` and
   nothing is drawn inside them (no glyphs, no flows, no contours); 0.35–0.6 glyphs, rings and
   names only; from 0.6 everything. The viewport's default fit is to the board's width with the
   top in view (`widthFitScale`); a double-tap on a namespace box (or on a node inside one, two
   taps within 400 ms, no single-tap delay) flies the camera to the box in 420 ms with M3's
   emphasized-decelerate (`fitRectMatrix`); the Fit button and `0` return to the width fit.
   Wheel, pinch and `+ − 0` stay.

Repaint discipline: the painter's key carries the hover and the detail level; the level changes
only when the scale crosses 0.35 or 0.6 (a `ValueNotifier` on the camera), so panning repaints
nothing; the label cache and the contour field (keyed on the selected cluster node too) stay.

Left for the service: nothing on the map acts on a node (cordon and drain are not wired); the
pod dots' node colours need `k8s.nodes[name].color` for the pod's node name, else the dot is ink.

## The ML workspace: Dagster runs and assets (2026-10-02)

The owner's ask: an ML workspace view of Dagster runs and assets, read through Dagster's GraphQL
API on the webserver, with links into the Dagster UI. The ops service reads Dagster and adds an
optional `ml` block to `GET /api/estate`; the client draws it on the nodes of namespace `ml` (the
Dagster webserver and daemon, its Postgres, the code locations: group `ns:ml` or an id
`k8s:ml/…`, `ServiceNode.inMlNamespace`). Those nodes' `reading.headline` and their alerts
(`RUN FAILED · NFLVERSE_INGEST (LAB)`, `CHECK FAILED · …`, `ASSET LATE · …`, `CODE LOCATION DOWN
· …`) come down like any node's and render through the existing headline and alert code. The
fixture that pins the shape is `mlJson()` / `liveEstateWithMlJson()` in `test/helpers.dart`
(the values Dagster held on 2026-10-02).

**Contract keys the client reads** (`MlWorkspace.fromJson` in
`lib/console/model/estate_data.dart`; every key optional, a key of the wrong shape reads as absent
and never fails the estate)

| Key | Read as | Absent |
|---|---|---|
| `ml` | `Estate.ml` (`MlWorkspace`) | nothing ML shows anywhere |
| `ml.uiUrl` | "Open in Dagster ↗" (a new tab) | no Open link |
| `ml.readAt` (epoch s) | `read HH:MM` beside the link; the moment the ages count from (`MlWorkspace.ageWords`: `5m ago`), so the service's clock dates the runs | ages count from the reader's clock |
| `ml.error` (str) | one muted line `Dagster not read · <error>` and the Open link, nothing else; "Show all" stays the pods | — |
| `ml.locations[] {name, env, status, error, deployed, url}` | LOCATIONS, one row each: `name · env`, then LOADED (ink), NOT DEPLOYED (muted, whatever the load error), or ERROR in the error colour (only a deployed location) with its error under it; the error is in the row's tooltip; a row opens `url` | `deployed` absent = deployed |
| `ml.runs[] {id, id8, job, status, location, env, startedAt, endedAt, durationS, pool, schedule, launchedBy, url}` (newest first, ≤ 20) | RUNS, the last 6: a status chip, the job, `env · duration · age`; the tooltip says `Run id8 · schedule … · pool …` or the launcher; a row opens `url`. `MlRun.statusKind`: SUCCESS → ok, STARTING/STARTED → running, QUEUED/NOT_STARTED → queued, FAILURE → failed, CANCELING/CANCELED → cancelled, anything else (MANAGED) → unknown. `durationWords`: `16.3 s`, `2m 05s`, `1h 02m` | `id8` = the first 8 of `id`; a queued run shows only its env |
| `ml.counts {queued, running, succeeded24h, failed24h}` | the RUNS caption: `RUNS · 1 RUNNING · 2 QUEUED · LAST 24 H · 1 SUCCEEDED · 3 FAILED` (running and queued only when > 0) | `RUNS` |
| `ml.pools[] {pool, limit, running, queued}`, `ml.maxConcurrentRuns` | POOLS: `gpu 0/1 · ingest 0/1 · refresh 0/1` (running/limit, `· n queued` after a pool where runs wait), then `max 3 runs at once` | each line left out; a null limit reads `—` |
| `ml.assets[] {key, group, location, lastMaterializedAt, lastRunId, partition, minutesLate, checks[] {name, status}, url}` | ASSETS · `n OF m MATERIALIZED`: the materialized ones (late or with a failed check first, then the newest; 8 at most, then `+n more materialized`) with their age, a chip per check (`✓` SUCCEEDED, `✗` FAILED/EXECUTION_FAILED, `…` IN_PROGRESS, `–` SKIPPED) and `LATE 12m` when `minutesLate > 0`; then one muted line `+10 never materialized`; a row opens `url` | — |
| `ml.schedules[] {name, location, cron[], timezone, status, nextTickAt}` | SCHEDULES: the name, RUNNING/STOPPED, `next HH:MM` in the reader's time zone (`clockWords`, as everywhere in the console); the name and the crons with their zone in the tooltip | — |
| `ml.sensors[] {name, location, status}` | under the schedules when any (caption `SCHEDULES · SENSORS`) | — |

**What the client does** (`lib/console/panels/ml_workspace_section.dart`, `estate_panel.dart`,
`overlays/table_view.dart`, `console_state.dart`)

1. **The Now tab of an ml node** carries `ML WORKSPACE · DAGSTER` above the generic readings, in
   the panel's runner captions and list rows (a hairline under each; a row with a page is one
   link, its status word included, for a screen reader). Other nodes and the other tabs are
   unchanged.
2. **"Show all" on an ml node** (with Dagster read) opens the fleet table as the runs table:
   RUN · JOB · STATUS · ENV · POOL · STARTED · DURATION, every run the service sent, a FAILURE in
   the table's accent, STARTED as the reader's clock with the age (`02:20 · 33m ago`); a row opens
   the run in Dagster. The header switches between `Pods` and `Dagster runs`; the Runbook's READ
   step still opens the pods (`ConsoleState.showFleet(id, runs:)`, `fleetRuns`).
3. **Links** open in a new browser tab through one opener: `ConsoleState.openLink`
   (`Future<void> Function(Uri)`), by default `ConsoleState.openInNewTab` = url_launcher's
   `launchUrl(uri, webOnlyWindowName: '_blank')`; tests inject their own and read the URLs.
   `ConsoleState.openUrl(url, what:)` follows http(s) only and says `No link for …` or `Could not
   open … · url` in a toast. The Changes tray's `Open PR ↗`, `Review on GitHub ↗` and `Merge on
   GitHub ↗`, and the code view's `Open in GitHub ↗`, open the pull request the same way (they
   copied it before); the copy stays as the card's secondary icon button (`Copy link`).
4. **Permalink on load**: `?sel=` in the page URL (`Uri.base`; `ConsoleState.initialUri`, injected
   in tests) is read once, when the first live estate arrives, and selects that node when the
   estate has it: a map node by id (`?sel=k8s:ml/dagster-dagster-webserver`, encoded or not) or by
   name, a cluster node as `node:<name>` or by its name; `#/?sel=…` reads too. The console opens on
   the Estate view's Now tab with the brief closed, so a shared link (or the platform session's
   screenshot) lands on the node; an unknown id changes nothing, and later polls never move the
   reader's own selection. The Share popover's permalink is unchanged (it names a map node by name,
   which resolves too).

**On the web**: Flutter's `RenderParagraph` keeps its intrinsics measurement across a font change,
and a chip sizes itself from it, so a chip first laid out while the bundled IBM Plex Mono was still
loading kept the fallback face's width and cut its word ("FAILU…"). `MlStatusChip` rebuilds its
chip under a new key on every `fontsChange`. Anything else that sizes text by intrinsics before the
fonts land (other chips, dropdown widths) can show the same; awaiting `GoogleFonts.pendingFonts`
before `runApp` would cure it app-wide.

Verified 2026-10-02 against a build served beside a fake ops service in headless Chromium:
`/?sel=k8s:ml/dagster-dagster-webserver` opened on the node with the brief closed, and Open in
Dagster, a run row, a location row, an asset row and a runs-table row each opened their Dagster
URL in a new tab.

## The data lake: Garage buckets, prefixes and pollers (2026-10-02)

The owner's ask: map the new `datalake` namespace (Garage S3, the shared home for raw and curated
data: `bronze` for the source pollers' raw drops, `silver-*` / `gold-*` curated per env) as a
PLATFORM band item with bucket sizes, the last write per prefix and the pollers' CronJob health.
The ops service reads Garage's admin API v2 (`GetClusterHealth`, `GetClusterStatus`,
`ListBuckets`, `GetBucketInfo`, with the scoped `garage-admin-reader` token) and lists prefixes
over S3 with the `console-reader` key, and adds an optional `lake` block to `GET /api/estate`; the
client draws it on the nodes of namespace `datalake` (group `ns:datalake` or an id
`k8s:datalake/…`, `ServiceNode.inLakeNamespace`). Those nodes (the Garage StatefulSet
`k8s:datalake/garage` with its headline `stored 1.2 GB · 340 obj`, the pollers' CronJobs
`k8s:<ns>/<name>` with `kind: "CronJob"` and a `last run` headline) and the alerts (`LAKE DEGRADED ·
1/2 NODES`, `LAKE NODE DOWN · GARAGE-1`, `LAKE DISK LOW · SPARK1`, `POLLER FAILED · ODDS`, `POLLER
LATE · ODDS`) come down like any node's and render through the existing headline and alert code.
The fixtures that pin the shape are `lakeJson()` (the values Garage held on 2026-10-02: healthy,
two nodes up, five empty buckets with their grants, no pollers), `lakeRichJson()` and
`liveEstateWithLakeJson()` in `test/helpers.dart`.

**Contract keys the client reads** (`LakeWorkspace.fromJson` in
`lib/console/model/estate_data.dart`; every key optional, a key of the wrong shape reads as absent
and never fails the estate; times are epoch seconds, and an ISO stamp reads too)

| Key | Read as | Absent |
|---|---|---|
| `lake` | `Estate.lake` (`LakeWorkspace`) | nothing lake shows anywhere |
| `lake.readAt` | `Garage v2.4.1 · read HH:MM` under the caption (the version when every node runs the same one); the moment the ages count from (`LakeWorkspace.ageWords`: `4m ago`), so the service's clock dates the writes | ages count from the reader's clock |
| `lake.error` (str) | one muted line `Lake not read · <error>`, nothing else; "Show all" stays the pods | — |
| `lake.health {status, knownNodes, connectedNodes, storageNodes, storageNodesUp, partitions, partitionsQuorum, partitionsAllOk}` | HEALTH: `healthy · 2/2 nodes · 256/256 partitions`, the status word in the error colour unless `healthy`; nodes = storage nodes up of the layout's (else connected of known); partitions = those with a write quorum, then `· 128/256 all replicas up` when fewer have every replica up; every count in the tooltip | `Health not read`; a missing status reads `not read`, muted |
| `lake.nodes[] {hostname, zone, isUp, capacity, dataAvailable, dataTotal, metaAvailable, metaTotal, version, lastSeenSecsAgo}` | NODES, one row each: `garage-0 · spark1`, UP (ink) or DOWN (error colour, with `last seen 5m ago`); the data disk's free share as a 6 px bar the way the node strip draws its disks (ink; the error colour under a tenth free, kubelet's default DiskPressure line; the outline while the node is down) with `1.0 TB free of 4.0 TB`; version, layout capacity and the metadata disk in the tooltip | `No nodes read`; `data not read` and no bar |
| `lake.buckets[] {name, objects, bytes, unfinishedUploads, created, lastWrite, grants[] {key, read, write, owner}, prefixes[] {prefix, objects, bytes, lastModified, truncated}}` | BUCKETS · `5 · 250 OBJ · 968 MB` (`5 · ALL EMPTY`): the name, `250 obj · 968 MB · 4m ago` (`empty · no writes yet`); under it its 4 newest prefixes, indented, `240 obj · 18 MB · 4m ago` (`240+` when the listing stopped at its cap), then `+n more` muted; then its grants in the house caption style, `sources-poller rw · ml-lab r · …` (Garage's letters r, w, o); the day it was created and any unfinished uploads in the tooltip | `No buckets yet` |
| `lake.pollers[] {name, namespace, schedule, suspended, lastScheduleAt, lastSuccessAt, active, lastJob {name, status, startedAt, finishedAt, durationS} \| null, late}` | POLLERS (the failed, the late and the suspended counted in the caption: `POLLERS · 1 FAILED · 1 LATE`): the name (`· <namespace>` outside datalake), a chip for the last Job in the runs' colours (SUCCEEDED ink, RUNNING tertiary, FAILED error), a LATE chip (tertiary) and a SUSPENDED chip (muted); under it the schedule in words (`*/10 * * * *` → `every 10 min`, any other cron as written) and `last success 4m ago` or `no success yet`, `no runs yet` without a Job, `1 running` while `active`; the cron, the last Job with its duration and the last schedule in the tooltip | `No pollers yet` |
| `lake.endpoints {inCluster, region, lan[], lanTransitional}` | ENDPOINTS: the `cluster` URL, the `LAN` URLs with one TRANSITIONAL chip while `lanTransitional`, the `region`; words, not links | no ENDPOINTS |

**What the client does** (`lib/console/panels/lake_section.dart`, `estate_panel.dart`,
`overlays/table_view.dart`, `console_state.dart`)

1. **The Now tab of a datalake node** carries `DATA LAKE · GARAGE` above the generic readings,
   with the ML section's placement and styles (runner captions, list rows with a hairline under
   each, `MlStatusChip`). Nothing in it is a link, as the lake has no UI: no row takes a tap.
   Other nodes and the other tabs are unchanged.
2. **"Show all" on a datalake node** (with the lake read) opens the fleet table as the prefixes
   table: BUCKET · PREFIX · OBJECTS · SIZE · LAST WRITE, every bucket's prefixes, the newest write
   first, LAST WRITE as the reader's clock with the age (`05:11 · 4m ago`); no row is bad and none
   takes a tap. The header switches between `Pods` and `Prefixes`
   (`ConsoleState.showFleet(id, prefixes:)`, `fleetPrefixes`); the Runbook's READ step still opens
   the pods.
3. **A CronJob node** (any namespace): its caption reads CRONJOB (`ServiceNode.caption`, the kind
   in capitals), and the identity card says its headline (`last run 4m ago`) above its detail,
   where the service puts the schedule, the last success and the last Job's status.
4. **Words**: `bytesWords` goes on to TB (decimal units throughout: kB, MB, GB, TB);
   `countWords` (`340`, `12.3k`, `1.2M`); `LakePoller.scheduleWordsOf`; the ages are the ML
   section's, counted from the read.

Verified 2026-10-02 against a release build served beside a fake ops service in headless Chromium:
`/?sel=k8s:datalake/garage` and `/?sel=k8s:datalake/odds` opened on the nodes with the section and
"Show all" on the prefixes table; the first look narrowed the endpoints' label column, which wrapped
`in cluster` and cut the LAN URLs in the real faces.
