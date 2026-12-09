# platform/axis-learning — Axis Learning

Owner direction 2026-10-05: "everything for this app lives there", the web app in `apps/axis-web`, lab and
prod like quantlay, the namespace renamed from `home`. The app is the
[axis-study](https://github.com/LSAL-Solutions/axis-study) repository (its `docs/ACCOUNTS.md` explains
the accounts design: households, row-level security, Auth0, pairing, live events).

| | prod | lab |
|---|---|---|
| Namespace | `axis-learning` | `axis-learning-lab` |
| Address (Cloudflare Access) | https://axis-learning.app | https://lab.axis-learning.app |
| Web app | `apps/axis-web/overlays/prod`, Flux `axis-web-prod` | `apps/axis-web/overlays/lab`, Flux `axis-web-lab` |
| Promoted from | the axis-study repository's `main` | its `development` branch |
| Files volume | `axis-web-data` 5 Gi (spark1) | `axis-web-data` 2 Gi (spark3) |
| Postgres | `axis-postgres` (spark3), nightly dumps to spark1 | `axis-postgres` (spark3), no dumps |
| OpenBao tree | `[internal]` (role `axis-learning`) | `[internal]` (role `axis-learning-lab`) |
| NATS account | `AXIS` (user `axis-web`) | `AXISLAB` (user `axislab-web`) |

| File | What |
|---|---|
| `00-namespaces.yaml` | both namespaces (warn restricted) |
| `10-networkpolicies.yaml` | default deny; the tunnel → web app; web app → its Postgres, NATS, Auth0 (443), Omni |
| `20-data.yaml` | the web app's files volumes (prune off: no app change can delete them) |
| `40-postgres.yaml`, `41-postgres-dump.yaml` | a plain postgres:17 StatefulSet per env; prod's nightly `pg_dump` (14 days) |
| `50-secrets.yaml` | ServiceAccount + SecretStore per namespace; ExternalSecrets for Postgres, NATS, Auth0 |
| `credentials.sh` | makes the Postgres passwords; writes the Auth0 settings and restarts the app |

## The Python server (2026-10-12)

The app's server is being replaced: axis-study `backend/` (Python) takes over from the Dart server, on the same
image name. It runs only with accounts, on **its own database** (`axis` on `axis-db`, empty at first: no data is
carried over, owner 2026-10-11), with live updates through **Supabase Realtime** (`45-realtime.yaml`, one per env on
the same database, reached at the site's `/socket/` through the tunnel), guides' pictures in **Garage** (datalake
buckets `axis-pictures-{lab,prod}`), and what's personal sealed (AES-256-GCM, keys in OpenBao). It reads only
`AXIS_*` settings (Secret `axis-server`, `50-secrets.yaml`); the Dart server reads only `AXIS_*`, so this can land
before the image switches, and the image can switch in either order without the two servers touching each other's
data.

| New | Where |
|---|---|
| `axis-db` with `wal_level=logical` | `40-postgres.yaml` (Realtime reads the server's messages from the WAL) |
| Supabase Realtime `axis-realtime`, tenant `axis` | `45-realtime.yaml`: its init makes the database `axis`, Realtime's roles and schemas |
| Secrets `axis-server`, `axis-realtime` | `50-secrets.yaml`, from `[internal]` |
| Policies: tunnel → Realtime :4000, Realtime → Postgres, server → Garage :3900 | `10-networkpolicies.yaml`, `60-cloudflared.yaml`, `platform/datalake/10-networkpolicies.yaml` |
| Buckets and keys `axis-pictures-<env>` / `axis-<env>` | `platform/datalake/bootstrap.py` → `[internal]` |

Steps, lab first:

1. Before the merge: `credentials.sh backend`, `credentials.sh realtime` (each env's keys, made once and kept),
   `platform/datalake/bootstrap.py` (the buckets and keys).
2. Merge: `axis-db` and `axis-realtime` start; `axis-server` and `axis-realtime` sync.
3. Cloudflare: the env's tunnel sends `<host>/socket/` to `http://axis-realtime.<namespace>.svc.cluster.local:4000`
   with the Host header `axis.realtime`, before the hostname's catch-all.
4. The image switches when axis-study's `development` (lab) or `main` (prod) carries the Python server.
5. Afterwards, in a pull request of its own: the `AXIS_*` settings, `axis-web-accounts`, `axis-web-nats`, the
   files volume and the node pin go, and `axis-postgres` (the Dart server's database) stops.

## Two ways the web app runs

With nothing set it is the **home server**: guides, answers and reviews as files on `axis-web-data`, everyone
on the LAN trusted, live updates in the pod. Once `[internal]` exists, the `axis-web-accounts` Secret
appears (Auth0 settings plus `AXIS_DATABASE_URL`) and, after a restart, it runs with **accounts**: households
in Postgres with row-level security, grown-ups signing in with Auth0, students' devices paired with a code, live
events through NATS JetStream (stream `AXIS_EVENTS` in the env's own account). The app creates its database
objects itself on start; the first household imports the files on the volume, so nothing she did is lost.

## Owner steps

1. **Before the first apply** (the database and NATS need their passwords):
   ```
   platform/shared-services/bootstrap.sh          # the axis-{prod,lab}-{read,write} policies and the two roles
   platform/nats/credentials.sh                   # AXIS / AXISLAB users → [internal], auth include
   sudo -n k3s kubectl -n infra rollout restart statefulset/nats   # load the new accounts
   platform/axis-learning/credentials.sh          # [internal]
   ```
2. **Merge**: Flux creates both namespaces, removes the old web app from `home` and starts `axis-web` in
   `axis-learning` (it seeds the guides on its new, empty volume) and in `axis-learning-lab`.
3. **Axis's files** were copied out of the old `home` namespace on 2026-10-05 (a one-time script, since removed).
4. **Turn accounts on**, lab first: `credentials.sh auth0 lab <domain> <audience> <client-id>`, try it, then
   the same for `prod`.

## Auth0 settings (one per env)

- **API**: identifier = the audience (e.g. `https://axis-learning`, lab `https://axis-learning-lab`), RS256,
  **Allow Offline Access** on.
- **Application**, type Native. Its Client ID is the third argument above. **Allowed Callback URLs** and
  **Allowed Logout URLs** (replace DOMAIN with the tenant's domain):
  ```
  world.axis.axisStudy://DOMAIN/ios/world.axis.axisStudy/callback
  world.axis.axisStudy://DOMAIN/macos/world.axis.axisStudy/callback
  axislearning://DOMAIN/android/world.axis.axis_study/callback
  ```
  Refresh Token Rotation on. Android builds also need `auth0Domain=DOMAIN` in `android/local.properties`.
- **Web sign-in** needs the site on HTTPS (the sign-in library needs a secure page): the tunnels' hostnames
  (`https://axis-learning.app`, `https://lab.axis-learning.app`) are the only addresses, so add their origins to
  Callback, Logout and Web Origins. The WiFi LAN address and `axis.home` are gone (owner 2026-10-08).

## Public edge (Cloudflare tunnels)

Owner direction 2026-10-05: "the full cloudflare tunnel deployment … for lab and prod". One tunnel per env, so a
lab change cannot touch the prod edge (quantlay's pattern). The connectors are `60-cloudflared.yaml` (two per env,
one per node); routes, Access and DNS live in Cloudflare, zone `axis-learning.app`.

| Tunnel | Hostnames | Service |
|---|---|---|
| `axis-learning-prod` | `axis-learning.app`, `www.axis-learning.app` (the landing page), `app.axis-learning.app` (the app and its API; `^/socket/` to Realtime with Host `axis.realtime`) | `http://[internal]` |
| `axis-learning-lab` | `lab.axis-learning.app`, `lab-site.axis-learning.app` | `http://[internal]` |

Every other path on a tunnel answers 404. Each connector token goes to OpenBao at `[internal]`,
key `TUNNEL_TOKEN` (UI: `http://<node>:31820`); the connectors start once it is there.

**Access first, then DNS.** The home server (prod until `credentials.sh auth0 prod …`) has no sign-in: it trusts
whoever reaches it, and on the LAN a NetworkPolicy is the only gate. So every hostname sits behind a Cloudflare
Access app with the owner-only rule (the estate console's) *before* its DNS record exists. Prod's gate comes off
only after accounts are on in prod. Lab's stays, like lab.quantlay.world. With HTTPS, grown-ups can sign in on the
web: add `https://lab.axis-learning.app` (and later `https://axis-learning.app`) to the Auth0 application's Allowed
Callback URLs, Allowed Logout URLs and Allowed Web Origins. Each overlay sets `AXIS_PUBLIC_URL` to its
hostname, so the plain-http LAN page offers grown-ups a "Sign in at …" button that goes there. The phone, tablet and
Mac apps can't get past Access; they keep using the LAN address until the gate comes off.

### The landing page in lab

The landing page (axis-study `site/`) is in the same image as the app. The server gives it, and `/demo/`, to the
hosts in `AXIS_SITE_HOSTS` (the lab overlay sets `lab-site.axis-learning.app`) instead of the app, and never the API;
every other host is the app as before. "Sign in" on it goes to `AXIS_PUBLIC_URL`, so in lab it sends owner and
visitors to `https://lab.axis-learning.app`, where the app and its Auth0 sign-in already are. Nothing about the app's
host moves in lab.

The host needs three things in Cloudflare, in this order (Access first, as above):

1. **Access**: a self-hosted application for `lab-site.axis-learning.app` with the reusable "Axis Learning: owner only"
   policy (the same as `lab.axis-learning.app`'s), and the "Host checks (service token)" policy if you want
   `cloudflare-access-checks.env` to be able to check it.
2. **Tunnel route**: in `axis-learning-lab`, a public hostname `lab-site.axis-learning.app` to
   `http://[internal]`, above the 404 catch-all. (The `/socket/` rule stays
   on `lab.axis-learning.app` only: the landing page has no live updates.)
3. **DNS**: the CNAME to the lab tunnel, proxied (adding the public hostname in the dashboard creates it).

Then `https://lab-site.axis-learning.app/` is the landing page once the lab image that carries it is applied (the
axis-study workflow proposes that pull request on every merge to `development`).

### The landing page in prod (owner 2026-10-21: the root lands on it, not on the sign-in)

Prod is the other way round: `axis-learning.app` and `www.axis-learning.app` are the landing page (the prod overlay's
`AXIS_SITE_HOSTS`), and the app and its API are on `app.axis-learning.app` (`AXIS_PUBLIC_URL`, `AXIS_LIVE_URL`). The
apex has no API any more, so before the overlay changes, in this order:

1. **Tunnel routes** in `axis-learning-prod`, above the 404 catch-all, copied from the apex's two: public hostname
   `app.axis-learning.app` with path `^/socket/` to `http://[internal]` (HTTP
   Host header `axis.realtime`), and `app.axis-learning.app` to `http://[internal]`.
   The dashboard also creates the **DNS** CNAME to the prod tunnel, proxied. No Access app on it (Auth0 is the sign-in).
2. **Auth0** (the *Axis Learning* application): add `https://app.axis-learning.app` to Allowed Callback URLs, Allowed
   Logout URLs, Allowed Web Origins and Allowed Origins (CORS). The apex stays listed until nobody has a session there.
3. Then merge the overlay change. The apex and `www` become the landing page at once; a build made before the move has
   the apex as its address (`StudyApi.hostedOrigin` is now the app host): change it in the app (**Grown-ups → the
   server card → Change**) or rebuild.

## Operations

- Logs: `kubectl -n axis-learning logs deploy/axis-web`. The Python server prints "Axis Learning on …" with its
  database, sign-in, pictures and live updates; the Dart server prints "Accounts on". Realtime:
  `kubectl -n axis-learning logs deploy/axis-realtime`.
- Database shell (the Python server's): `kubectl -n axis-learning exec -it axis-db-0 -- psql -U axis axis`. The Dart
  server's, while it runs: `axis-postgres-0`, database `axis_learning`.
- The schema: the server migrates on start; `python -m axis.server --migrate` does only that, `--print-schema`
  prints it.
- Restore a dump (the nightly dumps are of `axis` on `axis-db`): `gunzip -c <file> | psql -h axis-db -U axis axis`
  from a pod in the namespace.
- Rotate the data keys: in `[internal]`, put a new `<id>:<32 bytes, base64url>` first in `data_keys` and
  keep the old ones after it (the first seals, all of them open), then restart `axis-web`. Never drop a key while
  anything is still sealed with it.
- Rotate the Postgres password: delete `[internal]`, run `credentials.sh`, then
  `ALTER USER axis PASSWORD '…'` in `axis-db` (and `axis-postgres` while it runs; the image sets it only on first
  start) and restart `axis-web`.
