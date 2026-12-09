# Shared walkthrough and motion audit

Updated 21 September 2026 for the four-step page walkthrough and separate field guide.

## One guide, two lessons

`WalkthroughController` has no simulation, query, probability, or message-submission API. It owns eligible/active/paused/skipped/complete state, ordered capability-derived steps, versioned progress and a context binding. Back, Next, Skip, replay and completion only change guidance. Product changes come from actual controls and explicit actions.

`readTheGame` (home) and `useGameControls` (game) now have exactly four interface steps: full population, question rail, grey context paths, composer. Each target is the real control. The reusable `readRecordedField` lesson has five data steps: whole-game lines, drawn versus counted population, true extremes, individual tail strands, and the final-margin bars. Its copy follows the actual chart orientation and saved bundle counts.

First visits start the page guide once its anchors are ready. A field guide waits for a later browser visit after any page guide. Its memory is shared between home and Games, so learning the chart on one page does not start it again on another. Explicit replay remains available. If preference storage is unavailable, guides stay available on request without auto-repeating. A stale mounted chart cannot overwrite a completed lesson's memory.

Progress is stored at `quantlay.walkthrough.<lesson>.v1`. The existing introduction preference migrates through a small facade. An interrupted active lesson resumes as paused. Changing the game/snapshot pauses guidance; anchor and scroll completions use a generation guard. Product controllers continue to own query revisions and stale-result refusal.

## Real targets and owned surfaces

`WalkthroughAnchor` registers a live widget key and focus scope. `WalkthroughHost` measures the actual rendered bounds relative to its viewport after layout. Its hit-test region has real openings, including a separate opening for the homepage explanation. It never places a full-screen transparent input interceptor over the chart.

The shared market/attack/path brief becomes the owned target while open. Its existing sheet supplies the content; no second inspector is created. The tooltip waits while that sheet supplies its own scrim, then returns to the current step when it closes. Escape closes an owned surface and ends guidance in the same action. During a lesson the checkpoint readout uses its existing inline form, keeping its actions inside the target's accessible scope. Ending guidance leaves an inspected checkpoint inline until the visitor changes it, so completion cannot launch a surprise popup. Selected checkpoint dots have 48-logical-pixel hit areas and equivalent labeled controls.

Explicit close restores focus to the opener. Spotlight mode confines keyboard traversal to the guide, active target and owned focus descendants. A vertical outside user scroll pauses guidance without resetting the query or selected path. Inside scrolling, horizontal carousel movement and programmatic target reveal do not pause it. Outside-scroll pause does not restore focus or jump back to the opener. Opening global navigation pauses the guide first.

The guide now uses an anchored rich tooltip on every screen size. It fits beside, below or above the highlighted control without shrinking the page into a bottom dock. Flutter web semantics no longer disable dimming. A constrained explanation scrolls within its available space, and focus stays with the guide and active control. See the [Material guideline follow-up](material-guideline-followup.md) for the current layout, writing and timing decisions.

## Motion decisions

The app retains its reusable [Material transition patterns](https://m3.material.io/styles/motion/transitions/transition-patterns): the existing coordinated header route, fade-through between destinations, and shared-axis detail navigation. No new animation package or duplicate canvas was added.

- Page and field guides share a 46% scrim, fading in over 160ms. A single 220ms spring interpolates the live target's position, size and corner radii. The guide card begins 60ms later, on the site's own paper tone. Next, Done, Skip and Back remain words; Escape and guide-focused arrow keys work without stealing the chart's own keyboard controls.
- Shared type tokens change only their variable weight and width axes during guidance. The active target strengthens, the surrounding context steps down, and sizes, families and colors remain inherited.
- A field draws once per saved run: each path draws over 900ms, with a 2ms stagger. New questions recolor the existing paths over 180ms without replaying their geometry. Reduced motion renders the complete field immediately. Counts are exact committed values.
- Tooltips use a 400ms hover delay, immediate keyboard focus, an 8px gap and no long-press trigger. They never advance the walkthrough.
- Related updates interrupt from current state. The Three renderer retains scene identity and geometry, then stops drawing when idle.
- `GuidanceAttention` pauses decorative live-feed ticker activity while guidance is active. Feed records can still commit and retain their normal source/freshness and queued-arrival behavior.
- Data and guide state settle immediately under reduced motion; navigation and sheets use brief fades without spatial travel. No lesson step, calculation, popup or chat action waits for an animation to establish truth. See the [Material transition audit](material-transition-audit.md) for the current page, peer and sheet patterns.

## Verification and known platform limits

State/widget tests cover independent progress, capability removal, stale contexts, actual cutout input, explicit Apply, preserved selection, focus restoration and Escape ownership. Browser tests run the real HTML/Three scene under Flutter: custom filter draft/apply, shared D3 brief, overlapping-path pointer menu, labeled quarter detail, historical attack sheet and composer handoff. Recordings are produced for desktop, compact and reduced-motion modes, alongside screenshots and renderer frame/geometry diagnostics.

The audit verifies that the renderer stops while idle and retains geometry rather than rebuilding the population on each guide frame. It is a headless Chromium check, not a claim of measured 120Hz performance on physical hardware. Browser video/trace artifacts live under the configured `test-results/browser-<port>` directory.

A browser check found that the header logo's semantics had merged into a page-sized button, intercepting chart clicks. It now has an explicit semantic container. The resized chart's semantic node is also refreshed when viewport width changes. These boundaries are covered through real browser pointer selection, rather than screenshot-only assertions.

Flutter references checked during implementation: [semantic container boundaries](https://api.flutter.dev/flutter/widgets/Semantics/container.html), [accessible navigation](https://api.flutter.dev/flutter/widgets/MediaQueryData/accessibleNavigation.html), and [Scrollable.ensureVisible](https://api.flutter.dev/flutter/widgets/Scrollable/ensureVisible.html).


## Recorded verification — 18 September 2026

- Full Flutter suite: **266 passing tests**. Final guide/toolbar follow-up: **19 passing widget tests**.
- Renderer, chart, weather and feed contracts: **13 passing tests**.
- Browser suite: **5 passing scenarios** (homepage progress/replay; desktop, compact and reduced-motion controls tours; receipt-bound result review). The final browser input guard passed all four follow-up scenarios: desktop, compact, reduced-motion and completed-game review, including a physical click on a dimmed filter without changing the query.
- Release web build succeeds. Analysis of the changed review, walkthrough, explorer and toolbar files reports no issues. Whole-repository analysis retains eight pre-existing initializing-formal style notices in `corner_column.dart` and `lean_room.dart`.
- Browser recordings: `test-results/browser-5187/`; final input and review verification: `test-results/browser-5193/`. Screenshots: `test-results/walkthrough-*-*.png`, `test-results/review-desktop.png`, and `test-results/review-phone.png`.

The final frame audit recorded unchanged renderer identity and five geometries, with zero additional frames over a settled 550ms observation window in all three modes. This is an idle-work check, not an FPS claim.


The final browser input audit also tests a physical click on a dimmed outcome chip. Flutter web semantics can otherwise dispatch that button action around the painted mask. A web-only capture guard now admits events using the current target/guide bounds, permits owned popup routes, and consumes the outside pointer sequence before dismissing guidance. Outside wheel/touch scrolling pauses instead. It creates no full-screen HTML layer over the chart and removes its listeners on disposal. Fractional pointer coordinates are retained, including Chromium-generated clicks. Numerical frame snapshots are also written to `test-results/walkthrough-*-renderer.json`.

Current cross-page reading and loading behavior: [page communication and loading](page-communication-and-loading.md).
