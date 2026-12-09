# The estate visitor

The estate console's **visitor view** is a read-only view of the real estate. The live résumé
embeds it. This directory decides what that visitor may read, and the API server enforces it.

## The one place

`namespaces.yaml` lists the **blocked** namespaces (never visible; `personal` is the first) and the
**visible** ones. After an edit, run:

    python3 platform/estate-visitor/render.py

`render.py` writes two files:
- `30-bindings.yaml`: one RoleBinding per visible namespace;
- `platform/quantlay-ops/estate-visitor.env`: the ops service's config, as the ConfigMap `estate-visitor-config`. Its hash rolls the ops service. The ConfigMap must not share the account's name: kustomize would rewrite the impersonation grant's `resourceNames` to the hashed ConfigMap (it did, 2026-10-06, and every visitor read was refused).

CI runs `render.py --check`. It fails when the output is stale, or when a rule below breaks.

## Who reads

The account is `quantlay-ops/estate-visitor` (`00-serviceaccount.yaml`). No pod runs as it and it has no token. The ops service's own account, `estate-reader`, may **impersonate** it and no one else (`10-roles.yaml`). So every read a visitor makes is decided by the API server against these bindings:

| scope | may | never |
|---|---|---|
| cluster | `get`/`list` nodes, namespaces | anything else cluster-wide (no cluster-wide pod list) |
| each visible namespace (RoleBinding → ClusterRole `estate-visitor-namespace`) | `get`/`list` pods, services, endpoints, events, PVCs, deployments, daemonsets, statefulsets, replicasets, jobs, cronjobs, networkpolicies, pod metrics | Secrets, ConfigMaps, `pods/log`, `pods/exec`, `pods/attach`, `pods/portforward`, any `*/proxy`, tokens, any write |
| blocked namespaces | nothing: no binding, the API server refuses | |

Some values sit inside objects the visitor may read, so RBAC cannot cut them out:
- environment values in pod specs;
- event messages;
- status messages;
- addresses.

The ops service drops these the moment it reads them, then scrubs the answer of IPs, emails, image digests and OpenBao paths (quantlay_agent `ops/visitor.py`).

## The token

The résumé's server mints one token per visitor (the live résumé's `src/lib/visitor-token.ts`) and adds it to
every request it forwards, so the browser never holds one. It is an Ed25519 JWT with these claims:
- `iss: live-resume`;
- `aud: estate-visitor`;
- `sub: visitor:<hash>`;
- `scope: read`;
- `exp` at most 15 minutes after `iat` (the résumé uses 10);
- a `jti`.

The header carries `kid: live-resume-1`.

| | where |
|---|---|
| private key | OpenBao `[internal]`: `ESTATE_TOKEN_KEY` (base64 PKCS#8 DER). The résumé's ExternalSecret carries it into its Secret. |
| public keys | `keys/<kid>.pem` (public only; `render.py` refuses anything else), passed to the ops service as `ESTATE_VISITOR_PUBLIC_KEYS` |

To make the key, or replace it, run `python3 platform/estate-visitor/keys.py new [--rotate]`. It writes the private key to OpenBao with `kv patch`, as root, over stdin only, and writes the public key here.

## The way in

The console pod serves `/visit/` (the same build, re-based relatively and marked as the visitor view) and `/visit/api/` (proxied to the ops service, GET only) on two ports. Neither sets a cookie. Both send `Content-Security-Policy: frame-ancestors 'self' http://localhost:3000` and `Referrer-Policy: no-referrer`.

| port | who | what |
|---|---|---|
| 8080 | the owner, through estate.quantlay.world behind Cloudflare Access (no Bypass) | everything, plus `/visit/` as a preview: the owner's Access sign-in stands in for a token |
| 8081 | the résumé's server only (`platform/personal` egress → `estate-console:8081`, nothing else in quantlay-ops) | `/visit/` and `/visit/api/`, nothing else (404). The Access header is stripped, so only a résumé token gets in. |

The résumé presents them at `/console/` and `/console/api/` on its own origin (`ESTATE_VISITOR_URL`, `ESTATE_VISITOR_API` on its Deployment point at :8081). Its links: `/console/#/estate`, `/console/#/estate?sel=<node>`, `/console/#/since`, `?embed=1` for the stage, and `?demo=tour&from=resume&return=<url>` for the tour.

## Proof

After Flux applies, run `bash platform/estate-visitor/verify.sh`. It asks the API server (SubjectAccessReview, `kubectl auth can-i --as`) everything in the table above, and makes one real read in `personal` as the visitor, which must be Forbidden.
