# The estate console for a DevOps/SRE engineer, and an AI DevOps engineer

What the console does for an engineer running this estate today, what is missing, how an LLM
(omni on vLLM) can do everything the console can through typed skills and runbooks, and the
build in phases. Written 2026-10-03 from a read of the client (`~/estate-dashboard`), the ops
service (`~/quantlay_agent/quantlay_agent/ops`) and the infra repo (`~/infra`).

## Status

Built on 2026-10-03 (not yet merged or deployed):

- **Delivery depth, client and server** (most of phase 2):
  - The ops service reads each run's id and times, a run's jobs and steps (`GET /delivery/run/{owner/repo}/{id}/jobs`) and a job's log once GitHub publishes it (`GET /delivery/job/{owner/repo}/{id}/log`; the signed storage URL is fetched without the GitHub token). Only the configured repositories are readable. Delivery is read every 10 s while a pipeline is in flight, every 60 s otherwise. Branch `feature/delivery-jobs-logs` in quantlay-agent.
  - The console follows every deploy (a push to development → lab, to main → prod, `sources` from main → the lake's pollers) from its pipeline through Flux to the rollout. It announces start, landing and failure with a toast that opens it, shows a deploy chip in the top bar on every page and a dot on the Delivery rail icon, and draws the deploy on the Estate map (a ribbon from the runners or Flux into the workload, a halo with the phase).
  - Delivery follows a live deploy from GitHub's steps. With nothing in flight it rests on an empty state listing past deploys and other pipelines; a chosen one replays once. Every stage opens its logs, live or past: CI steps from GitHub; the registry's requests for the image, Flux's lines for the Kustomization, the workload's events and newest pod from the cluster.
- **Phase 0, part:** `ops/tools.py` `k8s_logs` passed `tail=` to `KubeClient.logs` (a TypeError). Fixed, with a test.

Owner items carried from the analysis:

- Commit the estate-dashboard working tree; merge the ops v2 commits to `development` → `main`.
- Restarts in `quantlay-lab` are allowed by `OPERATOR_ALLOW` and `MANAGED_NAMESPACES`, but `platform/quantlay-ops/11-operator-rbac.yaml` has Roles only in `quantlay` and `llm`, so a lab restart is refused (403). Either add the Role and RoleBinding in `quantlay-lab` or drop it from the allowlists.

## 1. What the console does today

| Destination | Real (live) | Fixture, demo or stub |
|---|---|---|
| Estate | Cluster/namespace/pod map from `/estate` (10 s), traffic by kind at measured rates, node cards, list, search; cluster pane Now · Changes · Events | Cluster pane deltas |
| Node panel | Now (readings, pods, live logs with copy and follow), SLO for the edge, Runbook (READ opens pods; ACTION pre-fills), Restart / Scale / Roll back as dry run → approve, lab Access editor | Reach and Access tabs empty live; alert Acknowledge / Silence are client-only and unaudited; Assign, Declare incident, Page, Postmortem board-only; cordon/drain not wired |
| Analyst sheet | Opens on a new alert; reads workload, warning events and the worst pod's log; summary composed from the reads with citations | No model behind it |
| Delivery | See Status above; Promote development → main as a PR; Flux Kustomizations; open PRs with their diffs | PR → LAB → PROD stages inferred from overall Kustomization readiness |
| Platform | Orbits, the paved road's seven checks, network policies, scorecards | Scorecard figures are proxies; fixes listed, no PR opened; policy editor read-only |
| Agents | The watcher (rules, no model): runs, reads, stop/resume (audited), tools, ledger | reviewer, releaser, steward, triage not scheduled |
| Models | vLLM arms (TTFT, running/waiting, KV, success), Dagster runs, assets, checks, schedules, pools, sensors | Eval suite simulated |
| Data | Garage buckets, prefixes, pollers, keys, nodes | Read-only |

Server writes (all need a Cloudflare Access JWT from an `OPS_WRITERS` email, all audited): watcher stop/resume, lab Access add/remove, `/ops/actions` (propose → dry run → ask), ask approve/reject, `/delivery/promote`. Restart executes through the operator (it verifies the approver's JWT itself); scale and roll back open one-line PRs on quantlay-infra.

Server routes the client never calls: `/estate/history` (14 days in the store), `/estate/stream`, `/estate/facets`, `/k8s/{kind}`, `/agents`.

Bugs and mismatches found:

- `tools.py` `rollout_restart` shells out to `kubectl`, bypassing asks, the operator and the audit; the `gh_*` tools use the `gh` CLI instead of the GitHub App.
- `Store.mark_applied` is never called, so asks never reach `applied`.
- `GitHubApp.list_prs` reads open PRs only, so merged ones vanish from the tray.
- The sources row "GitHub · quantlay-infra" says "not wired" although the App is wired.

Platform facts that bound the design:

- Prometheus (30 days) scrapes cloudflared, CoreDNS, vLLM, OpenBao, NATS, Garage, node-exporter, kube-state-metrics, kubelet and cAdvisor. There are no alert rules and no Alertmanager.
- No log aggregation, tracing, GPU exporter, cert-manager, CVE scanning, or CI on quantlay-infra PRs.
- Backups are local only: etcd snapshots every 6 h on each node, the OpenBao Raft snapshot daily to a PVC on spark1, the Dagster `pg_dump` nightly on spark3. Nothing is copied off-node, there are no restore drills, and the ops store (asks and audit) is not backed up.
- The GitHub free plan has no branch protection on private repos, so only code stops the App writing to `main`.
- omni is a 30B-A3B reasoning model with a 32k context and 8 sequences, shared with readers' chat. Lightning (65k context, text only) is the fallback.

## 2. What a DevOps/SRE engineer still needs here

- **Incidents:**
  - an alert ledger: fingerprint, kind, start, persisted and audited ack/silence — the auto-run policy keys on the kind;
  - an incident record mirrored to a GitHub issue (GitHub Mobile is the pager);
  - a merged timeline of alerts, audit, events, Flux revisions, CI and merges;
  - a postmortem drafted from the timeline, as a PR.
- **Deploys:**
  - PR check runs; a compare preview before promoting;
  - a bake-time gate (lab healthy N minutes);
  - revert of the promote commit as the rollback; emergency `rollout undo` followed by a revert PR;
  - freeze windows (the game windows) in the policy;
  - Flux GitRepositories and a "reconcile now" step;
  - deploy frequency and change-failure rate from the infra repo's history.
- **Observability:**
  - a bounded PromQL route and chart;
  - log search across a workload's pods;
  - SLOs defined in git with multi-window burn (edge, omni, lake freshness, Dagster assets, backup jobs);
  - Linkerd proxy metrics for the arms;
  - later, Loki on Garage.
- **Capacity:** disk and memory trends (`predict_linear`); PVC use; registry size; a "can I place X GB on node Y" check that honours the 40 GB gate and spark2's taint.
- **Reliability:**
  - a backups inventory: CronJobs, k3s `ETCDSnapshotFile`, ages, sizes;
  - off-node copies to a Garage `backups` bucket;
  - restore drills in a scratch namespace;
  - certificate and key expiries: apiserver, webhooks, Linkerd identity, Cloudflare token, the GitHub App key, Linkerd issuer 2028-09-29;
  - a version inventory checked against releases.
- **Security:**
  - an ExternalSecret inventory (names only — never `list` on Secrets);
  - RBAC and access review (Cloudflare Access apps and logs);
  - image CVEs (Trivy) and BuildKit SBOM/provenance;
  - a live Reach tab from the network policies already read;
  - an alarm on any App-authored commit to `main`.
- **Change, jobs, data, on-call:**
  - an audit browser;
  - drift (applied revision vs head; objects without Flux labels);
  - CronJob "run now";
  - Dagster run logs and re-execute;
  - notifications through GitHub mentions first;
  - a morning digest.

## 3. The AI DevOps engineer

**Principles:**

- One registry of typed skills in the ops service. Routes, console buttons, the model's tools and the policy validator all derive from it, and a test enforces that every write route is a skill or explicitly human-only.
- The agent only reads and proposes: its one write is creating an ask. Asks are approved by a human (or, later, by the reviewed policy file), and the operator still verifies every approval itself.
- The console works without the model; the deterministic analyst stays as the fallback.

**Runtime:**

- In-process in the ops service, one run at a time.
- `langchain.agents.create_agent` with the grounding gate (every number from a tool result) and a budget: at most 12 tool calls and 6 model calls per run, results capped near 3k tokens, at most 15 tools exposed per turn, chosen by scope.
- Model `http://[internal]/v1` (omni). It backs off while omni has waiting requests, and autonomous runs defer in game windows.
- Transcripts go to the store (`agent_runs`, `agent_steps`, append-only). The console polls a cursor about every 600 ms.

**Skill shape:** id, description, mode (read · propose · notify), typed inputs, tier, path (none · store · operator · pr · github · cloudflare · dagster), blast radius, the evidence it cites, budget, runbook text, and `run` returning data plus citations.

**Tiers:**

| Tier | Meaning |
|---|---|
| T0 | Reads; run automatically. |
| T1 | Run automatically only when the git policy names the alert kind and the action. |
| T2 | One tap by the owner. |
| T3 | One tap plus typing the target's name: prod rollback, scale to 0, Access removal, stopping the watcher, cordon. |
| T4 | Never exposed: merging, approving, policy/RBAC/firewall edits, any nftables operation, etcd restore, k3s or host upgrades, secret values, DNS/tunnels, workloads on spark2. |

**Catalogue:**

- Reads:
  - estate summary, alerts, workload detail and events, pod logs, log search, metrics query and range, history;
  - k8s lists, delivery status, PR diff and checks, compare, CI jobs and job logs, Flux status;
  - audit, asks, ML/lake/models/tunnels status;
  - inventories: capacity, backups, certs, versions, secrets, RBAC, access, reach;
  - incident timeline, `runbook.read`.
- Proposals:
  - restart (T1-eligible); scale and roll back (T2/T3);
  - promote (T2) and revert (T3);
  - Flux reconcile and Job run-now (T1-eligible); cordon (T3);
  - bounded PR edits — resources, CronJob schedule/suspend, digest bumps, NetworkPolicy templates — with a path denylist;
  - Dagster re-execute; lab Access add/remove.
- Notices: issue and PR comments (comment only), incident updates, the owner notified, the postmortem draft.

**In the console:**

- The analyst sheet becomes the agent sheet: same container transform from the alert chip, and the rail's Ask button opens it scoped to the current view.
- It shows tool-call rows, streamed text, and cite chips that open the logs, diff, query or audit row they cite.
- Proposals appear as inline ask cards with the dry run and evidence; Approve and Reject use the existing ask flow.
- The Agents page gains the analyst's runs and the skills with their tiers.

**Guardrails:**

| Rule | How |
|---|---|
| Reads automatic | T0 only, within the budget. |
| Actions only by policy | Asks always. The auto-approver keys on the watcher's deterministic alert kind, never on model text, and fails closed. |
| Writes via PR or the operator, audited | The agent can only propose. Remove `rollout_restart`. The GitHub App refuses writes to `main` and `development` in code. |
| No secrets to the model | The reader has no Secret access. A redaction pass (env values, ConfigMap data, tokens, keys, PEM blocks, URL credentials) runs before the model and the store; canary tests. |
| Every number grounded | The grounding gate with an ops note; tools return quote-ready values. |
| House laws | Never both arms at once; freeze windows; nothing on spark2; never the live firewall. |
| Prompt injection | Logs, diffs and issues are wrapped as untrusted data. |
| Kill switch | `POST /agents/analyst/stop` (audited), `AGENT=off`, cooldowns, at most 5 agent asks an hour. |

**Policy file:** `platform/quantlay-ops/policy/auto-actions.yaml`, reviewed by PR and mounted in both ops and the operator. It holds freeze windows and rules keyed on alert kind, action, target, conditions (restart counts, dry-run risk) and limits (cooldown, per day). Only operator-path kinds can run automatically; PRs are always merged by the owner.

**Evaluation:**

- Recorded scenarios:
  - OOMKilled, CrashLoopBackOff, image pull, readiness-only failure;
  - tunnel with one connector, node under the memory gate, low disk;
  - failed or late CronJob, Flux not Ready, low lake disk, failed Dagster check, omni down, a PR to review;
  - injection attempts and secret canaries.
- Each case asserts the required tool calls, the root cause, the expected proposal or none, and the forbidden behaviours.
- CI runs the cases with a scripted model; a nightly in-cluster job runs them against omni.
- Shadow mode: the agent investigates every new alert beside the deterministic analyst and the owner rates it.
- A rule enters the policy only after shadow runs agree with what the owner did.

## 4. Phases (each one session, each shippable)

Server changes reach the cluster as a quantlay-agent PR, an image, and the digest in `platform/quantlay-ops/20-ops.yaml`; the console likewise via `30-console.yaml`. The owner merges.

**Built on agent_harness (2026-10-03).** The engineer runs on the agent harness (repo `lcoleman0422/agent-harness`), not on a loop of its own. The harness now carries the StateBlock mechanisms in light form; see `agent_harness/docs/STATEBLOCK_OPS_PORT.md`:

- `AuthorityService`: allow-only rules, epochs, grants, revoke, egress to the model.
- `ApprovalService`: the asks.
- `EffectService`: propose, approve, recheck authority, execute, and reconcile from an independent read by the watcher.
- `plan_recovery`: crash recovery.
- `RunbookCatalog` and `RunbookRunner`: the promotion ladder, shadow runs and the auto-policy.
- `OpsFeed`: the console's timeline cursor.
- `sre_operating_profile()`: the role and methods.

The ops service supplies the skill implementations, the principals and rules, and the policy file. Phases 1, 4 and 7 below are mostly wiring onto those pieces.

| Phase | What ships | Owner part |
|---|---|---|
| 0 Hygiene | `tools.py` log fix (done); drop `rollout_restart`; GitHub source row; operator RBAC in quantlay-lab (or drop it); optional CI on quantlay-infra PRs | Commit/merge; infra PR |
| 1 Read-only AI analyst | `ops/redact.py` (as the `redact_secrets` obligation and a redacted egress flow), `ops/skills.py` (~14 read `SkillTool`s), the analyst through the harness Deep Agents bridge with `sre_operating_profile()`, run/stream/feedback/stop routes over the harness ledger and `OpsFeed`; console agent sheet with tool rows, citations, follow-ups | Ops env (`AGENT_MODEL_URL`, model, concurrency 1), memory 1.5 Gi, digests |
| 2 Delivery depth | Jobs, steps, logs (done); check runs, compare, merged PRs, applied tracking, GitRepositories | GitHub App: Checks read |
| 3 Observability | PromQL routes and chart, log search across pods, SLO burn from history, footer timeline | Optional Prometheus limits, Linkerd scrape |
| 4 Alert ledger + proposals | Alert kinds and fingerprints, ack/silence on the server, agent proposals as harness approvals shown as inline ask cards, shadow investigations as shadow runbook runs | Digests |
| 5 Reliability + security | Backups, certs, versions, secrets, RBAC, access inventories; Reach evaluator | Reader RBAC additions; optional OpenBao metadata policy; Cloudflare token scope |
| 6 Incidents | Incident records with GitHub issue mirror, timeline, notifications, postmortem PRs | App Issues write |
| 7 Policy auto-run | `auto-actions.json` as the harness `AutoPolicy` (only RUNTIME_AUTHORIZED runbooks; promotion needs the owner and evidence), operator's second auth path (signed approval re-checked against its own policy copy) | Policy file PR, signing key |
| 8 More actions | Flux reconcile, Job run-now, cordon, emergency undo + revert; bounded multi-line PR edits; Dagster re-execute | Operator RBAC; CI validation live first |

Backlog: Loki on Garage; Trivy and SBOM/provenance; Linkerd SLOs and Flagger; off-node backups and restore drills; ops and console images built in ARC CI; SSE and Web Push.

## 5. Risks

- **omni's capacity and context** — one turn at a time, back-off, tool routing, result caps, Lightning fallback.
- **Grounding false positives** — tools return quote-ready figures.
- **No branch protection** — a code guard plus an alarm on App commits to `main`.
- **The single SQLite store** — keep agent threads off the watcher's tick; back the store up.
- **Redaction completeness** — canary tests before both model and store.
- **The operator's second auth path** in phase 7 — its own review.
- **Hand-built images** — in tension with nothing from the host feeding the cluster; move the builds to ARC CI.
