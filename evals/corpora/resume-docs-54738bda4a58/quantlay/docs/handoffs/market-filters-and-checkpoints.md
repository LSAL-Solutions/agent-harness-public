# Market filters, shared brief, and checkpoints

Implemented against the 18 September 2026 handoff in the existing Flutter Material 3 application. Conversation screenshots are visual references only. The later requests refine the handoff: retain quick outcome chips and the small distribution on the page; dock the shared brief to the screen edge with a dimmed background.

## Reading flow

- Quick outcome chips remain directly below the trajectory, followed by the compact final-outcome distribution and the full-population count. They change the saved question immediately without opening a sheet. `Market filters` adds dependent, editable conditions; `View matches` opens the deeper readout.
- Editing has an explicit draft, preview, add/replace rows, ALL/AND conjunction, apply, discard, and a retained-draft label. Plot, headline, comparison and highlights keep the applied question until Apply. Up to two applied chips summarize it; additional rows remain accessible through the picker.
- Attack evidence, market results, and `Open one of these games` use one game-bound `GameBriefController` and one right-edge sheet. The outer edge is square, the top-left and bottom-left corners are rounded, and the page is dimmed. On phones the sheet leaves a 16 px outside strip. The floating game tools return when it closes.
- The sheet slides in using the shared Material motion duration and respects reduced motion. Market Readout / Charts / Paths tabs survive closing and reopening; a back action connects modes. The full game summary reuses the existing stored quarter-summary component.
- Vertical scrolling outside dismisses the brief while the page scrolls. Inside scrolling, zoom, hover, horizontal carousels and programmatic scrolling do not. The scrim deliberately passes pointer input through, retaining the requested nonmodal plot access. Close/Escape restore focus; outside dismissal avoids a scroll jump. Filters, selected path, draft and active tab survive dismissal. Game/run changes clear stale evidence.

## Source audit and probability authority

The existing explorer bundles contain 512 stable displayed rows and separate full-population marginals. The native source holds all 8,192 shared retained rows, quarterly home/away scores, final scores including OT, and admitted terminal player measures. Conjunctions use those shared rows, not the rendered sample or products of marginal probabilities.

`scripts/export_markets.py` verifies the native binding, full NPZ digest, world/population/generation identity, admitted variable definitions, all displayed row identities, full score marginals, and player threshold aggregates before writing any game. It transforms admitted `ANYTIME_TD` measures with the source's recorded scorer-indicator rule; passing touchdowns do not substitute for scoring touchdowns. Existing explorer/forecast digests stay unchanged.

The projection exports all 16 saved games to `assets/markets`, approximately 38.4 MB in total, loaded lazily by game. Dart validates the asset digest, identity, probability law, personnel scope, full row count, displayed-row equality and outcome marginals again. Failed loads do not substitute sample-based probabilities. Stale asynchronous responses are discarded.

The supplied law is `EXACT_UNIFORM_RETAINED_SIMULATION` under `PUBLISHED_FIXED_PERSONNEL_CONDITIONAL`. Counts are exact uniform retained frequencies. The source does **not** authorize a calibrated betting-product probability. No weights, calibration or price equivalence are invented.

Supported custom questions:

- Final/regulation/half/quarter winner, spread, total and team total, derived from stored score checkpoints.
- Admitted full-game receiving yards, receptions, rushing yards and passing yards for identified players.
- The recorded final scorer indicator as an explicitly custom question.
- Multiple conditions over the same global row IDs and forecast, with exact strict/inclusive/equality boundaries.

Missing measurements are unknown, not zero or loss. Their rows are excluded from the named eligible denominator. No eligible rows means unavailable; zero matches with eligible rows is a finite zero count. A logically empty integer intersection is identified separately. Supported integer-line and tie pushes remain distinct from wins/losses. Participation or settlement definitions requiring void flags or traces that the source does not contain are blocked; the current fixed-personnel dataset supplies no void flags. Compounds are exploratory conjunctions, not claims about sportsbook combination settlement.

## Catalog and quote boundary

The native `offers` are archived reference definitions: their book and quote timestamps are null and settlement terms incomplete. They appear only as saved reference thresholds, never current sportsbook offers. No sportsbook provider is currently connected.

`MarketCatalog`, `MarketOffer`, `MarketQuote` and the optional `marketCatalogs` live-feed field accept exact game/period/subject/measure/outcome/line/rules identities. The picker derives choices from the offered catalog and separately checks simulation capability. Different quotes remain attached to their exact offer. New catalogs are offered for deliberate refresh; selected lines and immutable quote identities do not move. Suspended, withdrawn, removed, missing-feed and stale quotes retain the applied question and expose price status. A newly connected price never updates a saved forecast.

Scorer offers need provider-specific qualification/participation evidence and remain disabled even though the saved custom indicator exists. First/last scorer, checkpoint-level player totals and ordered play events are unavailable. No combination price is fabricated from singles. Production quote adapters must supply the normalized, verified contracts; an archived threshold is not sufficient.

## Charts and checkpoints

- Three.js remains the trajectory renderer. It can highlight any selected full-population row without changing the stable 512-row background sample or silently using sample counts.
- The quick distribution retains original final-score support and fixed scale; applied compound questions overlay actual matching counts in each bin. It remains on the page for quick inspection.
- D3 array/shape/scale render the web readout's discrete histogram, named-population profiles, and exact stepped threshold curve. Flutter supplies authoritative counts, theme colors, layout, labels and controls; a Canvas fallback uses the same specification.
- All/matching histograms share bins and one scale. Conditional profiles name both denominators and normalize separately; empty matching populations are not normalized. Binary/count outcomes retain discrete mass. Strict `>` / inclusive `>=` / `<` / `<=` use the appropriate empirical step boundary. Alternatives replace only the target row and hold the other conditions fixed over the full eligible denominator. Offered thresholds are marked and retain quote context; unquoted thresholds are never presented as sportsbook offers.
- Charts expose value tables and semantic descriptions, with labeled populations and fixed outcome domains. Numerical headlines are exact rather than animated estimates. Reduced motion disables profile and sheet transitions.
- Selected paths expose stored Q1 / Half / Q3 / Regulation / Final checkpoints, coalescing identical regulation/final scores. Start is only the geometric origin, not a fabricated stored checkpoint. Tooltips preview scores; keyboard/touch buttons pin the same details. Desktop uses a clamped anchored popover; narrow/large-text layouts use an inline detail below the plot.
- Checkpoint details show actual cumulative scores and score deltas, the full stable path identity, previous/next, OT contribution, and a route into the shared game sheet. Applied player values are shown only at the final checkpoint. Score changes never imply a touchdown, turnover or other invented play.
- Coincident paths open a small explicit chooser. Its first eight nearby rows are labeled as a limited list, not a unique hit or representative sample. Selecting a path does not recalculate the population probability. Filters that exclude it close stale checkpoint details with an explanation.

## Verification

Automated coverage includes all 16 population bindings and marginals, AND conjunctions, exact line boundaries/pushes, partial and absent coverage, contradiction versus finite-tail zero, stale results, draft replacement/discard, quote update identity, threshold curves, chart bin conservation, shared-surface modes/back/focus/scroll, path checkpoints and responsive layout. Visual checks include light/dark, phone, 200% text, and a pinned desktop checkpoint, plus the existing homepage/workspace snapshots.

Verified on 18 September 2026:

- `flutter analyze`: no issues.
- 64 focused Flutter tests pass across market queries, shared workspace, checkpoints, attack integration, retained data, interactions and the reviewed visual snapshots (light, dark, phone and 200% text).
- Three Node renderer tests pass, including exact D3 bin-count conservation.
- Desktop and phone browser checks pass for market draft/apply, D3 charts, shared sheet/back/dismissal, checkpoints and attack integration. The existing desktop/phone trajectory and onboarding browser checks also pass after their scroll and copy expectations were updated for the current layout.
- `npm run build`: release web build succeeds. The existing LAN preview at `http://[internal]/` returns HTTP 200 and its watcher successfully reloads the changes.

The full repository suite is **not green** at this receipt: the broader run reports 201 passes and 23 failures around a separate, concurrently edited navigation component (`navigation.dart:355` overflows and changed navigation snapshots). The older attributed-briefing browser test also expects the superseded inline news presentation; the current live-feed panel opens reports separately. Those independent edits were preserved. The focused feature checks above pass against the current tree.

Browser fixtures remain labeled test data and are not shipped as forecasts or prices.

References: [Material side sheets](https://m3.material.io/components/side-sheets/overview), [D3 binning](https://d3js.org/d3-array/bin), [D3 step curves](https://d3js.org/d3-shape/curve#curveStep), [Flutter pointer listeners](https://api.flutter.dev/flutter/widgets/Listener-class.html).
