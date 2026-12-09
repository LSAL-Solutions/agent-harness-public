# quantlay.world backend: domain model (v1, draft for review)

Status: **draft v2**, 2026-10-12. The owner's decisions on v1's open questions are in §9. This is the first step of the backend rewrite. The owner's direction:

> "sunset delete the entire backend that exists now and start fresh … postgres realtime updates use flutter supabase … Python workers + SQL"

The model follows two guides the owner gave:

- **The data-modeling guide.** Model the domain, not the UI, the database or the API. Use entities and value objects, small aggregates, and explicit state machines. Check the model against every access pattern.
- **The OOP guide.** Use value objects instead of primitives, put behaviour with the data it changes, and add no interface that has only one implementation.

The schema is `backend/db/` (migrations `0001`–`0009`, tested in `backend/tests`; see `backend/README.md`). The Python workers come next.

Inputs (measured or read on 2026-10-12):

- **Every read the Flutter app makes:** 15 pages and features. These become the access patterns in §6.
- **The current report datastore schema.** These are the `forecasts.*`, `site.*`, `published.*`, `research.*` and `reports.*` tables in quantlay-infra `apps/quantlay-reports/base/sql`.
- **What the sources and the engine provide:**
  - nflverse: schedule, rosters, play-by-play;
  - ESPN: scoreboard, summary, plays, news;
  - The Odds API: catalogs, offers, quotes;
  - Open-Meteo: weather;
  - the TensorLens marginal forecast: 7 horizons, 7 quantile levels, about 60 targets, and 171 graph nodes per game.
- **Measured traffic and write rates.** These are in `docs/backend/` through the clean-house work.

## 0. What changes, in one paragraph

Today the app reads files: the week overlay, readings, summaries and live summaries. They are written as content-addressed blobs and fetched in chunks through RPCs. Most of their fields are shaped for the screens: `QuantlayGameForecastV2`, `QuantlayLiveSummaryV1`, `propsRef`, and so on.

The new backend stores the **domain** in typed tables: games, live states, forecasts, markets and quotes, and outcomes. The app reads it through PostgREST views and hears about changes through Realtime. Screen-shaped values are **derived**:

- **In SQL views,** for small joins.
- **In a few small tables a worker writes when a forecast is published,** where the derivation needs the forecast's distributions. Examples are a line's chance in 100 and the hero's "who wins". Those tables are measured read paths, not the model.

No file overlay, no chunk RPC and no sealer are needed.

## 1. Entities and value objects

| Name | Kind | Identity | Lifecycle |
|---|---|---|---|
| Team | entity (reference) | nflverse code, e.g. `ATL` | rare changes (names, colours) |
| Venue | entity (reference) | slug, e.g. `mercedes-benz-stadium` | rare changes |
| Player | entity (reference) | GSIS id `00-0039917` | name or position changes; joins and leaves teams |
| Sportsbook | entity (reference) | Odds API key, e.g. `draftkings` | rare changes |
| Week | entity | `(season, week)` | upcoming → in play → settled (derived from its games) |
| **Game** | **aggregate root** | `2026_05_BAL_ATL` | scheduled → in progress → final (§5.1) |
| GameState | entity (append-only) | `(game_id, revision)` | written once per observed play; never changed |
| **Forecast** | **aggregate root** | UUID v7, plus the engine's `prediction_digest` (unique) | computed → published → superseded or retracted (§5.2) |
| Distribution | value object (child rows of Forecast) | `(forecast_id, subject, target, horizon)` | immutable once written |
| **Market** | **aggregate root** | UUID v7, unique on its definition | open → closed at kickoff → settled (§5.3) |
| Quote | entity (append-only, child of Market) | UUID v7 | active, suspended or withdrawn; each change is a new row |
| LineReadout | derived, stored | `(forecast_id, market_id, line)` | written with the forecast; immutable |
| **Outcome** | **aggregate root** | `(game_id, subject, target, horizon)` | provisional → official (§5.4) |
| WeatherReading | entity (append-only) | `(game_id, issued_at)` | written per refresh |
| NewsItem | entity | `espn-<id>` | revised when the source changes it |
| Report | entity (existing `reports.game_reports`) | `report_id` | one edition per checkpoint |
| Account | entity | Auth0 subject `sub` | created at first sign-in |
| SeasonPass | entity | `(account_id, season)` | purchased → active → expired |
| QuestionAllowance | entity | `(account_id, window_start)` | counts a signed-in account's free Desk questions per window. Anonymous visitors are counted in the account service's memory only, as before: no visitor ids are stored (owner rule: accounts only for subscriptions, no user data) |
| TeamAlias, PlayerAlias | entity (translation) | `(source, alias)` / `(source, external_id)` | rows added as sources appear |

**Value objects** have no identity of their own and are stored in their owner's row:

- **Score:** `(home, away)` points. Both are ≥ 0.
- **Clock:** `(period, seconds_remaining)`. Period 1–4, or 5 and up for overtime; seconds 0–900.
- **FieldPosition:** `(possession: home|away, down 1–4, to_go, yardline_100)`.
- **Subject:** what a forecast, market or outcome is *about*. It is a `player`, a `team` or the `game`, and carries `player_id`, `team_id` or neither. This replaces today's string keys (`G`, `H`, `A`, GSIS ids, and node ids such as `G:ATL:person:00-…`).
- **Target:** a closed enum taken from the engine's registry, e.g. `passing_yards` or `anytime_touchdown`. Each target carries its **task** (`regression` or `classification`) and its **units** (`yards`, `count`, `points` or `indicator`).
- **Horizon:** `full_game | first_half | second_half | q1 | q2 | q3 | q4`.
- **Distribution:** two kinds. A regression target gets 7 quantiles (`q05 q10 q25 q50 q75 q90 q95`). A classification target gets a `probability` between 0 and 1. A distribution can also be explicitly `unavailable`, with a reason. Its own methods are `chance_over(line)`, `chance_under(line)` and `middle()`. This is the one implementation of the quantile CDF; today it lives in `site_forecast.py`.
- **Line:** a number on a half-point lattice (sacks use halves too).
- **AmericanPrice:** an integer with |x| ≥ 100.
- **Comparator:** `over | under | at_least | at_most | equals | wins`.
- **Settlement rule:** `boolean_question | push_at_line | tie_push`.

## 2. Relationships

| Relationship | Kind | Cascade | Notes |
|---|---|---|---|
| Game → Team (away, home) | many-to-one, required | restrict | away ≠ home |
| Game → Venue | many-to-one, required | restrict | neutral sites are venues too |
| Game → Week | many-to-one, required | restrict | via `(season, week)` |
| GameState → Game | many-to-one, required | cascade | a game's timeline |
| Forecast → Game | many-to-one, required | restrict | at most one *current* pregame and one *current* live forecast per game (§3) |
| Forecast → GameState | many-to-one, optional | restrict | live forecasts name the state they were computed from |
| Distribution → Forecast | many-to-one, required | cascade | written in one transaction with its forecast |
| Distribution, Market, Outcome → Player or Team | polymorphic via Subject | restrict | a `subject_kind` check plus nullable `player_id` / `team_id` FKs: one is set for player/team, neither for game |
| Market → Game | many-to-one, required | restrict | |
| Quote → Market, Sportsbook | many-to-one, required | cascade (market) | append-only |
| LineReadout → Forecast, Market | many-to-one, required | cascade (forecast) | |
| Outcome → Game | many-to-one, required | restrict | |
| Player ↔ Team per week | many-to-many via **RosterEntry** `(season, week, team_id, player_id, status, position)` | — | from nflverse weekly rosters; answers "who is on the team for this game" |
| SeasonPass → Account | many-to-one, required | cascade | |

Direction, which decides the indexes:
- **The app's direction:** game → its forecasts, markets, states and outcomes; player → their outcomes across games (history).
- **The workers' direction:** source id → game (an ESPN event id, or the Odds API's event and team names).

## 3. Aggregates

Each aggregate is changed in **one transaction** and referenced by ID from the others.

**Game**
- Root: `Game`.
- Value objects: `Score` (running and final), period scores, `GameResult` (final score, periods, overtime).
- Invariants:
  - `status` follows §5.1;
  - `final` requires a final score;
  - period scores sum to the final score, or are recorded as not reconciled;
  - `kickoff_at` lies inside its week.
- Written by: the schedule worker (nflverse) and the live worker (ESPN), through methods such as `game.kick_off(at)`, `game.record_final(result)` and `game.postpone()`. Nothing sets `status` directly.

**GameState**, a timeline of one game
- An append-only entity, not an aggregate with children.
- Invariant: `revision` strictly increases per game.
- The current state is the highest revision. A `game_states_current` view provides it, so there is no pointer to keep consistent.
- Today `revision = len(plays)`, bumped when the count does not advance. That rule stays in the live worker.

**Forecast**
- Root: `Forecast`. Children: its `Distribution` rows. Derived and stored with it: `LineReadout` rows and one `ForecastSummary` (§4).
- **Size exception, stated on purpose.** A forecast has about 8,400 distribution rows, far above the guide's "small aggregate". It stays one aggregate because:
  - the rows are **write-once**: created, validated and published in one transaction;
  - they are never modified;
  - they have no meaning apart from their forecast.

  So no concurrent-edit or consistency cost arises from the size. If that ever changes, split per subject.
- Invariants:
  - every Distribution's `(target, horizon)` is legal for its subject kind (the engine's registry);
  - a regression target carries exactly 7 increasing quantiles, a classification target a probability in [0, 1], an unavailable one neither;
  - a live forecast names its GameState, a pregame one doesn't.
- **Current selection:** a separate tiny row per `(game, kind)` (`forecast_selections`, with a revision) points at the current forecast. Publishing a forecast and moving the pointer happen in one transaction. That is the only cross-aggregate write, and it is the same pattern as today's `forecasts.editions`.

**Market**
- Root: `Market`, one book-independent question, e.g. *Bijan Robinson, rushing yards, full game, over*. Children: its `Quote` rows.
- **Definition:** `(game, subject, target, horizon, comparator, settlement)`. The **line** belongs to each quote, not to the definition. That is what lets a ladder of lines share one market.
- Mapping the Odds API's market keys to `(target, horizon)` happens **once, at ingest**. Today the same mapping exists in four places: `pull_odds.mjs`, `market_contract.dart`, `market_targets.py` and `site_forecast.py`.
- **Main line:** one rule. The line offered as *main* by the most distinct books with active quotes; on a tie, the lower line. It is a SQL view (`market_main_lines`), so every consumer agrees. Today there are four rules.
- **Spread convention:** stored as a **margin threshold** (`team_margin > line`) for the subject team, converted once at ingest. Today two conventions coexist.

**Outcome**
- One observed value per `(game, subject, target, horizon)`: `value`, `status provisional|official`, `source`, `observed_at`.
- Invariants:
  - `official` never goes back to `provisional`;
  - a player who did not play has no outcome (their markets void).
- **Settlement** of a market line (win, loss, push, void) is a view over Market, Quote line and Outcome. It is never stored twice.

**Account / SeasonPass**
- Minimal by rule: accounts exist only for subscriptions, and no other user data is stored.
- An `Account` holds only the auth subject and a created timestamp.
- A `SeasonPass` holds the season, `valid_until` and the payment reference.
- Picks stay on the device, as today (§12).

## 4. Derived values stored for measured reads

The guide says "normalize first, denormalize for measured performance needs". Two derived tables qualify. Both are written in the forecast's own transaction and are immutable:

| Table | Per | Why it is stored |
|---|---|---|
| `forecast_summaries` | forecast | The landing hero, the week board (up to 16 games) and the header rotation each need *who wins / tie / score middle / total range*. Those need the CDF of `team_margin` and the quantiles of `total_points` and the team scores. Computing them in SQL for 16 games on every read is wasteful, and in Dart it means shipping rows to phones (512 KB limit). |
| `line_readouts` | forecast × market × line | "N in 100 over/under at the book's line" for every prop, and the strongest calls, need the CDF at each quoted line. They are computed once by the `Distribution` value object in Python, the same code the engine contract already uses. |

When quotes move after a forecast is published, the forecast worker adds readouts for the new lines. Readouts are append-only and keyed by line, so nothing is rewritten.

Everything else is a view: counts, groupings, settlement, the current state, the current week, week standings and the main line.

## 5. State machines

### 5.1 Game
```
SCHEDULED → IN_PROGRESS → FINAL
SCHEDULED → POSTPONED → SCHEDULED      (new kickoff_at)
SCHEDULED | POSTPONED → CANCELLED
```
- Timestamps: `kicked_off_at`, `finaled_at`, `postponed_at`, `cancelled_at`.
- Rejected: FINAL → anything; IN_PROGRESS → SCHEDULED.
- ESPN's `STATUS_*` values map to these transitions in the live worker, and only there. Halftime is a GameState phase, not a game status.

### 5.2 Forecast
```
COMPUTED → PUBLISHED → SUPERSEDED    (a newer forecast of the same game and kind became current)
           PUBLISHED → RETRACTED     (operator; with reason)
```
- Timestamps: `computed_at`, `published_at`, `superseded_at`, `retracted_at`.
- Only a PUBLISHED forecast can be current.
- A pregame forecast cannot become current after its game's kickoff.

### 5.3 Market
```
OPEN → CLOSED (at kickoff; quotes after kickoff are refused for pregame reads) → SETTLED (all its outcomes are official)
OPEN → VOID (the game was cancelled)
```

### 5.4 Outcome
```
PROVISIONAL (ESPN box score) → OFFICIAL (nflverse play-by-play)
```
- An OFFICIAL value may be corrected only by a new official revision that records its source.

### 5.5 Quote
Each status change is a new row: `ACTIVE | SUSPENDED | WITHDRAWN`. The current status is the newest row per `(market, book, line, side)`.

### 5.6 SeasonPass
```
PENDING (checkout started) → ACTIVE (payment confirmed) → EXPIRED (past valid_until)
```

## 6. Access patterns, checked against the model

These are every read the app makes today (§0 inputs), grouped by page. "Index" names what makes the read cheap.

| # | Page and read | Served by | Index or Realtime topic |
|---|---|---|---|
| 1 | Landing: featured game (first in progress, else next kickoff, else latest final) | `games` by status and `kickoff_at` | `(status, kickoff_at)`; topic `week:<season>_<week>` |
| 2 | Landing hero: who wins, tie, score middle, total range, players with props, top 3 calls | `forecast_summaries` for the game's current pregame forecast; `line_readouts` ordered by lean | pk; `(forecast_id, lean_per100 desc)` |
| 3 | Hero rotation: the week's other games, each with its summary | games of the week ⋈ current forecast summaries (≤ 16 rows) | `(season, week)` |
| 4 | Hero in play: win now, last play, change since the last rerun | `game_states_current` ⋈ current live forecast summary | `(game_id, revision desc)`; topic `game:<id>` |
| 5 | Status tag and header strip: scores, phase | `games` (status, running score) | topic `week:<…>` |
| 6 | Week page: slate rows, filters (live, next, final), per-game summary, strong-call counts | games ⋈ summaries; counts from `line_readouts` | `(season, week)` |
| 7 | Week page live rail: score, down and distance, what moved | `game_states_current` for in-progress games | topic `game:<id>` |
| 8 | Game page header: identity, score, possession, record coming in | `games` ⋈ teams ⋈ venue; record = finals of earlier weeks (view) | `(season, team, week)` |
| 9 | Game page weather | newest `weather_readings` for the game | `(game_id, issued_at desc)` |
| 10 | Props tab: every line with its chance, grouped by stat; ladders; halves and quarters | `line_readouts` ⋈ markets for the game's current forecast, filtered by horizon | `(forecast_id, horizon, target)` |
| 11 | Props badge: count | count over `line_readouts` (view) | — |
| 12 | Players tab: players of the game, position chips, lines per player | `roster_entries` for the two teams in that week ⋈ readout counts | `(season, week, team_id)` |
| 13 | Player sheet: their distributions tonight, chosen line, alternates, history | `distributions` for (forecast, player); `line_readouts`; **history** = `outcomes` of earlier games | `(forecast_id, player_id)`; `(player_id, target, game kickoff desc)` |
| 14 | Live tab: state card, who wins now and its history, lines now vs pregame, box so far | `game_states` for the game (history chart = all revisions); live forecast summaries per revision; pregame summary | `(game_id, revision)`; topic `game:<id>` |
| 15 | Settlement and the "how it landed" notices | `outcomes` for the game; settlement view per market line | `(game_id)` |
| 16 | Picks (on device): count when picked, live count, settlement | `line_readouts` by `(market, line)`; settlement view | `(market_id, line)` |
| 17 | Report tab | existing `report_editions` / `report_articles` | topic `reports:<game>` |
| 18 | Search: games by team, players by name, the week's props | teams, games; `players.name` trigram; readouts of the week | `pg_trgm` on name |
| 19 | Track record: pregame forecasts vs outcomes per season | forecasts (kind pregame, superseded at kickoff) ⋈ outcomes (view or materialized view) | `(season)` |
| 20 | Account / Season Pass | `season_passes` for the auth subject | pk |
| 21 | News strip | newest `news_items` (league or the game's teams) | `(published_at desc)` |

**Awkward patterns found, and how the model handles them:**

- **#2, #3, #6 (summaries for many games).** These would need distribution math per read, hence `forecast_summaries` (§4).
- **#10, #16 (chance at a book line).** These need the CDF at arbitrary lines, hence `line_readouts`, written by the one `Distribution` implementation.
- **#13 (history).** Today a player's past games are embedded inside each prop of each reading. In the model they are just `outcomes` of earlier games: one copy, indexed by player.
- **Today's analytical blocks** (edges, scripts, tipping points, matchup rings, team evidence, watch list, the player sheet's why, splits and together):
  - the legacy V1 reading produced them;
  - the marginal engine does not.
  - **Owner:** they are redesigned around the MeshGraphNet game graph stored in TensorStore, keeping the site's tokens, and **no feature may regress** (§10).

## 7. IDs

Following the guide:

- **Natural keys** where the identity is external, stable and already everywhere:
  - teams: nflverse code, `text`, check `^[A-Z]{2,3}$`;
  - players: GSIS id, `text`, check `^00-\d{7}$`;
  - games: `YYYY_WW_AWAY_HOME`, `text`, check as today;
  - sportsbooks: Odds API key.

  They act as the guide's "prefixed IDs": human-readable and type-distinct.
- **UUID v7** for everything the system creates: forecasts, markets, quotes, weather readings, accounts and passes. PostgreSQL 17 has no built-in `uuidv7()`, so the Python workers generate them (`uuid6`/`uuid7` package, pinned). A small SQL function serves the rare SQL-side insert.
- **Aliases are data, not code (owner: yes; a translation table).**
  - `team_aliases(source, alias, team_id)`, primary key `(source, alias)`. Examples: ESPN `LAR`→`LA`, ESPN `WSH`→`WAS`, the Odds API's full names, TensorLens node codes.
  - `player_aliases(source, external_id, player_id)`, primary key `(source, external_id)`. Examples: ESPN athlete id → GSIS, an Odds API name → GSIS.
  - The key enforces one meaning per spelling per source, which a JSON column on `teams` cannot. Workers resolve with one key lookup. An ambiguous mapping can't be inserted, so it is refused, never guessed, as today's crosswalks require.

## 8. Who writes each aggregate (the workers)

| Aggregate | Writer | Source | Cadence (measured or stated) |
|---|---|---|---|
| Team, Venue, Player, RosterEntry | reference worker | nflverse (`games`, `roster_weekly`), the venues table | daily; rosters weekly |
| Game (schedule, postponements) | reference worker | nflverse schedule | daily |
| Game broadcasts (networks) | reference worker | ESPN scoreboard (national market) | each load: start, the week's cutover |
| Game (kickoff, final), GameState | live worker | ESPN scoreboard, summary and plays | every 5–10 s per live game; about 2 states/min/game |
| Forecast, Distribution, LineReadout, ForecastSummary | forecast worker | TensorLens completions (the engine's command queue stays on NATS: the one real queue) | pregame batch; live per state change |
| Market, Quote | odds worker | The Odds API | about every 20 min; every 15 min within 3 h of kickoff; frozen at kickoff |
| Outcome | outcome worker | ESPN box score (provisional), nflverse play-by-play (official) | at final; official within days |
| WeatherReading | weather worker | Open-Meteo | every 30 min until 4 h after kickoff |
| NewsItem | news worker | ESPN news | every 5 min |
| Account, SeasonPass | account service | Auth0, Stripe webhook | on demand |
| Market (one a ticket names), tracked line | ticket reader | a reader's ticket photo (§12) | on demand |

**Realtime.** Every write above ends by broadcasting one hint from inside its transaction. The client re-reads on the hint and on every rejoin, as the current datastore already requires. Topics:

- `game:<id>`: state, forecast selection, outcome, weather;
- `week:<season>_<week>`: game status, current-forecast changes, the slate;
- `reports:<game>`;
- `news`.

**Reads go through views in the `api` schema**, granted to `anon`. Row-level security goes on the base tables. That replaces today's model, where everything is public through owner-privileged views and every broadcast is public. Only `season_passes` needs a policy keyed by the caller's identity.

## 9. Decisions (owner, 2026-10-12)

1. **Sign-in: keep Auth0.**
   - PostgREST verifies Auth0 JWTs against the tenant's JWKS, and RLS reads the token's `sub`.
   - A small account service replaces the sunset session service's sign-in exchange, the Stripe webhook and the Desk relay. Its spec is `docs/backend/session-service.md`, kept with this rewrite.
2. **Main line: most distinct books' main line, tie → lower.** Confirmed.
3. **Team codes: nflverse codes everywhere,** with every other spelling in the translation tables (§7).
4. **Horizons: all 7** are stored for every forecast.
5. **Analytical blocks: built from the MeshGraphNet forecast by the ML team,** with the site tokens kept. The backend holds a typed slot per section and stores no graph copy (§11).
6. **No feature regressions.** Whatever the UI supports today stays, unless the owner says otherwise. §10 lists every feature with its source in the new model. A feature whose data the new sources don't produce yet is a gap to close, not a feature to drop.
7. **A live forecast's detail is not kept once a newer one replaces it** ("we do not need to keep the live update"). Its distributions, nodes, readouts and insight slots go when it is superseded; its row and summaries stay for the who-wins-now history. A saved pick keeps its own chance (§12).
8. **Saved picks and the ticket photo are accounted for** (§12): picks stay on the device; the server keeps a readout and a settlement for every line a pick can name.

## 10. Feature coverage: every current feature and its source (no regressions)

| Feature (today) | Today's source | New source | Status |
|---|---|---|---|
| Who wins, tie, score middle, total range | reading `game.*` | `forecast_summaries` | modelled |
| Strongest calls, props with chances, ladders at every line, halves and quarters | V2 props / V1 populations | `line_readouts` (every quoted line, all 7 horizons) | modelled |
| Players with props, line counts, Props badge | reading / feed stamp | views over `line_readouts` | modelled |
| Live state card, who wins now and its history, lines now vs pregame, box so far | live summary | `game_states` + live forecasts' summaries | modelled |
| Settlement, how it landed, pick settlement | reading `settlement`, feed finals | `outcomes` + settlement view | modelled |
| Weather, news strip, scores, record coming in | feed, Open-Meteo | `weather_readings`, `news_items`, `games` | modelled |
| Report tab | report datastore | existing `report_editions` | kept |
| Track record and calibration | receipts + finals | pregame forecasts ⋈ outcomes (view) | modelled |
| Sign-in, Season Pass, free questions | session service (sunset) | Auth0 + `accounts`, `season_passes`, `question_allowances`, account service | modelled; the service is to be rebuilt |
| Desk chat relay, voice (chat mic) | session service (sunset) | account service → agent server, Whisper | to be rebuilt (spec kept) |
| Where the edge is, also in the model | V1 `game.edges` | `insight_edges` (§11.2a) | slot defined; ML team produces |
| Where the points come from (matchup rings) | `matchupRings` | `insight_matchup_rings` | slot defined; ML team produces |
| Tipping points, how it might go (scripts), flow tab | V1 `game.tipping`, `game.scripts` | `insight_tipping_points`, `insight_scripts` | slot defined; ML team produces |
| Teams tab: tonight, offense, defense, coach, flags | V1 `ReadingTeam` evidence | `insight_team_rates`, `insight_team_evidence` | slot defined; ML team produces |
| Watch list | V1 `teams.watch` | `insight_watch_items` | slot defined; ML team produces |
| Player sheet: why, reasons, splits, together | V1 prop fields | `outcomes` (history); `insight_player_reasons`, `insight_together` | history modelled; slots defined, ML team produces |
| What if… scenes, same-game "together", joint ticket counts, live counts at other lines | V1 joint populations | `insight_scenes`, `insight_together`; live counts at other lines from `line_readouts` of live forecasts | slots defined; ML team produces |
| Saved picks: chance at pick, live chance now, how it landed | device (`Pick`), reading settlement | device `Pick` (+ market id); `api.line_readouts`, `api.line_settlements` over every readout line | modelled (§12); the app's `Pick` gains its market id at the client cutover |
| Ticket photo → saved picks | session service's slip reader and `ticket_register` (sunset with `~/quantlay_agent`) | ticket reader (§12): reads the slip, binds each leg, tracks lines no book quotes | schema modelled (`tracked_lines`); the reader is to be rebuilt with the workers |

## 11. The game graph

### 11.1 What exists (mapped 2026-10-12)

- **The MeshGraphNet game graph is not in TensorStore yet.** It exists as files from the PhysicsNeMo experiment:
  - Location: `quantmodel-data/experiments/physicsnemo_tensorstore/team_meshgraphnet/20261010T213823Z-08ed7a55-coaching-evidence-v2`.
  - Contents: `graph_tensors.npz`, `nodes.parquet` and `schema.json` (schema version 11), covering 79 games (2026 W1–W5).
  - The prod release `tl-3c6fe9f8…` (`model_revision same_weights_live_v1:f9ed3136…`) serves it.
- **TensorStore** (`tensorstore-lab`, namespace `ml`) holds the old engine's model families: player, coordinator, head-coach, penalty and staff niches; call profiles; tail rates; usage; production; scripts; matchup rings; layer thresholds. These are the **inputs** the graph's node features are built from, pinned per build. It also holds the old 8,192-path simulations for 2026 W3–W5.
- **One game's graph** (e.g. BAL @ ATL, 171 nodes):
  - **Players, one node per body:** 59 defenders, 13 WR, 10 OL, 9 TE, 7 RB, 6 special teams, 2 QB.
  - **Coaches:** 8 coach roles and 5 coach identities.
  - **Units:** 23 unit kinds × 2 teams. They are position units (OL, WR, …), functional units (protection, pass rush, coverage, …), parents (offense, defense, special), and special-teams phases.
  - **Team and game level:** 2 team units, 2 matchups (offense → defense, each direction), 1 game, 1 special-teams matchup.
  - **Node features:** 3,190 (1,595 values + masks). They include position, observed participation, history (zero pregame), and the 62 niche axes (5 player domains × 8, head coach 6, OC 8, DC 8) with covariances and affinities.
  - **Edges:** about 1,800–3,800 typed, directed edges per game across 114 relations. The groups are functional, matchup (e.g. `protection_pass_rush`, `rushing_run_defense`, `wr_coverage`, `qb_pass_rush`), game, team and history. Each edge carries 268 features, including 8 `profile_distance` values (niche distance between its endpoints).
- **What the served model returns:**
  - It returns marginal distributions (7 quantiles or a probability) per player, team and game node × 46 targets × 7 horizons.
  - It does not return embeddings (computed internally, not saved), attributions, attention, or joint samples (`joint_distribution: false`).
  - Live conditioning on observed events exists but is not validated.

### 11.2 How the model holds it (owner: no duplicate storage)

- **The backend stores no graph.** No graph tables, and no copy into TensorStore. The graph stays where the ML side keeps it, the release bundle. The owner ruled: "No, that is duplicating storage."
- **A forecast names its graph** through what it already carries: `bundle_id` and `model_revision` (§3).
- **Node ids reach players and teams through `forecast_entities`.** That is the node metadata each forecast already publishes: `node_id, node_type, family, role, person, team`, written with its distributions in one transaction. It is the only bridge pages need, e.g. `G:ATL:person:00-0039917` → player `00-0039917`, team `ATL`.

### 11.2a Analytics the ML team produces: typed slots, kept for every section

The owner rule is that **the ML team** produces the analytical sections from the forecast's distributions, e.g. team pass attempts. **The backend keeps a place for each** so no feature regresses. Each slot:

- is a child of the Forecast;
- is written by the ML team's producer in its own transaction after the forecast;
- is absent until produced. While it is absent, the UI shows that section's existing waiting state ("waiting for data" means fill the existing component, never remove it).

The slots are shaped by what the UI renders today, because the UI stays:

| Slot (table) | One row per | Fields (as the UI reads them today) | Serves |
|---|---|---|---|
| `insight_edges` | forecast × edge | key, name, side (team), strength, text, matters | Where the edge is, Also in the model |
| `insight_matchup_rings` | forecast × direction × ring | offence/defence team, ring, label, offence/defence units, offence_pts, defence_pts, carried_pts, pts, untracked; measures as child rows (key, label, unit, offence, defence, matchup, league, offence_wants_higher) | Where the points come from |
| `insight_tipping_points` | forecast × condition | key, label, share, win (home per 100 given the condition) | Tipping points |
| `insight_scripts` | forecast × script | key, name, share, win, final; per-prop over-given-script as child rows | How it might go, Flow tab, the player sheet's by-script |
| `insight_team_rates` | forecast × team × measure | key, tonight, league, unit; plus plays, pass per 100, carries, targets | Teams tab: tonight |
| `insight_team_evidence` | forecast × team × section | the offense, defense, coach and flags blocks: rows of (label, value, league, last, unit) | Teams tab: offense, defense, coach, flags |
| `insight_watch_items` | forecast × team × item | key, name, unit, threshold, value, past | Watch list |
| `insight_player_reasons` | forecast × player × target × reason | layer, direction, text, swing; tag | Player sheet: why |
| `insight_together` | forecast × prop pair | with-prop, label, both (per 100), unrelated (per 100) | Player sheet: together; same-game legs |
| `insight_scenes` | forecast × scene × prop | scene, share, over (per 100 given the scene) | What if… |

Rules for every slot:

- Rows reference their forecast, and through it the release and graph, so a slot never mixes two forecasts.
- They are written once per forecast and immutable, like `line_readouts`.
- A section shows only when its slot's producer has written it. Live forecasts may carry the slots too; the latest live forecast's slot wins, as for summaries.

### 11.3 Each analytical section, around the graph (no regressions)

| Section | Built from the graph today | Needs a new producer | Source until then |
|---|---|---|---|
| **Where the points come from** (matchup rings) | ring structure = unit pairs and edges: line (protection ↔ pass rush), run (rushing/run blocking ↔ run defense), pocket (QB ↔ pass rush), coverage (receiving/WR ↔ coverage); `profile_distance` per pair | **points per ring:** ablate each ring's edges, take Δ `team_points` | `MATCHUP_RINGS_V1` (TensorStore; W4–W5 JSON) |
| **Where the edge is**, also in the model | matchup edges and unit niches (distance, width, specialization) | per-unit and per-matchup Δ `team_margin` (ablation) | `TAIL_EVENTS_V1`, `GAME_STACK_V1`, `LAYER_THRESHOLDS_V1` |
| **Teams tab** (tonight, offense, defense, coach) | coach nodes' HC/OC/DC niches (mean, covariance, games, prior-only, affinity to team-seasons); team-unit marginals (points, touchdowns, margin, first/last score) | team sacks, interceptions, explosive plays, plays, carries, targets (player marginals can't be summed); 2026 call rates | `TAIL_EVENTS_V1`, `USAGE_VOLUME_V1`, `PLAYER_PRODUCTION_V1`, `COORDINATOR_NICHE_V1` call profiles (to 2025), `SCALE4_NICHES_V1`, `STAFF_PRODUCT_V1` |
| **Flags** | — (no penalties domain in the graph) | add penalties as a graph domain, or a penalties producer | `SCALE4_NICHES_V1` penalties (to 2026 W4) |
| **Watch list** | — | thresholds tied to graph outputs | `LAYER_THRESHOLDS_V1` + `TAIL_EVENTS_V1` + `USAGE_VOLUME_V1` |
| **Player sheet: why** | the player node's niches, participation, chart role, affinities | per-player attribution (perturbation; an offline harness exists in `frozen_workload_diagnostic.py`) | `USAGE_VOLUME_V1`, `PLAYER_PRODUCTION_V1` |
| **Player sheet: history, splits** | — (graph history fields are zero pregame) | — | `outcomes` (this model), from the nflverse play-by-play ingest; a splits view over play-by-play |
| **How it might go** (scripts) | halftime-lead buckets from the `firstHalf` margin quantiles | win or final score *given* a script needs joint or conditional output | — |
| **Tipping points**, What if…, together, joint ticket counts, live counts at other lines | `first_score` marginals only | **joint samples or validated conditional forecasts** (scenario forks with injected events, or a trained joint decoder) | — |

**Reading the table:** the columns are the ML team's working notes on what the graph and TensorStore offer. **Producing the slots of §11.2a is theirs** (owner: "we will leave that to the ML team; just account for it still being there"). The joint rows (tipping points, What if…, together) are theirs to derive too. The backend's part is the slot, not the method.

### 11.4 Decided (owner, 2026-10-12)

1. **No graph copy in TensorStore or Postgres:** that would duplicate storage. Forecasts reference their release, and node ids map through `forecast_entities`.
2. **The analytics belong to the ML team.** They are derived from the distributions, e.g. team pass attempts. The backend keeps a typed slot for every section (§11.2a), so no feature regresses.

## 12. Saved picks and the ticket photo

**A saved pick lives on the reader's device**, as today, because accounts exist only for subscriptions. The device's `Pick` (`lib/features/picks/picks.dart`) records:
- the game, the market and line, and the side;
- the chance when it was picked;
- for a live pick, the moment (state revision and clock);
- its source: a page, or a ticket.

At the client cutover it gains the market's id, so every read below is by `(market_id, line)`. The server stores no pick and no reader.

**Tracking a pick** is two reads:
- `api.line_readouts` gives the line's chance now, from the current pregame or live forecast;
- `api.line_settlements` gives how it landed.

So the server keeps a readout from each forecast, and a settlement, for **every line a pick can name**. That is `markets.readout_lines`, which is two things:
- every line any book ever quoted for the market, even after the line moved;
- every **tracked line**: a line a ticket named that no book quotes. It names the market and the line, never a reader.

A new line is an event: a `readout_lines` notice naming its games. On it, the forecast worker adds the current forecasts' readouts at that line, rather than waiting for the next forecast.

**Live retention** (decision 7): a live forecast's readouts go when it is replaced. A live pick keeps the chance it was picked at itself, and reads the current live chance now.

**The ticket photo**, rebuilt as a backend service (the *ticket reader*). The old slip reader and `ticket_register` went with `~/quantlay_agent`. Its contract, from what worked on 2026-10-01:

1. **Read the slip** in a separate call on the image arm:
   - no thinking, temperature 0.2, `top_k` 1, no tools;
   - a JSON schema `{declared_leg_count, legs: [{text}]}`;
   - the count checked in code, and re-read once if short;
   - a phone screenshot is not resized.
2. **Bind each leg's own words** to a market: game, subject (through the alias tables), target, horizon, comparator and line.
   - A leg that can't be bound exactly is refused alone, never guessed.
   - A market no book quotes yet is defined.
   - A line no book quotes is tracked.
3. **Answer** each bound leg with its `market_id`, line, side and chance now, and each refused leg with its reason. The device saves the bound legs as picks with source `ticket`.
4. **Keep nothing:** not the photo, not the transcript, not the reader.

The ticket reader's database login can define markets, track lines and read `api`. It can't quote, write aliases, or see accounts.

