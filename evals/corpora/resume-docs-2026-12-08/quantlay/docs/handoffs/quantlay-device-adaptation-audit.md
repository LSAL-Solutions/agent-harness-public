# Quantlay — device adaptation: implementation and observed audit

Audit date: 19 September 2026 UTC (18 September in the workspace's New York time zone). Implements the device-adaptation handoff, Version 2, plus the request for restrained asymmetric editorial layout. This is a runtime and source audit of the existing application, not device certification.

## Result and scope

The existing Quantlay shell now responds to both available width and height. Compact and short windows retain the same game, forecast, exact query and conditioned player views; they present fewer simultaneous controls and charts. Deep market, player, path and attack reading uses the shared brief in a full-screen route when space is constrained. The draft picker and chat retain their existing state owners. Back/Close and Escape dismiss transient content explicitly.

The layout adds small editorial steps without changing palette, type, texture, chart units or data. The homepage game section steps inward 32 px; its supporting highlights have a 40 px trailing inset. Desktop games use two continuous 3:2 reading columns. Below 1,100 px of available content width, games use one reading column in both orientations; Market & model follows the explorer directly. The attack follows the explorer and Players follows market/model without waiting for a taller neighboring panel. Updates follows the wider analysis column. The original smaller forecast and follow-up cards use the narrower column, sharing a top edge when they fit side by side and stacking otherwise. Empty feeds retain these separate cards and show labeled sample stories in the game workspace. The wide game columns and support row have no artificial vertical offsets. Review supporting copy starts 24 px below its chart. Guild keeps its existing 8:4 and 5:7 compositions and 52/56 px offsets. These steps disappear when width, height or enlarged text makes them impractical. Tables, chart axes and controls retain their internal alignment.

## Actual target and source inventory

- Repository: `[internal]/quantlay`. No Git commit exists in this worktree; the review receipt records file SHA-256 values instead of inventing a commit identifier. Existing concurrent work was retained.
- SDK: Flutter 3.47.4, Dart 3.13.3; framework `9584c6713b324636289d067944a46fd6b49df14b`. Existing SDK and dependencies retained.
- Shipped project target: Flutter **web**. `web/` and its manifest exist. There are no iOS, Android, macOS, Windows or Linux runner projects in this checkout. Pure Flutter chart fallbacks are present; that does not establish a shipped native application.
- Runtime evidence: Linux headless Chromium **153.0.8010.12**, Playwright 1.63.0. Release bundles were built into isolated `build/browser-test-*` directories. Touch-capable browser contexts are not represented as real phones.
- Source fixture: saved DEN–KC, week 1 of 2026, issued 1 September 2026 at 15:09 UTC. Exact aggregates use 8,192 retained games; the stable trajectory drawing uses 512. No simulation was rerun, no source dataset was edited, and no historical conditioned view was reconstructed from marginal joins.
- Baseline: running DDC preview at port 5180. After captures: isolated release builds. This comparison establishes layout, not a before/after performance benchmark across build modes.
- Missing data are deliberate evidence states: browser tests abort the weather request and retain the actual unavailable feed/final-score states. They do not substitute illustrative scores or sportsbook prices. A separate support-layout browser test injects two explicitly labeled illustrative reports into an isolated build; it does not change the production feed.

The source audit inspected `LayoutBuilder`, `MediaQuery`, safe/keyboard insets, `kIsWeb`, conditional platform-view imports, `PopScope`, `LocalHistoryEntry`, fixed dimensions, carousels, gesture handlers and lazy-render ownership. The changes extend existing components rather than introducing a second shell or platform-specific feature implementation.

## Component adoption and ownership

| Existing owner | Presentation extension | State retained in |
| --- | --- | --- |
| `QuantlayHeader`, `QuantlayPage`, shared navigation | One useful toolbar; 56 px in short/keyboard contexts, 72 px otherwise. The feed is hidden on mobile and in short/keyboard windows; the introductory masthead yields in short windows. Developer controls opt in with `?dev=1` in debug only. | Existing page, imprint preference and navigation owners |
| `layout/adaptation.dart` | Shared presentation facts and minimum-width split policy; keyboard editing stays separate from short-window classification. No OS-based feature gates. | No domain state in this policy |
| `ExplorerPage`, `GamesBand`, `CompactGameActions` | Builds / Chat / Saved stay pinned in a full-width bottom bar below 1200 px or in compact/short layouts, using desktop clay colors. Game selection and guidance remain in the page; paths are followed by market/model, players and concise support. | `ExplorerController`, `MarketController`, selected/pinned ordinal and snapshot key |
| `AlignedWorkspaceRow`, `AnalysisPair`, `EditorialInset`, `GuildColumns` | Unequal tracks with aligned tops; continuous natural-height game columns remove blank inter-row space. Compact content retains one reading flow. | Existing feature controllers; offsets are presentation only |
| `GameBriefSheet`, `GameBriefController` | Same market/player/path/attack content promoted to full screen; safe edges and keyboard applied once; compact background scrolling cannot dismiss it. Roomy market behavior remains. | Shared brief mode, tab, player conditions, selected bin, reading/return state |
| `MarketFilterControls`, `MarketPicker` | Full-screen compact editor; cancel preserves the unapplied draft; explicit Apply opens the shared readout. | Existing `MarketController` draft/applied query |
| `GameChatSheet`, `AnalystPanel` | Full-screen compact conversation with a reachable composer and no ineffective height handle. Closing Chat restores the pinned game tools bar; inline Ask / More actions remain available in the conversation. | Existing analyst, composer, history and chat scroll controller |
| `TrajectoryView`, `VisibleChart` | Readable sparse checkpoint labels, named controls, Expand chart; unmount offscreen/covered canvases and reconstruct from the same state. | `ExplorerController` and `TrajectorySpec` |
| `MarketChartSurface` | Existing web renderer lazily mounted inside its bounded surface; exact result and Flutter chart alternatives retained. | Existing `MarketChartSpec`, selected result/bin |
| `GamesSection`, `GameUpdateCarousel` | Games have a compact finite preview. Updates show one manual lead at all widths, with explicit expansion into the page scroller; incoming reports preserve the lead by ID. | Existing game choice and report ID |
| `AttackMatchupPanel` | Compact Run / Pass choice with one chart and readout; existing side-by-side comparison when readable. | Existing side, lane and depth selections |
| `ReviewPage`, `ReviewRange` | One dominant range/actual chart, compact resolved-event disclosure, semantic page heading; actual marker and source unchanged. | Existing review, metric, receipt and final observation |
| `WhatIfPage`, `ResultResponse` | Conversation first, one expanded result and one selected chart on compact screens; older result summaries remain reopenable. | `WhatIfController`, original result controllers, draft, world/query IDs |
| `GuildFrame`, `GuildPage` | Shared compact shell, concise entry and participation disclosure; existing editorial asymmetry in roomy views. | `GuildController`, drafts, category and reading position |
| `AccountForm`, `account_flow.dart` | Same form/state, full-screen compact surface and scrollable keyboard-aware body; normal adaptive progress/confirmation controls. | Existing `AccountController`, provider and return intent |
| `QuantlayComponentThemes` | Shared 48 px button minimum; explicit minimum on the More trigger. | No state change |

The web trajectory bridge is Three.js/WebGL (`renderer/explorer.js`), reached through the existing transparent `HtmlElementView` and a Flutter tap recognizer. Market charts use the existing JS chart bridge with Flutter semantics and painter fallback. No new D3/native bridge or UI dependency was installed. Ordinary chart drag gestures are not registered: a swipe remains the surrounding page's gesture.

## Observed defects and corrections

The separate [observed log](evidence/adaptation/observed-log.md) records reproduction, severity and evidence classification.

1. In short landscape, the old toolbar/feed, fixed matchup rail and floating dock left very little useful chart space. The 844×390 and 568×320 baseline captures reproduce it. The short header is now 57 px including its rule, the rail moves to a named menu, and compact actions scroll with content.
2. Compact game and update previews used vertical carousels inside a vertical page. Compact variants now show a lead/finite preview and an explicit growing list.
3. Opening a compact market editor exposed a real PageStorage type collision: an unkeyed expansion tile read a scroll offset as its open/closed bool. The editor scroll key no longer shares that storage namespace.
4. The first target-size audit found the More trigger at 47 px high. Its explicit 48 px minimum now passes. Compact header/actions pass Flutter's labeled-target and text-contrast guidelines.
5. An explicit heading semantics wrapper was missing on What happened. The release navigation journey now finds that destination as a heading.
6. Desktop explorer rows waited for the tallest neighboring card, leaving a large blank area below the chart and below Players. Independent columns now maintain a 32 px gap to the next panel at 1182×1026, 1440×1100 and 2560×1440. The lower default order is context → follow-ups → updates, increasing in width; adjacent tops align.

## Validation and acceptance matrix

Statuses distinguish automation from hardware validation. “Pass” below means the stated fixture/runtime only.

| Scenario | Status | Evidence and boundary |
| --- | --- | --- |
| All 13 requested viewport fixtures | Pass — widgets and release browser | [Browser matrix](evidence/adaptation/browser-matrix.json); no captured runtime errors or accidental document-width overflow. Same query, snapshot, path, pin and checkpoint retained in widget matrix. |
| 320×568 / 568×320 | Pass — layout fixtures | Portrait keeps a single reading flow; short window removes repeated chrome. [Portrait](evidence/adaptation/after-game-320x568.png), [landscape](evidence/adaptation/after-game-568x320.png). |
| 360×800 / 800×360, 390×844 / 844×390, 430×932 / 932×430 | Pass — layout fixtures | [390 portrait](evidence/adaptation/after-game-390x844.png), [844 landscape](evidence/adaptation/after-game-844x390.png); remaining captures listed in the matrix. |
| 768×1024, 1024×768, 600×800, 540×900, 1280×800 | Pass — layout fixtures | Same application and domain state; local split minimum and short-height gate. [Desktop](evidence/adaptation/after-game-1280x800.png). |
| Alternate line → matching path → checkpoint → rotate → return | Pass — release browser | Custom total over 47.5, 2,398 / 8,192, Path 0000 DEN 54–10 KC; draft close/reopen, full-screen readout and checkpoint identity asserted. |
| Player → conditions → Markets/Matchup/History → resize → analyst/What if | Pass — existing release browser and widget journeys | Published trailing view remains 31 completions / 46 targets; exact retained population and tab/return context preserved. No user-data run. |
| What if draft → resize/keyboard; saved result restore | Pass — draft/layout/controller fixtures | [Portrait](evidence/adaptation/after-what-if-390x844.png), [landscape](evidence/adaptation/after-what-if-844x390.png). Real harness run/background completion: **not available**, unchanged from the feature contract. |
| 1182×1026 and wide desktop gaps | Pass — exact widget geometry and release browser | 32 px between each panel and its predecessor, within the analysis columns; Updates keeps the wider column’s edges, while the smaller support cards keep the narrower column’s edges. [Responsive flow](evidence/adaptation/after-column-flow-1182x1026.png), [wide desktop](evidence/adaptation/after-updates-2560x1440.png). The browser fixture also opens the taller Kansas City win market card. |
| Mobile header updates removed | Pass — release and live DDC | Latest updates group absent at 390×844; no empty feed slot. [Live preview](evidence/adaptation/dev-game-390x844.png). |
| New updates while reading | Pass — deterministic widget feed | A new source-valid report does not replace the selected lead or change the saved forecast. Compact list uses the page scroll. External publisher/open-tab return is not a real-device claim. |
| Outlying actual → switch total/margin | Pass — sourced-shape widget fixture | Explicit test-only 85–10 final, 390 px / 200% text: both actuals above P90, domain extends past actual, marker label stays within the chart. Production awaiting-final state separately captured. |
| Contribution signed out / return / cancel | Pass — existing account/Guild provider fixtures | Same object/version/category and saved draft; no implied contribution submission. Real production authentication not exercised by this audit. |
| Donation signed out | Pass — public unavailable state | Existing funding page remains reachable without an account gate; no checkout because donations are not open. |
| Light/dark, reduced motion, 200% type, keyboard and safe edges | Pass — targeted widget fixtures | 320/390 width and 844×390 with enlarged text; 24 px side and 20 px bottom safe-area fixture; 240/300 px keyboard. Flutter checks do not emulate a physical notch or browser chrome. |
| 48 px, labels, contrast | Pass — compact header/action scope | Flutter `androidTapTargetGuideline`, `labeledTapTargetGuideline`, `textContrastGuideline`. This is not an all-screen contrast or screen-reader certification. |
| Back / Escape / full-screen outside scroll | Pass — Flutter route events and release interaction | Draft/tab retained; compact market remains open on outside wheel input. Browser Back closes the expanded chart before leaving the game. Native predictive/edge Back and browser process restoration remain unverified. |
| Safari, iOS/Android hardware, PWA installed mode, native screen readers | Not tested | No hardware or native runner available. VoiceOver/TalkBack, address-bar changes, keyboard variants and real refresh/GPU timing still require device testing. |

Validation totals: 115 distinct widget checks across the regression and final layout runs, six browser journeys, a clean scoped analysis and a passing production build. Automated commands and final results are recorded with the [review receipt](evidence/adaptation/receipt.json). The selected regression suite covers the shared components changed here. Existing widget map-tile HTTP 400 messages come from Flutter's test HTTP client and are not fixture data inputs. Full-repository analysis includes unrelated concurrent-file findings; the scoped changed-file analysis is reported separately.

## Before and after

| View | Before | After |
| --- | --- | --- |
| Game, 390×844 | [DDC baseline](evidence/adaptation/before-game-390x844.png) | [Release](evidence/adaptation/after-game-390x844.png) |
| Game, 844×390 | [DDC baseline](evidence/adaptation/before-game-844x390.png) | [Release](evidence/adaptation/after-game-844x390.png) |
| Game, 568×320 | [DDC baseline](evidence/adaptation/before-game-568x320.png) | [Release](evidence/adaptation/after-game-568x320.png) |
| The week, 390×844 | [DDC baseline](evidence/adaptation/before-week-390x844.png) | [Release](evidence/adaptation/after-week-390x844.png) |
| The week, 844×390 | [DDC baseline](evidence/adaptation/before-week-844x390.png) | [Release](evidence/adaptation/after-week-844x390.png) |

[Guild portrait](evidence/adaptation/after-guild-390x844.png), [Guild landscape](evidence/adaptation/after-guild-844x390.png), [What happened awaiting final](evidence/adaptation/after-review-390x844.png), [focused path](evidence/adaptation/after-path-390x844.png), [expanded landscape chart](evidence/adaptation/after-expanded-chart-844x390.png).

## Performance measurement

The [budget](evidence/adaptation/performance-budget.md) was written before the measurement run. Offscreen charts release their live platform surface; reopening restores the current specification. Exact aggregates remain independent of the 512 drawn paths. The visibility gate watches both the surrounding horizontal explorer carousel and the vertical page; the final browser scroll check verifies zero remaining trajectory surfaces after reaching Players. Idle evidence is in [chart runtime](evidence/adaptation/chart-runtime.json). See [measured release findings](evidence/adaptation/performance-findings.md) and [touch / browser-Back / disposal evidence](evidence/adaptation/chart-input-and-lifecycle.json).

The 100 ms input-to-paint target is not yet consistently met; the receipt and findings record the measured misses and long tasks. These are headless release-web measurements. They do not provide native frame/raster timings, physical-device allocation totals or Safari/Android GPU performance. Retaining the existing paint cap is a deliberate decision until representative device profiling supplies evidence for changing it.

## Reference decisions

- [Flutter adaptive best practices](https://docs.flutter.dev/ui/adaptive-responsive/best-practices): extend components around available space and preserve their state; applied to the existing explorer, brief and conversation owners.
- [Flutter SafeArea and MediaQuery](https://docs.flutter.dev/ui/adaptive-responsive/safearea-mediaquery): distinguish safe areas, keyboard insets and local constraints; applied once at the appropriate shell/detail boundary.
- [Android window size classes](https://developer.android.com/develop/ui/compose/layouts/adaptive/use-window-size-classes): width and height are independent context. Quantlay's 760/540/680 thresholds are product fit decisions, not copied Android mandates.
- [Flutter PopScope](https://api.flutter.dev/flutter/widgets/PopScope-class.html): preserve existing route Back semantics and explicit transient dismissal; no blanket browser-history trap.
- [Flutter adaptive controls](https://docs.flutter.dev/ui/adaptive-responsive/general): existing adaptive progress and simple confirmation controls are used where supported by the pinned SDK. The brand shell and chart behavior remain shared.
- [Material side sheets](https://m3.material.io/components/side-sheets/overview) and [bottom sheets](https://m3.material.io/components/bottom-sheets/overview): references for detail/picker behavior, not permission for a new shell. The Material pages expose a JavaScript shell to text browsing; no numerical breakpoint claim is attributed to them.

## Tablet spacing refinement

The iPad mini width study removes the intermediate `AnalysisPair` from the game page. At 744×1133, 1133×744, 768×1024 and 1024×768, Market & model spans the same width as the explorer and follows it by 24 px. It no longer leaves a tall empty track alongside either explorer view. Existing query, selected path, pin and forecast identity remain in their existing controllers during rotation.

Weather and the venue stay together as context. They use equally wide square frames with their existing different outlines. At narrower panel widths or enlarged text they stack with matching dimensions. The map fills its frame and retains a one-tile edge buffer so resizing has neighboring tiles ready. This does not introduce a new map, source, weather reading or simulation input.

Validation: 33 adaptation, workspace and venue widget checks; scoped analysis of the changed files; production web build. Browser evidence uses a clearly labeled weather fixture only in the test browser and real venue tiles. This is a Chromium viewport check, not a physical iPad/Safari certification. See [tablet layout measurements](evidence/adaptation/tablet-layout.json) and [portrait weather/map](evidence/adaptation/tablet-conditions-744x1133.png).

## Running preview

The live DDC preview initially continued showing the old layout because Flutter rejected a hot reload after const widget fields changed. A fresh development compile on the same port and feed endpoint resolved it. The [live smoke check](evidence/adaptation/dev-smoke.json) confirms the 390×844 header has no updates strip. No source data, endpoint or saved fixture was replaced.
