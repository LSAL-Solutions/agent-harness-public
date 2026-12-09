# Material transition audit

Reference: [Material 3 transition patterns](https://m3.material.io/styles/motion/transitions/transition-patterns) and [applying transitions](https://m3.material.io/styles/motion/transitions/applying-transitions), read 18 September 2026. The current guide has six patterns; the older four-pattern Flutter codelab is not the decision framework.

| Interaction | Material pattern | Implementation |
| --- | --- | --- |
| The week, Games, What if, What happened, The guild | Top level | Outgoing page fades away before the requested destination fades in. No translation, zoom or separate flying masthead. |
| A game/evidence link or Guild article, and Back | Forward/backward | Android-style horizontal slide with fade; iOS horizontal parallax. The entry point determines the pattern, rather than applying the same effect to every route. |
| Explorer pages, Guild categories, Readout/Charts/Paths, player chapters | Lateral | Contents travel horizontally in unison, without fades or parallax. Titles and the explorer's return action travel with their content. Natural heights settle with the transition. |
| Brief and player sheets | Enter/exit beyond bounds | Enter from and return to the right edge. The Android-style transition also expands on the horizontal axis; iOS retains the surface shape. The scrim fades independently. |
| Game conversation | Enter/exit beyond bounds | Same edge pattern, from the bottom. No sheet opacity fade during spatial travel. |
| Compact navigation menu | Enter/exit within bounds | Android-style expansion down from the menu’s top origin; iOS scales in and fades out. |
| Hover, selected shapes, outcome predicates and counts | State changes, not navigation | Keep existing distinct hover/selection feedback and commit exact values. Do not invent a page transition or container transform for a filter. |

A container transform is appropriate when the same persistent container or hero expands into its detailed state. This audit does not turn unrelated pages or transient hover outlines into shared containers. Stable loading placeholders remain in their existing content bounds; no decorative loading delays were added.

## Problems corrected

- Replacing top-level routes used to pop through the previous screen before opening another. A retained destination reader now changes the active page on one fade clock, keeps drafts and scroll positions, and accepts the most recent destination when interrupted.
- The older fade-through included a z-axis scale; main navigation now uses only sequential fades. Detail navigation no longer uses the scaled shared axis.
- The explorer removed its old body immediately and shifted the replacement by 24 px. Both peer views now move together. Inactive views retain state without active focus, semantics, tickers or chart canvases.
- The brief only animated its entrance; closing removed it immediately. Presence now retains its contents until exit completes, and reopening reverses from the current progress.
- Modal briefs previously combined a route fade and a second sheet animation. They now use the route's single animation to drive the sheet.
- Readout and player chapter changes no longer replace content instantly; Guild tabs no longer use a top-level fade-through.

## Accessibility and scope

Reduced motion removes slide, axis expansion, parallax and decorative morphing in these transitions, using brief fades. Queries and counts commit without waiting for animation. The follow-up uses Material’s suggested easing/duration pairs, scaled by purpose: 500 ms emphasized for large page movement, 300 ms for smaller lateral changes, and 400 ms emphasized deceleration / 200 ms acceleration for sheet entry and exit. See the [guideline follow-up](material-guideline-followup.md) for the current tooltip and writing audit.

Closing a brief preserves the applied question and selected tab. Transition-only wrappers never rerun a simulation or change source data. Hidden destination chart surfaces are suspended through the existing visibility boundary.

## Verification

- 93 widget/unit regression tests passed across motion, explorer, adaptation, workspace, Guild, markets, player analysis, What if and navigation. The final menu follow-up passed 20 tests, including Android and iOS entrance/exit behavior.
- Scoped analysis reports no issues; the production web build succeeds.
- Main navigation, lateral explorer views, sheet position, tab retention and Escape dismissal pass in the release browser at 1440 × 1100 and 744 × 1133 with normal motion, and 390 × 844 with reduced motion.
- Both player journeys pass, including conditional analysis, chapter changes, expansion, paths, closing/reopening, compact resize and What-if handoff. Both Guild journeys pass, including tab state, article navigation and device drafts.
- [Receipts and screenshots](evidence/material-motion/receipt.json) record the checked source hashes and viewport evidence. Browser artifacts are under `test-results/browser-5261/` (player), `browser-5262/` (Guild) and `browser-5263/` (transition journeys).

These are Chromium and Flutter checks; they do not establish frame-rate guarantees on physical devices or Safari.
