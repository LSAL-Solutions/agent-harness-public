# quantlay-backend

quantlay.world's backend (quantlay `backend/README.md`; the domain model is quantlay `docs/backend/domain-model.md`),
beside each env's cells: lab in `quantlay-lab`, prod in `quantlay`.

| Object | What it is |
|---|---|
| `quantlay-backend-db` | Postgres 17 on Longhorn, never on spark3; logical WAL for Realtime |
| `quantlay-backend-migrate` | `quantlay-worker migrate`: roles, then each migration not yet applied (the SQL is in the image) |
| `quantlay-backend-rest` | PostgREST over the `api` schema; the cells' nginx serves it at `/backend/rest/v1/` |
| `quantlay-backend-realtime` | Supabase Realtime (tenant `quantlay`); the cells' nginx serves it at `/backend/realtime/v1/` |
| `quantlay-backend-{reference,live,odds,forecast,outcome,context,research}` | the workers, one replica each, each as its own database login |
| `quantlay-backend-accounts` | sign-in, the Season Pass, free questions, the Desk relay, voice: `/api/` |
| `quantlay-backend-tickets` | the ticket reader: `/api/tickets/` |

**Image.** `[internal]/quantlay/backend`: quantlay CI builds it from `main` and proposes its digest for both
overlays (quantlay `ci/promote.py`); the merge is the deploy. Until the first digest lands, the pods wait on the image.

**Secrets.** `credentials.sh` makes the database's passwords and copies the account service's into
`[internal]` (owner-run, like the other credential scripts). The report writer's and the engine's
passwords are the reports datastore's (`[internal]`, `tensorlens-writer`); the NATS logins are
`[internal]` and, for the odds worker following the shared odds feed (no longer written: the
producer pipeline in `apps/quantlay-pipeline` replaced the poller), `[internal]`
(`platform/nats/credentials.sh`). The odds key is the pipeline's alone (`platform/ml/26-pipeline-secrets.yaml`), as are
the `reference_worker` and `odds_worker` logins it copies into `[internal]`.

**Who reaches it.** The cells (nginx), the agent server (it publishes reports as `report_writer` and reads the research
inputs through PostgREST), the engine in `ml` (it hands over completions as `tensorlens_engine`). The workers reach
the public internet on HTTPS only (no private range: never the host), NATS, the agent server and the image model.

**Voice.** The account service relays clips to Whisper when `WHISPER_URL` is set. No Whisper runs in the cluster yet
(the sunset session service reached the one on spark3's host, which nothing in the cluster may do), so voice answers
`VOICE_NOT_CONNECTED` until one does.
