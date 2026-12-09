# Accounts: households, sign-in, live feedback

Every family is a **household** in Postgres. Grown-ups sign in with Auth0 on their own device; a student's device is
paired with a code from a grown-up (and unpaired in one tap). Each household sees only its own data, and a student
only her own work. What's personal is encrypted at rest. Live updates go out through Supabase Realtime on the same
Postgres. The server is `backend/` (Python): **backend/README.md** for its parts, **backend/MODEL.md** for the
domain model.

## How it fits together

```
 her iPad ──┐   HTTPS (the API)              ┌── Postgres (axis)
            ├──► Axis Learning server ───────┤     row-level security per household, personal columns sealed
 Mom's ─────┤   (backend/, any number        ├── object storage (Garage, S3): guides' pictures, sealed
 phone      │    of pods)                    └── the model server (guides from photos, answer checks)
            │   WebSocket (live updates)
            └──► Supabase Realtime ◄── the same Postgres: events sent in the transaction that made the change
 Auth0 ◄────┘ grown-ups sign in (OIDC, PKCE); the server checks the access token
```

- **She turns a guide in** → `PUT /api/answers/<guide>` → the server stores it and, in the same transaction,
  publishes `sheet.turned_in` → every grown-up device in the household gets a toast ("Axis turned in
  “Geography”") and refreshes.
- **A grown-up reviews it**: *Got it* or *Try again* on each part, a note on each question, and **Send back** for a
  whole question. A question being sent back can also **start over**: when the review is sent, the server clears her
  answers to it. Sending publishes `review.sent` → her devices show "Mom sent 2 back to fix" and the questions
  reopen with the notes next to them.
- **Unpair a device** (Family & devices → Unpair) → its token stops working at once, it can't rejoin a live channel,
  and the device goes back to "Who's using this device?".
- **A grown-up deletes their account** (Family and devices → Delete my account, or the grown-up's menu) →
  `DELETE /api/account`. They leave the household; when they are its last grown-up the household goes with them,
  everything in it (children, devices, guides, answers, reviews, helper chats) and its pictures in object storage, and
  its devices are unpaired at once. When the owner leaves, the grown-up who joined first owns the household. Then the
  server deletes their Auth0 user, revoking Apple's token first when they signed in with Apple (**Deleting
  accounts** below). Copies in the nightly database backups age out within 16 days (lab's within 9).

Events only say what changed. The apps then fetch the data itself, and fetch everything again whenever their live
channel rejoins, so an update missed while offline still arrives.

## Who sees what

Kubernetes RBAC controls who may change the cluster. It doesn't decide which family's data a request may read. The
server decides with the household's role table, and Postgres enforces it again underneath:

1. Every request is signed in. A grown-up's Auth0 access token is checked against the tenant's published keys
   (RS256), issuer, audience and expiry. A student device sends the token it got when it was paired (`axd_…`); the
   server stores only its SHA-256 hash.
2. The server finds the household member that token belongs to (`owner`, `grownup` or `child`).
3. The request runs in a transaction that switches to the `axis_app` role (no login, no superuser, no `BYPASSRLS`)
   and sets `axis.household`, `axis.member`, `axis.role` and `axis.device` for that transaction only.
4. Row-level security policies on every table (`backend/src/axis/data/schema.py`) only show `axis_app` its own
   household's rows, and only let a student see her own answers, the reviews that were *sent* to her, her chats with
   the study helper (which only she writes; grown-ups read them), and finished guides that are hers (or the
   household's) and approved when approval is on. Column grants keep device and code
   hashes out of `axis_app`'s reach, and grown-ups' sign-in subjects sit in a table it can't read at all.

Even a bug in a query can't return another household's rows. The tests (`backend/tests/test_data.py`,
`backend/tests/test_api.py`) check this through the API and with raw SQL as `axis_app`. The owner connection is used
only for migrations, for redeeming sign-ins, pairing codes and invites, for deleting a grown-up's account, and for the
answer checker's ratings.

| Role | Can |
|---|---|
| `owner` | everything a grown-up can; started the household |
| `grownup` | see every child's work, review, send back, manage the household (its name and settings, members' names and grades), approve guides, add guides and pictures, add children, make pairing and invite codes, unpair devices |
| `child` | read her (approved) guides, write her own answers, ask the study helper about them, read feedback once it's sent, unpair her own device |

## Live updates

There is no socket of the server's own. Each change's transaction publishes its event with Supabase's
`realtime.send` (`axis.publish`), so it goes out only if the change commits, and Supabase Realtime, running on the
same database, delivers it on private channels:

| Channel | Who may join | What it carries |
|---|---|---|
| `grownups:<household>` | the household's grown-ups | every event in the household (`helper.flagged` only here) |
| `everyone:<household>` | every member | events about the whole household |
| `child:<member>` | that child, on a device still paired | events about her |

The app asks the server for a **live token** (`POST /api/live`): ES256, 15 minutes, carrying household, member, role
and device. Realtime checks it against the server's public key set, and `axis.may_hear` (a policy on
`realtime.messages`) checks the claims against the database on every join, so a member who left, or a device that was
unpaired, is refused at once and dropped when its token ends. The app refreshes the token before it ends.
`GET /api/config` names the socket (`live.url`) and the anon key that opens it (`live.key`, public).

## Encryption at rest

What's personal is sealed before it leaves the server (`axis.crypto`): household, member and device names, grades,
guides' content, drafts and the pages they were written from, her answers and turned-in rounds, reviews (and each round's copy as sent), the checker's
ratings, her chats with the study helper, and every picture.
AES-256-GCM, each value bound to where it lives, so a copied or altered value won't open. The keys are one setting,
`AXIS_DATA_KEYS`: the first key seals, the others still open what they sealed, so a key rotates by putting a new one
first and keeping the old one until nothing uses it.

## The database

The server makes what it needs on start: the database if it's missing (`CREATEDB`), then numbered migrations,
applied once inside one transaction under an advisory lock so several replicas can start at once
(`axis.schema_migrations` records them). It refuses a database whose migrations another server made. Once Supabase
Realtime has made its `realtime` schema on the database, the server puts `axis.may_hear` on `realtime.messages`
(on every start).

```sh
python -m axis.server --print-schema > schema.sql          # to read it, or have a DBA apply it
AXIS_DATABASE_URL=… python -m axis.server --migrate       # apply and exit
AXIS_LIVE_KEY=… python -m axis.server --jwks              # the live key's public key set, for Realtime's tenant
```

Tables: `households`, `members`, `sign_ins` (grown-ups' Auth0 subjects), `devices`, `pairing_codes`, `invites`,
`guides`, `answers`, `answer_rounds` (every turned-in round), `reviews`, `review_rounds` (each round's review as
sent), `checks`, `helper_chats` (her chats with the study helper, per question per round).

The first grown-up to sign in starts the first household. After that, only grown-ups with an invite code can join,
unless `AXIS_OPEN_SIGNUP=true`.

## Settings

| Variable | Example | |
|---|---|---|
| `AXIS_DATABASE_URL` | `postgres://axis@axis-db:5432/axis?sslmode=disable` | its own database; `sslmode`: `disable`, `require`, `verify-full` |
| `AXIS_DATABASE_PASSWORD` | from a Secret | keeps the password out of the URL |
| `AXIS_AUTH0_DOMAIN` | `your-tenant.us.auth0.com` | |
| `AXIS_AUTH0_AUDIENCE` | `https://axis-learning` | the Auth0 API's identifier |
| `AXIS_AUTH0_CLIENT_ID` | `abc123…` | the Auth0 application the apps use (public) |
| `AXIS_DATA_KEYS` | `2026-10:<32 bytes, base64url>` | the keyring what's personal is sealed with |
| `AXIS_LIVE_KEY`, `AXIS_LIVE_KEY_ID` | a P-256 private key (PEM), `axis-live` | signs live tokens; Realtime holds its public key set |
| `AXIS_LIVE_URL` | `wss://lab.axis-learning.app/socket` | Supabase Realtime as the apps reach it; unset: no live updates |
| `AXIS_S3_ENDPOINT`, `AXIS_S3_BUCKET`, `AXIS_S3_ACCESS_KEY`, `AXIS_S3_SECRET_KEY`, `AXIS_S3_REGION` | `http://[internal]`, `axis-pictures-lab`, …, `garage` | guides' pictures |
| `AXIS_OPEN_SIGNUP` | `false` | `true`: any signed-in grown-up may start a household |
| `AXIS_AUTH0_MANAGEMENT_CLIENT_ID`, `AXIS_AUTH0_MANAGEMENT_CLIENT_SECRET` | from a Secret | optional: deleting an account deletes the Auth0 user too (**Deleting accounts** below) |
| `AXIS_APPLE_TEAM_ID`, `AXIS_APPLE_KEY_ID`, `AXIS_APPLE_CLIENT_ID`, `AXIS_APPLE_PRIVATE_KEY` | from a Secret | optional, with the two above: Sign in with Apple's key, so a deleted account's Apple token is revoked |
| `AXIS_PASS_UNTIL` | `2027-06-30` | optional: the Axis Learning pass on sale lasts until then (a school year); unset, nothing is sold and nothing is locked |
| `AXIS_STRIPE_SECRET_KEY`, `AXIS_STRIPE_PRICE_ID`, `AXIS_STRIPE_WEBHOOK_SECRET`, `AXIS_PASS_PRICE_CENTS` | from a Secret, `price_…`, from a Secret, `2999` | the pass on the web: Stripe Checkout and its webhook (`/api/billing/stripe`) |
| `AXIS_APP_STORE_BUNDLE_ID`, `AXIS_APP_STORE_PASS_PRODUCT` | `world.axis.axisStudy`, `axis.pass.2026` | the pass in the apps: a non-renewing subscription, one product per school year (notifications at `/api/billing/app-store`) |
| `AXIS_PUBLIC_URL` | `https://app.axis-learning.app` | the app's https address; the plain-http home page sends grown-ups there to sign in, and so does "Sign in" on the landing page |
| `AXIS_SITE_HOSTS` | `axis-learning.app www.axis-learning.app` | host names (space or comma separated) that get the landing page (`site/`, built into the image at `AXIS_SITE`) and the demo instead of the app, never the API. Unset: every host is the app. Needs `AXIS_PUBLIC_URL` |
| `AXIS_LLM_URL`, `AXIS_LLM_MODEL` | `http://[internal]/v1`, `nemotron-3-nano-omni` | optional: guides written from photos, and her answers checked (docs/MODELS.md; `AXIS_CHECK*` there too) |

In the cluster they come from OpenBao through External Secrets (see **Kubernetes** below); nothing is typed into a
manifest.

## Setting up Auth0

1. **APIs → Create API**: name *Axis Learning*, identifier `https://axis-learning` (that's `AXIS_AUTH0_AUDIENCE`),
   signing algorithm RS256. Under its settings, turn on **Allow Offline Access** so the apps stay signed in.
2. **Applications → Create Application → Native**, name *Axis Learning*. Its **Client ID** is
   `AXIS_AUTH0_CLIENT_ID`. In its settings:
   - **Allowed Callback URLs** and **Allowed Logout URLs**, one per line (bundle id `world.axis.axisStudy`,
     Android package `world.axis.axis_study`):
     ```
     world.axis.axisStudy://YOUR_DOMAIN/ios/world.axis.axisStudy/callback
     world.axis.axisStudy://YOUR_DOMAIN/macos/world.axis.axisStudy/callback
     axislearning://YOUR_DOMAIN/android/world.axis.axis_study/callback
     https://YOUR_SITE
     ```
     `YOUR_SITE` is the https address the web app is served on: `lab.axis-learning.app` for lab,
     `app.axis-learning.app` for prod (`axis-learning.app` and `www` are the landing page, which has no sign-in). Sign-in comes back to exactly that origin, with no path or trailing slash.
   - **Allowed Web Origins** and **Allowed Origins (CORS)**: `https://YOUR_SITE`.
   - **Refresh Token Rotation**: on.
3. **Android builds** need the domain at build time: add `auth0Domain=your-tenant.us.auth0.com` to
   `android/local.properties` (or set `AUTH0_DOMAIN` when building). iOS, macOS and the web read it from the server.

Sign-in on the **web** needs the site on HTTPS (browsers only allow the sign-in library's cryptography on secure
pages). Students' devices don't sign in, so a plain-HTTP address still works for them. On an http page, the grown-up
card is turned off and, when the server has `AXIS_PUBLIC_URL`, a **Sign in at …** button goes to the https address
instead.

In prod the landing page is `axis-learning.app` and `www.axis-learning.app` (both in `AXIS_SITE_HOSTS`); its **Sign in**
goes to `AXIS_PUBLIC_URL`. The app is on its own host, `app.axis-learning.app`: its tunnel needs the same two public
hostnames the apex had (path `^/socket/` to Realtime with the Host header `axis.realtime`, everything else to the web
app), and Auth0 needs `https://app.axis-learning.app` in **Allowed Callback URLs**, **Allowed Logout URLs**, **Allowed
Web Origins** and **Allowed Origins (CORS)**. A build made before the move (`hostedOrigin` was the apex) points at a host
that has no API now: change the address in the app (**Grown-ups → the server card → Change**) or rebuild.

## Deleting accounts

The App Store requires that an account made in the app can be deleted in the app, and that deleting an account made
with Sign in with Apple revokes its Apple token. Deleting an account always deletes the household's data (above);
deleting the sign-in at Auth0 needs a Management API application:

1. **Applications → Create Application → Machine to Machine**, name *Axis Learning account deletion*, authorized for
   the **Auth0 Management API** with the permissions `delete:users`, `read:users` and `read:user_idp_tokens` (the last
   shows Apple's refresh token among the user's identities). Its Client ID and Client Secret are
   `AXIS_AUTH0_MANAGEMENT_CLIENT_ID` and `AXIS_AUTH0_MANAGEMENT_CLIENT_SECRET`.
2. **Authentication → Social → Apple**: turn on fetching Apple's refresh token, so Auth0 keeps one to revoke. Its Team
   ID, Key ID, Client ID (the Services ID) and Client Secret Signing Key (the `.p8` file) are `AXIS_APPLE_TEAM_ID`,
   `AXIS_APPLE_KEY_ID`, `AXIS_APPLE_CLIENT_ID` and `AXIS_APPLE_PRIVATE_KEY`.

Without the Management application the household's data still goes and the response says `signIn: kept`; the app
then says the family's data is deleted rather than the account. A failure part way answers 503 and nothing is lost
by trying again: `account_kept` (nothing was deleted) or `signin_kept` (everything but the sign-in was).

## Kubernetes

Everything for the app lives in [quantlay-infra](https://github.com/LSAL-Solutions/quantlay-infra), like quantlay:
`platform/axis-learning/` (namespaces, Postgres, Supabase Realtime, secrets, network policies; its README has the
owner steps) and `apps/axis-web/` (the server, `overlays/lab` and `overlays/prod`).

| | prod | lab |
|---|---|---|
| Namespace | `axis-learning` | `axis-learning-lab` |
| Address (HTTPS, through the tunnel) | https://axis-learning.app | https://lab.axis-learning.app |
| Deployed from | `main` | `development` |
| Secrets (OpenBao) | `[internal]` | `[internal]…` |
| Pictures (Garage, ns `datalake`) | bucket `axis-pictures-prod` | `axis-pictures-lab` |

The workflow (`.github/workflows/axis.yml`) builds every pull request; a merge to `development` promotes its image
to lab, and a merge to `main` promotes to prod: the digest lab ran when `main`'s tree is the tree lab built,
otherwise `main`'s own build. Flux applies what's promoted.

- **Postgres** (`axis-db`): postgres:17 on Longhorn with `wal_level=logical` (Realtime reads its messages from the
  WAL), a nightly `pg_dump`.
- **Supabase Realtime** (`axis-realtime`): one per environment, its tenant `axis` on the same database; the tunnel
  sends `/socket/` to it with the Host `axis.realtime` (Realtime takes the tenant from the host's first label).
- **Secrets**: `platform/axis-learning/credentials.sh` makes the Postgres and Realtime passwords, the data keys and
  the live key (its public key set beside it, for Realtime), and stores the Auth0 settings
  (`credentials.sh auth0 <lab|prod> DOMAIN AUDIENCE CLIENT_ID`); the Garage key comes from the datalake's
  `bootstrap.py`. External Secrets turns them into the server's environment.
- **HTTPS**: a Cloudflare tunnel per environment (`platform/axis-learning/60-cloudflared.yaml`) serves the site on
  its https hostname, behind Cloudflare Access (owner only) until the owner opens it. Access is a browser sign-in,
  so the phone, tablet and Mac apps can't get past it. Pairing's rate limit counts per caller by Cloudflare's
  `CF-Connecting-IP`.

## Moving to a cloud

Nothing in the app is tied to the cluster:

- **Postgres**: any managed Postgres 13+ with logical replication (Amazon RDS / Aurora, Google Cloud SQL, Azure
  Database for PostgreSQL, Neon, Crunchy Bridge), or Supabase itself, whose Realtime is the one used here. Change
  `AXIS_DATABASE_URL` (with `sslmode=verify-full`) and restore a `pg_dump`. The connecting user needs to own the
  schema and be able to `CREATE ROLE` once, or a DBA runs `--print-schema` and `GRANT axis_app TO <user>`. The
  row-level security moves with the data.
- **Object storage**: any S3 (AWS, R2, MinIO): `AXIS_S3_*` only. Pictures are sealed before they get there.
- **Auth0** is already hosted. Another OpenID Connect provider (Cognito, Entra ID, Keycloak, Zitadel) needs only the
  issuer and keys address the server checks (`OidcVerifier` in `backend/src/axis/signin/oidc.py`) and the app's
  sign-in (`Auth0SignIn` in `lib/data/session.dart`) changed.
- **The server** is a stateless container on port 8080, so it can run as several replicas behind any load balancer,
  or on Cloud Run, App Runner or Container Apps.

## What's next

- **Phone notifications** while the app is closed: a small worker that hears the households' channels and sends
  APNs and FCM pushes. Today a device learns the news when the app is open, or the next time it opens.
- Removing a grown-up from a household.
