# Games page and side-sheet data contract

The existing Games layout, labels, chart formats and shared `GameBriefSheet`
remain the presentation contract. This module changes data routing. It does not
create another card, a live-state selector, a population or a probability law.

| Existing surface | Required data and join | Source / admission | Loading boundary |
| --- | --- | --- | --- |
| Schedule rail and game header | season/week/game ID, actual home/away, kickoff, venue | `current_week/binding.json` → sealed weekly snapshot | Existing weekly refresh; whole slate metadata only |
| Saved fan/density and questions | saved summary, original-world mass, final joint score mass; display paths by digest | `deliveryCatalog.games[gameId]`; partial summaries stay separate from uniform forecasts | Existing card mechanism. This feeder never fetches paths, a population or the renderer |
| Live score/period/clock | exact season/week/away/home match, observed score/status and observation timestamp | Live feed on 8788; scoreboard is an observation, not a probability authority | Server follows sealed current-week catalog every poll, caches parsed unchanged catalog |
| Weather | game kickoff, venue coordinates, provider horizon/as-of | Existing weather repository | Independent existing request; missing weather cannot be filled by historical team context |
| Market & model / market sheet | exact game, market definition/period/settlement, independently timestamped book quote; full population or original-world summary for the model column | `markets/index.json` for uniform counts; sealed `finalScoreMass` for supported final-score bounds; per-game live catalog revision for quotes | The original rail accepts prices independently of a population. Bounded reads retain original mass. Missing player/period model reads remain blank; no population is loaded for quote-only rows |
| Attack: Rates | team offense rush counts/quantiles and targeted-throw depth counts; actual opponent's defensive slices; declared season/roster cut | `GameContextV1` companion, each side joined by **team AND role** | One context request per selected game, independent of the full forecast |
| Attack: Sources & attack study sheet | same observed cells, denominators, source pointers/digests, offense/defense identity | Same already-loaded context | No new population or broad history read; the existing sheet consumes `AttackEvidence` |
| Attack: Zones | game-bound native mechanical tensor, axes/units and world/population lineage | Existing mechanical-space index | Demand load; a different game's tensor is never transplanted |
| Players panel / all-player sheet | published identities, positions and historical counts; all-player sheet additionally joins exact own-team identities with saved numerical or posted lines | Context companion + source-bound forecast references + canonical roster identities in the odds catalog | Existing top-three page treatment; sheet filters to players with lines. No line/price text is added for posted contracts. No per-player detail requests until opened |
| Player detail: history / matchup | exact published scope cells, sample sizes, gain quantiles, lineage and scope JSON pointers; actual opponent's independently observed shell mix | One `GamePlayerContextV1` packet per opened player | Separate detail lane; raw player cells preserved, opponent comparison explicitly sourced; no invented intersection or changed conditioning |
| Player detail: saved outcomes / market dossier | exact game + forecast digest, player/team identity, source-bound joint measures; separately published dossier probabilities | Existing uniform population; optional matching per-game dossier companion | History opens without either. No full-slate dossier download when no matching dossier exists |
| Since saved / availability / news | timestamped report, publisher, rights-compatible public text, exact game/team/input-receipt relationship | Existing live report contract | No news/provider selected means no invented reports; historical attack data cannot supply them |

The Week-3 data currently admits 15 partial summaries; SEA–WAS has no admitted
saved population. For those 15 games the new feed publishes recorded **2025**
attack context and 213 player-detail sections. The roster bridge remains dated
**2026-09-01**. It is historical context, not a claim of current availability.
The original window text remains a statement of that source cut. Existing
sheet actions that require an admitted forecast (Ask / changed-input handoff)
use their disabled state while it is absent; opening historical evidence does
not silently select a different forecast.

Week-3 joint player-market populations, calibrated player lines and native
mechanical-space records are absent from the registered public indexes. Their
existing unavailable states stay in place. The local live feed does carry Week-3 book quotes. Those quotes alone cannot produce a
model curve. Companion capability flags describe only companion-provided data;
external live quotes retain their separate catalog/revision authority. The current bounded final-score read is still provided by the
existing saved card. No surviving-subset normalization is introduced.

## Isolated publisher and automatic cutover

`scripts/publish_game_companions.py` reads only the sealed week's **registered
public assets**. It does not scan native simulation folders, import Torch, run a
model or read population rows. The companion pointer lives at:

```
current_week/companions/binding.json
  → data/<manifest-sha256>.json
    → games[gameId].context
    → games[gameId].players[teamCode:playerId]
    → games[gameId].playerDossier (only when exactly bound)
```

Every section carries destination game, forecast-read digest and home/away
codes, with source lineage independent of that destination binding. For a
partial card the binding uses `PartialCardSummary.digest`; its scheduled
`ExplorerMember` has no forecast digest. Full forecasts retain their member
digest. The two are never substituted.

Observed offense slices follow their own team. Defensive slices follow the
**opponent team**, irrespective of home/away position in the old source game.
Player scope rows and source pointers remain unchanged. An opponent-shell
comparison may come from a different historical exhibit, with a separate exact
pointer. It does not become a jointly conditioned player/opponent forecast.
Conflicting source windows or team/role records stop publication; they are not
silently pooled. No unsupported game delays supported game entries merely by
lacking a population.

Payloads are sealed first; the pointer is replaced atomically only while the
parent week still matches. Unchanged week/compiler digests skip projection.
Changed sources flow through the weekly publisher; the companion follows on its
next 60-second check. Compiler changes also rebuild the companion cut. Failed
construction keeps the previous pointer. Matching market dossiers and future
uniform population capabilities are discovered from their registered indexes.

The client checks the pointer at most once per minute per repository, including
while the Games page stays open. A changed game/forecast requires its own exact
binding. Late results cannot land on the newly selected game.

## Loader budgets

`GameCompanionRepository` is shared by page and side-sheet consumers:

- Separate lightweight queue: at most **2 page reads + 1 detail read**, independent
  of the existing population/worker queue.
- In-flight requests and decoded immutable payloads are deduplicated by SHA-256.
- Decoded cache: at most **32 entries and 512 KiB of source bytes**. This is a
  source-byte budget, not a claim that Dart object overhead is zero.
- Maximum individual response: **256 KiB**, enforced while streaming as well as
  before JSON decode. A request, including its streamed body, has a 10-second total deadline.
- Queued requests for an old selected game stop before network work starts.
  Already-running requests can finish into the bounded cache; snapshot tickets
  prevent stale application.
- Invalid digest, role, team, game or source scope fails admission. A missing
  partial-game companion never falls back to unrelated Week-1 context.
- Opening attack detail reuses the page data. Opening one player fetches only
  that player's packet (plus a matching dossier if one actually exists).
- No population JSON, display-path sample, WebGL surface or hover index is
  allocated by this module. The separate mobile density/fan work retains ownership
  of those resources.

Initial Week-3 publication: manifest **56,295 bytes**, largest context/player
section **14,279 bytes**, all context/player payloads together **2,173,263 bytes**.
The browser downloads only the selected game's context and requested details.
A full projection measured **71.52 ms**, with **28,096 KiB peak process RSS**;
an unchanged-parent check took **0.11 ms**. These are publisher measurements,
not page load time. LA–DEN context is 13,709 bytes, so cold context delivery is
roughly 70 KB including the slate manifest; opening a player adds one small packet.

## Local operation

```sh
python3 scripts/publish_game_companions.py
python3 scripts/publish_game_companions.py --watch 60
systemctl --user status quantlay-game-companions-dev-v1.service
systemctl --user status quantlay-page-feed-dev-v1.service
```

Installed locally on Spark2:

- `quantlay-game-companions-dev-v1.service`: 64 MiB soft / 128 MiB hard memory,
  50% CPU quota, nice 10, automatic restart.
- `quantlay-page-feed-dev-v1.service`: port 8788, 384 MiB soft / 512 MiB hard memory,
  100% CPU quota. Preserves `--odds=data/odds`; replaces the earlier manually
  started local feed process. The feed catalog now follows the published week
  and rejects digest tampering or backward week movement.

These are local development services. No production deployment was performed.
The independent publisher can be packaged alongside the weekly publisher later;
its content-addressed payloads need immutable caching and the binding needs
revalidation/no-store on the production server.

## Verification

- Python source-lineage, offense/defense-role, mass/count preservation,
  deterministic replay, missing-game and corrupt-source controls.
- Dart lazy-load, no-population-read, byte/cache limit, request coalescing,
  retry and identity/digest rejection controls, plus existing player-analysis
  and Games-frame regression checks.
- Node feed controls: existing score normalization and new weekly cutover,
  unchanged-catalog caching, corruption and regression refusal.
- Local development uses 5180 and the existing attack/player sheets. UI checks are operator-owned; the membership-only change was verified with data tests and static analysis only.


## Player status contract (presentation remains site-owned)

The page retains **the top three players per team**, the existing desktop
portrait row, compact lead/list, team filter, remaining-player summary and
`All N players` link. The existing player sheet lists all players with saved lines, independently of the page cap.
Status never expands the page into an all-roster grid. Theme, dimensions,
spacing and shell stay owned by the site.

A missing comparison band no longer hides the recorded players. The existing
cards retain their original numerical reading when admitted. Saved book lines
can admit players to the list without becoming displayed bookmaker text,
thresholds or prices. A quote-only player uses the existing missing-number
marker; it does not acquire a model probability. Otherwise a page portrait
remains recorded/waiting. Missing book prices
cannot dim or suppress an available saved line. The sheet no longer claims
that all lines are inside a usual range when it has no comparison calibration.

`deliveryCatalog.games[gameId].playerLineDelivery` may point to a sealed small
`QuantlayPlayerLineDeliveryV1` receipt. It must match game, forecast digest and
sorted `TEAM:playerId` roster keys exactly. Supported statuses are `building`,
`waiting`, `complete`, `none`, `unpublished`, and `error`. A declared target
must equal the registered roster count; the integer count must be between
zero and that target. Only active work (`building`/`waiting`) with both count
and target earns a running readout. Waiting without a target gets words only.
`complete`, `none`, and unavailable publication never produce a progress
counter. This metadata does not create a probability or infer a line from a
quote. No receipt means `unpublished`, not an invented running job.

The isolated publisher includes that receipt in the small game-context
section, with the original receipt reference. It follows the same weekly
cutover and client refresh as the other context. Row availability still comes
from admitted numerical data, independent of progress metadata. At this cut,
LA–DEN has 15 context players and 33 distinct canonical players with saved book offers in the sheet. Its joint simulated
player-line measure is not published in the registered indexes. There is no
declared player-line job or target, so it has no progress counter.

The existing player source details retain both recorded-player and independent
opponent-source lineage. A partial game's forecast field now uses the actual
saved-summary digest rather than the empty scheduled-member digest.


## Saved odds join and original market rail

The raw Week-3 odds ledger already contained player lines. The earlier export
looked up identities only in full uniform forecast files, so partial games
lost all player offers during normalization. `scripts/odds_identities.mjs`
now joins exact normalized player names to the observed canonical week's own-team
roster identities, retaining same-ID source-backed names from the sealed context. The normalization is Unicode normalization, case and
whitespace only. There is no fuzzy name match, cross-team assignment or new
roster assertion. Ambiguous and unmatched names remain explicitly recorded.
Each normalized catalog includes its sealed source digests and JSON pointers.

`pull_odds.mjs` uses this join for both provider pulls and raw-ledger replay:

```sh
node scripts/pull_odds.mjs --season=2026 --weeks=3 --from-raw
```

Replay used no provider request and preserved every previous offer and quote
across all 16 games. The original context-only join admitted 15 LA–DEN identities;
the canonical-roster extension admits 33 (including quarterbacks and kickers),
adding 814 offers while preserving the previous 3,523 offers and all their prices.
Existing source timestamps remain unchanged. Future pulls
resolve against the then-current sealed week; the feed publishes a per-game
revision and the open page follows it without a build flag or release.

`MarketFilterController.catalogIdentity` binds quotes to the selected game
independently of its numerical population. Player cards, player detail and the
existing Games rail use that same catalog. Top three per team, the full-player
sheet, card treatments, theme and mobile fan ownership remain unchanged.
A saved book line is evidence of a quoted contract, not evidence of an admitted
model probability. The existing source details carry offer ID, quote ID,
revision, source, American odds and quote timestamp.

`GameMarketCarousel`, `GameMarketRail`, `GameMarketPreview` and their existing
sheet are shared by partial and uniform games. The duplicate partial question
list was removed; the original hero rail and support columns receive the
current source. No second rail treatment was introduced. Uniform counts keep
the original denominator. `SummaryMarketRead` indexes sealed final-score
weights once per measure and uses binary search for final margin, total and
team-total thresholds. Those reads keep the original unresolved mass in their
bounds. It refuses player, quarter, regulation-only, different-game and
unregistered-rule reads. It never uses the display paths as a population.
Book gaps and hypothetical conditional counts require their original complete
numerical authority; a bound or missing model read cannot become a point gap.

The catalog request is shared/coalesced by game and revision, with at most two
parsed games cached, an 8 MiB streamed response limit and a 20-second request
budget. Wrong identity/revision and superseded in-flight replies are rejected.
Offer/quote validation and entity indexing are linear in catalog size; portraits
query their entity's offers rather than repeatedly scanning the whole catalog.
This lane does not allocate a population, display sample, fan renderer or hover
index. The saved odds feed refresh does not change simulation probabilities.


## Player-sheet membership only (2026-09-24)

`playerLines` returns only entries with an admitted saved numerical line or an
active posted contract. It unions those identities across the game's two teams,
deduplicates by GSIS ID, and feeds the existing position groups/search/detail
navigation. Losing a quote removes a quote-only entry from the sheet. The page
keeps its existing top three per team; its `All N players` count reflects the
sheet membership.

Posted lines are eligibility data in the portraits and player list. They do
not add bookmaker names, American odds, timestamps or threshold values to those
surfaces. The original numerical reading format remains when model data exists.
The existing market/detail contracts keep their separate source and price data.
No type style, padding, card, theme, sheet shell or mobile renderer was replaced.

`scripts/odds_roster.py` verifies the latest acquired weekly-roster SHA-256,
reads only identity columns, and selects the latest REG week at or before the
requested week. A future roster week cannot supply membership. Conflicting
same-ID records are refused. Recorded `full_name`, `first_name + last_name` and
`football_name + last_name` can supply exact aliases; fuzzy, nickname and
word-order guesses are not admitted. Unmatched names remain in each catalog's
`unmatchedPlayerNames` receipt rather than acquiring a fabricated ID.

The current source is observed at `2026-09-24T00:30:48.252579+00:00`, from the
2026 Week-3 canonical roster, SHA-256
`27c5848536d7f68b1f13673b869dd36061c684b4b1d4305fbf86b50cc4279603`.
It is separate from the older historical workload context. It establishes
roster identity, not a fresh probability or injury/availability claim.

The odds publisher invokes the projection once per root/season/week per run,
with a 20-second timeout and 4 MiB output bound. Python requires `pyarrow`.
`QUANTLAY_CANONICAL_ROSTER_ROOT` selects the canonical production root and
`QUANTLAY_ROSTER_PYTHON` selects the interpreter. The default is the local
`quantmodel-data/canonical/nfl/full_world_production/v1` tree. Normal odds pulls
and raw replay share this path, so the next week's roster follows automatically.
Only identities with actual offers enter the small catalog identity map.
The browser uses its existing catalog cache and per-entity index; no extra
population, roster request or rendering allocation is added.

Validation: 33 unique LA–DEN players join through the real source fixture;
quote-only rows have no model counts or inline bookmaker text, wrong-team
identities are rejected, and removing the catalog empties the quote-only sheet
while retaining the original page context. Original offers/prices survive replay.
No browser/UI check or production deployment was performed for this change.


## Market question families (2026-09-24)

`market_question_families.dart` collapses the source contracts for presentation,
not for probability accounting. The existing rail, table, compact preview and
market sheet all use `gameMarketQuestions`. Raw exact contracts remain in
`gameMarketRows` and each family's `members` collection. No source offer or
quote is removed by grouping.

There is one navigation row for moneyline, margin, totals, exact score, each
team total and each player. Other genuinely different game questions remain
separate. Four stable sections group game result, total points, game shape and
players/scoring. A family's period, team side, measure, comparator and settlement
are selected inside the question side sheet. They are not pooled into one
probability. Different rules or participation authorities do not share a family.

Numeric questions use the existing draggable distribution control when a full
column is admitted. With quote-only data the threshold control moves through
the declared offered range and the model stays unavailable. Dragging looks up
the cached column; query publication is coalesced over 120 ms. Family rows are
cached by source, independently of the selected threshold. A price and gap
attach only to their exact contract; moving away does not carry the opening
quote to a different question. Opening/closing a family keeps its selected
parameter when returning from details to the sheet list.

Exact score opens one joint, two-dimensional score grid. Its population comes
from the native exact-score column or the sealed original-world joint score
mass, never multiplied marginals or display paths. A uniform population's mode
is shown with its actual count and denominator even when that cell has no book
quote. Partial weighted data retains its unresolved mass and has no invented
cell count. The grid is constructed only when opened; it creates no fan,
WebGL surface, display-path sample or hover index.

List model cells now say `Unresolved` for non-point original-mass bounds, or
`Unavailable` when the exact read is absent. The original bounds stay in source
read details. Closed weighted bounds can provide a point probability and a gap;
nonzero unresolved width cannot. Existing full-population count probabilities
and matched book probabilities retain their subtraction in percentage points.
A missing gap with an unresolved model is explicit in the question expansion.

Local LA–DEN control: 2,158 exact questions become 46 family rows, including
33 players and one exact-score family. Every original row identity remains in
a family's members. No simulation or source data was changed. The existing
site typography, card shell and surrounding layout retain ownership of the
presentation. The operator owns the browser/visual review on 5180.

### Question navigation and chart ownership

The chart-attached `GameMarketCarousel` selects the exact question through
`ExplorerController.selectMarket`. Its family row follows the active threshold,
including the matching quote or its absence. Tapping that active family again
opens its controls in the question sheet. Exact score also opens its grid.
Controls opened from the chart keep driving that chart, with the existing
120 ms coalescing. Unsupported reads open their source details without changing
the chart or inventing a population.

Standalone `GameMarketRail` rows open the same question side sheet and do not
change the chart while browsing parameters. The rail stays at three rows per
section: no inline expansion and no Show fewer mode. Its All questions button,
the compact list footer, and the chart's All questions menu item open the
searchable catalog. The catalog reuses `GameBriefSheet`, its player-directory
width, edge transition, theme, focus and close behavior. Search includes a
family's hidden parameters, periods and player measures while returning the
family only once. Search text, scroll and chosen parameters survive list/detail
navigation; source refresh updates the open sheet, and changing game closes it.
The chart's full catalog keeps chart-control behavior; standalone entry keeps
browse-only behavior until an explicit action.

Partial saved games now admit arbitrary supported full-game final-score
questions (moneyline, margin, total, team total, exact score). Their predicates
highlight only the corresponding recorded paths and density mass. Original-mass
bounds supply the read; the drawn paths do not supply its denominator. They
remain outside the uniform market kernel. Unsupported periods, players or
settlement/rules authorities do not replace the current question. The existing
live-state treatment remains present; unsupported live-question probabilities
are not substituted. This extends read selection, not the probability law.

Verification: nine data/controller tests pass, including source identity
conservation, search, exact-score aggregation, quote matching, partial and
uniform chart selection. Static analysis and the 5180 dev hot reload pass.
Browser/visual review remains with the operator; nothing is released to production.

### Deployed chart reference restored (2026-09-24)

The chart reference is release `flutter-20260924012146-3eff56d70a4b`, source
`3eff56d70a4b5fed596944bd2be94aa886f9545969861ac48150b72ad16d2d3f`.
The frozen source manifest verifies the archived files. `GameFanLayout` and
`QuantlayChartTheme` are still byte-identical to that release. The attached
shape and dashed threshold painters retain the deployed drawing code.

The partial-source adapter had omitted the deployed quarter guides, kickoff
origin and threshold label. Both source types now use those same shared
components. `SavedOutcomeGeometry` supplies the existing chart with recorded
margin extremes (including intermediate leads), and bins final density on its
final-margin range. It no longer uses a symmetric total-score envelope as a
margin axis. Geometry is cached per saved source. Density retains original
world mass; missing quarters and unresolved events are not filled in. The
chart's render domain is not the registered convergence-range authority.

The chart-side market controls and standalone searchable question sheet stay
connected. Mobile density-only behavior, lazy fan allocation and typed storage
remain in place. This restores the chart treatment locally; it does not roll
back current week data or deploy a previous application bundle. Eleven combined
geometry/data/controller tests and static analysis pass. The operator compares
the 5180 render with the supplied screenshot; no browser check was performed.
