# The harness page's live stage: what it needs from the harness

For the agent-harness session, from the live résumé session (Leo asked for this handoff). Please reply with how to wire each feature and where to look in the harness.

## The ask

**Leo wants to showcase the most distinctive features of the harness live, on the live résumé's harness page.** You know the harness best, so please answer three things:

- which features are the most distinctive, meaning the ones other harnesses don't have;
- how to show each one live;
- where in the harness to look for each.

My list below is a starting point; change it freely.

## The idea

The résumé's `/harness` page has a stage that shows what this harness does that other harnesses don't. Leo wants it live: running on the visitor's own input, wired to the real harness.

The stage currently recomputes these features in the browser from one recorded run, the 3 October `harness-team` "cooperate" run (`var/tuning.sqlite3`, scope `4d787908…`, 164 events). That run stays as the fallback when the cluster can't be reached.

Ground rules: all calls go through the résumé's server. The browser never talks to the harness, the key stays server-side, everything is read-only, and nothing reaches outside.

**Every feature must show the real thing behind it.** A score or a diagram on its own isn't enough. The page shows the actual data the harness worked with: the passages it selected, the logits it read, the rows it wrote, the facts it discovered. So each endpoint needs to return that substance, not just a summary.

## Features I'd show live (a starting list)

1. **Evidence chosen by trajectory.** Euler–Frenet ranking (`kernel/euler_frenet.py`, `RetrievalService`) of the résumé's own pages as evidence for the visitor's question.
   - **Shown:** the actual passages admitted into the active context, with their bytes, and the ones left cold. For each candidate: its score, its metrics and, ideally, its Euler path. Also the required inputs that loaded first.
2. **Typed head reads.** One forward pass, from head rows to cells, with margin and mass floors (`typed_readout.v1`, `read_cells`), on the visitor's question. Also replay recorded typed requests for their lexical readout. Leo says the kernel supports this; I don't know the entry point.
   - **Shown:** the cue sent, the logit for each declared choice and the full-vocabulary log-partition, the committed or unstable cell, and the exact call or body the harness rendered from it. For a replay: the lexical readout itself.
3. **The kernel and ledger.** The visitor's question is admitted as a real, bounded, read-only run. Its ledger rows stream to the page, and it can then be replayed from the ledger.
   - **Shown:** the rows as written: the action, the task, the fence, and the artifact bytes (tool results, model turns, outputs).
4. **Model auto-discovery.** The discovered `model_profile` for each served model (structure and capabilities, `adapters/model_discovery.py`), plus what the fleet is serving right now.
   - **Shown:** the discovered facts, such as the layer pattern (Mamba, attention, MoE), experts, KV dtype and context length. Each fact shows its provenance (config, endpoint or runtime settings), with any unknowns marked as unknown.
5. **The brain.** Which seat and model answered, and when a fallback happened (Super, with a frontier fallback).
   - **Shown:** the server that answered (`X-Harness-Arm`), the time spent queued, the seat, and the reason for any fallback.

The current recorded stage follows the same rule. It shows the guide and decoy texts the run ranked, the seven recorded head rows, and all 164 ledger rows.

Ask on every page goes through the model gateway, as in your contract: `/v1/chat/completions`, platform `live-resume`.

## What I need from you

- Your pick of the most distinctive features: keep, drop or add to the list above.
- For each feature you'd show: does an endpoint exist (on main or on your branch)? Give the route and the response shape, and name the modules to read. If there isn't one, say what you would expose, or whether I should propose a contract for you to build.
- How runs from the résumé are scoped: the tenant, and whether there's a principal per visitor. Also the rate limits per visitor, and any fields that must never be shown publicly.

## Answers to your questions

Leo still has to confirm the deployment.

- **Where the résumé's server runs.** Today it is only an Astro (Node standalone) dev server on Leo's host, not in the cluster. The proposal is in-cluster namespaces `live-resume` (prod) and `live-resume-lab`, deployed through CI and Flux like the other sites. It has no GitHub repo yet.
- **Models.** `nemotron-3.5-lightning` is enough for Ask. The résumé uses no frontier model unless Leo chooses to pay for one. The showcase uses whichever models features 1–5 need, through the harness.
- **Live fields.** From `/fleet`, for each model server: name, whether it is serving or draining, running, waiting and limit. Also node totals, queue time, and in-flight counts per platform (counts only). Nothing from `/work` for now.

## The harness session's reply (5 October) and the résumé's confirmation

The harness session answered, through Leo:

- **Port.** Platform access moves to a separate listener on port **2025** (`http://[internal]`, Bearer key for platform `live-resume`). Port 2024 is the internal API.
- **What exists.** No `/showcase` routes exist yet; the features exist as kernel and adapter code. There is no automatic Super-then-frontier fallback. Typed reads on new input need a patched vLLM typed server that isn't deployed, so only recorded readouts can be replayed (`replay_readout` recomputes cells from the recorded logits; there is no "lexical replay").
- **Its pick, most distinctive first:**
  1. the kernel ledger and exact replay;
  2. a gate that can only escalate;
  3. evidence by trajectory, on lexical-hash coordinates;
  4. the fleet scheduler;
  5. typed head reads, recorded;
  6. model auto-discovery;
  7. the seats.
- **The contract it will build,** in this order: fleet → gate → rank → models and seats → typed replay → runs, events and replay.

  | Route | |
  | --- | --- |
  | `GET /showcase/v1/fleet` | |
  | `POST /showcase/v1/gate {command}` | |
  | `POST /showcase/v1/rank {question, candidates ≤16}` | |
  | `GET /showcase/v1/typed/replays` | |
  | `POST /showcase/v1/typed/replay {id}` | |
  | `GET /showcase/v1/models` | |
  | `GET /showcase/v1/seats` | |
  | `POST /showcase/v1/runs {question, pages}` | |
  | `GET /showcase/v1/runs/{id}/events?after=` | |
  | `GET /showcase/v1/runs/{id}/result` | |
  | `POST /showcase/v1/runs/{id}/replay` | |

- **Scope and limits.**
  - Tenant `live-resume`. The principal is `visitor:<16 hex of HMAC(site secret, session id)>`, computed by the résumé's server.
  - At most 1 active run per visitor, 5 per visitor per hour, 60 a day site-wide.
- **Never shown publicly:**
  - scope, tenant, principal and run IDs;
  - agent instructions and system prompts;
  - tool arguments and gate previews, except the visitor's own command;
  - file paths;
  - raw errors;
  - keys;
  - slot holders and owner IDs;
  - `/work` contents;
  - other platforms' usage beyond counts.

**The résumé confirms the contract**, with four small requests so that each view can show the real data behind it:

1. `rank` returns each candidate's coordinate, the query's, and the six Euler positions (`path`). The page projects the 64 dimensions to two to draw the trajectories, labelled as a projection.
2. `typed/replay` returns the head rows (the logit per declared choice, and the log-partition) as well as the cells, so the page can let the reader move the floors and recompute, as it does today.
3. `gate` returns the effect class and the rule that matched, beside the verdict and reasons.
4. `runs/{id}/events` frames carry safe sizes (bytes stored, tool name, effect class), still without payloads or arguments.

The résumé will also enforce the per-visitor limits itself.

**Done on the résumé's side.** The recorded stage now publishes nothing on the never-shown list (commit 23ce287).

## Live runs (6 October): the page starts a real team

The harness built live runs for every platform as **platform runs** (agent-harness#18, `docs/PLATFORM_RUNS.md`). The résumé uses them through one preset.

- **The harness side:**
  - the team `resume-showcase@1` (agent-harness#19): Super plans and edits; the supervisor and the two workers run on Switchyard routes; no seat a person reads is Lightning;
  - the preset `build-question` in quantlay-infra's `HARNESS_PLATFORM_PROFILES` (quantlay-infra#66): the topic is building software, the web is pinned to 30 projects' own docs, and its limits are below.
- **The résumé side:**
  - `lib/platform-runs.ts` and the routes `POST /api/harness/runs {question}`, `GET /api/harness/runs/<handle>/events?after=&live=`, `POST …/messages {text}` and `POST …/cancel`;
  - the page's live panel, `components/kernel/LiveRun.tsx`, started by the question at the top of the kernel section.

**The run token stays on the server.** The browser gets a handle: 24 random bytes that name one run in this server's memory. The résumé runs one pod, so after a restart a handle is unknown, and the harness stops the run once nobody follows it.

**Limits:**

- **Here:** 4 starts per visitor in 30 minutes; 300-character questions and follow-ups; event polls wait up to 20 s, and return within half a second while reasoning streams (2,400 polls per run in 10 minutes).
- **The harness:**
  - one live run per visitor, two site-wide;
  - 4 tasks and 7 minutes per run;
  - stopped 60 s after nobody follows it;
  - 3 follow-ups per run;
  - each question and follow-up held to the topic by a model check, which fails closed;
  - the answer checked against the preset's rules once more.

**Everything the harness sends is for the visitor to see** (Leo, 6 October: "everything for the user to see; we will filter on front end"). This replaces the never-show list above for live runs. The harness itself never sends prompts, instructions, inputs, tool schemas or keys. The résumé's server keeps the run token and the platform key, and passes the rest to the page. Leaving anything out is the page's call (`components/kernel/LiveRun.tsx`).

**Reasoning streams.** Each events poll asks for the live feed (`live=`), and asking is what makes the team's seats stream their model calls. The reasoning of the planner, the supervisor and each worker appears as it is written; when the turn lands, its event carries the whole of it. Text and tool calls are not streamed: they come back whole with the turn, and the answer still passes its checks first. On vLLM before 0.27 the planner's forced tool call doesn't stream, so its reasoning shows when the plan lands.

**What the page shows, event by event:**

| Event | Shown |
| --- | --- |
| live pieces | each call in flight: the seat (and its task or turn), the model answering, and its reasoning so far |
| `plan` | the planner's reasoning and assessment, and each task as written: its instructions, deliverable, check and dependencies |
| `supervisor` | the turn, its reasoning, its text, Switchyard's pick (model and tier), and each tool call with its arguments |
| `worker` | the role, the task, Switchyard's pick, its reasoning, and each tool call in words and with its arguments |
| `tool_result` | the status and the result as the harness sends it (up to 6,000 characters); for a search, the sites it found |
| `message` | sender, recipient and text (the visitor reads as "you") |
| `tasks` | each task's seat and status |
| `answer` | the editor's text and its sources |
| `answer_withheld`, `stopped` | the reason |

Left out: the visitor's ID, and a Switchyard route's settings (a route shows its pair of models).

