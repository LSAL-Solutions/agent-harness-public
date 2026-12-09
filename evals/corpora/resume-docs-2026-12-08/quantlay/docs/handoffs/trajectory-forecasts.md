# Trajectory model forecasts in the existing components

The Games page's components (the fan, the shape, the question list and its
MODEL column, the Questions sheet, the curves, the players, the path filters)
read one data contract: a full uniform forecast per game, an explorer bundle
and a market population. The native world publishes week 1 that way. For week
3 it published only bounded partial summaries, so every question read
"Unresolved". The trajectory model (quantmodel `scripts/game_trajectory_v1/`)
now publishes this week's open games in that same contract, and the
components fill with no client change. Written 2026-09-27.

## Flow

```text
quantmodel site_population.py --simulate    (GPU, once per week's stage)
    the stage's frozen law at 8,192 paths, the stage's seed (the first 256 are the walk-forward record's)
    → <WF>/site_population/w03/8192/<gameId>.<sha256>.npz   (the population's identity: populationSha256)
quantmodel site_population.py --export --write   (no simulation; the odds refresh runs it after catalog changes)
    → assets/explorer/<gameId>.json  QuantlayExplorerBundleV1 + a row in assets/explorer/index.json
    → assets/markets/<gameId>.json   QuantlayMarketPopulationV1 + a row in assets/markets/index.json
scripts/publish_current_week.py (unchanged path)
    an explorer row → the game's delivery entry gets member + summary + fan (partialSummary is not attached)
    the markets index and populations are sealed into current_week/data like every public asset
the client: game_path_delivery.dart (summary, fan), market_population.dart (population, in the worker)
```

## What each file holds

- **Bundle.** 8,192 paths (`N`). The first 512 ordinals make the fan, each
  with the cumulative home margin and total at Q1, half, Q3, regulation and
  final (overtime included). It carries exact histograms of the final total
  and home margin, the books' most common main total as `totalLine`, and
  `issueAt` = when the paths were simulated.
- **Population.** Every path's ten checkpoint scores (the score questions and
  the path filters read these), plus measures:
  - the game: total, both margins, both team totals, game touchdowns, and
    first and last team to score where offered;
  - each offered player in the simulated personnel: pass, rush and receiving
    yards, receptions, anytime TD, and wherever offered: pass attempts,
    completions, pass TDs, interceptions, rush attempts, touchdowns, kicking,
    first and last TD scorer, longest completion, rush and reception, sacks.
    A passer's interceptions are thrown; a defender's are caught.
- **Size:** 200–248 measures, 3.8–4.6 MB of JSON per game (week 1's are
  2.4 MB). Parsed in the worker, one game at a time on a phone. The owner asked
  for every line served ("site is missing a lot of data", 2026-09-27).
- **Still unsupported (`unsupported`, ~150 lines across the week):**
  - players the books offer who have no snap in the simulated personnel
    (fullbacks, returners, deep receivers);
  - offensive players who appear only on coverage or return units (no
    offensive role, so no touches);
  - a book's player the roster does not list, such as Miami's kicker line:
    the roster has Riley Patterson.
  These read "not in this simulation"; an all-zero column would claim 0%.
- **Identity.** `worldRef` is `trajectory-world:<sha of the world document>`,
  `generation` is `game_trajectory_v1:<run>`, and `populationRef` is
  `population:<game>:sha256:<source npz>:N8192`. The client compares these
  for equality only; they name this model, not the native one. The world
  document (stage, snapshot, law, seed, knowledge through week W−1) is kept
  beside the source.

Every file passes a validator that mirrors the client's admission before any
index row is written (`validate` in `site_population.py`): constants, identity
equality, histograms, the fan's scores, scores against the histograms, measure
shapes, identities.

## Rules the data follows, and why

- **A published bundle never changes.** Re-exports keep the published bundle
  byte for byte; only the population is rebuilt, when books offer new players.
- **A new saved version opens (client rule, 2026-09-27).** Each browser keeps
  the summary digest it last showed for a game
  (`quantlay.game.paths.v1.<gameId>`). The rule in `game_path_delivery.dart`:
  - When the published summary differs from a digest restored from an earlier
    visit, and nothing of the old version is on screen, the new version opens.
  - A change while a version is on screen shows "The forecast summary
    changed…"; "Retry saved game" then opens the new version
    (`ExplorerController.retry` → `GamePathDelivery.openNewVersion`).
  - Before this rule, a browser that had seen the native partial stayed on the
    error.
- **A game that has kicked off is never rewritten.** ATL@GB keeps the native
  partial summary it was published with (and its receipt).
- **Zones read this model's own field** (owner, 2026-09-27: "use the updated
  version … display whatever we have"; chose "build ours, adapt wording"). A
  game whose forecast is the trajectory bundle carries the trajectory model's
  field; a game with a native partial summary (ATL@GB) keeps the native one.
  - Producer: quantmodel `scripts/game_trajectory_v1/site_mechanics.py`.
    `--capture` re-runs the published simulation with `capture_snaps=6` (a
    record-only hook on `Sim`; the random stream is untouched) and asserts
    every path's scores equal the published npz. `--build` reads each path's
    fourth and fifth snaps through the play tensor `PLAY_TENSOR_V1`.
  - A row per path (stride 19): ordinal, side, elapsed seconds, the league
    drift's step `ref a` = μ(ξ)·scale·Δt and the path's step `a` over six
    play-state coordinates (field, down, to go, own and opposing timeouts,
    margin; offense frame), and four term sizes (league drift, diffusion
    2·D·scale²·Δt, the field F in standardised units, game deviation
    |a − ref a|²). The chart projects field change × to-go change.
  - Publisher: `scripts/trajectory_mechanics.py`, called from
    `publish_current_week.py`, attaches a field only when its population
    reference equals the game's published member.
  - Client (`workspace/mechanical_space_data.dart`, `mechanical_space.dart`):
    the coordinates, term names and panel wording come from the field's
    `coordinates`, `forces` and `law`; a native field (8 coordinates, seven
    forces, stride 26) reads exactly as before.
- **The week-load gate still holds.** The first ranked game with a partial
  summary (ATL@GB) must verify against its completion run; it does.

## Starting quarterbacks

The walk-forward stage's usage shares split each team's dropbacks among its
quarterbacks by history. On 28 of 32 week-3 teams the backup threw 15–50% of
passes (Cleveland: Sanders 17.5 attempts, Watson 15.8), so "Watson over 17.5
completions" read 1.1%. The site's simulation now gives every quarterback's
dropback and carry shares to the starter (`site_population.starter_players`):
- the depth-chart QB1 of the snapshot before the week's first kickoff, the
  starter the dependency tilt already uses, when he is active;
- else the active quarterback with the most dropbacks (Washington: Daniels is
  not active, so Mariota).

After the fix every starter throws 31–35 times, and Watson's line reads 75%.
The frozen walk-forward stage is untouched; the run record names the rule and
the corrected shares' digest.

## The question list's drill-down

The Games page's question table and the All questions sheet share one filter
(`lib/features/markets/market_table_filter.dart`, held on the explorer
controller, reset when the game changes):
- **Market:** All, Game, Team totals, Players.
- **Group:** QB, Rushing, WR, Touchdowns, Defense, Kicking, Alternates. The game
  and the teams have Alternates only.
- **Market again:** the group's markets (pass yards, completions, …).

Filtered to one market, each family's row reads that market's line, chosen by
the family's own rule (full game, the book's main line, counted and priced,
over, nearest even money). An interception line is a passer's under QB and
anyone else's under Defense. Alternates are the book's non-main lines, each its
own row, which drives the chart to that exact line. Tapping a chosen chip clears
it and the levels below it.

## Filtering paths by game script

The existing filters condition the paths on any question the population can
count, joined by all or any: who leads at Q1, half or Q3, by how much, totals
by period, full-game player lines. Every other question re-counts over the
matching paths. Game script beyond the score (pass rate, possessions, pace)
would need per-path statistics the client does not read today: the
population's `checkpointStats` and `eventTrace` slots are never read.

## The odds refresh

`scripts/odds_refresh.mjs` on `quantlay-odds-refresh-dev-v1.timer`. Details:
catalog pulls per game at 24 h and 75 min before kickoff; game lines hourly,
every 15 min inside 3 h; nothing after kickoff; floors 6,000 / 1,000 credits.
After a catalog change it starts `quantlay-trajectory-refresh-dev-v1`, which
runs `site_population --current --export --write`: about a minute, no
simulation, the bundles kept, the populations rebuilt for newly offered
players.

A lines-only pull re-prices the three main markets and moves the catalog's
`asOf`; every other quote keeps its time from the last full pull. The
question rows used to drop any quote older than two minutes before `asOf`,
so the first lines-only pull left CAR@CLE at "Priced 3 / All 58". That
window is removed (owner: "no 2min rule", 2026-09-27): each offer shows its
newest active quote, and the quote carries its own time.

```bash
node scripts/odds_refresh.mjs --dry-run
systemctl --user stop quantlay-odds-refresh-dev-v1.timer
journalctl --user -u quantlay-trajectory-refresh-dev-v1 -o cat | grep '^\[wf\]'
```

## A new week

Week W needs the walk-forward stage W (a new in-season pull, the stage's
tables and J+ directory: `walkforward_2026.py`), then:

```bash
cd [internal]/quantmodel
.v-qm/bin/python -m scripts.game_trajectory_v1.site_population --week W --simulate --paths 8192   # ~9 min on the GPU
.v-qm/bin/python -m scripts.game_trajectory_v1.site_population --week W --export --write
```

Publish before any native partial summary reaches browsers for those games,
or those browsers need their site data cleared.

## Not done

- **The calibrated gap slate.** The market rail's "WIDEST GAP" and the gap rows
  read `calibratedGap` from `assets/homepage/context.json`
  (`QuantlayWeeklyStateGapV1`, `lib/features/homepage/calibrated_gap.dart`).
  No week carries one. The model's rank calibration and win-only pick layer
  (`site_export.py`) could fill it; its bands, quote freshness and
  whole-week coverage rules need their own export.
- **Settling Sunday's games:** the week's play-by-play pull, then the review's
  settlement path.
- **Production:** spark1 is down. A web capsule freezes `web/current_week` with
  these files.
- **Other client changes in this work (no visual change):**
  - `section_index.dart` `startOf`: no measuring through a sliver that has not
    laid out. The tools bar arriving with a full bundle changes the page's
    bottom inset, and measuring in that frame asserted.
  - `main.dart`: the shadow-queue state is no longer polled (its file never
    existed; each poll was a 404; owner: remove).
  - `game_market_rows.dart`: the two-minute quote window is gone (see the odds
    refresh).
  - `scroll_field.dart` `scroll`: a scroll that starts inside layout (content
    shrinks under a settled position, for example when the question filter
    narrows the list) measures after the frame. Measuring in that frame set a
    listened value mid-layout and asserted "Build scheduled during frame".
- **Dev server trap:** `explorer_controller.dart` and
  `market_table_filter.dart` import each other, so DDC serves them, with
  `game_market_rows.dart` and `market_question_families.dart`, as one bundle
  (`market_question_families.dart.lib.js`). A hot reload that creates such a
  cycle leaves the old per-file modules in the page bootstrap, and every fresh
  load fails "Library … was previously defined". Restart the one dev server
  after adding an import that closes a cycle.
- **Retired in this change:** the separate lines and picks cards and the
  `trajectory` keys in the published week. `site_export.py` remains the pick
  layer's research tool; its cache is no longer attached.
