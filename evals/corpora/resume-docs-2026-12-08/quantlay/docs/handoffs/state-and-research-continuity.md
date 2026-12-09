# State, loading and research continuity

The existing ChangeNotifier controllers and immutable forecast/query models remain the state layer. The changes narrow their ownership and notification boundaries; they do not introduce a parallel Riverpod/Bloc store. The site's typography, paper/ground ladder, clay navigation field, teal brand tails and weather palettes remain in use.

## Ownership and lifetime

| State | Owner / lifetime | Contract |
| --- | --- | --- |
| Identity, appearance, shared navigation and live feed | App session | Mounted outside destination transitions. The one app feed may keep polling for the shared schedule; hidden pages do not start another poll. |
| Selected game, immutable forecast, applied query, metric and selected path | Shared ExplorerController | Week, Games, related player reads and conversation use the same snapshot and applied research context. Returning to a retained section restores its widgets and scroll controllers. |
| Draft filter and preview | MarketFilterController | Draft changes notify the editor, not the entire page. Continuous edits debounce for 120ms. Applying validates and publishes the query, full-population result and denominator together. The latest valid request wins. |
| Hover, inspection, tab, reading offset and expansion | Owning chart/sheet | Path hover remains in the chart. Player controllers keep reading anchors; only changes to the active Escape layer or expansion notify the surrounding brief. |
| Retrieved populations and calculations | Repositories and ForecastCalculator | Requests deduplicate by forecast identity; failed reads can retry. One persistent worker keeps four forecasts, with 64 cached calculations per forecast. The rendered result cache is also bounded to 64 per population. |
| Player readers | GameBriefController | Eight recently used player controllers per active forecast; stale readers are disposed. Closing a sheet retains useful state. Changing the forecast clears incompatible player readers. |
| Draft conversations and What-if configuration | Retained section controllers | Survive section switches. A player handoff uses the existing What-if controller and app route, appending its question without deleting unfinished words. |
| Saved builds, views and pins | Existing explicit stores | Existing device-local saves survive refresh. Unsaved text, arbitrary scroll positions and every transient panel are not silently persisted across a browser restart. |

## Navigation

One outer scaffold contains the existing header, navigation lattice and shared controls. A retained nested navigator owns each visited destination. The selected navigation indicator changes immediately; only the destination body fades out for 72ms and in for 168ms. Reduced motion switches directly. Offstage branches have tickers, focus and accessibility excluded, while keeping their controllers and scroll position.

The routes are `#/`, `#/games`, `#/what-if`, `#/what-happened`, `#/guild` and `#/support`. Game identity travels in the query. Browser Back/Forward restores destinations through the Router. Selecting another game drops a previous game's encoded `view` query. The game bar can supersede a loading selection rather than waiting for it. The small schedule catalog supplies this bar; opening it no longer downloads every dense forecast on the slate.

Flutter's nested route semantics originally hid the otherwise visible header from accessibility. Each branch now has an explicit semantics boundary, so the shared header remains reachable. A modal mobile drawer temporarily removes background accessibility nodes as expected; this does not dispose the header widget.

## Player and conversation context

A player opens against the current applied game query. Parent, OR and WITHOUT conditions retain their meaning. Its own statistic and local conditions are a separate layer. The displayed question and exact eligible population commit together after preparation; an old player's completion cannot replace the player currently open.

Reopening a cached player preserves its reading offset and explicit choice to use the full population. Changing the page query refreshes the inherited cohort. Editing a local draft while that refresh is pending neither cancels the inherited cohort nor applies the draft. The player sheet is one continuous readout; an explicit offer updates its question without creating a sparse market tab.

The player can explicitly choose “Use full population for this player.” This changes that reader, not the applied page filter. A question cannot be used as its own conditioning evidence. The UI explains incompatible conditions rather than showing a misleading probability. A deeply nested OR/WITHOUT query which cannot be encoded by the current one-parent game-view contract stays in the player reader; it is never silently flattened to AND.

Conversation turns pin the snapshot, applied query, exact count and denominator at submission. Regenerating or following up retains that context after navigation. Result identities include the query fingerprint, so differently conditioned findings do not share an identity. Player handoffs carry their own immutable PlayerEvidence packet.

## Persistent calculations and independent arrival

Browser entry point: `lib/features/calculations/forecast_worker_entry.dart`; compiled by `scripts/build_explorer.mjs`. The worker fetches the dense saved asset itself, validates its digest, snapshot identity, complete population, scores, drawing-sample agreement and marginal counts, then retains the calculation dataset. Subsequent messages send conditions and return exact counts, bins and packed row masks. The initial visible question rail is prepared in one batch.

The full population determines probabilities even when only 512 paths are drawn. Native release/profile uses a persistent Dart isolate through the same pure kernel. The browser implementation uses a real Web Worker; it does not assume Dart `compute` moves web work off the UI thread. Squadron was evaluated; introducing another worker framework is unnecessary for this single conditional transport.

The current player/path readers still receive an initial immutable copy of the prepared population for drill-down and exact fallback. Hydration yields between short chunks; this is not a worker-only data model or a new split server API. If background processing fails, the same exact kernel is available locally. Ordinary root-bundle asset reads share a six-request limit. Optional page sections begin on approach during idle time, and fast scrolling or an inactive destination postpones them.

No UI update is an implied simulation run. Runs and shared preparation remain server responsibilities; no backend execution or new data endpoint is invented here.

## Acceptance and evidence

The focused tests cover:

- A stable header widget and restored filter/scroll across normal and reduced-motion section changes; browser URLs and Back/Forward.
- Draft-only notifications and one atomic apply notification with 2,398 of 8,192 saved games for the fixture's total-over-47.5 question.
- Inherited player cohorts, OR semantics, reopening reading anchors, explicit full-population opt-out, rapid competing contexts and late responses from inactive players.
- Bounded player retention, local hover notifications and immutable conversation context after the page changes.
- Worker/native/local exact row parity, cache identity, push/unknown outcomes, digest rejection and compact browser replies.
- The actual loading shell remaining mounted, with the same nav/heading/game-bar bounds and one document load while delayed data arrives.

Browser timing receipts and test commands are recorded with the final verification below. Timing is measured separately from correctness: worker round-trip wall time includes browser scheduling, and an initial prepared copy still has a hydration cost.


## Shared inner bar and compact mobile game

The app shell owns one mounted `InnerGamesBar`, its catalog future and carousel position. The bar remains in place beneath navigation across Games, What if, What happened, Guild and Support. The review page shares its selected settlement with that bar without replacing the game research controller. Week keeps the same bar offstage.

Mobile starts with the compact 84px scene. The authoritative count is a shaped button in the existing bottom tools bar; the repeated top answer panel and floating count strip have been removed. The field follows its question rail with a short path hint. Player portrait grounds are shortened to 0.8 of card width and use the compact spacing scale.

## Continuous player dossier

The single player reader follows the supplied layout: identity and target allocation; conditions; typical saved-game outcome, middle-80% range and distribution; recorded man/zone coverage; recorded routes; shell sample counts; saved market lines; partial weekly workload; sources. It inherits site colour/type/spacing and `QuantlayRegisterTheme`, with shared `EvidenceCard` / `EvidenceBar` components. `QuantlayReaderTheme` owns the 520px drawer, 28px leading corners and 30% scrim. Mobile is full height. Enlarged text switches narrow statistical bars to readable rows.

The source is `state-trace-sports/src/rails/playerDossiers.js` and its published conditioned/parity documents. `npm run export:players` copies verified data only; it does not change source repositories or run a model. Route drive results are explicitly team-level and are not blended onto a transferred player's own route history. Shell counts remain visible without promoting unsupported shell rates. Weekly receipts are labeled as a partial record, not an invented complete season or target-share series.

`player_markets.json` projects 444 linked contracts for 16 games. Every contract matches the bound forecast's reference by player, species, side, threshold and source SHA-256. The UI uses **`quantlay_probability`** exactly, not `market_probability`, path frequencies, or the touchdown dossier's evidence-only conditional scoring rate. Whole counts out of 100 are shown in the main rows; the market comparison retains one decimal. These probabilities keep their original saved matchup settings when a user filters the simulated games. The provenance disclosure carries the original source document, pointer and digest. Missing probabilities remain missing.

The reusable `SectionTabs` applies a single clay underline on a continuous hairline to readers that retain multiple meaningful panels. A one-panel reader has no redundant tab control. Labels never wrap, and selecting an offscreen label scrolls it into view.
