# quantlay.world backend

The rewrite of the site's backend: **Postgres + Supabase Realtime, read by the app with `supabase_flutter`, written by Python workers.**

- `docs/backend/domain-model.md` is the model this implements.
- `docs/backend/session-service.md` is the spec of the sunset session service, which the account service rebuilds.

This folder holds the database (`db/`), the Python package that fills it and serves the app (`src/quantlay/`), their tests, the image and CI.

## The database (`db/`)

| File | Holds |
|---|---|
| `roles.sql` | PostgREST's and Realtime's roles, plus one login per worker. Each login is enabled only when its password is in the environment. The database's environment (`QUANTLAY_ENVIRONMENT`, lab or prod, required) goes to `meta.environment`, which only the owner writes; `shared.environment()` reads it. |
| `migrate.sh` | Runs `roles.sql`, then each numbered migration not yet applied, each in one transaction, recorded in `meta.migrations`. It is the same runner as the reports datastore's migration Job. |
| `0001_reference.sql` | Teams, venues, players, weeks and rosters; the translation tables `team_aliases` and `player_aliases`; the engine's target registry (46 targets, with the subjects and horizons each is legal for) |
| `0002_games.sql` | Games, with their status state machine, and their append-only timeline (`game_states`) |
| `0003_markets.sql` | Markets (one book-independent question each), append-only quotes, and the one main-line rule (`market_main_lines`) |
| `0004_forecasts.sql` | Forecasts and their state machine; `forecast_entities` (node id → player or team); distributions; summaries and line readouts; `publish()` and `retract()` |
| `0005_outcomes.sql` | Outcomes (provisional → official), and settlement as a view |
| `0006_context.sql` | Weather readings and news |
| `0007_insights.sql` | The ML team's typed slot for every analytical section (domain model §11.2a) |
| `0008_accounts.sql` | Accounts, Season Passes and free-question counts, under row-level security keyed on the token's `sub` |
| `0009_api.sql` | Everything the app reads: the `api` schema, one view per access pattern (domain model §6) |
| `0010_picks_and_live_retention.sql` | Every line a saved pick can name gets readouts and settles (`readout_lines`: ever quoted, plus lines a ticket photo named); a new line notifies the forecast worker; a replaced live forecast keeps only its row and summaries (domain model §12) |
| `0011_engine_inbox_and_events.sql` | The engine's completions inbox (`forecasting.receive_engine_completion`, its own login, nothing else); prod's operator approvals (below); a game's status as an event (`games` notice); the live tab's state fields |
| `0012_reports.sql` | The game reports, moved from the reports datastore (contract checks unchanged; a report publishes only against a request this database queued); a request's input is a frozen research input here, and its forecast keeps its detail; the ready-request outbox (a game's pregame report at most every 12 hours) |
| `0013_app_reads.sql` | What the app reads beside a forecast's rows: its prediction digest and when it was computed (`api.forecasts`), and its players as its graph names them, with their team (`api.forecast_players`) |

**The engine's door.** A completion is received once (a digest seen before is a duplicate, or refused again). In
prod, a release that isn't production-qualified is taken only for the games an operator approved, by the exact
authority document its bundle pins; otherwise the inbox answers `refused` and the engine records that and moves on.
The owner approves and revokes, and can try again a completion the forecast worker set aside:

```sql
select forecasting.approve_operator_release('<the bundle's operator-activation.json, bundle_id resolved>'::jsonb);
select forecasting.revoke_operator_release('<approval_id>', '<why>');
select forecasting.retry_completion('<completion_id>');   -- one set aside after repeated failures, bytes kept
```

The private schemas (`league`, `markets`, `forecasting`, `accounts`) hold the domain. The app sees only `api`.

### Rules the database enforces, whoever writes

- **State machines.** Games, forecasts, markets, outcomes and Season Passes only move along their transitions. Entering a state stamps its time.
- **Written once.** Game states, distributions, summaries, readouts, quotes, weather and the insight slots are never changed after they are written.
- **Legal subjects.** A distribution, market or outcome must name a (target, subject, horizon) the engine allows, and carry the shape its target's task asks for:
  - a regression target has 7 increasing quantiles;
  - a classification target has a probability;
  - an unavailable one has neither, with a status saying why.
- **One current forecast** per game and kind, moved by `publish()` in the forecast's own transaction. A forecast older than the current one is refused, and so is a pregame forecast after kickoff.
- **One main-line rule:** the line the most distinct books offer as main with an active quote; on a tie, the lower line.
- **Least privilege.** Each worker can write only its own aggregates. `anon` and `authenticated` read only `api`.
- **Realtime hints.** Every write ends with a hint, sent from inside its transaction, on `game:<id>`, `week:<season>_<week>` (the week as in game ids: `week:2026_05`) or `news`. The app re-reads on the hint, and on every rejoin.

### Tests

```sh
python3 -m pytest -q backend/tests
```

The tests need Docker, `psycopg` 3 and `pytest`. They:
- start a throwaway `postgres:17`;
- run `migrate.sh` in it, as the cluster's Job will (then once more, to show it is a no-op);
- check each rule above;
- serve a second migrated database through the cluster's pinned PostgREST (`v14.17`), and read it over HTTP the way `supabase_flutter` does, with a signed token.

To use other images, set `BACKEND_TEST_IMAGE` and `BACKEND_TEST_POSTGREST`.

## The package (`src/quantlay/`)

The class pattern of the rewrite (the OOP guide, as Axis Learning's backend applies it): the domain's entities own their
rules and tell-don't-ask methods, value objects replace primitives, the database's repositories sit behind each
transaction (`Session`), and the sources are adapters behind small interfaces, so every worker takes its collaborators
in its constructor and the tests hand it stand-ins.

| Package | Holds |
|---|---|
| `ids` | `TeamCode`, `PlayerId`, `GameId` (natural keys as value objects), `new_id()` (UUID v7) |
| `league` | `Game` (its state machine), `GameState`, `Score`, `Clock`, `Outcome` (provisional → official), `AliasBook` (every source's spelling, refused rather than guessed), the target registry, stat lines, weather, news |
| `markets` | `Market` (its state machine), `MarketDefinition` (the book-independent question), `Line` (the half-point lattice), `Quote` |
| `forecasts` | `Distribution` (the one quantile CDF: the engine's readout, checked against it), `Chance`, `Forecast` (from the engine's native document: its nodes, summaries, readouts), the research input |
| `data` | `Database` (a worker's own login; its notices), `Session` and the Postgres repositories |
| `sources` | nflverse, ESPN, The Odds API, Open-Meteo: what each serves, as the league's values |
| `live` | ESPN → the engine's state document (`QuantlayLiveStateV1`, checked against quantmodel's normalizer); the engine's lane (NATS KV + hint) |
| `workers` | one per aggregate (below) |
| `pipeline` | the producer pipeline as Dagster assets (below): the league from the frozen nflverse snapshot, the books' reads in the lake, the markets applied from them, and the checks that say whether each did its work |
| `accounts` | the account service: sign-in (a sealed cookie, no session table), the Season Pass, free questions, the Desk relay, voice |
| `tickets` | the ticket reader: a slip photo → legs bound to markets, or refused |

### The workers

Nothing runs on a timer. A worker wakes on the database's notices, or follows something live (each pass starts when
the last ends, paced by its source), or waits for the moment the schedule names. A worker that follows notices
(`workers.base.Events`) listens first, then catches up on what it may have missed (at start and after every
reconnect), so a deploy, a crash or a dropped connection loses no event; a handler that fails is logged and the worker
catches up after a pause, and a lost connection reconnects.

| Worker | Wakes on | Writes |
|---|---|---|
| `reference` | start; a week's last final | teams, venues, weeks, games, players, rosters, ESPN's ids (nflverse); the week's networks (ESPN's scoreboard) |
| `live` | a game near kickoff or in progress (follows it) | the game's status and score, its states; each state to the engine's lane (ESPN) |
| `odds` | each read of the shared odds feed (NATS `SOURCES_ODDS`, its own durable consumer); kickoff and cancellation (`games`) | markets, quotes, closing and voiding |
| `forecast` | `engine_completions`, `readout_lines` | forecasts, summaries, readouts, publishing; research requests at checkpoints |
| `outcome` | a final (`games`); nflverse's numbers while a final lacks them | outcomes, settling and voiding markets (ESPN, nflverse) |
| `context` | the games of the next week (follows them); ESPN news | weather readings, news |
| `research` | `research_requests` | ready events to the agent server (`POST /events`, `game.ready`) |

The books are read once for lab and prod (owner 2026-10-14: one key, one poll): `quantlay-worker odds-poller` runs in
`quantlay-sources` with no database, reads The Odds API on the old refresh's schedule (`markets/odds_schedule.py`: in
full when a game has no read yet and at 24 hours and 75 minutes before kickoff, the slate's game lines hourly and every
quarter hour near kickoff, a listing every six hours until the player props post; each full read asks only for the
markets the books list) and publishes each read to the stream `SOURCES_ODDS` (`sources/odds_feed.py`); its clock is the
KV bucket `sources-odds-clock`. Each env's `odds` worker writes its own database from the stream.

### The producer pipeline (`src/quantlay/pipeline/`)

The league and the markets reach each env's store in one chain, started by new nflverse data, so the books are read for
data the store already holds (the week-7 props were read before their roster and dropped, silently):

```
nflverse_snapshot ─▶ <env>/league ─▶ odds_reads ─▶ <env>/markets
(quantmodel's)       the snapshot's    every event     the stored reads applied;
                     games, players,   in full, once   a blocking check per step
                     rosters, ESPN     for both envs
```

- `chain_when_nflverse_changes` (every 5 minutes) starts an env's chain (`chain_lab`, `chain_prod`) for the newest
  snapshot that env's ingest froze (each env ingests onto its own volume). The run key is job + snapshot, so a snapshot
  is one chain however often the sensor looks, and after a deploy or a stopped sensor the newest snapshot is chained as
  soon as the sensor looks (older ones frozen meanwhile are superseded by it).
  `<env>/league` reads that snapshot (`SnapshotNflverse`: the reference worker's own
  sync over the parquet files, through the same parsers as the CSV releases), so the model's inputs and the store are one
  version. `odds_reads` reads the books once (the second env's run finds every event fresh since the snapshot and spends
  nothing) into the lake (`lake.py`: S3, `odds/reads/<event>/<kind>/<time>.json` and the event's read clock).
  `<env>/markets` applies the newest stored reads with that env's `odds` login (`OddsWorker.apply`: it writes only what
  moved, so applying a read again is free).
- The checks are blocking (`checks.py`): `rosters_cover_the_week` (every game within a week has players on both teams)
  stops the chain before the books are read, and `player_props_matched` (a read that carried player markets opened some,
  with at most a quarter of its players unmatched) fails the markets step with the game and the reason. A read that
  came before its roster is not lost: it is in the lake, and the next markets step applies it.
- `refresh_when_due` (every ten minutes) asks for `refresh_<env>` when the schedule has a read due (the checkpoints, the
  hourly game lines, the probes for props) once a chain has applied the books to the env, unless a chain or refresh for
  it is waiting or running. Chains follow the data and refreshes follow the clock: a chain that stopped at a check (a
  roster not posted yet, props that matched nobody) does not stop the game lines and the reads before kickoff, and its
  failed run keeps saying what is wrong. One run at a time (pool `chain`). The sensor runs in the code location's pod,
  which therefore holds the books' key and the lake's secret (not the databases' logins).
- Runs are small pods (`runs.py`) with that env's two database logins, the books' key, the lake's secret, and that env's
  producer volume read-only (lab and prod each ingest onto their own, so the mount is the job's, not the location's).

The code location is `quantlay.pipeline.definitions`, in the `pipeline` image (`docker build --target pipeline`; the lock
is `requirements-pipeline.txt`, from the `pipeline` extra). `pipeline/` needs that extra (dagster, boto3, pyarrow); the
workers do not import it.

A new database is brought up to date by the `reference` worker's start (the season's league; past games finished
from nflverse's scores) and `quantlay-worker backfill`, once, as the outcome worker's login: provisional and official
outcomes for every final of the season so far (ESPN, nflverse). Both are idempotent. Forecasts are not backfilled: a
pregame forecast publishes only before its kickoff.

The services: `accounts` (`/api/auth`, `/api/billing`, `/api/chat`, `/api/voice`) and `tickets` (`/api/tickets/read`).
Run any of them as `quantlay-worker <name>` (`migrate` applies `db/`); the settings are the environment
(`src/quantlay/cli.py`). The image is `backend/Dockerfile`; CI is `.github/workflows/backend.yml`.

### Tests

```sh
cd backend && python -m pytest -q
```

Locally the tests start a `postgres:17` container and the cluster's pinned PostgREST image. CI has no Docker:
`ci/test-services.sh` starts a pinned Postgres 17 in the job, with psql and PostgREST's release binary, and points
the tests at them. Schema tests run in a rolled-back transaction; worker tests each get a database of their own,
cloned from a migrated template, and connect as the worker's own login.
