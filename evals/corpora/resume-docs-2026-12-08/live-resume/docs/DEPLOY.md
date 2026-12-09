# Deploying the live résumé

For the platform agent, which builds the deployment from this repository. The site runs only inside the cluster: Ask calls the harness's model gateway, which admits only labelled namespaces.

## What it is

Astro 7 with the Node adapter in standalone mode. Pages are prerendered to static HTML. One route runs on the server: `POST /api/ask`. There's no database and no storage; nothing about visitors is kept.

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
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | Optional: Cloudflare Turnstile on the form, on when both are set |
| `ASC_API_BASE` | Optional, for tests: a stub in place of `https://api.appstoreconnect.apple.com` |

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
- **TestFlight access needs more egress than that:** `api.appstoreconnect.apple.com:443`, and `challenges.cloudflare.com:443` if Turnstile is on. A default-deny policy that lacks them makes the form answer "That didn't work on my side" (502), and the bot check, which fails closed, refuse everyone. Add them to the Deployment's policy in quantlay-infra before setting the secrets.
- The server never calls Quantlay.

**Client IPs.** Behind Cloudflare, `/api/ask` limits each visitor (8 questions per 10 minutes) by `cf-connecting-ip`. With one replica the limit holds exactly; with more, each replica keeps its own count.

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
