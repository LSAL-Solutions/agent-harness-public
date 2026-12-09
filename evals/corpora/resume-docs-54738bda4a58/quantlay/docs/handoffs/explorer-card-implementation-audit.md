# Quantlay explorer card — implementation audit

18 September 2026 · source: `state-trace-sports` at `4387b979e2fe6aa8c2ee0699b769ff920bc4119b` · destination: Flutter `quantlay`.

This is an implementation audit of the supplied explorer, walkthrough, and returning-user briefing proposal. It does not implement or publish the card.

## Recommendation

Keep the existing JavaScript Three.js path renderer for the first Flutter web implementation. Extract the Game fan into a small renderer with an explicit data/state interface; let Flutter own the card, controls, distribution, tutorial, navigation, preferences, and theme. The present Flutter project has only web platform scaffolding. Responsive mobile web is within this recommendation; native iOS/Android embedding is a separate decision.

The explorer and its full-population outcome distribution can be built from existing retained data. The returning news briefing needs a new content and fact-to-input receipt layer. Existing editorial documents are generated model commentary, not an external news feed.

Keep the approved geometric navigation and static masthead. Replace the lead-card illustration below them. Leave the Game reference fixtures available as development examples while introducing the real explorer through a distinct data contract.

## What is actually present

| Area | Verified implementation | Reuse / change |
| --- | --- | --- |
| Renderer | JavaScript Three.js **0.171.0**, React/Vite wrapper | Keep Three.js; there is no existing Flutter integration. |
| Game fan | [`fan.js`](../../state-trace-sports/src/render/fan.js), [`gameField.js`](../../state-trace-sports/src/render/gameField.js) | Reuse path construction and served membership; extract from research-stage chrome. |
| Stage | [`SportsStageRenderer.js`](../../state-trace-sports/src/render/SportsStageRenderer.js), [`SportsStageCanvas.jsx`](../../state-trace-sports/src/stage/SportsStageCanvas.jsx) | Currently perspective camera, OrbitControls, continuous render loop, many world groups and DOM labels. Add a compact Game-only host. |
| Current data | [`originalUIWorld.js`](../../state-trace-sports/src/live/originalUIWorld.js), [`originalUIBinding.json`](../../state-trace-sports/src/live/originalUIBinding.json) | Digest and identity admission already exist. Preserve them. |
| Reads | [`world.js`](../../state-trace-sports/src/live/world.js), [`gameUniverseScene.js`](../../state-trace-sports/src/scene/gameUniverseScene.js), [`gameCondition.js`](../../state-trace-sports/src/scene/gameCondition.js) | Read highlighting preserves the population. Explicit conditioning has different semantics. |
| Exact distributions | [`thresholdField.js`](../../state-trace-sports/src/scene/thresholdField.js), current bundles' `thresholds.fields` | Full-population discrete masses are already served; use these. |
| Individual paths | [`signatureField.js`](../../state-trace-sports/src/render/signatureField.js) | Picking exists inside the active signature lens, not the default PATHS lens; selection is renderer-local. Add a default-fan callback to Flutter. |
| Retained event detail | [`mechanicalWorld.js`](../../state-trace-sports/src/live/mechanicalWorld.js), [`useUniverseExperience.js`](../../state-trace-sports/src/state/useUniverseExperience.js), [`mechanicalPlayback.js`](../../state-trace-sports/src/scene/mechanicalPlayback.js) | Exact `PLAYBACK` requests with `view: PATH`, `worldRef`, and `ordinal` exist. Service availability and football timeline UX need integration. |
| Existing guide | [`guidePreference.js`](../../state-trace-sports/src/onboarding/guidePreference.js), `NavigationGuide.jsx` | Three-step navigation modal and local completed/skipped flag. It is not the proposed card walkthrough or returning-session logic. |
| Flutter destination | [`page.dart`](../lib/page.dart), [`artwork.dart`](../lib/widgets/artwork.dart), [`game_fixture.dart`](../lib/features/game/game_fixture.dart) | Lead card currently uses SVG illustrations and 10,000 sample outcomes. Game reference uses 16 generated visual fixtures. Neither is this source graph. |
| Flutter theme | [`QuantlayRenderPalette`](../lib/theme/quantlay_render_palette.dart), [`QuantlayCoachMark`](../lib/widgets/coach_mark.dart) | Reuse semantic colors and coach-mark appearance. Make tutorial content/count configurable. |

### The graph's encodings

| Visual encoding | Actual meaning |
| --- | --- |
| Horizontal stations | Kickoff plus Q1, halftime, Q3, end of regulation, final including OT. Fixed layout positions, not continuous elapsed game time. |
| Vertical position | Home score minus away score from the served path's `margin` array. It is not a latent tensor coordinate. |
| Depth | Deterministic hashed display lane. It has no football or tensor measurement meaning. |
| Straight connectors | Connections between quarter checkpoints. They do not disclose when individual scoring events happened. |
| Current right-hand bars | Counts of rendered paths by final-margin bin, not full-population outcome mass. |

A displayed path has six plotted vertices and five segments. With 512 paths, the base fan contains 2,560 segments (5,120 duplicated line vertices). This is a source-derived geometry count, not a device performance measurement.

A frontal orthographic projection is appropriate for this public reading surface: it removes perspective distortion from a score chart. Keep axes explicit and spatial inspection optional. If a question changes the measure from margin to total points, change both the measure and axis labels while preserving path IDs. A final-total distribution must not appear to share a final-margin axis.

## Findings that affect implementation

### 1. The game ID alone is insufficient

The current application prefers native retained worlds in `loadRetainedWorld` in [`useSportsDemo.js`](../../state-trace-sports/src/state/useSportsDemo.js). It does not simply load `runtime/demo_paths/<game>.json` for every current game.

All **16 current native bundles** contain **8,192 retained paths**, with the **first 512 global row ordinals** displayed. Historical/legacy `demo_paths` contains 240 bundles: 137 at N=4,096 and 103 at N=8,192. Never hardcode either count.

For the same `2026_01_DEN_KC` game ID, total over 42.5 is **41.1377%** in the current native population and **39.6362%** in the legacy paths document. Both contain 8,192 paths. Matching only the matchup or N can silently mix different simulations.

Carry `gameId`, `worldRef`, `populationRef`, `generation`, source digest, issue time, and measurement scope together. Use the current bundle admission rules. Select the bundle once and retain its identity through tutorial steps, questions, distribution, path detail, and briefing navigation. Loading errors should remain explicit rather than falling back to an older population unnoticed.

The sample current bundle is a **1 September 2026, Week 1 snapshot**, with published fixed personnel and `productBettingProbabilityAuthorized: false`. Show it as retained simulation output, with its actual date and scope. Source integrity and passing UI tests do not establish predictive validation. Do not relabel it as a fresh Week 2 forecast or claim a news update changed its personnel.

### 2. The full distribution is available already

`ThresholdFieldV1.knots` provides exact `p_lt`, `p_eq`, and `p_gt` at each supported discrete value. `thresholdRead` answers an arbitrary threshold without fitting a curve. For the current uniform population, `p_eq * N` is an exact integer count; keep that assumption tied to the admitted probability law.

Verified DEN–KC examples:

| Question | Matches in full population | Full-population mass | Matching displayed paths |
| --- | --- | --- | --- |
| Total > 42.5 | 3,370 / 8,192 | 41.1377% | 215 / 512 |
| Total > 47.5 | 2,398 / 8,192 | 29.2725% | 150 / 512 |

The existing `paths.over` flag uses the bundle's **42.5** line. A tutorial chip labeled **47.5** must compare each displayed final total with 47.5 and obtain its full read from the matching threshold field. Reusing the precomputed `over` flag would highlight the wrong paths.

Render discrete masses directly or aggregate them into disclosed score bins. For the example, all 133 total-support values sum to mass 1; support extends from 2 to 206. Preserve tails and score discreteness. D3 is optional: Flutter CustomPainter can render these supplied values without a second JS chart surface. If a JS chart needs D3, add only direct module dependencies used by that code. Binning the support knots as equally weighted observations would be incorrect; sum their masses.

Do not reuse either existing `DistributionSection` as an empirical histogram. One builds a display curve from quantiles; the other generates a seed-dependent decorative curve. Likewise, the research fan's `binPartition` counts only the 512 rendered rows.

Combined questions need a joint full-population read. The existing cover-and-over joint is tied to its served thresholds. Two marginal threshold fields cannot establish an arbitrary winner-and-total intersection or its conditional distribution. For the initial card, use supported single questions; add combined questions only with an exact shared-population joint query or export. Never multiply marginals or substitute the display sample's ratio.

### 3. The current fan clips real values

`fanYScale` fits approximately the central envelope; `buildFanGeometry` clamps y to ±12.6. On current DEN–KC this clamps **45 of 512 final endpoints**, and 51 paths at one or more stations. Every current bundle has affected final paths, ranging from 18 to 49.

The companion research binning also places out-of-range samples in its edge bins. Copying that behavior into a public score chart would hide the true tail locations.

For the public card, compute an honest linear score extent from the admitted display paths and show the full distribution's support. If a central-range view is later needed, show explicit overflow counts/markers and a full-range action. Do not silently flatten values. The source geometry test remains useful for identity; the public projection should intentionally correct this display limitation.

### 4. Path selection and path detail are separate work

Default fan interactions currently select terminal bins or reads. The signature lens can pick a row and highlight it, but holds its selection internally; the click does not automatically open a football timeline.

Expose a callback carrying the **population-qualified path ID and global ordinal**, plus the current snapshot/revision. The verified signature bundle already uses IDs like `populationRef:row:0`; the first-512 sampling law supplies the same global ordinals. Do not identify paths only by their position after filtering.

Quarter detail is immediately available from `ledger.team.display.qsH/qsA` and the margin/total checkpoints. Final home/away scores can be checked against `(total ± margin) / 2`; final minus regulation supplies OT scoring where present. First ship **“Open this path's quarter summary”** with actual values.

The repository also has a read service for retained path events: `POST /scenario-api/mechanics/playback-query`, operation `PLAYBACK`, `view: PATH`, exact world and ordinal. Reuse its admission checks and verify terminal/quarter parity before offering an event timeline. That service was inspected, not called in this audit. Its initial bundle contains a population summary frame, which must never be shown as one path. These are simulated retained events, not observed NFL play-by-play.

### 5. The briefing is a separate data feature

The audited application has model-generated editorial documents, source digests, issue-time metadata, and logo/headshot media. No external article feed or end-to-end reported-fact → model-input → displayed-run inclusion receipt was found. The local Base44 User schema defines a role, not walkthrough preference fields. Flutter currently has neither account preference integration nor a browser bridge.

This does not block the real explorer. Until news data exists, returning users should see a dated current-game outlook or a clearly labeled briefing preview. Do not invent articles or badges to make the state appear complete.

## Proposed implementation contract

Use a small, immutable `ExplorerBundleV1` projected from an admitted source bundle. This is a proposed frontend contract, not an existing backend API.

```text
snapshot
  gameId, worldRef, populationRef, generation
  sourceSha256, issueAt, sourceMode, measurementScope
  populationCount, probabilityLaw, productProbabilityAuthorized

display
  samplingRule
  paths: pathId, globalOrdinal, checkpoints, overtime
  checkpoints: station, homeScore, awayScore, margin, total

outcomes
  total and margin discrete masses with source field refs
  exact supported question reads and their event definitions
  raw population mass separate from any authorized calibrated value

selection
  snapshotKey, revision, metric, questionExpression
  selectedPathId, pinnedPathIds
```

A read expression must include measure, comparator, threshold, home/away convention, final/regulation scope, and AND/OR composition where supported. Keep full-population results separate from `matchingShownCount`.

If a positive full-population read has zero displayed matches, explain that no matching path is in the display sample. Do not fabricate one or silently regenerate the sample. An exact service can later supply a qualifying ordinal with explicit provenance.

### Flutter and JavaScript boundary

```mermaid
flowchart LR
  B[Admitted retained bundle] --> C[Flutter explorer controller]
  C --> Q[Question controls and exact summary]
  C --> D[Flutter discrete distribution]
  C --> J[Typed JavaScript bridge]
  T[QuantlayRenderPalette] --> J
  J --> G[Three.js Game fan]
  G -->|Path ID and snapshot revision| C
  C --> P[Quarter summary or retained event detail]
```

Suggested files in `quantlay`:

```text
lib/features/explorer/
  explorer_bundle.dart
  explorer_repository.dart
  explorer_controller.dart
  explorer_card.dart
  trajectory_view.dart
  trajectory_view_web.dart
  outcome_distribution.dart
  path_detail.dart
lib/features/introduction/
  introduction_controller.dart
  introduction_preference.dart
lib/features/briefing/
  briefing_item.dart
  inclusion_receipt.dart
  briefing_card.dart
web/explorer/                  # locally bundled, pinned Three.js and extracted renderer
scripts/export_explorer.mjs   # admitted projection + digest receipt; no model rerun
```

Use `HtmlElementView` and typed `dart:js_interop` for the web host. Flutter documents bounded layout, DOM attachment, and pointer/overlay constraints for embedded elements; integration must account for these rather than treating WebGL as a Flutter canvas. [Flutter embedding documentation](https://api.flutter.dev/flutter/widgets/HtmlElementView-class.html), [Dart interop documentation](https://dart.dev/interop/js-interop).

Expose a narrow renderer API: `mount`, `setSelection`, `setPalette`, `resize`, `setVisible`, and `dispose`. Transfer immutable path arrays once per snapshot; send small state updates afterwards. Reject callbacks and async results from old snapshot revisions. Reuse one active scene as the lesson advances; selecting a chip or changing theme must not recreate it.

Use a fixed frontal orthographic camera for the default chart, with OrbitControls disabled so page scrolling works. An optional spatial view can enable controls deliberately. The camera changes the projection, not the values. [Three.js OrthographicCamera](https://threejs.org/docs/pages/OrthographicCamera.html).

Inject colors from `QuantlayRenderPalette.of(context)`, including background, geometry, selected/pinned paths, labels, and realized/market/scenario semantics when used. Remove the extracted renderer's private cyan/amber palette. Keep copy and controls in Flutter's TextTheme; put coach marks alongside the WebGL region where possible. Test overlays, touch scrolling, keyboard selection, and a textual alternative. Restore focus after guide dismissal.

Render on demand and during short transitions. Stop when hidden; handle resize, context loss, reduced motion, and disposal of buffers, materials, callbacks, observers, and pending animation frames. The source's always-running loop and NOW pulse are not needed in a calm lead card.

Bundle locally instead of loading Three.js from a CDN. Preserve digest checks on the LAN URL: the source's [`sha256.js`](../../state-trace-sports/src/lib/sha256.js) already supports plain HTTP LAN origins without relying solely on WebCrypto. Serve retained assets from the Quantlay origin. If event playback is added, provide a same-origin proxy to the read service; the source Vite proxy does not automatically exist in Flutter. Keep the service's loopback binding. Extend the existing development watcher to rebuild the JS bundle before reloading, while retaining `npm run dev` and its LAN binding.

Do not mount the entire research React app in an iframe for the card: that would bring its own navigation, tutorial, styling, data loader, and selection state into the Flutter flow. The existing `SportsStageRenderer` also builds Team, Player, Market and other groups, so extracting the Game geometry is materially narrower than embedding that factory unchanged.

## Walkthrough and returning-session behavior

The four lessons operate the normal explorer controller: reveal the retained paths; choose a supported question; inspect its exact distribution; open a real path summary. Use brief user-controlled transitions, visible Skip/Close, and immediate reduced-motion states. A reveal exposes existing checkpoints; it is not a new simulation.

Persist a versioned preference containing `unseen | inProgress | completed | dismissed`, last step, and explicit decision time. Keep it separate from snapshot and selection state. Anonymous storage is device-local; account persistence requires a real account settings service. A reload during a lesson should offer Continue rather than replaying automatically.

Decide lead mode once per visit, not in every widget build:

| Event | Lead behavior |
| --- | --- |
| First visit | Usable explorer plus optional introduction. |
| Complete or dismiss | Remove teaching; keep the explorer and selection for this visit. Persist the choice for later visits. |
| Later visit with a recorded decision | Briefing, or a dated game outlook when no briefing is available. |
| Deliberate replay from briefing | Temporarily show introduction; finish/close returns to briefing. |
| Route change, app tab change, browser focus change | Preserve the current visit's lead mode. |

Implement an explicit session scope so storage changes do not replace a card mid-use. For web, document whether new browser tabs share a browser-session token or begin a new visit; ordinary tab switching and reloads should preserve an existing visit. This is a small lifecycle decision still to freeze, not a reason to block the data/renderer work.

## Briefing records and honest inclusion states

Separate article records from underlying developments and inclusion evidence:

```text
Article: id, canonicalUrl, publisher, publishedAt, updatedAt,
         headline, shortSummary, gameIds, developmentId
Fact: id, developmentId, entity, claim, sourceRef,
      observedAt, availableAt, revision
InclusionReceipt: factId, inputFieldRef, inputVersion,
                  inputCutoff, gameId, worldRef, populationRef,
                  generation, sourceDigest, receiptStatus
BriefingSelection: articleId, relevantFactIds, exactSnapshotRef
```

A confirmed included status requires a receipt into the displayed run. “Awaiting update” requires evidence that a relevant fact is absent from that run; lack of provenance means unknown, not awaiting. “Already reflected” needs an earlier-source receipt. Partial inclusion names the included fact. Several articles about one development must not imply several new effects.

A timestamp comparison alone is insufficient. The research market clock metadata also explicitly distinguishes nominal quote labels from content availability; it is not a substitute for a news-input receipt.

Show publisher/time links separately from “Explore this game.” The latter opens the stored snapshot identity, retains the update as context, and offers an explicit newer-version action if applicable. It must not silently open whatever happens to be latest. If the stored version is unavailable, say so.

Probability comparisons require the same event definition, thresholds, scope, compatible conditioning, and admitted probability semantics. A general snapshot difference is “changed since the previous snapshot,” in percentage points. Claiming that a particular article caused the change requires a controlled comparison.

## Build order and acceptance

1. **Data adapter first.** Export one current game with digest, stable row IDs, exact distributions, question definitions and quarter detail. Refuse mixed legacy/native identities. Remove the lead's hardcoded 10,000 and fixture answers only when the real bundle is admitted.
2. **Real explorer card.** Mount the extracted fan in the Flutter lead position, fix clipping, apply the existing theme, link a supported question and discrete distribution, and open a selected quarter summary. Keep the same controller in the full explorer destination.
3. **Introduction lifecycle.** Add four data-backed steps, explicit dismiss/completion, quiet resume, current-session preservation, later-session switching, and deliberate replay. Reuse the coach-mark visual language.
4. **Briefing shell and evidence.** Build the featured update plus two manually selected related items. Wire actual sourced records and receipt statuses; use the dated-outlook empty state until sources are available.
5. **Exact snapshot navigation and optional event detail.** Complete briefing-to-world routing and admission; add retained event playback only after its service and row identity are verified.

Review the proposal's four states on desktop and mobile web: first-use graph; selected question with matching full-population count/distribution; sourced returning briefing with honest inclusion status; briefing opening its exact stored game snapshot.

Acceptance checks should cover strict inequalities and equality/pushes; all discrete masses summing to one; source/world/population mismatch refusal; 42.5 versus 47.5; joint-read unavailability; stable displayed IDs on resize/filter/reduced motion; zero shown matches; unclipped tails; correct selected ordinal and score detail; theme updates; keyboard/touch behavior; guide focus/resume/dismiss/replay; stale async results; unavailable snapshots; and repeated mount/dispose without growing WebGL resources.

Benchmark the extracted card on the actual desktop and phone browsers before deciding on a renderer migration: first meaningful graph time, payload/parse cost, selection latency, transition frame time, offscreen activity, and memory after repeated navigation. Current native bundles are **1,113,588–1,213,977 bytes each** uncompressed (18,133,609 bytes for all 16); the DEN–KC advanced signature bundle alone is another 2,133,245 bytes. Load one compact lead projection initially, not the whole week or signature lens. No performance benchmark was performed in this audit.

## Verification performed

The six existing read-only test files `originalUIAlignment`, `scene`, `pathsLedger`, `signature`, `gameExpansion`, and `pathFamilies` passed: **34 tests, 0 failures**.

An additional read-only data inspection verified all **16 current bundle SHA-256 digests**, their identities, and **1,872 threshold fields** whose masses sum to one and give integer counts at N=8,192. It measured the clipping counts, payload sizes, and example reads above. The machine-readable results are in [`explorer-card-audit-evidence.json`](explorer-card-audit-evidence.json).

These checks establish internal data and selection consistency for the inspected assets. They do not verify prediction quality, live news ingestion, a running mechanical read service, or Flutter/WebGL performance. No source-app code, scientific artifacts, live service, or current Flutter UI was changed by this audit.
