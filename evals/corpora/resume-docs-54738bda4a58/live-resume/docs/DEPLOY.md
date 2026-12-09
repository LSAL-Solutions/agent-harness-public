# Deploying the live résumé

For the platform agent, which builds the deployment from this repository. The site runs only inside the cluster: Ask calls the harness's model gateway, which admits only labelled namespaces.

## What it is

Astro 7 with the Node adapter in standalone mode. Pages are prerendered to static HTML. One route runs on the server: `POST /api/ask`. There's no database and no storage of its own; nothing about visitors is kept. (The Lab keeps one number, Haiku's spend for the day, in the agent server's store: see "The Lab".)

| | |
| --- | --- |
| Build | `npm ci && npm run build` (Node 22 or later), producing `dist/` |
| Run | `node dist/server/entry.mjs`, with `HOST=0.0.0.0` and `PORT=4321` |
| Health | `GET /` returns 200. It is rendered per request: the root chooses its site by host (below) |
| Image | `Dockerfile`: `dist/` and the production `node_modules` on `node:22-bookworm-slim`, running as uid 1000 on a read-only filesystem (the Deployment gives it an empty `/tmp`). Built and promoted by CI on every push to `main` |

## Environments

The résumé server runs in namespace **`personal`**, created by quantlay-infra#54 (merged), as Deployment `live-resume` (quantlay-infra `platform/personal`). CI/CD deploys it: every push to `main` builds the image on the `live-resume` runners (`.github/workflows/image.yml`) and `ci/promote.py` commits its digest to `platform/personal/kustomization.yaml`, which Flux applies. Nothing is built or pushed by hand. No lab environment is set up.

| | Production |
| --- | --- |
| Namespace | `personal` (quantlay-infra#54) |
| Branch | `main` |
| OpenBao tree | `[internal]` |
| Hostname | owner to choose |

## Configuration

**Runtime secret.** The key comes from Secret `live-resume`, mounted whole as environment variables. ExternalSecret `live-resume` (quantlay-infra#54) projects `[internal]` into it. The route reads it server-side with `astro:env/server` `getSecret`; it is never a `PUBLIC_` variable.

```yaml
envFrom:
  - secretRef:
      name: live-resume
```

| Variable | Value |
| --- | --- |
| `HARNESS_GATEWAY_KEY` | From the Secret: the `live-resume` platform key, sent as the bearer |
| `HARNESS_GATEWAY_URL` | Optional. It defaults to `http://[internal]/v1` |
| `HARNESS_ASK_MODEL` | Optional: Ask's model. It defaults to `nemotron-3-nano-omni` (Omni, the chat lane) |
| `HARNESS_DEMO_MODEL` | Optional: the harness page's live demo, once it calls the gateway. It defaults to `nemotron-3.5-lightning`, because it's faster |
| `ESTATE_TOKEN_KEY` | From the Secret: the Ed25519 private key (base64 PKCS#8 DER, `kid` live-resume-1) that signs visitor tokens for the estate console's visitor view. It is managed in quantlay-infra (`platform/estate-visitor/keys.py`), which keeps the private key in `[internal]` and the public key beside the visitor's RBAC and in the ops config. Rotate it only there (`keys.py new --rotate`), so both halves change together |
| `ESTATE_VISITOR_URL`, `ESTATE_VISITOR_API` | Set on the Deployment by quantlay-infra: the console's visitor port, `estate-console.quantlay-ops:8081`, at `/visit/` and `/visit/api/`. Never the owner's `:8080` or the ops API `:8710`, which no visitor token guards |
| `ASC_ISSUER_ID`, `ASC_KEY_ID`, `ASC_PRIVATE_KEY` | From the Secret: the App Store Connect API key for TestFlight access (role App Manager): the Issuer ID, the Key ID, and the `.p8` as PEM or base64 PKCS#8 DER. Without them TestFlight access is off |
| `TESTFLIGHT_GROUP_FIELD_APP`, `TESTFLIGHT_GROUP_AXIS_LEARNING`, `TESTFLIGHT_GROUP_QUANTLAY` | The external TestFlight group's id for each app. An app without one isn't offered; with none set, TestFlight access is off |
| `TESTFLIGHT_DAILY_LIMIT` | Optional: invitations a day across everyone. It defaults to 50 |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | Optional, from the Secret (fields of `[internal]`): the Cloudflare Turnstile widget for `lcoleman.myliveresi.com`. The TestFlight form's bot check is on when both are set, and so is the Lab's: it needs both for live runs (its recorded runs need nothing). See "The Lab" below |
| `ASC_API_BASE` | Optional, for tests: a stub in place of `https://api.appstoreconnect.apple.com` |
| `AGENT_SERVER_URL`, `AGENT_SERVER_KEY`, `AGENT_ASK_ID` | Set by quantlay-infra (`platform/personal/20-live-resume.yaml`). The Lab uses the same URL and key, as platform `resume` in tenant `resume-visitors`, to run the two eval arms and to keep its spend counter in the agent server's store |
| `LANGFUSE_TRACES_URL` | Optional, public (not a secret): where the agent server's traces open in Langfuse, up to the traces list, e.g. `https://langfuse.ctechgrp.com/project/<projectId>/traces`. `GET /api/agent` hands it to the landing's chat, which links each answer to `<this>/<trace id>` (the trace id is the first 16 bytes of SHA-256 of the run id, hex). Read per request, so setting it needs no rebuild; unset, the chat shows no trace link. Until the agent server records public traces for Ask (agent-protocol `APS_LANGFUSE_PUBLIC_AGENTS`), a visitor who opens the link meets Langfuse's sign-in |
| `AGENT_TENANT` | Optional: the key's tenant, the first label of the spend counter's store namespace. It defaults to `resume-visitors` |
| `PROMETHEUS_URL` | Set by quantlay-infra: `http://[internal]/prom`. Where the Lab's serving numbers come from; without it `/api/lab/sparks` answers 503 |
| `LAB_HAIKU_DAILY_USD`, `LAB_SUPER_SLOTS`, `LAB_PAIRS_PER_DAY`, `LAB_TIMEOUT_SUPER_S`, `LAB_ALLOWED_HOSTS` | Optional Lab settings: Haiku's spend cap per UTC day (20), Super runs at once for the public (2), live pairs a day across everyone (300), a Super run's wall-clock limit in seconds (200), and the hostnames a Turnstile token may be solved on (`lcoleman.myliveresi.com`) |
| `ASK_*` | Optional settings for Ask's chat guard (`src/lib/ask-guard.ts`; `src/lib/ask-config.ts` has the list and the defaults). The chat runs on the agent server only with `AGENT_SERVER_URL`, `AGENT_SERVER_KEY` and the Turnstile pair (the Lab's); without the pair `GET /api/agent` says `agent: false` and the chat answers through `/api/ask`. Defaults: a session lasts 60 minutes and 20 questions; a conversation holds 12; an address gets 10 questions in 10 minutes, 60 a UTC day, 10 new conversations an hour; everyone gets 1,500 questions a UTC day and an estimated US$5 (`ASK_DAILY_USD`, at `ASK_USD_PER_RUN` = 0.004 a run); 6 runs at once with 6 more waiting up to 20 s (`ASK_SLOTS`, `ASK_QUEUE`, `ASK_QUEUE_WAIT_S`); `ASK_ALLOWED_HOSTS` lists the hostnames a Turnstile token may be solved on (`lcoleman.myliveresi.com`) |

The `live-resume` profile (agent-harness#9) allows the fleet's chat models, priority 3, 4 requests at once (two per lane), 1,024 completion tokens and a 20-second queue. Each caller names its lane in `src/lib/gateway.ts`, and the lane names its model. Ask asks for 400 tokens, for answers of at most 120 words. Omni is a reasoning model, so every call sends `chat_template_kwargs: {enable_thinking: false}`, and any `<think>` block is stripped.

**The key.** No one issues it by hand. The harness keeps a live `live-resume` key at OpenBao `[internal]` and writes it there itself (agent-harness `adapters/key_provisioning.py`, target `{"platform": "live-resume", "label": "site", "path": "personal/prod/live-resume"}`). ExternalSecret `live-resume` brings it into the Secret within 15 minutes. The pod reads it when it starts, so a pod that started before the key existed needs one restart.

Without the key, Ask answers "isn't reachable right now" (503). The rest of the site works.

**TestFlight access.** `/testflight` and `/api/testflight` let a visitor ask to be added to an app's external TestFlight group; Apple then sends the invitation. It is off until the API key and at least one group id are in the Secret (a pod that started before they were there needs one restart). While it is off, `/testflight` says so and offers email, the landing's Field App cell stays "Private iOS app", and `/api/testflight` answers 503 to a POST. Switching it on needs no rebuild: the landing asks `GET /api/testflight` and turns the cell into the link.
- Apple's side: each group's first build must have passed Beta App Review before outside testers can install it, and an app takes at most 10,000 external testers.
- The email is passed to Apple and is not stored or logged. The server keeps a hash of it in memory for a day, to stop repeats. Limits per visitor (3 per 10 minutes), per address (2 a day) and a daily total (`TESTFLIGHT_DAILY_LIMIT`); like Ask's, they are per replica.
- Rotate the key in App Store Connect and in the Secret together.

**Build-time variable.** `PUBLIC_QUANTLAY_EMBED` (a build arg in the Dockerfile) is no longer used: it set the live Quantlay view on the case pages' stages, which are gone.

## Network

- **Gateway access:** #54 labels `personal` with `harness-platform-access: "true"`, so the harness's `internal-agent-service` policy admits it to port 2025 (agent-harness docs/MODEL_GATEWAY.md).
- **Network policy:** #54 deliberately adds no default-deny. The Deployment's manifests bring their own, a default-deny with these rules:
  - ingress on 4321 from the Cloudflare tunnel pods only;
  - egress to kube-dns (`kube-system`, port 53 UDP and TCP) and to `agent-harness/agent-service:2025`;
  - egress to `quantlay-ops` `estate-console:8081` only, the console's visitor port (quantlay-infra#58);
  - nothing else.
- **The Lab's egress** (quantlay-infra `platform/personal/10-networkpolicies.yaml`): the agent server `:2026` (the two arms, and the spend counter's store), Prometheus in `quantlay-ops` `:9090` (the serving numbers), and Cloudflare's published IPv4 ranges on `:443` (Turnstile's siteverify at `challenges.cloudflare.com`, which a NetworkPolicy can't name, so the ranges are the rule; this also fixes the TestFlight form's bot check, below).
- **TestFlight access needs more egress than that:** `api.appstoreconnect.apple.com:443`, and `challenges.cloudflare.com:443` if Turnstile is on. A default-deny policy that lacks them makes the form answer "That didn't work on my side" (502), and the bot check, which fails closed, refuse everyone. Add them to the Deployment's policy in quantlay-infra before setting the secrets.
- The server never calls Quantlay.

**Client IPs.** Behind Cloudflare, `/api/ask` limits each visitor (8 questions per 10 minutes) by `cf-connecting-ip`. With one replica the limit holds exactly; with more, each replica keeps its own count.

## The Lab

`/lab` is public. Its page and six recorded runs need nothing; **live runs** need the agent server and the Turnstile pair. What
protects it is listed in the README ("The Lab"). What to set, and what to look at:

**Turnstile (once, by hand).** Create a Turnstile widget for `lcoleman.myliveresi.com` (managed mode, no other hostname: the server
also checks the hostname and the action `lab` in Cloudflare's answer) and put its site key and secret in OpenBao beside the other
fields of the site's Secret. It needs a Cloudflare API token with Account, Turnstile, Edit, and a Bao login. The secret goes
from Cloudflare's reply into OpenBao without printing:

```bash
curl -sS -X POST "https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT_ID/challenges/widgets" \
  -H "Authorization: Bearer $CF_TURNSTILE_TOKEN" -H "Content-Type: application/json" \
  --data '{"name":"live-resume lab (lcoleman.myliveresi.com)","domains":["lcoleman.myliveresi.com"],"mode":"managed","region":"world","bot_fight_mode":false,"clearance_level":"no_clearance"}' \
  | jq '{TURNSTILE_SITE_KEY: .result.sitekey, TURNSTILE_SECRET_KEY: .result.secret}' \
  | bao kv patch -mount=kv [internal] -
kubectl -n personal rollout restart deploy/live-resume   # the Secret projects within 15 minutes; the pod reads it at start
```

`bao kv patch` merges, so `HARNESS_GATEWAY_KEY` and `ESTATE_TOKEN_KEY` stay. If a secret is ever lost, rotate it:
`POST /accounts/$CF_ACCOUNT_ID/challenges/widgets/$SITEKEY/rotate_secret` and patch the new one in the same way.
Setting the pair also turns the TestFlight form's bot check on (it needs the same egress).

**The spend counter.** Haiku's dollars for the UTC day are kept in the agent server's store, in the namespace
`[resume-visitors, site-lab, spend, <YYYY-MM-DD>]`, one item per site process (its key is a random instance id), and the day's
total is their sum, so a pod that starts while the old one drains never overwrites its count. The site's own filesystem is
read-only and its `/tmp` goes with the pod, which every merge to main replaces; the store is Postgres behind the agent server,
reached with the key the site already holds. Without a readable counter Haiku is off and the Lab runs Super only. To look at
today's count: `POST /store/items/search` with `{"namespace_prefix": ["resume-visitors", "site-lab", "spend", "<day>"]}` as
the `resume` or `evals` platform. To reset it, delete those items.

**Cloudflare, not done here.** A WAF burst rule is the recommended outer guard (the free plan allows one rule, counted per IP over
10 seconds): when `http.request.uri.path` starts with `/api/lab/`, more than 20 requests in 10 seconds from one IP, block for 10
seconds. A pair is one request, so real use never gets near it. The in-process limits do the rest.

**What the Lab is allowed to run.** The agent server's Cedar policy (`agent-server-policy`) forbids anonymous callers and the
events platform's worker runs, and allows the rest by default, so the résumé's key (a named platform in tenant `resume-visitors`)
may run the eval arms. The site is what keeps it to the two arms: the Lab's route builds the run body itself. A Cedar rule that
limited the `resume` platform to `resume-ask`, `resume-ask-eval-haiku` and `resume-ask-eval-super` would back that up on the
server's side; it isn't in place (a run's team members act under the same platform, and nothing here has tested a rule like that
against them).

**What it costs.** Haiku bills to the Anthropic key the agent server already uses for `resume-ask` (the owner's platform key,
`[internal]`); there is no separate key. At the median a Haiku answer is about a quarter of a cent.

## Two sites, one service

The service answers for two hostnames, and the root picks the site by the request's `Host` (`src/lib/hosts.ts`):
- `myliveresi.com` and `www.myliveresi.com`: the Live Résumé product's landing (`src/pages/live-resume.astro`).
- every other host, `lcoleman.myliveresi.com` included: Leo's portfolio (`src/pages/index.astro`).

Both hostnames need DNS records and a Cloudflare tunnel ingress rule pointing at this service. The tunnel must pass the
visitor's `Host` header through, which is cloudflared's default; an `httpHostHeader` override would send everyone to the
portfolio. Only the root changes by host: `/build`, `/testflight` and `/console/` answer on both hostnames.

## Owner decisions still open

- The résumé's public hostname is `lcoleman.myliveresi.com`, and the product's is `myliveresi.com` (above). Quantlay's guided demo also needs it on its return allow list (`QUANTLAY_DEMO_RETURN_ORIGINS`, quantlay#46).
- Whether the résumé gets a lab environment, and if so whether it sits behind Access, as the other labs do.
