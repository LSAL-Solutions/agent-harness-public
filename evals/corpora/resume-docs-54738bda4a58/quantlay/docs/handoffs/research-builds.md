# Research builds and the left sheet

Implemented against the 19 September 2026 handoff in the existing Flutter workspace.

## Presentation

The game dock opens **Builds** with a layers icon and label. Chat and Saved retain their existing functions; Saved also links to the build library. The editor uses the current Material color scheme, typography, controls and a smooth surface, without adding another textured shape.

A 420 px left sheet shares the game workspace when the window is at least 1200 px wide, is not short, and text is not enlarged beyond the available reading space. That leaves at least 732 px after content padding for the game. Smaller windows use a full-screen editor. Draft and scroll state remain mounted across a resize. No device-name checks are used.

The desktop sheet stays open while the game scrolls. Close, the dock toggle, Escape and route Back dismiss it. Opening player/market details or Chat suspends the editor; Ask opens the existing composer with the build name and revision, and closing that conversation returns to Builds. The full-screen editor scopes keyboard traversal; the desktop sheet leaves the page reachable. The left edge uses the existing Material entrance/exit timings and curves, and reduced motion changes the presentation immediately.

Guidance checked against primary sources:

- [Material side sheets](https://github.com/material-components/material-components-android/blob/master/docs/components/SideSheet.md): standard sheets allow simultaneous interaction; coplanar sheets resize the adjacent content and are unsuitable for narrow windows. The document explicitly supports either screen edge.
- [Flutter adaptive design practices](https://docs.flutter.dev/ui/adaptive-responsive/best-practices): available window space, touch targets, input methods and preserved state guide adaptation.
- [Material motion transitions](https://m3.material.io/styles/motion/transitions/transition-patterns): the implementation reuses Quantlay's existing edge-motion tokens rather than adding an independent animation system.

## State and saved research

`ResearchBuildController` owns multiple stable-ID, revisioned builds above the navigator. It supports creation, renaming, duplication, archiving/restoration, exact outcome replacement/removal, outcome/condition roles, evaluation, comparison and revision-checked Undo. Canonically identical events count once; saved quote references remain separate sources.

Definitions and evaluation references are saved through the existing local preference boundary. The UI says **On this device**; there is no claim of cloud sync. Storage failure leaves an in-memory draft and evaluated result intact and offers Retry. Account changes clear private visible state and reject tools bound to another owner. Signing in during guest work preserves the local draft return intent; account data is not copied back into the guest workspace.

The canonical market picker is reused with its own draft controller, so adding or editing build outcomes does not apply filters to the open game. Exact market and player events, including a player event's Given conditions, can be added from their existing analysis surfaces. Historical observations are represented only as supporting evidence, not simulated outcomes.

## Evaluation authority

`BuildEvaluation` orchestrates the existing `MarketResult` evaluator. The evaluator now accepts an explicit cohort of validated row ordinals; its default behavior is unchanged.

For a build with outcomes T and Given conditions G:

1. Establish eligibility for every required measurement across the complete saved population.
2. Evaluate G within that eligible population.
3. Evaluate the intersection of T within the worlds that meet G.
4. Divide the matching count by that conditional cohort size.

With no Given conditions the denominator is the complete eligible population. A zero-size conditional cohort produces an unavailable probability. Missing measurements are not replaced with zeros. Pushes, losses and unknown values remain separate. Every cumulative intersection bar uses the same denominator. A saved result retains its evaluated definitions and revision; edits never relabel old counts as the new result.

The published population adapter admits only exact uniform retained simulations with verified shared row identities. It supplies full score paths and supported player measures. There is no published weighted/calibrated probability or cross-game joint-world adapter. Cross-game builds remain editable and show separate per-forecast results, but no combined probability. No multiplication of marginals, join of player cohort aggregates, or inferred combination price is used.

Build readouts reuse the existing distribution charts and path detail component in an expanded analysis screen, with Readout, Charts and Paths. Two-build comparison requires the same snapshot, source, eligibility and Given definitions; otherwise it withholds the headline difference and overlap. Supported comparisons use actual matching-row intersections.

## Harness seam

`ResearchBuildTools` is the typed host interface for create, duplicate, rename, add/replace/remove, role changes, evaluate, compare and opening matching paths. Its context is captured from the current owner, build ID and expected revision. Mutations share the deterministic UI controller and idempotency receipts. The outcome resolver checks the admitted population before returning a canonical clause. Stale contexts produce conflicts.

The existing Chat can explain the saved build's exact definitions and result. No external model, new simulation endpoint or cross-device storage is connected by this change. Those remain harness integration points; the editor and evaluator work without them.

## Validation

The focused tests use an explicitly illustrative eight-world joint fixture, with only two paths in its display sample. They cover dependence, unconditional and conditional denominators, missing measurements, exact threshold boundaries, pushes, impossible predicate intersections, redundant thresholds, duplicate sources, unsupported players, cross-game scope, revision conflicts, idempotency, Undo, stale asynchronous replies, account isolation and local persistence.

UI checks exercise 390, 834, 1182, 1440 and 1920 px widths and a 932×430 short window, plus resize, outside scrolling, Escape, draft restoration and the existing conversation. Browser evidence is kept in `docs/evidence/builds/`.

The full browser flow passed for creation, naming, canonical event selection, exact evaluation, Charts/Paths, responsive resizing, returning from Chat and local reload persistence. Existing market, motion, workspace and responsive editor checks were also run.

Final focused analysis: no issues. Browser checks passed for the Builds lifecycle and responsive report layout. Mock-report checks confirm that examples remain outside the live feed, scores and prices, and yield to revealed real reports.
