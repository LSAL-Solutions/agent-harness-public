# Player analysis: current source and interface audit

Inspected 18 September 2026. Flutter workspace `[internal]/quantlay` has an unborn HEAD (no commit exists); the exact input revision is recorded by the digest-bound assets below. Producer checkout: `4387b979e2fe6aa8c2ee0699b769ff920bc4119b`. Live runtime: `http://[internal]/`, Games → player card. Development runtime and source were inspected, not an old published site.

## Before / reusable system

`workspace/player_detail_sheet.dart` was a separate modal, width 480, portrait height 190, a target total repeated in prose and no analytical control. Desktop, tablet and phone captures: `/tmp/quantlay-player-before-{desktop,tablet,phone}.png`. Portrait/header occupied much of the first phone screen. Escape/Close and route restoration worked. Only carousel entry existed; market subject, path and analyst citations had no player-sheet action.

Reuse `GameBriefController` / `GameBriefSheet`, `MarketPopulationRepository`, `MarketResult`, the bounded D3 `MarketChartSurface` (Flutter painter fallback), semantic type/color tokens, and the one `WorkspaceAnalyst`. Keep the trajectory renderer untouched. Existing market outside-wheel dismissal must not dismiss player reading. Native Flutter rendering is implemented via existing fallback; only web is configured and browser-tested in this workspace.

Pinned dependencies: Dart 3.13.3, Flutter 3.47.4 (framework `9584c6713b324636289d067944a46fd6b49df14b`), animations ^2.1.1, web ^1.1.1; D3 array ^3.2.4 / scale ^4.0.2 / shape ^3.2.0, Playwright 1.63.0. No new dependency or chart iframe.

## Field-to-view inventory

| Source / field | Meaning, population, conditions | Capability / view |
|---|---|---|
| `assets/homepage/context.json`, receivers `id`, `priorTeams`; conditioned `identity` and `lineage` | GSIS resolves the published subject; selected roster as of 2026-09-01; historical team stays separate. Position and availability are not established by receiving workload. | Connected identity; compact portrait / source disclosure. |
| Conditioned `<game>.json` `routeCoverage.receivers.targets` | Charted receiving opportunities in 2025, not all routes, current availability or a target-share prior. | Existing season total; preserve exact count. |
| `lineage.current.committeeShare` / `preGateShare` | Issue-time depth-chart allocation input, not historical target share. `deltaF=0`, no earned arrival blend. | Context only; no derived forecast adjustment. |
| Receivers `vs.MAN/ZONE.{tgt,completions,compRate,yQ}` | Catch rate population is targets; gain quantiles are completed passes. Published rate rounded to two decimals; exact completion counts separate. `qv` in `quantmodel/scripts/conditioned_exhibits_g1.py` establishes p10,p25,p50,p75,p90, NumPy linear, rounded2. | Verbatim digest-bound conditioned-view projection; C5 rates and C2 gain intervals. Never a probability inferred from interval length. |
| `lattice.<predicate>.routeCoverage.receivers` | Precomputed player-conditioned view, one axis at a time: trailing/leading (offense score view), half, own territory (>60 yards to goal), midfield (21–60), red zone (≤20). `withheld` counts preserved. | Historical draft/apply only. No cross-axis combinations or forecast effect. |
| `families`, `vsShell`, `oppShellMix` | Top route marginals, separate opponent charted coverage mix. No route→coverage joint, no player-specific opponent-adjusted result. | Modest matchup context; C6 omitted, no inferred Sankey. |
| `lineage.prior.issues`, `history.s2024` | Partial retained workload receipts and separate season samples; not complete per-game history or forecast series. | History rows with source game/team; no C4/C7 manufactured from a partial list. |
| `assets/markets/<game>.json` `measures`, `identities`, `scores` | Admitted terminal player values on every shared ordinal of current fixed-personnel world. Full 8,192 population; not 512 display sample. Export verifies NPZ/hash, marginals and shared paths. | Connected C1 distribution, exact custom threshold, same-world condition and path. No count inferred from display. |
| Same market file `references` | Archived lines; no sportsbook, quote time or full settlement authority. | Named archived references / custom questions. No fabricated active offers, price or continuous offered ladder. |
| `MarketCatalog` | Normalized exact offer and quote IDs; status/time preserved by existing market controller. | Support entry with exact clause; suspended selections remain identified. |
| Unserved native variables | Refused personnel coordinates, missing checkpoint player stats / sequence events. | Keep unavailable; no zero replacement. |
| Optional FTN/PFF grades / licensed evaluation | No connected/display-authorized structured result in this client. | Unavailable; no provider entitlement claimed. |

### Critical population distinction

Legacy `src/live/playerAllocationAudit.json` holds earlier worlds. Its DEN–KC world is `8d726f…`, population `f866b1…`; these **do not match** current `e6d303…` / `193bb3…` in the current explorer/market assets. The current `full_week_r3_v1:37a9bc8f7b90588e7205` record explicitly supports `PUBLISHED_FIXED_PERSONNEL_CONDITIONAL`. Do not transfer an old hold by game ID alone. Current frequencies are retained simulation results, not authorized betting probabilities; `productBettingProbabilityAuthorized=false` remains preserved.

## Implementation plan resolved by audit

1. Replace the separate biography modal with player mode in the shared brief; 680px sheet, expansion capped at 1200px, full width phone. Modal focus/barrier for player mode, one scroller, close/back restoration, no outside-scroll dismissal.
2. Readout: one current saved-player distribution and exact custom threshold; separate historical summary. Simulation subset A compares against full reference; P(B|A) excludes B from its own denominator. Explicit draft/apply, reset, fixed axes, exact values.
3. Matchup/History: select the existing published views by source digest, GSIS and exact predicate; single-axis historical conditions only, source quantile intervals, traded-player lineage, visible suppressed counts. Historical edits never change simulated outcomes.
4. Markets: exact custom events and real catalog offers if present; archived lines labeled. Use same settlement engine and path IDs. Ask action prepares existing conversation with immutable evidence, never sends or runs automatically.
5. Check sparse/missing measures, fast identity switching, lifecycle, increased text and responsive density. Rich fixture Sutton; moved Walker SEA→KC; receiving/rushing outcomes Harvey; passing outcomes Mahomes; sparse Ronnie Rivers (one target, no promoted coverage cell); no matching quote for all current archived references. Semantic suspended quote and absent path join fixtures remain explicit.

Referenced handoff filenames for typography and first-use were not present. Current `docs/visual-system-v2.md`, `docs/attack-brief-and-motion.md`, `docs/market-filters-and-checkpoints.md`, `docs/what-if-conversation.md` and current theme own implementation continuity. Historical chart panels remain smooth, rectangular; texture confined to identity media.

References checked: [Flutter adaptive guidance](https://docs.flutter.dev/ui/adaptive-responsive/best-practices), [Flutter accessibility](https://docs.flutter.dev/ui/accessibility). [Material side sheets](https://m3.material.io/components/side-sheets/overview) returned JavaScript-only content; dimensions above are product decisions, not quoted M3 rules.


## Deployed conditioned-view contract (user clarification)

`state-trace-sports/src/rails/playerDossiers.js:32` resolves `playerState` to `conditioned[side].lattice[state].routeCoverage.receivers`; `ALL` selects the base receiver row. `src/live/responses.js:173` calls these **conditioned-VIEW intents**. The Flutter implementation follows that same selection contract. It does not recreate an intersection by joining route and coverage marginals or by filtering aggregates in the client.

The producer is `quantmodel/scripts/conditioned_exhibits_g3.py:49` and its season-boundary successor `scripts/conditioned_exhibits_g4.py:1`. Predicates are applied to the player's own observations before aggregation. G4 retains those published objects across teams under `PLAYER_IDENTITY_SEASON_BOUNDARY_V1`; the issue-time roster selects the current side. Historical observations remain the player's prior-system evidence, with current-system team context alongside and δF = 0 between them.

`scripts/export_players.mjs` copies each entire published player row, including its status, withheld counts, families, and coverage cells. Every view has an exact source JSON pointer, source SHA-256, game, generation, registry, player identity and predicate. `PlayerConditionedView` resolves this object for chart, readout and analyst evidence. The runtime verifies `conditioned_exhibits_g4`, `lattice_g4.0`, subject and source binding. Unsupported combinations return unavailable; there is no broader-sample substitution. The necessary roster/world identity checks establish context only; they do not generate the conditioned views.

Verified all **1,808 views across 226 players / 16 games** against their original JSON pointers: byte-digest checks pass and each decoded player row equals the source verbatim. **1,084 withheld coverage cells** remain preserved. For Sutton's trailing/zone view, the served result is 46 targets, 31 completions, and gain quantiles `[6, 6.5, 12, 21.5, 31]`. Rivers retains one zone target below floor six, with no invented rate or interval.

Saved-world questions use a separate, already-admitted full-population result: the existing `MarketPopulation` / `MarketResult` contracts and shared ordinal IDs. Selecting a historical view cannot change that population or synthesize an opponent-adjusted forecast. No producer, model, or deployed source was changed or run.

## Resolved older-screen semantics

The current Mike Evans row has 61 observed Tampa Bay targets; the selected San Francisco committee prior is 19.8%. The older 18.1% display cannot be reproduced from the inspected current issue and is not used. The older `p.share` field is an allocation prior, not an observed target share. The route/drive `n = 204` originated in team-family context, not the player's coverage denominator; it is not promoted to a player finding. Catch rates use targets, gain quantiles use completed passes. No `Max / P(TD)` mixed-unit column was carried forward.

## Implemented surface and limits

- Shared `GameBriefController` player mode: 680px, Expand to 1200px, full-width phone; edge-attached with inward rounded corners. A modal route hosts the same brief, so outside input is blocked while reading. It is not a second drawer implementation.
- Readout, Matchup, Markets and History appear when supported and retain controller state; conditions draft/apply/cancel together. Per-chapter reading sections survive width changes, expansion and reopen. Pinned chart details clear before Escape dismisses the reader.
- C1 saved-outcome counts and C3 exact custom threshold curve use the full eligible population. C2 supplied quantiles and C5 published coverage rates use the conditioned-view receipts. Baselines stay visible on common axes. Chart/table/narrative share the same numerical results. Charts retain Flutter semantics with the web chart DOM excluded; native painter fallback is reused.
- Historical views preserve single-axis predicates and publication floors. Traded history, current-team prior and unfiltered opponent context remain separately labeled. No inferred density, route/coverage flow, pooled sparse estimate, or complete history series.
- Market subject, player card and existing analyst can open the same player mode. A passing-only market subject resolves from the current population identity without displaying a fabricated zero receiving workload. Missing or conflicting identity rejects the affected result.
- Matching paths use exact shared world IDs and explicitly apply the player question/cohort to the game explorer. Existing chat receives a result-keyed evidence packet and an unsent draft. What if opens its existing screen with player/team/game context; no simulation request is submitted.
- Current source has archived thresholds, not verified sportsbook quotes. Exact incoming offer identity and quote status are preserved; suspended offers cannot become active prices. Physical native devices and screen readers have not been tested in this web-only workspace.

## Validation

**40 Flutter checks passed** across `player_analysis_test.dart`, `workspace_test.dart`, `market_workspace_test.dart` and `market_model_panel_test.dart`. They cover source predicates and lineage, sparse withheld cells, a passing-only subject, missing values and conflicting identity, full-population conditional denominators, strict/inclusive boundaries, suspended quote identity, stale async responses, shared brief return state, 320px at 1.7× text, 1200px expansion, and the shared conversation at 2× text with the keyboard. Shared regression checks also caught and resolved a disclosure/scroll PageStorage collision; the market panel retains its current layout work and its own source-disclosure state.

**Two end-to-end browser flows passed**, with normal motion on desktop and reduced motion on phone. They exercise apply/cancel, the actual trailing coverage view, reading-position restoration on expansion, exact path handoff/back, pinned-bin Escape, close/reopen, an unsent analyst question, and navigation into the existing What if screen. The live DDC page was also inspected at `http://[internal]/`: one player reader, no page/Flutter errors through open, expand and phone resize.

Scoped Flutter analysis: **no issues**. `npm run build`: **passed**, producing `build/web`. The existing chart renderer and native painter fallback remain in use. Flutter's fake HTTP client emits the existing map-tile 400 messages during widget checks; no network data is used for player test assertions.

The early dev-runtime check surfaced a semantics geometry exception at the same site discussed in [Flutter's upstream report](https://github.com/flutter/flutter/pull/192724). Reading anchors now use empty markers instead of reparenting an entire platform chart subtree; the final live and browser checks report no such exception. The SDK was not patched or upgraded.

### Review evidence

- Before: [desktop](evidence/player-sheet-before-desktop.png), [tablet](evidence/player-sheet-before-tablet.png), [phone](evidence/player-sheet-before-phone.png).
- Current: [readout on desktop](evidence/player-sheet-readout-desktop.png), [expanded readout](evidence/player-sheet-readout-expanded.png), [published conditioned comparison](evidence/player-sheet-conditioned-expanded.png), [phone in dark theme](evidence/player-sheet-readout-phone.png).
- [Reviewed file digests](evidence/player-sheet-receipt.json) record the implementation in this workspace with no existing Git commit. No commit, push, SDK change, model run, or source-repository mutation was performed.
