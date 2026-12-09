# Performance conventions

How the app stays cheap per frame. The audit and plan these come from is the
owner's plan file of 2026-09-22 (`~/.claude/plans/lively-dreaming-codd.md`);
the load side is in `loading-performance-audit.md`. `npm run verify:perf`
counts the patterns below and fails when a count rises above
`scripts/perf_conventions_baseline.json`; lower a count on purpose, then
record it with `--update`.

## Build

- A scroll listener never calls `setState` for a tick. It writes geometry to
  a `ValueNotifier` or the render object, and rebuilds only behind a
  changed-value guard on a quantised value (the sticky heading's 12 steps,
  the hero header's half pixels, the pinned section header's whole pixels).
  Reference: `lib/widgets/sticky_header.dart`, `lib/widgets/bounded_hero_header.dart`,
  `_ScrollDerived` and `_RailCard` in `lib/widgets/slate_rail.dart`.
- A builder that follows a listenable passes everything that does not depend
  on it as `child`. Reference: `lib/widgets/masthead.dart`.
- A reading of the population is memoised on its controller and keyed by the
  identities it reads, never rebuilt per build or per drag frame:
  `GameOutcomeData.of`, `MarketLadderReading.of`, `gameMarketRows`,
  `ExplorerController.selectableSet`. A new reading of that kind follows the
  same shape: an `Expando` on the controller, a record key, a short list.
- Nothing sorts, encodes JSON or scans the population inside `build()`.
  Identities that are compared in loops are cached on the object
  (`MarketDefinition.identity`, `MarketClause.identity`, `MarketQuery.contentKey`,
  `MarketCatalog.index`).
- A whole-page gesture takes a `Listener`, never a recognizer that competes
  with every scroller on the page (`lib/widgets/swipe_across.dart`).
- Presentation reads one `MediaQuery` aspect at a time (`sizeOf`, `paddingOf`,
  `viewInsetsOf`, `textScalerOf`), never `MediaQuery.of`.

## Paint

- `shouldRepaint` compares fields. It never returns `true`, and it never
  compares an object that is reallocated per build by identity; give that
  object `==` instead (`QuantlayTactile`).
- `paint()` allocates nothing per element and lays out no text; medians,
  densities and label painters come from the reading or a cache.
- A painter that animates on its own, and each card or block on a scrolling
  page, sits behind a `RepaintBoundary`: block level, never per small widget.
- No `Opacity`, `saveLayer`, `ShaderMask` or `ColorFiltered` under scroll or
  animation where a colour alpha or a clip does the same.
- A crest from a 500² asset says its decode size (`cacheWidth`, `ResizeImage`).

## Time

- A periodic timer is gated: the live feed pauses while the page is hidden
  and announces only real change; an audit stops with the page it runs on.
- A frame is never forced from a scroll listener (`ensureVisualUpdate` is for
  metrics and lifecycle changes).

## Arrival

- A population that lands is staged, never dropped onto a gesture. The
  market controller holds its publish while `hold` is true; the Games page
  sets it on a drag-driven scroll start and clears it on scroll end, and the
  market curve sets it for the length of a threshold drag
  (`MarketFilterController.hold`). Blocks keep their prior state until the
  publish, so an arrival reads as the population arriving, not the page
  stalling.
- A block arrives once, whole (`QArrivalGate`, `lib/features/loading/arrival_gate.dart`).
  Its placeholder keeps the slot, and the page keeps scrolling, until the
  block's owner says its data is complete (`ready`) and the block's layout
  has held still for three frames (at most 900 ms); then the slot takes the
  block's height and the block fades in, in the same box. The block is
  built once, laid out unseen beneath the placeholder while it settles,
  never re-mounted, and never returns to its placeholder: later changes
  land in place. A block complete at first build appears at once. Rows
  landing one by one publish behind the gate, never onto the page.
- A shell is the component it stands in for. A placeholder takes the
  layout of what fills it (`SkeletonLayout`: `prose`, `cards`, `curve`,
  `week`, `strip`, the fan card, the hero, the scene, players, review), in
  the same frame and at the same height, so the arrival changes ink, not
  shape. The Games page's shell is its whole block list (`_GamesShell`).
- Destinations crossfade (`QuantlayDestinationReader`): the arriving section
  fades in over the one leaving, which stays beneath it until the fade
  completes. No frame between pages shows the bare ground.
- The arrival frame computes only what it draws. The recorded population's
  hover index (`RecordedPathPopulation.counts`) is built on the first probe;
  arrival computes the station bounds alone.
- What the arrival frame still does: evaluate the applied market, rebuild
  every block under the page's one merged listener, and re-send the fan's
  state to the web renderer. Splitting the subscription (blocks that read
  the population listen for themselves) is the plan's phase 3 and waits for
  a profile-build number: `scripts/profile_build.sh` builds a measurement
  capsule behind the 40 GB memory floor and `HOST=0.0.0.0 node
  scripts/static_server.mjs <out> 5290` serves it on the LAN with `?perf=1`.

## Measuring

Build with `--dart-define=QUANTLAY_FRAME_READOUT=true` and open the page with
`?perf=1`: a readout at the foot of the page records build, raster and span
percentiles from `SchedulerBinding.addTimingsCallback`, counts the frames over
16.7, 33 and 100 ms, and copies a JSON summary to the clipboard. The boot page
marks `quantlay:first-frame` on the performance timeline. Without the define
nothing is compiled in; without `?perf=1` nothing is drawn.

- Market rows evaluate one sorted column per (species, entity, period) and count each offer by binary search (`game_market_rows.dart`); never evaluate the population once per offer, and index complementary quotes by ladder before removing the margin.
