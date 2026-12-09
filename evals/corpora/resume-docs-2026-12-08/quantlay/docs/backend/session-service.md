# quantlay.world session service: functional specification

Status: **sunset** (owner, 2026-10-11: "this is being rewritten so just note the functionality and sunset the service and all code related to it"). This document records what the service did, so a rewrite can be built from it alone.

How to read the citations:

- The cited code was removed with this document. Read it at tag `archive/server-2026-10-11` (quantlay `main` at `b5e42ab`), e.g. `git show archive/server-2026-10-11:deploy/session/quantlay_session/session_server.py`.
- `session_server.py:573` and the like mean `deploy/session/quantlay_session/<file>`. `serve.py`, `Dockerfile`, `requirements.txt` and `README.md` mean `deploy/session/<file>`. `test_*.py` means `deploy/session/tests/<file>`. `session.yml` means `.github/workflows/session.yml`.
- `*.dart` files are under `lib/`. §11 gives each file's full path once.
- `infra:<path>:<line>` means the `quantlay-infra` repo at `origin/main` `a162d96`. `infra#185:<path>:<line>` means the unmerged branch `origin/apps/quantlay-session` at `d3e1a8f`.
- "Host" means spark2, as observed on 2026-10-12 around 04:00Z.

---

## 1. Purpose and status

The service was a backend-for-frontend behind quantlay.world's own `/api/` prefix. It was framework-free: Python standard library `http.server` plus `cryptography`. It did five jobs:

1. **Sign-in.** It ran Auth0's authorization-code flow with PKCE as a confidential client. Tokens stayed on the server, encrypted. The browser held only an HttpOnly cookie (`session_server.py:1-22`).
2. **Season Pass and free questions.** It sold a Stripe Checkout one-time payment and kept the pass on the Auth0 user's `app_metadata`. It counted free Desk questions in memory (`billing.py:1-14`).
3. **Reader channels.** It relayed end-to-end-encrypted messages and kept only ciphertext (`channels.py:1-14`).
4. **The Desk chat relay.** It sent questions to the harness agent `quantlay-desk` on the agent server. Without that agent it fell back to the retired typed gateway (`agent_server.py:1-25`, `session_server.py:573-663`).
5. **The chat mic.** It passed audio clips to Whisper on spark3 and returned the text (`session_server.py:527-559`).

### Where it ran

| Where | State | Evidence |
|---|---|---|
| Production process | systemd user unit `quantlay-session` on spark2 (`~/.config/systemd/user/quantlay-session.service`), PID 2716, started 2026-10-06 00:21 EDT. It ran `deploy/serve_session.py` from `~/quantlay_agent` with `~/stateblock_deepagents/.venv/bin/python`. That directory is deleted and the process's cwd shows `(deleted)`. It listened on `[internal]` and `127.0.0.1:8795`. | unit file, `/proc/2716`, `ss -ltnp` |
| Production stores | `/tmp/w9bavVuf/sessions.db` and `/tmp/w9bavVuf/channels.db`. Both files are **deleted but still held open** by PID 2716. On 2026-10-12 they were copied out (integrity ok) to `~/backups/quantlay-session-sunset-2026-10-12/` (0700/0600): `sessions_v2` 2 rows; `channels`, `messages` and `reports` 0 rows each. | `/proc/2716/fd` |
| Production chat mode | Gateway mode. The process environment has no `AGENT_SERVER_URL` or `AGENT_SERVER_KEY`. `--gateway http://127.0.0.1:8700` points at unit `quantlay-gateway`, which has been inactive since 2026-10-11 02:14 EDT. So `GET /api/chat/v1/health` returns `502 {"error":"GATEWAY_UNREACHABLE"}` and the app shows saved answers (§11). | process environ (names only), probe |
| Production routing | quantlay-web nginx (namespace `quantlay`) proxies `/api/`, `/api/chat/` and `/api/channels/` to `http://[internal]`. | `infra:apps/quantlay/overlays/prod/nginx-prod.yaml:129-169`, `infra:apps/quantlay/base/web-cell.yaml:94-134` |
| Lab routing | The lab nginx sends `/api/` to `http://[internal]`. That Service does not exist (it is only on infra#185), so every lab `/api/*` request fails at nginx. | `infra:apps/quantlay/overlays/lab/nginx-lab.yaml:42,127-163` |
| This repo's copy | `deploy/session` (package `quantlay_session`), "unchanged but for the package name" (`__init__.py:3-4`). `session.yml` builds `[internal]/quantlay/session`. The `main` run 38118091903 (2026-10-11 06:32Z) failed at **Tests**, so no image was ever pushed. The fix, quantlay PR #82, is still open. | `gh run view` |
| Cluster app | infra PR #185 (`apps/quantlay-session`) is open and never merged. Its image digests are all-zero placeholders. | `infra#185:apps/quantlay-session/overlays/*/kustomization.yaml` |

### Sunset inventory

These items exist only for this service:

- `deploy/session/**`
- `.github/workflows/session.yml`
- quantlay PR #82
- infra PR #185 and branch `apps/quantlay-session`
- the host unit `quantlay-session` and its environment files `~/.env/{session,auth0,stripe,pass}.env`
- nginx `/api` locations in prod, base and lab
- lab NetworkPolicy `session` and web-cell egress to it (`infra:clusters/lab/networkpolicies.yaml:44-45,56-73`)
- dev relays to `:8795`: `web_dev_config.yaml:6-7`, `scripts/phone_lane.mjs:37-41,217-235`, `infra local-dev/dev.py:259-268`

Client code that calls the service is listed in §11.

State that lives **outside** the service and survives it:

- the Auth0 users' `app_metadata.pass`
- Stripe payments and Checkout sessions
- agent-server threads, keyed by an HMAC visitor id

Nothing in SQLite needs migrating:

- A session is re-created by signing in again.
- Channel messages are ciphertext whose keys exist only in invite links.

---

## 2. HTTP routes

### Rules for every route

| Rule | Behaviour | Cite |
|---|---|---|
| Server model | `ThreadingHTTPServer` with one thread per request and HTTP/1.0 responses, so the connection closes after each response. A method other than GET or POST gets the stdlib's 501. | `session_server.py:736-739` |
| JSON responses | `Content-Type: application/json`, `Cache-Control: no-store`, `Content-Length` | `session_server.py:354-363` |
| Redirects | `302` with `Location` and `Cache-Control: no-store` | `session_server.py:365-371` |
| Logging | None. URLs carry codes and states, so they are never logged. | `session_server.py:346-347` |
| Origin resolution | `proto` is the first value of `X-Forwarded-Proto` (default `http`). `host` is the first value of `X-Forwarded-Host`, else `Host`. If `host` is an `--alias` key, the origin is the alias's value. Otherwise the origin is `proto://host` and must be one of the `--origin` values. | `session_server.py:197-205` |
| Served origin | Required on every route except `POST /api/billing/webhook`. Failure: `403 {"error":"ORIGIN_NOT_SERVED"}`. | `session_server.py:373-377,499-503` |
| CSRF | Every POST except the webhook needs an `Origin` header that is absent or equal to the resolved origin. Failure: `403 {"error":"CROSS_SITE"}`. | `session_server.py:505-506,579-580` |
| Session | Read from the cookie `ql_session`, or `__Host-ql_session` on https origins. A missing or expired session is treated as signed out, never as an error. | `session_server.py:349-352` |
| Client address | First value of `CF-Connecting-IP`, else `X-Forwarded-For`, else the socket peer. Trusted as-is. | `session_server.py:379-380` |
| Unknown path | `404 {"error":"NOT_FOUND"}` | `session_server.py:493,525` |

### Auth

| Method and path | Gates | Request | Responses | Side effects | Cite |
|---|---|---|---|---|---|
| `GET /api/auth/session` | served origin | query `fresh=1` (optional) | `200 {"principal": {"id": str (Auth0 sub), "email": str ("" if none), "displayName": str\|null} \| null, "configured": bool, "pass": {"season": int, "until": "YYYY-MM-DD"} \| null}` | Updates the session's `seen` time. `fresh=1` bypasses the 5-minute pass cache. | `session_server.py:468-471,260-266` |
| `GET /api/auth/login` | served origin | query `returnTo` (a path on this site), `screen=signup` (optional) | `302` to Auth0 `/authorize` with `Set-Cookie` for the flight cookie `ql_auth` (600 s). `503 {"refusal":"SIGN_IN_NOT_CONNECTED"}` when the Auth0 client is not configured. Any other refusal: `400 <payload>`. | none | `session_server.py:480-482,223-239,488-492` |
| `GET /api/auth/callback` | served origin, `ql_auth` cookie | query `code`, `state`, or `error` | Success: `302` to `<origin><returnTo>`, setting `ql_session` (30 d) and clearing `ql_auth`. `?error=…`: `302 <origin>/?signin=failed`. Refusal: `302 <origin>/?signin=<code lowercased>`, for example `sign_in_expired`. | Creates the session row. | `session_server.py:483-491,241-258` |
| `POST /api/auth/logout` | served origin, CSRF | body ignored | `200 {"logoutUrl": "https://<AUTH0_DOMAIN>/v2/logout?client_id=…&returnTo=<origin>" \| null}` and clears `ql_session` (Max-Age=0) | Deletes the session row. No session is required. | `session_server.py:521-524,315-318` |

### Billing

| Method and path | Gates | Request | Responses | Side effects | Cite |
|---|---|---|---|---|---|
| `GET /api/billing/offer` | served origin | none | `200 {"season": int, "until": str, "price": int\|null (cents), "currency": "usd", "freeAsks": int, "freeWindow": "day"\|"week", "available": bool}`. `{"available": false}` only when there is no Billing object, which never happens in `serve.py`. | none | `session_server.py:477-479`, `billing.py:67-69` |
| `GET /api/billing/quota` | served origin | query `owner_ref` | `200 {"unlimited": true}` for an unmetered origin, a pass holder, or no Billing. Otherwise `200 {"unlimited": false, "allowed": int, "used": int, "left": int, "window": "day"\|"week", "resets_at": "YYYY-MM-DDT00:00:00+00:00"}`. | Never spends a question. It reads the session, which updates `seen`, before the unmetered check. | `session_server.py:472-476,268-274`, `billing.py:120-129` |
| `POST /api/billing/checkout` | served origin, CSRF, session | body ignored | `200 {"url": <Stripe Checkout URL>}`. `401 {"error":"SIGN_IN_REQUIRED"}`. `503 {"refusal":"PASS_NOT_ON_SALE"}`. `503 {"refusal":"BILLING_UPSTREAM","detail":"<status> <body ≤300>"}`. | Creates a Stripe Checkout Session (§4). | `session_server.py:511-520`, `billing.py:179-189` |
| `POST /api/billing/webhook` | **no** origin or CSRF check; requires the `Stripe-Signature` header | raw Stripe event, read up to 1,000,000 bytes | `200 {"received": true, "result": "granted"\|"ignored"\|"unpaid"\|"no account"}`. `400 {"refusal": "WEBHOOK_NOT_CONFIGURED"\|"WEBHOOK_STALE"\|"WEBHOOK_SIGNATURE"\|"BILLING_UPSTREAM", "detail"?}`. `503 {"error":"BILLING_NOT_CONFIGURED"}` without a Billing object. | Writes the pass to Auth0 (§4). | `session_server.py:561-571`, `billing.py:191-221` |

### Channels

All channel routes need a served origin; POSTs also need the CSRF check. §5 describes the model.

| Method and path | Gates | Request | Responses | Cite |
|---|---|---|---|---|
| `POST /api/channels` (or `/api/channels/`) | session, plus a Season Pass when Billing exists | `{}` | `200 {"id": str (22 chars), "closeToken": str (32 chars), "created": float (epoch s), "keepDays": 30}`. `401 {"error":"SIGN_IN_REQUIRED"}`. `402 {"refusal":"PAYWALL","offer":<offer>,"detail":"making a channel comes with the Season Pass"}`. `429 SLOW_DOWN` above 20 creations a day. | `session_server.py:407-413`, `channels.py:102-111` |
| `GET /api/channels/{id}` | none | none | `200 {"id","created": float,"last": float,"closed": bool,"seq": int,"keepDays": 30}` | `session_server.py:390-391`, `channels.py:122-125` |
| `GET /api/channels/{id}/messages` | none | query `after` (int, default 0) | `200 {"id","closed": bool,"seq": int,"messages":[{"seq": int,"at": float,"poster": str (16 hex),"nonce": str,"ciphertext": str}]}`. At most 100 messages with `seq > after`, oldest first. | `session_server.py:392-393`, `channels.py:159-165` |
| `GET /api/channels/{id}/events` | none | query `after` (int) | `200 text/event-stream` for up to 1 h (§5) | `session_server.py:394-395,430-455` |
| `POST /api/channels/{id}/messages` | **only the id** (anyone holding the link) | `{"owner_ref"?: str, "nonce": base64url (16–24 chars), "ciphertext": base64url (1–16384 chars)}` | `200 {"seq": int, "at": float}`. `410 CHANNEL_CLOSED`. `400 INVALID_NONCE` or `INVALID_CIPHERTEXT`. `429 SLOW_DOWN`. | `session_server.py:414-417`, `channels.py:141-157` |
| `POST /api/channels/{id}/close` | the close token | `{"closeToken": str ≤64}` | `200 {"id","closed": true}`. `403 NOT_THE_CREATOR`. | `session_server.py:418-419`, `channels.py:127-137` |
| `POST /api/channels/{id}/report` | only the id | `{"seq": int ≥1, "reason"?: str (cut to 40, default "other"), "words": str (1–4000)}` | `200 {"reported": true}`. `400 INVALID_SEQ` or `INVALID_REPORT`. | `session_server.py:420-421`, `channels.py:167-177` |

Errors shared by all channel routes:

- POST body over 32,768 bytes: `413 {"error":"TOO_LARGE"}`.
- Body that is not JSON, or not a JSON object: `400 {"refusal":"INVALID_JSON"}`.
- A bad integer (such as `after`) or a type error: `400 {"refusal":"INVALID_REQUEST"}`.
- A malformed or unknown id: `404 {"refusal":"CHANNEL_NOT_FOUND"}`.
- An unknown subpath, or `GET /api/channels` with no id: `404 {"error":"NOT_FOUND"}`.
- No channel store: `503 {"refusal":"CHANNELS_NOT_CONNECTED"}`.

Refusals map to HTTP status as follows; any other refusal is 400 (`session_server.py:385-428`):

| Refusal | HTTP status |
|---|---|
| `CHANNEL_NOT_FOUND` | 404 |
| `SLOW_DOWN` | 429 |
| `NOT_THE_CREATOR` | 403 |
| `CHANNEL_CLOSED` | 410 |

### Chat (`/api/chat/*`)

All chat routes need a served origin; POSTs also need the CSRF check. Any body over 14,000,000 bytes gets `413 {"error":"TOO_LARGE"}` (`session_server.py:576-583`). §6 covers the mapping and the order of checks.

| Method and path | Desk mode (agent server configured) | Gateway mode (retired) | Cite |
|---|---|---|---|
| `POST /api/chat/v1/chat` | Quota check, then `200 text/event-stream` of app events (§6). Every failure arrives as an `error` event inside a 200. | Quota check, then a streamed relay to `<gateway>/v1/chat`. | `session_server.py:587-619,688-731` |
| `GET /api/chat/v1/health` | `200 {"ok": true, "agent": "<AGENT_ID>"}` (no upstream call) | relayed | `session_server.py:678-679` |
| `GET /api/chat/v1/inbox` | `200 {"items": []}` | relayed | `session_server.py:680-681` |
| `* /api/chat/v1/tasks…` | `503 {"code":"TASKS_NOT_CONNECTED","detail":"tasks are not connected to this Desk yet"}` | `401 {"refusal":"SIGN_IN_REQUIRED"}` without a session. `402 {"refusal":"PAYWALL","offer":…,"detail":"Desk tasks come with the Season Pass"}` without a pass. Otherwise relayed. | `session_server.py:590-596,682-683` |
| `POST /api/chat/v1/resume` | `200` with one SSE frame `{"type":"error","refusal":"DESK_PAUSED","detail":"The Desk has no paused step to go on with"}` | relayed | `session_server.py:684-685` |
| any other `/api/chat/*` | `404 {"error":"NOT_FOUND"}` | relayed verbatim to `<gateway><path without /api/chat>?<query>` | `session_server.py:620,686` |

In gateway mode, if the gateway cannot be reached the response is `502 {"error":"GATEWAY_UNREACHABLE"}`. If the gateway answers with an HTTP error, its status and body are passed through (`session_server.py:621-630`).

### Voice

| Method and path | Gates | Request | Responses | Cite |
|---|---|---|---|---|
| `POST /api/voice/transcribe` | served origin, CSRF, 20 clips per 600 s per client address | raw audio body; `Content-Type: audio/*`, codec parameters allowed | `200 {"text": str, "seconds": number}`. Only the keys `text`, `seconds` and `error` from Whisper are passed on. `503 {"error":"VOICE_NOT_CONNECTED"}`, `415 {"error":"NOT_AUDIO"}`, `400 {"error":"NO_AUDIO"}`, `413 {"error":"TOO_LARGE"}` above 8 MiB, `429 {"error":"VOICE_BUSY","detail":"a lot of clips in a short time; try again in a few minutes"}`, `502 {"error":"VOICE_UNREACHABLE"}`. A Whisper error is relayed with its status and filtered body, falling back to `{"error":"VOICE_FAILED"}`. | `session_server.py:527-559` |

### Health

The service has no health route of its own. The only health-like route is `GET /api/chat/v1/health`, which is synthesized in Desk mode and relayed in gateway mode. The cluster manifest used TCP probes on port 8795 (`infra#185:apps/quantlay-session/base/session.yaml:82-83`). The startup line (§9) is the only readiness signal.

### Error and refusal codes

Refusal objects come from `refusals.py`. `BoundaryRefusal(reason_code, operation?, reference?, detail?)` serializes as `{"refusal": code, …non-null operation/reference/detail}` (`refusals.py:45-74`). A reason code must be 1–512 characters with no whitespace or control characters (`refusals.py:23-32`). This service only ever sets `detail`.

Responses use three different envelope keys: `error`, `refusal` and `code`.

| Code | Key | HTTP or carrier | Raised by |
|---|---|---|---|
| `ORIGIN_NOT_SERVED`, `CROSS_SITE` | error | 403 | origin and CSRF checks |
| `NOT_FOUND` | error | 404 | unknown path |
| `TOO_LARGE` | error | 413 | chat, channels, voice |
| `SIGN_IN_REQUIRED` | error (checkout, channels) / refusal (tasks) | 401 | session gate |
| `SIGN_IN_NOT_CONNECTED` | refusal | 503 | login without Auth0 (`session_server.py:225-226`) |
| `SIGN_IN_EXPIRED`, `SIGN_IN_MISMATCH` | refusal | callback redirect `?signin=` | flight cookie (`session_server.py:244-256`) |
| `AUTH_EXCHANGE_FAILED` | refusal | callback redirect | token endpoint HTTP error (`session_server.py:76-81`) |
| `AUTH_INVALID`, `AUTH_EXPIRED` | refusal | callback redirect | ID-token check (`auth.py:73-101`) |
| `AUTH_NOT_CONFIGURED` | refusal | (unreachable) | `Auth0Verifier` constructor (`auth.py:45-46`) |
| `AUTH_REQUIRED` | refusal | SSE error event | a device `owner_ref` starting with `account:` (`session_server.py:310-312`) |
| `PASS_NOT_ON_SALE` | refusal | 503 | checkout (`billing.py:181-182`) |
| `BILLING_UPSTREAM` | refusal | 503 (checkout) / 400 (webhook) | Stripe or Auth0 HTTP error (`billing.py:50-52`) |
| `BILLING_NOT_CONFIGURED` | error | 503 | webhook without Billing |
| `WEBHOOK_NOT_CONFIGURED`, `WEBHOOK_STALE`, `WEBHOOK_SIGNATURE` | refusal | 400 | `billing.py:193-205` |
| `PAYWALL` | refusal | 402 (channels, tasks) / SSE error event (chat) | `session_server.py:410-412,594-596,600-611` |
| `CHANNELS_NOT_CONNECTED`, `INVALID_JSON`, `INVALID_REQUEST` | refusal | 503 / 400 / 400 | channel handler |
| `CHANNEL_NOT_FOUND`, `SLOW_DOWN`, `NOT_THE_CREATOR`, `CHANNEL_CLOSED` | refusal | 404 / 429 / 403 / 410 | `channels.py` |
| `INVALID_NONCE`, `INVALID_CIPHERTEXT`, `INVALID_SEQ`, `INVALID_REPORT` | refusal | 400 | `channels.py:47-50,169-172` |
| `INVALID_MESSAGE`, `INVALID_IMAGE` | refusal | SSE error event | `agent_server.py:219-225` |
| `DESK_UNREACHABLE`, `DESK_FAILED`, `DESK_PAUSED` | refusal | SSE error event | `agent_server.py:145,149,290,339,374-376`, `session_server.py:685` |
| agent-server codes, uppercased (for example `THREAD_BUSY`, `HTTP_<status>`) | refusal | SSE error event | `agent_server.py:259-265` |
| `TASKS_NOT_CONNECTED` | code | 503 | `session_server.py:683` |
| `GATEWAY_UNREACHABLE` | error | 502 | `session_server.py:626-627` |
| `VOICE_NOT_CONNECTED`, `NOT_AUDIO`, `NO_AUDIO`, `VOICE_BUSY`, `VOICE_UNREACHABLE`, `VOICE_FAILED` | error | 503 / 415 / 400 / 429 / 502 / relayed | `session_server.py:531-558` |

---

## 3. Sessions and auth

### Sign-in: authorization code with PKCE, as a confidential client

1. The browser navigates to `GET /api/auth/login?returnTo=<path>[&screen=signup]` (`session_server.py:480-482`).
2. The server generates (`session_server.py:227-229`):
   - a PKCE `verifier` (`token_urlsafe(48)`)
   - a `state` and a `nonce` (`token_urlsafe(24)` each)
3. The server seals a **flight** blob, `{"v": verifier, "s": state, "n": nonce, "r": safe returnTo, "o": origin}`, with Fernet under `SESSION_KEY`. It sets the blob as cookie `ql_auth` with Max-Age 600 (`session_server.py:229,239`).
   - A `returnTo` is kept only if it starts with `/`, does not start with `//`, and has no `\`. It is cut to 1024 characters; anything else becomes `/` (`session_server.py:215-220`).
4. The server answers `302` to `https://<AUTH0_DOMAIN>/authorize` with (`session_server.py:230-239`):
   - `response_type=code`, `client_id=AUTH0_CLIENT_ID`, `redirect_uri=<origin>/api/auth/callback`
   - `scope=openid profile email offline_access` (`session_server.py:52`)
   - `state`, `nonce`, `code_challenge=base64url(sha256(verifier))`, `code_challenge_method=S256`
   - `audience=AUTH0_AUDIENCE` when set
   - `screen_hint=signup` when asked
5. Auth0 redirects back to `GET /api/auth/callback?code&state`. The server decrypts `ql_auth` with a 600 s TTL; failure is `SIGN_IN_EXPIRED`. It then checks that `code` and `state` are present, that `state` matches in constant time, and that the flight's origin equals the current origin; failure is `SIGN_IN_MISMATCH` (`session_server.py:244-249`).
6. The server exchanges the code: form `POST https://<domain>/oauth/token` with `grant_type=authorization_code, client_id, client_secret, code, code_verifier, redirect_uri`, 15 s timeout. An HTTP error becomes `AUTH_EXCHANGE_FAILED`, with detail taken from `error_description` or `error` (`session_server.py:250-253,71-81`).
7. The server verifies the **ID token** with `Auth0Verifier(domain, audience=AUTH0_CLIENT_ID)` (`session_server.py:192,254`; `auth.py:73-101`):
   - RS256 only, with a `kid`
   - keys from `https://<domain>/.well-known/jwks.json`, cached 600 s and refetched for an unknown `kid`
   - `iss == https://<domain>/`
   - `aud` contains the client id
   - `exp ≥ now−60`, and `nbf ≤ now+60` when present
   - non-empty `sub`
   - then `nonce` must equal the flight's nonce; failure is `SIGN_IN_MISMATCH` with detail `nonce` (`session_server.py:255-256`)
8. The server creates the session (`session_server.py:133-142,257-258`):
   - cookie value: random `token_urlsafe(32)`
   - row id: `sha256(cookie)` hex
   - row blob: Fernet of `{"who": {"sub", "email", "name" (name, else nickname)}, "tokens": {"access_token", "refresh_token", "expires_in"}}`
   - the ID token is **not** kept
9. The server answers `302` to `<origin><returnTo>`, setting `ql_session` and clearing `ql_auth`. On `?error=` it redirects to `/?signin=failed`; on a refusal, to `/?signin=<code lowercased>` (`session_server.py:483-491`).

### Cookies

| Cookie | Name on https / http origins | Value | Attributes | Lifetime |
|---|---|---|---|---|
| Session | `__Host-ql_session` / `ql_session` | random 43-character id; the database stores only its sha256 | `Path=/; HttpOnly; SameSite=Lax`, plus `Secure` on https | `Max-Age` 30 days, set **only at sign-in** |
| Flight | `__Host-ql_auth` / `ql_auth` | Fernet token of the sign-in secrets | same | 600 s; cleared (`Max-Age=0`) on callback |

Source: `session_server.py:207-213`.

### Encryption

`SESSION_KEY` is a Fernet key, required at startup (`serve.py:51-53`). It encrypts two things:

1. the flight cookie
2. the session blob at rest

What is in the clear on disk:

- the hash of the cookie
- the timestamps
- the access-token expiry

There is no email, name or sub in the clear (`session_server.py:111-131`; asserted by `test_session_server.py:57-62`).

### Lifetime and refresh

- **Idle limit:** 30 days since `seen`. **Absolute limit:** 90 days since `created`. Both are checked when a session is read; an expired row is deleted then (`session_server.py:54-55,152-155`). Every read updates `seen` (`session_server.py:156`).
- **Access-token refresh** runs only on the gateway path. When the token is 60 s or less from expiry, the server sends `grant_type=refresh_token` to `/oauth/token`, merges the new tokens over the old ones, and stores them, so the refresh token rotates. A failure means no Bearer is sent (`session_server.py:320-337,616-619`). In Desk mode the Auth0 tokens are stored but never used.

### Logout

`POST /api/auth/logout`:

1. deletes the row for the cookie
2. clears the cookie
3. returns Auth0's `https://<domain>/v2/logout?client_id=…&returnTo=<origin>`, or `null` without Auth0

The browser then navigates to that URL (`session_server.py:521-524,315-318`).

### `fresh=1`

On `GET /api/auth/session`, `fresh=1` makes the pass lookup skip its 5-minute per-account cache and ask Auth0 now (`session_server.py:471`, `billing.py:165`). The app uses it after returning from Stripe (§11).

### Identity strings ("owner")

| String | Meaning |
|---|---|
| `account:<sub>` | a signed-in account |
| `reader:<16 hex>` | a device id, sent by the app as `owner_ref` |
| `ip:<address>` | fallback when there is neither |

A request without a session may not claim `account:…` (`session_server.py:304-313`). The gateway applied the same rule (`auth.py:104-111`, which this server keeps only for tests).

### Origins, unmetered origins and aliases

- `--origin` (repeatable) lists the public origins served (`serve.py:44`). On the host these were:
  - `https://quantlay.world`
  - `https://lab.quantlay.world`
  - `http://localhost:5190`
  - `http://[internal]`
  - `http://[internal]`
- `--unmetered-origin` lists origins whose chat is not counted and whose quota reads `{"unlimited": true}` (`session_server.py:474-475,597`). On the host: the LAN dev server `http://[internal]`.
- `--alias HOST=ORIGIN` lists Host values a proxy may send in place of the public origin (`session_server.py:201-203`). On the host:
  - `127.0.0.1:8795=http://[internal]`
  - `[internal]=https://quantlay.world`

---

## 4. Billing and quota

### The offer

The offer is configured, not stored: `PassOffer(season=PASS_SEASON, until=PASS_UNTIL, price_cents=PASS_PRICE_CENTS or None, currency="usd", free_asks=FREE_ASKS, free_window=FREE_WINDOW)` (`serve.py:69-71`, `billing.py:58-69`).

`available` is true only when all of these hold (`billing.py:156-158`):

- a Stripe key
- `STRIPE_PRICE_ID`
- `PASS_PRICE_CENTS`
- the Auth0 M2M client is configured, which also needs `AUTH0_DOMAIN`

Live value on 2026-10-12: season 2026, until 2027-02-15, price 2999, `freeAsks` 3, `day`, `available: true`.

### Checkout

`POST https://api.stripe.com/v1/checkout/sessions`, sent as a form with `Authorization: Bearer <stripe key>` and a 20 s timeout (`billing.py:179-189`). Fields:

- `mode=payment`
- `line_items[0][price]=STRIPE_PRICE_ID`
- `line_items[0][quantity]=1`
- `client_reference_id=<sub[:200]>`
- `metadata[sub]=<sub[:500]>`
- `metadata[season]=<season>`
- `payment_intent_data[metadata][sub]=<sub[:500]>`
- `allow_promotion_codes=true`
- `success_url=<origin>/?pass=welcome`
- `cancel_url=<origin>/?pass=cancelled`

The response's `url` is returned to the browser.

### Webhook

1. **Signature check** (`billing.py:191-206`):
   - parse the `Stripe-Signature` header into `t=` and one or more `v1=` values
   - `t` must be within ±300 s of now, else `WEBHOOK_STALE`
   - `HMAC-SHA256(STRIPE_WEBHOOK_SECRET, "<t>." + raw body)` hex must equal some `v1`, else `WEBHOOK_SIGNATURE`
   - no secret configured: `WEBHOOK_NOT_CONFIGURED`
2. **Handling** (`billing.py:208-221`):
   - only `checkout.session.completed` and `checkout.session.async_payment_succeeded` are handled; any other type returns `"ignored"`
   - `data.object.payment_status` must be `"paid"`, else `"unpaid"`
   - the account is `client_reference_id`, else `metadata.sub`; with neither (or no M2M admin) the result is `"no account"`
   - the season is `metadata.season`, else the configured season
3. **Effect**: Auth0 Management `PATCH /api/v2/users/{sub}` with `{"app_metadata": {"pass": {"season": <season>, "until": PASS_UNTIL, "ref": <checkout session id>}}}`. The account's cached pass is dropped, and the result is `"granted"`.

Stripe must be configured, in the dashboard and not in git, to POST to `https://<origin>/api/billing/webhook`.

### Entitlement: what the app sees as "has a pass"

`Billing.entitlement(sub, fresh)` works as follows (`billing.py:160-177`):

- It requires the M2M client.
- It reads `GET /api/v2/users/{sub}?fields=app_metadata&include_fields=true` and takes `app_metadata.pass`.
- Results are cached per account for 300 s; `fresh` skips the cache. On a `BILLING_UPSTREAM` error it reuses the last cached value.
- The pass is valid when `pass.season == PASS_SEASON` and today's UTC date (ISO string) is on or before `pass.until`.
- It returns `{"season", "until"}`; `ref` is never exposed.

**M2M token** (`billing.py:86-94`):

- `POST https://<domain>/oauth/token` as JSON, with `grant_type=client_credentials`, `client_id=AUTH0_M2M_ID`, `client_secret=AUTH0_M2M_SECRET`, `audience=https://<domain>/api/v2/`
- cached until 60 s before it expires
- needs the scopes `read:users` and `update:users_app_metadata` (`billing.py:9-11`)

### Free questions

- **Counts:** `FREE_ASKS` questions (default 3) per window, kept **in memory** in `FreeAsks` with key `(key, bucket)` (`billing.py:107-142`). A restart forgets them. Each process counts on its own, which is why the cluster app was pinned to 1 replica.
- **Windows:**

  | `FREE_WINDOW` | Bucket | Resets at |
  |---|---|---|
  | `day` | UTC date `%Y-%m-%d` | next 00:00 UTC |
  | `week` | ISO week `%G-W%V` | next Monday 00:00 UTC |

  Any other value behaves as `day`. Older buckets are deleted on each spend (`billing.py:116-142`).
- **What is metered:** only `POST /api/chat/v1/chat…` from a metered origin. Voice, resume, channels, health, inbox and tasks are never metered. Voice is free by design (`session_server.py:527-530`).
- **What is not metered:**
  - a session whose account has a valid pass
  - any request when there is no Billing object
  - any request from an `--unmetered-origin`
- **Key** (`session_server.py:288-302`):
  1. `account:<sub>` when signed in
  2. else the body's `owner_ref`, client-chosen and not validated
  3. else `ip:<address>`

  The key is cut to 160 characters. The quota read uses the same key, except that `owner_ref` is first cut to 128 characters (`session_server.py:273`).
- **Spend:** `take()` returns `(allowed, left_after)`. When nothing is left, the chat gets the PAYWALL SSE frame (§6). The question is counted **before** it reaches the Desk or the gateway, so a question that then fails still costs one (`test_billing.py:109-113`).
- **Remaining-count header:** in gateway mode the server added `X-Quantlay-Free-Asks-Left: <n>` to the **upstream** request. The browser never sees it (`session_server.py:612-613`).

### Environment names

| Purpose | Names |
|---|---|
| Stripe key | `STRIPE_KEY`, else `live_secret_key`, else `dev_secret_key` (`serve.py:73`) |
| Stripe price and webhook | `STRIPE_PRICE_ID`, `STRIPE_WEBHOOK_SECRET` |
| Offer | `PASS_SEASON`, `PASS_UNTIL`, `PASS_PRICE_CENTS`, `FREE_ASKS`, `FREE_WINDOW` |
| Auth0 M2M client | `AUTH0_M2M_ID`, `AUTH0_M2M_SECRET` |

---

## 5. Reader channels

### Model

- The channel key is made on the reader's device. It travels only in the invite link's fragment, `/c/<id>#k=<key>`, which browsers never send to a server (`channels.py:4-5`).
- Every message is AES-GCM ciphertext sealed on the device.
- The server checks message shape only. It cannot read any message except a reported one (§ Reports).
- **Wire format as the tests use it:**
  - key: 32 random bytes, base64url without padding (`channels.py:197-199`)
  - nonce: 12 random bytes, base64url (16 characters)
  - plaintext: JSON such as `{"kind":"text","author":"Lee","text":"…"}`
  - no associated data

  Source: `test_channels.py:21-30,39`.
- **There is no channel client in `lib/`.** The plaintext schema exists only in the tests.

### Access

| Action | Who may do it |
|---|---|
| Create a channel | a signed-in account with a Season Pass, whenever a Billing object exists. With the pass not on sale, nobody can create one (§12). |
| Read or post | anyone with the channel id |
| Close | anyone with the creator's close token. Only its sha256 is stored, and it is not tied to an account (`channels.py:127-137`). |

### What the server stores

Full schemas are in §8.

- per channel:
  - the id
  - created and last-post times
  - `sha256(creator)`
  - `sha256(closeToken)`
  - the closed flag
  - the latest seq
- per message:
  - seq and time
  - `sha256(poster)[:16]`, so readers can tell posters apart without learning who they are
  - nonce and ciphertext
- per report: the reporter's decrypted words, the only plaintext stored (`channels.py:57-64,154,175`)

### Poster identity and rate limits

The poster key is, in order (`session_server.py:415-416`):

1. `account:<sub>` when signed in
2. the body's `owner_ref` (up to 128 characters)
3. `ip:<address>`

Rate limits are kept in memory per process (`channels.py:36-38,90-98,104,148-149`):

| Action | Key | Per minute | Per day |
|---|---|---|---|
| create | `sha256(creator)` | 20 | 20 |
| post | `sha256(poster)` | 30 | 500 |
| post | `sha256(address)` | 60 | 1000 |
| report | none | unlimited | unlimited |

Exceeding a limit returns `SLOW_DOWN` (429).

### Validation

- A channel id must match `^[A-Za-z0-9_-]{22}$`; anything else is `CHANNEL_NOT_FOUND` (`channels.py:39,113-120`).
- Nonce and ciphertext must be base64url (`^[A-Za-z0-9_-]+={0,2}$`): the nonce 16–24 characters, the ciphertext 1–16384 (`channels.py:34,40,47-50`).
- A closed channel takes no posts: `CHANNEL_CLOSED` (`channels.py:143-145`).

### Live events (SSE): `GET /api/channels/{id}/events?after=N`

The handler first checks that the channel exists; an unknown channel gets a JSON 404 (`session_server.py:434`). It then answers `200` with:

- `Content-Type: text/event-stream`
- `Cache-Control: no-store`
- `X-Accel-Buffering: no`

The stream stays open for up to 3600 s. It waits up to 20 s at a time for a change (`channels.py:185-194`) and sends one of these frames:

| Frame | When |
|---|---|
| `event: seq` + `data: {"seq": N}` | a new message has landed |
| `event: closed` + `data: {}` | the channel was closed; the stream then ends |
| `: keep-alive` (comment) | nothing changed within 20 s |

Source: `session_server.py:430-455`.

There are no `id:` lines. A reconnecting client passes the last seq it saw as `after`. The page then fetches `/messages?after=…` and decrypts the messages itself.

### Close and report

- **Close** sets `closed = 1` if the token's hash matches. Every open events stream is woken (`channels.py:127-137`).
- **Report** stores `(at, channel, seq, reason ≤40, words 1–4000)` for moderation. It does not check that the seq exists or that the channel is open (`channels.py:167-177`).

### Retention

A sweep runs at most once a minute, triggered by create, describe or post (`channels.py:74-88`). It deletes:

- messages older than 30 days
- channels with no post for 30 days, together with their messages
- reports older than 90 days
- rate-limit entries idle for more than a day

---

## 6. Chat

### Mode selection

Desk mode needs **both** `AGENT_SERVER_URL` and `AGENT_SERVER_KEY` (`session_server.py:194`, `serve.py:61-63`). Otherwise every `/api/chat/*` request is relayed to `--gateway`. The gateway is retired: its code (`quantlay_agent/gateway.py`, `deploy/serve_gateway.py`, port 8700) no longer exists.

### Order of checks for `/api/chat/*`

Source: `session_server.py:573-615`.

1. **Served origin.** Else 403 `ORIGIN_NOT_SERVED`.
2. **CSRF, POST only.** Else 403 `CROSS_SITE`.
3. **Body size.** Over 14,000,000 bytes: 413 `TOO_LARGE`. The body is then read in full.
4. **Session** lookup.
5. **Desk mode, not the ask.** If the request is anything other than `POST /api/chat/v1/chat`, it is answered locally (health, inbox, tasks, resume or 404) and the steps below are skipped.
6. **Gateway mode, tasks.** For `/api/chat/v1/tasks…`: 401 without a session, 402 PAYWALL without a pass.
7. **Quota.** Applies to a POST whose path starts with `/api/chat/v1/chat` from a metered origin. It spends a free question unless the reader has a pass; with nothing left, the reader gets the PAYWALL frame and nothing goes upstream.
8. **Upstream.** Desk mode: `_desk`. Gateway mode: the relay.

The PAYWALL frame is a `200` with `Content-Type: text/event-stream`, a `Content-Length`, and one frame (`session_server.py:600-611`):

```
event: error
data: {"type":"error","refusal":"PAYWALL","offer":{…offer JSON…},"detail":"the free questions for now are used; the Season Pass makes them unlimited"}
```

### Request body

The app sends (`chat_service.dart:57-70`):

```
{"owner_ref": str, "tier": "free", "thread_id"?: str, "arm"?: str, "tools"?: {…},
 "message": {"text": str, "game_id"?: str, "scope"?: str, "image_data_uri"?: str, "notes"?: {str: str}}}
```

The Desk uses these fields:

- `owner_ref`, `thread_id`
- `message.text`, `game_id`, `scope`, `notes`, `image_data_uri`
- a top-level `text` when `message` is missing

`tier`, `arm` and `tools` are ignored (`agent_server.py:347-352`).

### Who the agent server sees

The reader is `account:<sub>` when signed in, else the body's `owner_ref` (up to 128 characters), else `ip:<address>`. A device `owner_ref` starting with `account:` is refused with one SSE frame, `{"type":"error","refusal":"AUTH_REQUIRED","detail":"An account speaks only with its sign-in"}` (`session_server.py:304-313,697-700`).

Each request to the agent server carries:

- `Authorization: Bearer <AGENT_SERVER_KEY>`, the `quantlay` platform's key
- `X-Visitor-Id: hex(HMAC-SHA256(key=AGENT_SERVER_KEY, msg="desk-visitor:<owner>"))[:32]`

The agent server keeps each visitor's threads apart and never learns the account or device id. The Auth0 token is never sent (`agent_server.py:248-256,297-299`; `test_agent_server.py:211-214,231-232`).

### The question sent to the model

Source: `scope.py:14-36`, `agent_server.py:216-226`. The text is built from these lines, joined with `\n`:

1. `[Game on the page: <game_id>]` when `game_id` matches `^\d{4}_\d{2}_[A-Z]{2,3}_[A-Z]{2,3}$`
2. `[On the page: <scope trimmed, ≤300 chars>]`
3. `[Reader notes: k=v; …]`: the first 16 notes whose keys match `^[a-z_]{1,32}$`, each value cut to 200 characters
4. `[Mentioned: <kind> <id> <label>; …]`: up to 12 composer mentions of the form `@[label](kind:id)`, where kind is one of `player|team|game|coach|member|desk`. In the words, each mention is replaced by its label.
5. the reader's words

Limits:

- The scoped text must be 1–8000 characters, else `INVALID_MESSAGE` "A question is 1 to 8000 characters".
- An `image_data_uri` must be a string starting `data:image/` of at most 4,000,000 characters, else `INVALID_IMAGE`. With an image, the content becomes `[{"type":"text","text":…},{"type":"image_url","image_url":{"url":<data URI>}}]`.

### Threads and runs on the agent server

Source: `agent_server.py:269-284,341-376`.

1. **Thread.** A `thread_id` that parses as a UUID, in any form including 32 hex characters, is normalized to the canonical form. Without one, the server creates a thread: `POST /threads` with `{"metadata":{"surface":"desk"}}` returns `thread_id` (15 s timeout).
2. **Run.** `POST /threads/{thread}/runs/stream`, socket timeout 600 s, body:

   ```
   {"assistant_id": AGENT_ID, "input": {"messages": [{"role":"user","content": <content>}]},
    "stream_mode": ["messages-tuple"], "multitask_strategy": "interrupt", "if_not_exists": "create",
    "metadata": {"surface": "desk"}}
   ```

   The body never carries `context`, `config` or `command` (`test_agent_server.py:207`).
3. **Foreign thread.** If the client named a thread and the run answers 404 (another reader's thread, or one from before sign-in), the server silently creates a new thread and runs again (`agent_server.py:353-360`).
4. **Thread event.** The first event to the browser is `{"type":"thread","thread_id":<thread>,"arm":AGENT_ID}`.
5. **Cancel.** `POST /threads/{thread}/runs/{run_id}/cancel`; errors are ignored. The `run_id` comes from the stream's `metadata` event. It is cancelled when:
   - writing to the browser fails, checked at the next event or keep-alive, so within about 20 s of the reader leaving
   - the stream cannot be parsed

   If cancel was requested before `metadata` arrived, the run is cancelled as soon as its id is known (`agent_server.py:318-330`, `session_server.py:726-731`).
6. **Agent-server errors.** An HTTP error with `{"code","message"}` becomes `{"type":"error","refusal": code uppercased (or HTTP_<status>), "detail": message[:200]}`. A network failure becomes `DESK_UNREACHABLE` "The Desk could not be reached". A stream that is cut, or ends without `end` or `error`, becomes `DESK_UNREACHABLE` "The Desk's answer was cut off". Any other exception cancels the run and becomes `DESK_FAILED` "The Desk's answer could not be read" (`agent_server.py:248-267,332-339,373-376`).

### Streaming format to the browser (Desk mode)

The response is `200` with:

- `Content-Type: text/event-stream`
- `Cache-Control: no-store`
- `X-Accel-Buffering: no`

Each event is one `data: <json>\n\n` frame with no `event:` line. A `: keep-alive\n\n` comment goes out after 20 s without an event, because Cloudflare closes idle streams at 100 s (`session_server.py:60,702-731`).

How the agent server's SSE becomes app events (`agent_server.py:68-205`):

| Agent-server frame | App event(s) |
|---|---|
| `metadata` with `{"run_id"}` | none; the run id is recorded |
| `messages`, data `[chunk, meta]` or `["messages", [chunk, meta]]` | skipped unless `meta.lc_agent_name` is absent or equals AGENT_ID, which drops helper agents' words |
| model chunk (`type` `AIMessageChunk` or `ai`, `meta.langgraph_node == "model"`) with reasoning (`additional_kwargs.reasoning_content` or `reasoning`, or content blocks of type `reasoning` or `thinking`) | `{"type":"status","label":"Thinking"}`, once per stretch of reasoning |
| model chunk with words, in a turn that has not called a tool | `{"type":"text","delta": str}` |
| first tool-call chunk in a turn that already showed words | `{"type":"retract"}`: those words leave the screen |
| a tool call once both its id and name are known | `{"type":"tool_call","id","name","args":{},"label": step label}` |
| `type: "tool"` message for an announced call | `{"type":"tool_result","id","name","status":"ok"\|"error","result":null}`. Tool output never leaves the server. |
| a whole `ai` message whose chunks were already streamed | ignored |
| `end` | `{"type":"done","text": <words on screen>,"follow_ups":[],"ungrounded":false}` |
| `error` | `{"type":"error","refusal":"DESK_FAILED","detail": message or error, cut to 200}` |
| `input.requested` | `{"type":"error","refusal":"DESK_PAUSED","detail":"The Desk paused for a step it cannot take here"}` |

Step labels (`agent_server.py:47-53`):

| Tool name | Label |
|---|---|
| `write_todos` | "Planning" |
| `read_file`, `ls`, `glob`, `grep` | "Reading its notes" |
| `write_file`, `edit_file` | "Taking notes" |
| `task` | "Asking a helper" |
| any other | the name with `_` replaced by spaces |

### The retired gateway fallback (gateway mode)

In gateway mode the server:

- relays the method, the body (unchanged) and `Content-Type`
- maps the path `/api/chat/<rest>?<query>` to `<--gateway>/<rest>?<query>`
- adds `Authorization: Bearer <Auth0 access token>` for a signed-in session, refreshed as in §3
- adds `X-Quantlay-Free-Asks-Left` when metered
- uses a 600 s timeout
- relays the status and `Content-Type`, adds `Cache-Control: no-store` and `X-Accel-Buffering: no`, streams the body as it arrives, and inserts `: keep-alive` comments into SSE after 20 s of silence

Source: `session_server.py:616-663`.

The gateway's own event vocabulary is visible today only in the app's decoder (§11): `ui`, `interrupt`, `guardrail`, `follow_ups`, `ungrounded`, plus inbox and tasks bodies. With `--gateway ""` and no agent server, a chat request raises inside the handler and the connection drops (§12).

---

## 7. Voice

Request handling for `POST /api/voice/transcribe` (`session_server.py:527-559`):

1. `--whisper-url` empty: 503 `VOICE_NOT_CONNECTED`.
2. MIME type not `audio/*`: 415 `NOT_AUDIO`.
3. `Content-Length` zero or missing: 400 `NO_AUDIO`.
4. Over 8 MiB (`VOICE_MAX_BYTES`, `session_server.py:58`): 413 `TOO_LARGE`.
5. Rate limit: 20 clips per 600 s per client address, kept in memory. A refused clip is not counted. The address map is pruned only once it holds more than 5000 entries (`session_server.py:59,276-286`). Over the limit: 429 `VOICE_BUSY`.
6. The server sends `POST <whisper-url>/v1/transcribe` with the raw bytes and the browser's `Content-Type`, codec parameters included, 90 s timeout. Whisper ran on spark3 at `http://[internal]`.
7. The server returns Whisper's status with only `text`, `seconds` and `error`; the test's `ms` field is dropped. A network error, timeout, or non-JSON answer: 502 `VOICE_UNREACHABLE`.

Behaviour:

- **Nothing is kept or logged.** Neither the clip nor its text.
- **Free.** A clip costs no free question; the words only fill the composer.

Effective production limits are tighter than the server's own. Voice falls under nginx's `/api/` location, with `client_max_body_size 1m` and `proxy_read_timeout 30s` (`infra:apps/quantlay/overlays/prod/nginx-prod.yaml:133-143`).

---

## 8. Storage

### `sessions.db` (`--db`)

Defaults: `~/quantlay-session/sessions.db` on the host (`serve.py:45`), `/data/sessions.db` in the cluster.

| Table | Column | Type | Meaning |
|---|---|---|---|
| `sessions_v2` | `id` | TEXT PRIMARY KEY | sha256 hex of the cookie value |
| | `blob` | BLOB NOT NULL | Fernet(`SESSION_KEY`) of `{"who":{"sub","email","name"},"tokens":{"access_token","refresh_token","expires_in"}}` |
| | `expires` | REAL NOT NULL | access-token expiry, epoch seconds (`now + expires_in`) |
| | `created` | REAL NOT NULL | sign-in time; drives the 90-day absolute limit |
| | `seen` | REAL NOT NULL | last read; drives the 30-day idle limit |

Source: `session_server.py:123-124`.

**Legacy table.** `sessions` (the first layout, with email and name in clear columns) is dropped with `DROP TABLE IF EXISTS sessions` on every start. Its sessions were discarded (`session_server.py:121-122`).

### `channels.db` (`--channels-db`)

Defaults: `~/quantlay-session/channels.db` (`serve.py:46`), `/data/channels.db` in the cluster.

| Table | Columns |
|---|---|
| `channels` | `id TEXT PRIMARY KEY` (22 chars), `created REAL NOT NULL`, `last REAL NOT NULL` (last post, or creation), `creator TEXT NOT NULL` (sha256 of `account:<sub>`), `close_hash TEXT NOT NULL` (sha256 of the close token), `closed INTEGER NOT NULL DEFAULT 0`, `seq INTEGER NOT NULL DEFAULT 0` (last message number) |
| `messages` | `channel TEXT NOT NULL`, `seq INTEGER NOT NULL`, `at REAL NOT NULL`, `poster TEXT NOT NULL` (first 16 hex of sha256(poster key)), `nonce TEXT NOT NULL`, `body TEXT NOT NULL` (base64url ciphertext); `PRIMARY KEY (channel, seq)` |
| `reports` | `at REAL NOT NULL`, `channel TEXT NOT NULL`, `seq INTEGER NOT NULL`, `reason TEXT NOT NULL`, `words TEXT NOT NULL` (plaintext) |

Source: `channels.py:57-64`.

### Retention

| Data | Rule | When enforced |
|---|---|---|
| session row | idle 30 d, absolute 90 d | only when that cookie is presented; abandoned rows are never swept |
| browser session cookie | 30 d from sign-in, not refreshed | browser |
| channel messages | 30 d | sweep, at most once a minute, on create, describe or post |
| channels | 30 d after the last post | sweep |
| reports | 90 d | sweep |

### In-memory state (lost on restart, per process)

| State | Lifetime | Cite |
|---|---|---|
| free-question counts | current day or week | `billing.py:113` |
| voice clip times per address | 600 s | `session_server.py:190` |
| channel rate-limit timestamps | 24 h | `channels.py:69` |
| pass cache per account | 300 s | `billing.py:154,165` |
| Auth0 JWKS | 600 s | `auth.py:27` |
| Auth0 M2M token | until 60 s before it expires | `billing.py:88` |

The database files are opened by one process each, with a lock around each statement (`check_same_thread=False`). This is why the cluster app was a single replica with `Recreate` (`infra#185:apps/quantlay-session/base/session.yaml:1-2,54-55`).

---

## 9. Configuration

### Command-line flags (`serve.py:41-49`)

| Flag | Default | Meaning | Host value | Cluster value (infra#185) |
|---|---|---|---|---|
| `--host` (repeat) | `127.0.0.1` | address to listen on | `[internal]`, `127.0.0.1` | `0.0.0.0` |
| `--port` | `8795` | port | 8795 | 8795 |
| `--gateway` | `""` | the retired typed gateway; used only without the agent server | `http://127.0.0.1:8700` | not set |
| `--origin` (repeat, required) | none | a public origin served | five origins (§3) | `https://quantlay.world` (prod), `https://lab.quantlay.world` (lab) |
| `--db` | `~/quantlay-session/sessions.db` | sessions store | not set; the live file is deleted (§1) | `/data/sessions.db` |
| `--channels-db` | `~/quantlay-session/channels.db` | channels store | not set | `/data/channels.db` |
| `--unmetered-origin` (repeat) | none | origin with no quota | `http://[internal]` | not set |
| `--alias HOST=ORIGIN` (repeat) | none | a Host value that stands for an origin | two aliases (§3) | `quantlay-web.<ns>.svc.cluster.local=<origin>` |
| `--whisper-url` | `""` | Whisper base URL | `http://[internal]` | same |

### Environment

| Name | Default | Meaning | Host source | Cluster source (infra#185) |
|---|---|---|---|---|
| `SESSION_KEY` | **required**; startup fails without it | Fernet key: flight cookie and session blobs | `~/.env/session.env` | Secret `session` ← OpenBao `quantlay/<env>/session` |
| `AUTH0_DOMAIN` | `""` | tenant domain; without it sign-in is "not connected" and there is no pass | `~/.env/auth0.env` | ← `quantlay/<env>/auth0` |
| `AUTH0_CLIENT_ID`, `AUTH0_CLIENT_SECRET` | `""` | Regular Web Application (confidential client); also the ID-token audience | auth0.env | same |
| `AUTH0_AUDIENCE` | `""` | API audience requested at `/authorize`, which the gateway checked | auth0.env | same |
| `AUTH0_M2M_ID`, `AUTH0_M2M_SECRET` | `""` | Management API client for the pass | auth0.env | same |
| `AGENT_SERVER_URL` | unset → gateway mode | agent server base URL | **not set** | `http://[internal]` |
| `AGENT_SERVER_KEY` | unset → gateway mode | the `quantlay` platform key on the agent server | **not set** | Secret `session-agent-key` ← `platform/ops/agent-keys/quantlay-desk-prod` (prod), `quantlay/lab/harness` property `HARNESS_GATEWAY_KEY` (lab) |
| `AGENT_ID` | `quantlay-desk` | harness agent (assistant) id | not set | `quantlay-desk` |
| `STRIPE_KEY` / `live_secret_key` / `dev_secret_key` | `""` (first non-empty wins) | Stripe secret key | `~/.env/stripe.env` defines `dev_secret_key` only | ← `quantlay/<env>/stripe` |
| `STRIPE_PRICE_ID` | `""` | Stripe Price for the pass | stripe.env | same |
| `STRIPE_WEBHOOK_SECRET` | `""` | webhook signing secret | stripe.env | same |
| `PASS_SEASON` | `2026` | season sold and honoured | `~/.env/pass.env` | ConfigMap `season-pass`: `2026` |
| `PASS_UNTIL` | `2027-02-15` | last valid day (ISO) | pass.env | `2027-02-15` |
| `PASS_PRICE_CENTS` | unset → `price: null`, not on sale | displayed price | pass.env | `2999` |
| `FREE_ASKS` | `3` | free questions per window | pass.env | `3` |
| `FREE_WINDOW` | `day` | `day` or `week` | pass.env | `day` |
| `REVISION` | `unknown` | image build argument (Dockerfile); unused by the code | n/a | image |

`dev_publishable_key` is also present in `stripe.env` and is unused.

### Hard-coded constants

| Constant | Value | Cite |
|---|---|---|
| Auth0 scopes | `openid profile email offline_access` | `session_server.py:52` |
| `AUTH_TTL` | 600 s | `session_server.py:53` |
| `IDLE_DAYS`, `ABSOLUTE_DAYS` | 30, 90 | `session_server.py:54-55` |
| `REFRESH_EARLY` | 60 s | `session_server.py:56` |
| `MAX_BODY` (chat) | 14,000,000 B | `session_server.py:57` |
| `VOICE_MAX_BYTES` | 8 MiB | `session_server.py:58` |
| `VOICE_LIMIT`, `VOICE_WINDOW` | 20 clips per 600 s | `session_server.py:59` |
| `HEARTBEAT` | 20 s | `session_server.py:60` |
| `TEXT_LIMIT`, `IMAGE_LIMIT` | 8000 chars, 4,000,000 chars | `agent_server.py:43-44` |
| agent run timeout | 600 s | `agent_server.py:45` |
| JWKS TTL, clock leeway | 600 s, 60 s | `auth.py:27-28` |
| Stripe signature tolerance | 300 s | `billing.py:33` |
| pass cache | 300 s | `billing.py:165` |
| channel keep, report keep | 30 d, 90 d | `channels.py:32-33` |
| channel page, ciphertext max | 100, 16384 chars | `channels.py:34-35` |
| channel post limits | 30/min, 500/day | `channels.py:36-37` |
| channel creation limit | 20/day | `channels.py:38` |
| channel body max | 32,768 B | `session_server.py:398` |
| webhook body max | 1,000,000 B | `session_server.py:565` |

### Startup line

The service prints one JSON line on start: `{"listening": [...], "origins": [...], "signIn": bool, "gateway": str, "desk": "<id> on <url>" | "gateway", "passOnSale": bool, "freeAsks": int}` (`serve.py:80-82`).

### Build and deploy

- **Image** (`Dockerfile:3-17`):
  - base `python:3.12-slim-bookworm`, pinned by digest
  - runs as uid 1000
  - `/data` for the stores
  - exposes 8795
  - entrypoint `python serve.py`
- **Dependencies** (`requirements.txt`): `cryptography==50.0.1` and `pydantic==2.13.5`. Pydantic is used only for unused type aliases.
- **CI** (`session.yml:10-57`):
  - on a PR or a push to `development`/`main` touching `deploy/session/**`: run pytest, then build with BuildKit to `[internal]/quantlay/session:<sha>`
  - on push: `ci/promote.py --app quantlay-session --env lab`
  - on `main` with `vars.PROMOTE_PROD == 'true'`: `--env prod --from-lab`
  - promotion writes `apps/quantlay-session/overlays/<env>/kustomization.yaml` in infra (`ci/promote.py:65`), which does not exist on infra `main`
- **Cluster app** (infra#185, never merged):
  - Deployment `session`: one replica, `Recreate`, read-only root filesystem, uid 1000
  - 1 Gi Longhorn PVC `session-data` at `/data`
  - Service `session:8795`
  - ConfigMap `season-pass`
  - ExternalSecrets `session` and `session-agent-key`
  - NetworkPolicy: ingress from `quantlay-web` only; egress to DNS, agent-server `:2026`, `[internal]`, and public `:443`

### Proxy in front (nginx)

All three nginx files set the same proxy headers: `Host $host`, `X-Forwarded-Proto https`, `X-Forwarded-Host $host`, `Connection ""`. `Cookie`, `Origin`, `CF-Connecting-IP` and `Stripe-Signature` pass through.

| Location | Body limit | Read timeout | Buffering | Cite |
|---|---|---|---|---|
| `/api/` (auth, billing, webhook, voice, `POST /api/channels`) | 1 MB | 30 s | default | `infra:apps/quantlay/overlays/prod/nginx-prod.yaml:133-143` |
| `/api/chat/` | 16 MB | 3600 s | off | `nginx-prod.yaml:144-156` |
| `/api/channels/` | 32 KB | 3600 s | off | `nginx-prod.yaml:157-169` |

The base and lab files repeat these locations (`infra:apps/quantlay/base/web-cell.yaml:98-134`, `infra:apps/quantlay/overlays/lab/nginx-lab.yaml:127-163`).

---

## 10. External dependencies

| Dependency | Calls made | Auth | Timeout | Cite |
|---|---|---|---|---|
| **Auth0, browser side** | `GET https://<AUTH0_DOMAIN>/authorize?…` (302 from login); `https://<domain>/v2/logout?client_id&returnTo` (URL returned by logout) | none | n/a | `session_server.py:239,318` |
| **Auth0 token endpoint** | `POST /oauth/token` as a form: `authorization_code` (with `code_verifier`, `redirect_uri`) and `refresh_token`, both with `client_id` and `client_secret` | client secret | 15 s | `session_server.py:71-81,250-253,329-332` |
| **Auth0 JWKS** | `GET /.well-known/jwks.json` | none | 10 s | `auth.py:35-37,57` |
| **Auth0 Management API** | `POST /oauth/token` as JSON (`client_credentials`, audience `https://<domain>/api/v2/`); `GET /api/v2/users/{sub}?fields=app_metadata&include_fields=true`; `PATCH /api/v2/users/{sub}` with `app_metadata.pass` | M2M Bearer | 20 s | `billing.py:86-104,36-52` |
| **Stripe** | outbound `POST https://api.stripe.com/v1/checkout/sessions` (form; no SDK, no pinned `Stripe-Version`); inbound webhook `checkout.session.completed` and `checkout.session.async_payment_succeeded` | Bearer secret key; HMAC webhook secret | 20 s | `billing.py:179-221` |
| **Agent server** (`http://[internal]`, Agent Protocol / LangGraph-Platform style) | `POST /threads`; `POST /threads/{id}/runs/stream` (SSE: `metadata`, `messages`, `end`, `error`, `input.requested`); `POST /threads/{id}/runs/{run}/cancel`. Error body `{code, message}`; another visitor's thread is 404. | `Authorization: Bearer AGENT_SERVER_KEY` (platform `quantlay`, tenant `quantlay-readers` per infra#185) + `X-Visitor-Id` | 15 s; 600 s for streams | `agent_server.py:229-284` |
| **Whisper** (spark3, `http://[internal]`) | `POST /v1/transcribe` with a raw audio body. Answers `{"text","seconds","ms"?,"error"?}`; the app treats 413 and 422 as "unheard". | none | 90 s | `session_server.py:545-559`, `voice_input.dart:63-66` |
| **Typed gateway** (retired, `http://127.0.0.1:8700`) | every `/v1/*` path relayed | Bearer Auth0 access token, when available | 600 s | `session_server.py:616-663` |

The real Auth0 domain and audience are in the Secret, not recorded here. The tests use `quantlay.us.auth0.com` and `https://api.quantlay.world` as fixtures (`test_session_server.py:34-36`).

---

## 11. Client contract (`lib/`)

### Build switches

- `QUANTLAY_CHAT_URL=/api/chat` and `QUANTLAY_SESSION_AUTH=true` are set by `ci/web/build.sh:12` (production and lab) and `scripts/phone_lane.mjs:37,113`. They are read in `lib/platform/quantlay_config.dart:56-62,76`.
- `/api/chat` resolves against the page's own origin.
- `SessionAccountProvider` is chosen when `sessionAuth` is set (`lib/main.dart:203`).
- `AccountSession.accessToken` is null for redirect providers, so the app never sends a Bearer header on this path (`lib/main.dart:208-210`, `session_account_provider.dart:101`).

### Calls

| Caller (`lib/…`) | Call | Fields read | On failure |
|---|---|---|---|
| `features/account/session_account_provider.dart:39-56` (`_read`) | `GET /api/auth/session[?fresh=1]`, 15 s | `configured` (false → `provider.available = false`, so sign-in shows as unavailable); `principal.id`, `principal.email`, `principal.displayName`; `pass.season` (num), `pass.until` (date) via `SeasonPass.decode` (`season_pass.dart:18-24`) | Non-200 throws. `AccountController.start` catches it and shows **signed out** (`features/account/account_controller.dart:53-66`). |
| `session_account_provider.dart:63-77` (`restore`) | as above. `?pass=buy`: if signed in without a pass, starts checkout. `?pass=welcome`: reads with `fresh=1`, then polls up to 6 more times, 2 s apart, until a pass appears. | as above | Polling gives up silently. `?pass=cancelled` and `?signin=<code>` are never read. |
| `session_account_provider.dart:80-96` | navigates to `/api/auth/login?returnTo=<current place>[&screen=signup]`, or `?returnTo=/?pass=buy` from "buy" | n/a | Navigation. A 503 `SIGN_IN_NOT_CONNECTED` would show raw JSON. |
| `session_account_provider.dart:112-121` (`signOut`) | `POST /api/auth/logout`, 15 s | `logoutUrl` (navigates to it when it is a non-empty string) | Non-200: returns silently. The controller still clears local state (`account_controller.dart:77-85`). |
| `features/account/season_pass.dart:79-90` (`PassRepository.offer`) | `GET /api/billing/offer`, 10 s, read once per visit | `season` (required), `until`, `available`, `freeAsks`, `freeWindow`, `price`, `currency` | `null`. The sheet shows "On sale soon" with the button disabled (`season_pass_sheet.dart:151-166`). `seasonPassAllows` lets the feature through: nothing is locked before the pass can be bought (`season_pass_sheet.dart:32-45`). |
| `season_pass.dart:94-110` (`checkout`) | `POST /api/billing/checkout`, 20 s, no body | `url` (navigates to it) | 401 → "Sign in first." Other non-200 → "The Season Pass isn't on sale yet." Missing url or exception → "Checkout is unavailable. Please try again." |
| `features/account/season_pass_sheet.dart:32-45,64-83` | `seasonPassAllows` gates saved picks (`features/picks/pick_sides.dart:65,176`, `features/picks/picks_tracker.dart:321`), What if… (`features/reading/what_if_sheet.dart:54`) and Desk cards (`features/chat/desk_cards.dart:729`, `features/chat/desk_tracker.dart:154`). A signed-out buyer calls `signInToBuy`. | `principal.seasonPass`, `offer.available` | see above |
| `features/chat/chat_service.dart:131-145` (`health`) via `features/chat/chat_repository.dart:74` | `GET /api/chat/v1/health`, 4 s, remembered per visit | `ok == true` | false → the chat answers from **saved answers** instead of the model (`features/workspace/analyst_controller.dart:799-847`). |
| `chat_service.dart:148-170` (`chat`) via `chat_repository.dart:95-120` | `POST /api/chat/v1/chat`, streamed with `fetch` (`features/chat/sse_transport_web.dart:10-62`); 90 s gap timeout between byte chunks, which keep-alives reset | Request body as in §6. `owner_ref` is `account:<principal.id>`, else a device id `reader:<16 hex>` kept in preference `quantlay.chat.reader.v1` (`chat_repository.dart:49-66`). SSE: only `data:` lines, JSON objects only, `event:` names ignored (`chat_service.dart:176-211`). Events: `thread` (`thread_id`, `arm`; the thread is remembered per game), `text.delta`, `status.label`, `retract`, `tool_call` (`id`, `name`, `args`, `label`), `tool_result` (`id`, `status`; `"error"` marks the step failed), `done` (`text` replaces the streamed words; `follow_ups`), `error` (`refusal`, `detail`, `text`). Also decoded, from the gateway era: `ui`, `interrupt`, `guardrail` (`features/chat/chat_events.dart:16-73`). | Non-2xx, network error or timeout → "The Desk could not be reached." `error` event → `detail + "."` or the refusal in words (`chat_events.dart:190-196`). `PAYWALL` → "That's your free questions for now. The Season Pass makes Ask the Desk unlimited." with a "See the Season Pass" button (`analyst_controller.dart:966-970`, `features/workspace/analyst_panel.dart:850-861`). Empty answer → "The Desk gave no answer. Your last result is still available." (`analyst_controller.dart:1001-1005`). `interrupt` → "The Desk paused for a decision this build cannot take yet." |
| `chat_repository.dart:123-145` → `chat_service.dart:152-153` (`resume`) | `POST /api/chat/v1/resume` with `{owner_ref, tier, thread_id, arm?, decisions?, tool_results?, tools?}` (`chat_service.dart:89-97`) | same events | Without a thread: local `NO_THREAD` error. Desk mode always answers `DESK_PAUSED`. |
| `features/chat/desk_api.dart:283-298` (`quota`), called when the chat opens and after each answer (`analyst_panel.dart:88-91`, `analyst_controller.dart:365-370,997`) | `GET /api/billing/quota?owner_ref=<ownerRef>`, 12 s | `unlimited`; `allowed` (≤0 → treated as no quota); `used`, `left`, `window` (`week` or else `day`); `resets_at` (ISO string or epoch seconds) (`desk_api.dart:43-61`) | `null` → no quota banner. Otherwise a banner with questions left and an Upgrade action (`analyst_panel.dart:985-1004`). |
| `desk_api.dart:302-320` (`tasks`), from `features/workspace/analyst_desk.dart:190-194` | `GET /api/chat/v1/tasks?owner_ref=…`, 12 s | `tasks[]`: `id`, `title`, `instruction`, `when`, `runs`, `last_run` | `null` → "Sign in with the Season Pass to see your tasks." (`analyst_desk.dart:220-226`). Desk mode always gives 503. |
| `desk_api.dart:323-362` (`createTask`), from `desk_cards.dart:960-995` | `POST /api/chat/v1/tasks` with `{owner_ref, title, instruction, trigger, scope}` | 200 → task object. 401 → "Tasks belong to an account: sign in, then accept again." plus a sign-in redirect. 402 → "Desk tasks come with the Season Pass." plus the pass sheet. Other → `detail`. | Desk mode: "The Desk could not set that up: tasks are not connected to this Desk yet." |
| `desk_api.dart:364-367` (`deleteTask`) | `POST /api/chat/v1/tasks/<id>/delete` | status 200 | ignored |
| `desk_api.dart:257-280` (`inbox`, `deleteInbox`) | `GET /api/chat/v1/inbox?owner_ref=…` (`items[]`); `POST /api/chat/v1/inbox/<id>/delete` | `items[]`: `id`, `kind`, `title`, `subtitle`, `unread`, `gameId`, `summary`, `markdown`, `links`, `sections`, `sources`, `cards` | Currently never called: the analyst's inbox is `null` (`analyst_controller.dart:347-350`). |
| `features/chat/voice_input.dart:34-72` (`VoiceInput.transcribe`), from `features/chat/elements/voice_button.dart:75-94`; the mic shows only on compact layouts (`analyst_panel.dart:1365`) | `POST /api/voice/transcribe`, derived from the chat URL ending in `/api/chat`. Raw body with `Content-Type` = the recorder MIME (`audio/webm;codecs=opus`, `audio/webm`, `audio/mp4` or `audio/ogg;codecs=opus`; `features/chat/voice_capture_web.dart:12-15`). 60 s timeout; clips stop at 60 s (`voice_button.dart:30`). | `text`, trimmed | Shown as a snackbar: 429 → "A lot of clips in a short time…". 413 or 422, or empty text → "Didn't catch that…". Other non-200 or exception → "Voice isn't reachable right now. Type your question instead." |
| `features/account/password_account_provider.dart:39-86` (`LocalPasswordAccountProvider`, only with `QUANTLAY_PASSWORD_AUTH` and **without** session auth) | `GET /api/auth/session` (`principal`); `POST /api/auth/login` JSON `{email, password}` (expects 200 `{principal}`, 401, 429); `POST /api/auth/logout` `{}` | `principal.id`, `email`, `displayName` | **Not implemented by this service.** `POST /api/auth/login` answers 404, which shows as "Sign-in is unavailable. Please try again." |

### Development relays

All of these assume the service at `:8795`:

- `web_dev_config.yaml:4-7` relays `/api/` → `http://127.0.0.1:8795/`.
- `scripts/phone_lane.mjs:41,217-235` relays `/api/` → `QUANTLAY_SESSION_URL` (default `http://127.0.0.1:8795`), adding `x-forwarded-host` and `x-forwarded-proto`; on error it answers `502 {"error":"SESSION_UNREACHABLE"}`.
- `infra local-dev/dev.py:259-268` uses `QUANTLAY_API_TARGET`, default `http://127.0.0.1:8795/`.

### What a rewrite must keep for the current app to work unchanged

1. **Same-origin paths and statuses** as in §2. The app branches on 200, 401, 402, 413, 422 and 429, not on body codes, except `detail` for tasks.
2. **Session read.** `GET /api/auth/session` returns `principal` / `configured` / `pass` with the shapes above.
3. **Chat stream.** The chat stream is SSE `data:` JSON with the event types above. The first event is `thread`. Every failure is an `error` event inside a 200; the paywall is refusal `PAYWALL`.
4. **Health.** `GET /api/chat/v1/health` returns `{"ok": true}`, or the chat silently falls back to saved answers.
5. **Quota.** `GET /api/billing/quota?owner_ref=…` returns `{"unlimited": true}` or `{allowed, used, left, window, resets_at}`.
6. **Offer and checkout.** `GET /api/billing/offer` and `POST /api/billing/checkout` work as above. Checkout sends the browser back to `/?pass=welcome`, and the session read with `fresh=1` must reflect the pass within about 12 s.
7. **Logout.** `POST /api/auth/logout` returns `logoutUrl`.
8. **Voice.** `POST /api/voice/transcribe` returns `{"text"}`.

---

## 12. Tests and known gaps

### Test coverage

41 tests, all passing locally on 2026-10-12 (`python3 -m pytest -q tests` in `deploy/session`). CI on `main` failed before running them (§1).

| File | Tests | What they assert |
|---|---|---|
| `test_auth.py` | 7 | A valid RS256 token verifies, and the JWKS is fetched once then cached (`:49-55`). Wrong issuer, audience, expiry or empty sub is refused (`:58-70`). Another key, an unknown kid, or garbage is refused (`:73-80`). `owner_for`: a device never speaks as an account (`:83-86`). |
| `test_session_server.py` | 10 | Sign-in round trip (`:42-62`): authorize URL has S256, redirect_uri and audience; the flight cookie is `__Host-`, HttpOnly, Secure, SameSite=Lax; the code exchange sends `code_verifier` and the client secret; the principal shape; the database file contains no cookie, refresh token, email, name or sub; the ID token is not kept. A foreign state is `SIGN_IN_MISMATCH` and a garbage flight is `SIGN_IN_EXPIRED`; `screen_hint=signup` (`:65-73`). `safe_return` cases (`:76-78`). Unserved origin is refused; no `__Host-` on http (`:81-85`). Refresh at expiry−10 s rotates the refresh token (`:88-98`). Gateway relay carries `Bearer`, streams 3 frames, and a foreign `Origin` gets 403 (`:101-135`). |
| `test_billing.py` | 5 | A paid webhook grants and an unpaid one does not (`:48-53`). Wrong secret is `WEBHOOK_SIGNATURE` and an old timestamp is `WEBHOOK_STALE` (`:56-61`). Free asks run out and return the next day; `resets_at` is midnight UTC (`:64-72`). Checkout form fields (`:75-85`). Over HTTP, quota counts even when the upstream fails (502); the third ask gets PAYWALL SSE with the offer; checkout without a session is 401 (`:88-119`). |
| `test_channels.py` | 5 | Ciphertext comes back in order, the file contains no plaintext, and the sweep after 30 days gives `CHANNEL_NOT_FOUND` (`:33-49`). Only the token closes; a closed channel refuses posts (`:52-60`). The 31st post in a minute is `SLOW_DOWN`; bad base64 is `INVALID_CIPHERTEXT`; a path-traversal id is `NOT_FOUND` (`:63-74`). `wait` wakes on a post (`:77-82`). Over HTTP: create without sign-in is 401, posting needs only the id, read and decrypt work, an unknown id is 404, and a wrong close token is 403 (`:85-112`). |
| `test_voice.py` | 2 | A clip reaches Whisper at `/v1/transcribe` with its MIME and comes back as `{text, seconds}` only; a non-audio body is 415; a foreign Origin is 403 (`:49-61`). The third clip with a limit of 2 is 429; no Whisper is 503 `VOICE_NOT_CONNECTED` (`:64-75`). |
| `test_agent_server.py` | 12 | Chunk-to-event translation, including retract, labels, ignoring helper and middleware output, `DESK_FAILED` and `DESK_PAUSED` (`:182-192`). New thread, run body fields, scoped text, Bearer and HMAC visitor with no raw id (`:195-215`). Tool output and helper words never reach the browser (`:218-223`). A signed-in reader is the account; the Auth0 token is not sent; a device claiming `account:` gets `AUTH_REQUIRED` with no upstream call (`:226-237`). A 32-hex thread id is reused; a 404 thread gets a new one (`:240-252`). Upstream 409 becomes `THREAD_BUSY`; a stream error becomes `DESK_FAILED` with no `done`; pause becomes `DESK_PAUSED`; unreachable becomes `DESK_UNREACHABLE` (`:255-271`). Image parts; an oversized image is `INVALID_IMAGE` with no run (`:274-285`). Quota and paywall in Desk mode (`:288-296`). Disconnect cancels the run (`:299-313`). An unreadable stream gives `DESK_FAILED` and cancels (`:316-326`). Health, inbox, tasks and resume stubs (`:329-341`). Without the key, the gateway relay is used (`:344-375`). |

### Not covered by tests

- `/api/auth/session` and logout over HTTP
- `/api/billing/offer`
- the webhook over HTTP
- `fresh=1`
- the pass gate on channel creation
- channel events SSE
- the report route
- the `Auth0Admin` HTTP calls
- `serve.py` wiring
- nginx limits

### Known gaps and bugs

1. **Dangling references to code that does not exist.**
   - `agent_server.py:21-22` names `quantlay_session.research_runs`.
   - `scope.py:2` names the typed gateway `gateway.py`.
   - The docstrings in `auth.py:1-9` and `session_server.py:5,11-13` describe the gateway checking tokens; `owner_for` (`auth.py:104-111`) is used only by tests.
   - `serve.py:17-18,43` mention `--gateway`, "which no longer exists".
   - `requirements.txt:1` refers to quantlay-agent's lock.
   - `README.md:3-5` claims a cluster deployment that never merged.
   - Client and scripts name the deleted `quantlay_agent` files: `chat_events.dart:2`, `quantlay_config.dart:53`, `desk_api.dart:1-3`, `scripts/dev.mjs:62-63`, `scripts/phone_lane.mjs:38-39`.
   - `infra:clusters/lab/networkpolicies.yaml:66-67` allows egress to the retired `desk:8700`.
2. **Dead dependency.** `refusals.py:15-20` defines `Reference` and `Sha256`, which nothing uses; they are the only reason `pydantic` is a dependency.
3. **No upstream configured.** With no agent server and `--gateway ""`, `urllib.request.Request("/v1/…")` raises `ValueError` outside any `try`. The handler crashes and the connection drops (`session_server.py:620-621`).
4. **Unhandled network errors.**
   - `_post_form` and `billing._request` catch only `HTTPError`. A DNS or connection failure to Auth0 or Stripe raises and drops the connection: in sign-in callback, checkout, the webhook, and `GET /api/auth/session` on a pass-cache miss (`session_server.py:71-81`, `billing.py:46-52,168-171`).
   - The webhook also crashes on a validly signed body that is not JSON, or has a non-numeric `metadata.season` (`billing.py:206,216`).
5. **Rotating `SESSION_KEY` breaks old cookies.** `SessionStore.get` raises `InvalidToken` for any blob sealed with an old key. Every request carrying an old cookie then drops, until the cookie expires up to 30 days later (`session_server.py:158`).
6. **Session lifetimes.** The browser cookie's Max-Age is set once at sign-in and never refreshed, so the 30-day sliding idle window and the 90-day absolute limit never come into play: sessions end 30 days after sign-in (`session_server.py:258`). Abandoned rows are never swept (`session_server.py:152-155`).
7. **Weak quota key.** Signed-out readers are keyed by a client-chosen `owner_ref`, so rotating it or clearing storage resets the count (`session_server.py:296-302`).
   - The count is spent before validation and before the upstream call, so failed questions cost one (`test_billing.py:109`).
   - The count is per process and resets on restart.
   - Read and spend cut `owner_ref` to different lengths, 128 and 160 (`session_server.py:273,302`).
   - A device sending `owner_ref: "account:<x>"` spends from that account's bucket before Desk mode refuses it.
8. **Paywall when nothing is for sale.** The quota applies even when the pass is not on sale (`available: false`). Readers then hit PAYWALL while the sheet says "On sale soon". Channel creation likewise requires a pass that cannot be bought (`session_server.py:185,410`), unlike the client's rule that nothing is locked before the pass is sold (`season_pass_sheet.dart:28-31`).
9. **Remaining-count header goes the wrong way.** `X-Quantlay-Free-Asks-Left` goes to the upstream, not the browser, and does nothing in Desk mode (`session_server.py:612-613`).
10. **Address trust.** `CF-Connecting-IP` and `X-Forwarded-For` are trusted blindly. nginx sets neither, so off-Cloudflare traffic, such as the LAN NodePort, shares nginx's address for voice and channel limits and the `ip:` quota (`session_server.py:379-380,541,598`).
11. **nginx limits are below the server's.** The prod `/api/` location (1 MB, 30 s) is tighter than voice's 8 MiB and 90 s (`nginx-prod.yaml:141-142`): clips over 1 MB get nginx's 413, which the app calls "unheard", and slow transcriptions time out.
12. **Reports.** No rate limit, no check that the seq exists, and plaintext stored for 90 days (`channels.py:167-177`).
13. **Channels have no client.** Nothing in `lib/` calls `/api/channels`.
14. **Ignored redirect parameters.** `?signin=<code>` and `?pass=cancelled` are never read by the app, so a failed sign-in shows nothing.
15. **Password provider mismatch.** `LocalPasswordAccountProvider` expects a password `POST /api/auth/login`, which this service never implemented.
16. **Pass edge cases.**
    - Checkout does not check for an existing pass, so double purchase is possible (`session_server.py:511-520`).
    - The displayed price (`PASS_PRICE_CENTS`) is not tied to the Stripe Price's amount.
    - The granted `until` is always the configured `PASS_UNTIL`, even for a different `metadata.season` (`billing.py:216-219`).
    - Webhook events are not deduplicated. Re-delivery is harmless because the PATCH is the same.
    - The validity date uses `datetime.now`, not the injected clock (`billing.py:175`).
17. **Desk-mode stubs.** Tasks (503), inbox (`[]`) and resume (`DESK_PAUSED`) are stubs. The Auth0 access and refresh tokens are kept and refreshed for a gateway that no longer exists (`session_server.py:674-686`).
18. **Edge configuration.**
    - `FREE_ASKS=0` paywalls every question, but the client treats `allowed ≤ 0` as "no quota" and shows no banner (`desk_api.dart:47-48`).
    - An unknown `FREE_WINDOW` behaves as `day`.
19. **Server details.**
    - HTTP/1.0 with no keep-alive.
    - Methods other than GET and POST get the stdlib's 501.
    - Each channel events stream holds a thread for up to an hour, and the thread count is unbounded.
    - The voice address map is pruned only above 5000 entries.
20. **Production was not this code.** The live process ran the 2026-10-06 `quantlay_agent` copy from a deleted directory, in gateway mode, against a stopped gateway. Its SQLite files are deleted-but-open (§1).
21. **CI and deploy never completed.** The `main` CI run failed at Tests. Promotion targets an infra path that exists only on unmerged PR #185. Lab nginx points at a Service that does not exist.
