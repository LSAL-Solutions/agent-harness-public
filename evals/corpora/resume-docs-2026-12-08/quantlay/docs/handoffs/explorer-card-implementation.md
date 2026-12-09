# Retained Game explorer, introduction, and returning outlook

The lead card now opens the admitted Game population from `state-trace-sports`, using its Three.js fan geometry. Flutter owns the questions, discrete distribution, count, selection, quarter detail, tutorial and visit preference. No simulation is run by this feature.

## Source and identity

`scripts/export_explorer.mjs` reads `../state-trace-sports` by default (or the directory supplied as its argument). It verifies the original binding hashes, uses the source world's admission function, checks the uniform retained law and score checkpoints, and writes a small projection of each of the 16 games into `assets/explorer/`. It never modifies the source repository. `index.json` records the source commit, source bundle digest, projected bundle digest, game, generation, world and population identity.

Every game has 8,192 retained paths and a stable display sample of the first 512 global row ordinals. The app verifies the projected file's SHA-256 and identity before using it. A request for an unavailable saved version fails explicitly; retry keeps that version request. Async load tickets prevent a late request from overwriting a newer game.

For `2026_01_DEN_KC`, the **Total over 47.5** read is **2,398 / 8,192** (29.3% of the retained simulation), with **150 / 512** matching displayed paths. The source reference line is **42.5**, whose retained count is **3,370 / 8,192**. These are different events. The source is the 1 September 2026, 15:09:52 UTC fixed-personnel snapshot for Week 1; neither figure is presented as a validated betting probability or a current news-conditioned forecast.

## Views and interaction

- The graph preserves all displayed records and all quarter values. Its y domain includes the actual extrema; the source renderer's envelope clamp and hashed presentation depth are disabled. A fixed frontal orthographic camera presents home-minus-away margin or combined total, with explicit metric labels. Horizontal stations are kickoff, Q1, half, Q3, regulation, final including overtime; connections do not invent individual plays.
- The discrete companion chart uses the complete full-population support and counts already admitted in the source bundle. There is no smoothing, truncation or reweighting. Flutter `CustomPainter` is sufficient for these integer masses; no D3 dependency is needed.
- Single questions highlight real matching display ordinals. Counts are computed from full-population masses, independently of viewport width or motion settings. Tap a line or use the keyboard-accessible previous/next controls. Pin survives read changes and remains labeled when outside the selected read; changing games clears path state.
- Quarter detail derives the actual cumulative home/away scores from the selected row's total and margin. Its path ID and source digest are available under Path source. Event-level play-by-play is not connected.
- The permanent Game explorer destination and lead-card action open an explorer that can select any of the 16 saved games. The previously approved illustrative game grid and development Game reference remain separate, labeled previews.

## Linked explanation and price

The desktop lead has the real path view on the left, a morphing explanatory panel at top right, and a steady price comparison below it. Compact layouts stack these within the same card. All panels consume the same controller and snapshot; the explanation does not maintain a second selection.

The four user-controlled steps reveal paths, highlight the selected outcome, explain its frequency, and open a matching game. The default teaching read is **Kansas City ahead by 7 or more**: **2,500 / 8,192 = 30.5%**, with **143 / 512** matching displayed paths. Back to the first step restores all paths. The upper silhouette and sentence use the shared 200 ms motion token and respect reduced motion. Its fixed stage height keeps the lower comparison aligned.

The lower panel introduces “What the price means.” Its initial sportsbook example is explicitly hypothetical: **+200 → 33.3% implied chance before margin adjustment**. Quantlay’s **+228 equivalent odds** translate the same 30.5% retained model chance; they are not a second quoted price. Percentages and comparison bars transition together. The full source count, date and retained-simulation scope stay available.

Editable examples are scoped by game and outcome. Changing to another read never carries an unrelated price across. `ExplorerPrice` and `ExplorerController.acceptQuote` provide a typed seam for a supplied sportsbook quote with source and timestamp; no live quote provider is connected. A newly supplied quote updates the comparison without changing paths, weights or the saved world. Validation excludes invalid American odds and finite equivalents for 0% / 100%.

**Open one of these games** expands an actual matching path’s cumulative quarter scores in the left pane, retaining the comparison at right. On mobile, a compact copy of the overall comparison accompanies the opened summary. Opening from the initial invitation first selects the named outcome. The hidden graph retains its scene and pauses rendering; closing the summary returns to it. Full Game exploration retains its modal quarter detail.

## Renderer lifecycle and motion

`renderer/source/` contains the original fan and deterministic hash helpers with commit attribution. `renderer/explorer.js` adapts them to a locally bundled Three.js 0.171.0 scene. `HtmlElementView` has transparent input handling; Flutter owns touch and semantic controls, and the bridge returns a stable global row ordinal on a hit.

The same scene survives tutorial steps, metric/read changes, selection and theme updates. Geometry is cached by metric. Rendering is on demand; there is no ambient loop. A resize observer keeps the viewport correct, and hidden tabs/covered scenes stop work. Each state change paints once, even if the chart is offscreen, so Flutter’s retained HTML canvas is current when revealed. Browser intersection gating is deliberately avoided: Flutter’s clipped platform-view slots can report non-intersection for a visible chart. Disposal removes the observer, event listeners, buffers, materials and the WebGL context. A WebGL creation failure or context loss uses a real-data Flutter painter with the same projection and picking semantics.

All colors come from `QuantlayRenderPalette.of(context)` and the existing Material 3 theme. Ordinary focus uses 200 ms; revision 5 coordinates the chart, companion frame and comparison through one 400 ms clock. An explicit first step reveals the existing chart through a Flutter clip. Reduced motion completes this immediately. There are no replacement physics constants or resampled trajectories.

## Introduction and visits

First use shows a working explorer with Try and Skip. The optional four steps teach the graph, the highlighted outcome, its chance and price, and quarter detail. Back, close and replay remain available. Explicit dismissal switches intentionally to the returning presentation. An open path stays available until inspection ends; completion switches after that inspection.

The anonymous preference is stored under `quantlay.introduction.v1` in local storage. `quantlay.explorer.visit.v1` stores the deliberately selected visit mode. Completion/dismissal persists the returning presentation for subsequent visits. The lower row has a separate visibility-based preference under `quantlay.analysis-row.v1`. An unfinished lesson offers Continue without automatically playing the guide. Replaying from the returning card comes back to it on completion/dismissal. Storage failures leave the current session usable.

No sign-in or account preference service exists in this starter. `IntroductionStore` is the seam for one; device preferences are the implementation today.

## Briefing contract and honest fallback

`assets/briefing/index.json` is intentionally an empty `QuantlayBriefingFeedV1`. The source app has no verified external article feed or source-to-input inclusion receipts. Production therefore displays an honest unavailable update state beside the saved-game hero. The revision 5 returning layout and ranking gate are detailed in [homepage revision 5](homepage-revision-5.md). It does not invent news or mark an article as included from its publication time.

The briefing renderer accepts attributed reporting when a provider supplies it. Each item has `id`, `developmentId`, `headline`, `summary`, `publisher`, HTTPS `url`, `publishedAt`, `snapshot` and `facts`. Snapshot fields are `gameId`, `digest` (the projected bundle digest), `worldRef`, `populationRef`, and `generation`. Duplicate coverage is collapsed by development ID, newest first. A source action opens the publisher; the separate game action resolves the exact catalog member and retains the story context in that saved game.

An optional fact receipt must match the fact and all snapshot fields and include `receiptRef`, `inputRef`, a SHA-256 `inputDigest`, and `inputCutoff`. Recognized explicit verdicts are `CONFIRMED_USED`, `CONFIRMED_USED_EARLIER_SOURCE`, and `CONFIRMED_NOT_USED`; missing/mismatched/unknown evidence yields no inclusion claim. Partial inclusion stays fact-specific. These checks validate the provider contract, not the truth of arbitrary article text: the upstream provider must actually resolve and verify those input receipts before publishing this feed. No numerical causal-effect claims are implemented.

## Development and verification

`npm run dev` builds the renderer, binds Flutter to `0.0.0.0:5180`, and watches Dart, renderer, web and asset edits. Ordinary Dart changes hot reload; a development-only same-host event stream on port 5280 refreshes the browser after successful asset/renderer recompilation so external JavaScript is also renewed. The dev runner updates the served bundle through hot reload before navigation; it avoids tearing down the engine immediately before that refresh. The event-stream client is excluded from release builds. `npm run build` rebuilds the local JS bundle before Flutter release output. `npm run export:explorer` intentionally refreshes bundled data from the source; runtime never requires either research checkout or network access to it.

Checks:

- `npm run analyze`
- `npm test` — all-world admission/digests/mass, strict reads, quarter identity, stale-load and version refusal, introduction persistence, fact-level provenance, responsive layouts and deterministic visual goldens.
- `npm run test:renderer` — real checkpoints and extreme endpoints survive both metric projections and selected geometry.
- `BROWSER_TEST_PORT=5197 npm run test:browser` — actual WebGL lifecycle, read/pin/detail, one-scene walkthrough, returning saved-game routing, themes, corrupt-asset refusal, context-loss fallback, and existing navigation/composer/preview flows.

Browser checks emulate mobile viewport and reduced motion; they are not a physical-device GPU benchmark. Native platforms use the deterministic painter fallback; no native app packaging is added here.
