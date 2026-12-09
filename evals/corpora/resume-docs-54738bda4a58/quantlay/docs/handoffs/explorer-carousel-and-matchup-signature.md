# Explorer carousel and matchup signature

Implemented 18 September 2026 against the game-explorer carousel handoff. The large Games explorer now has exactly two views: the original path explorer first, then “How this game shapes up.” The upper game switcher, vertical updates feed and 3:8:5 support tracks keep their existing responsibilities.

## Source admission and the scientific boundary

`node scripts/export_matchup_shapes.mjs` reads the existing admitted producer worlds in `state-trace-sports/public/runtime/native_ui_v1/games/`. It verifies each member SHA-256, calls the producer's `admitOriginalUIWorld`, checks the selected explorer world's identity, and verifies the referenced input files. All 16 current games have both directions. The script does not invoke a model, simulation, data provider or new backend.

The public research polygons come from `paths.coupling`, not a public per-team native tensor projection. The producer's `scripts/project_original_ui_worlds.py` deliberately retains these nine-coordinate **issue-time conditioning inputs**, with a separate native settlement output. `src/rails/gameDossiers.js` documents the limitation; per-team native tensor amplitudes are not served here. The page therefore labels the view “Saved matchup inputs · drive-ending composition.” The production descriptor describes differences from the league reference rather than asserting a defensive cause.

- `effH` / `effA`: served normalized offense × opposing-defense × home-field input compositions, with κ = 200 shrinkage. The browser never recomposes them.
- `lg`: the served league drive-ending composition. It is not this team before conditioning, an opponent-neutral counterfactual, or an earlier forecast.
- Class order: touchdown, field goal, missed field goal, punt, turnover, turnover on downs, opponent touchdown, safety, end of half. Research OPP / SAF / END are label abbreviations for the last three; the source renderer abbreviates class strings, not independent tensor axes.
- The source multiplier is `effectiveWeight / max(leagueWeight, 0.0001)`. It is a relative composition lift, not a win probability, expected-points quantity, or strength score.
- Per-coordinate support and uncertainty are not published. κ is a shrinkage setting, not a sample size. Issue time is preserved; a separate input cutoff is unavailable, and the source information-law note is carried verbatim in detail.
- Separate defensive-unit geometry and localized controlled attribution are unavailable. Production has a named defensive context, no miniature invented defense body, and no causal connector. The existing historical Run / Pass study stays available below.

The exported assets are independently digest-bound to the exact explorer forecast digest, world, population, generation, source digest, canonical team direction, issue time, season and week. A mismatch or absent file becomes an explicit unavailable state. Samples cannot enter the production analyst context.

## Geometry and claims

The display retains the producer's fixed ruler from `src/render/deformationRuler.js`:

`r = 4 + 2.6 × tanh(log(max(weight / max(leagueWeight, 0.0001), 0.000001)) / 0.9)`

The same camera, nine-axis order, scale and identity transform are used for both records. The reference uses nine corresponding vertices at radius 4, rather than subtracting a circle from a polygon (which would create false changes even for identical values). Dashed neutral reference, solid teal conditioned signature. The selected angular region clips the actual polygon set differences: clay for contraction, teal for expansion; both treatments have explicit quantity-relative text. Their signs are not offense-good/offense-bad judgments. No area-derived statistics are computed.

The default and at most three choices rank the **absolute percentage-point difference** in the supplied composition weights, ties in source order. Rare-event ratios and dramatic geometric dents do not determine the selection. The reference refinement gives the saved shape a larger centered scene using the same fixed maximum radius across games and directions. Labels sit outside the geometry; all nine named quantities remain in the expandable value list. The selected coordinate has a heavier outline segment and point, its quantity is named immediately below, and at most three two-line selection cards sit beneath a divider. Replay sits beside the persistent line-style legend. The selected quantity, reference and change remain explicit without hovering; cards stack with narrow widths and large type. Interpreted deltas require a compatible reference and verified quantity interpretation. Conditioned-only records retain their served projected body with no delta or replay. An incompatible frame or unverified football interpretation does not receive mechanism labels.

Replay interpolates once for 560 ms and settles at the served conditioned shape; it is labeled in evidence as visual interpolation. It does not apply an opponent, run a simulation, or represent intermediate scientific states. Reduced motion uses the endpoint. Changing direction or leaving the view ends replay at that endpoint.

## Navigation, state and evidence

The carousel uses 270 ms horizontal settling, finite Previous/Next controls, a 1/2 indicator and the neighboring title. Navigation shares the metadata row where space allows, above the editorial heading, and wraps on compact layouts. The navigation surface alone accepts horizontal swipes. It does not wrap, autoplay or capture chart/input arrow keys. Inactive content is offstage, excluded from focus and semantics, and has tickers disabled. Only active content contributes height; the heading does not move with the settling body.

The trajectory subtree stays mounted exactly once. Its existing renderer gets `active: false` on the second view. Filters (including unfinished drafts), selected path, pinned paths, metric/domain and linked distribution stay in their existing controller/widget instances. Game/run changes reset the carousel and invalidate old brief/context. The tour explicitly returns to the path view; changing views pauses an active tour.

“Inspect matchup” uses the existing screen-edge brief, scrim and dismissal behavior. It carries direction, selected quantity, conditioned/reference IDs and all source records. Closing preserves the carousel position and quantity. “Prepare a question” opens the existing chat with structured evidence and an unsent draft; it preserves an existing draft. Explicitly sending the supported signature question returns a saved-evidence explanation, with the same claim limits. Neither preparation nor sending this explanation changes outcome filters or reruns the forecast.

Large panel gaps are 32 px. Explorer padding is 32 px on roomy layouts / 24 px compact. Support-row internal 3:8:5 sizing is unchanged.

## Reference composition and development preview

The development app now opens **Illustrative preview** within the explorer's second view. **Saved inputs** switches back to the verified nine-coordinate comparison. Both children retain their own direction/selection state, but inactive content is excluded from focus, semantics and animation. The release default (`showPreview: false` via `kDebugMode`) exposes only verified saved inputs.

The preview implements the reference's actual two-body composition: a large irregular attack on the left, a smaller olive defense on the right, a curved connector, dashed reference, shaded selected region, Pass rush / Coverage / Run front choices, and a linked football headline. Its hand-drawn Cartesian geometry lives in `matchup_story_preview.dart`; it is not reconstructed from saved input weights, native tensor geometry, sampled trajectories, or a real defensive attribution. Both team directions are explicitly examples. The conditioned illustration stays whole when selecting mechanisms; only the highlight, connector and explanation change. Replay is a single reference-to-example morph. Narrow screens stack the context and keep the full attack visible.

The page displays “Illustrative preview · not a [matchup] forecast” and labels its explanations as examples. There is no conversion from this drawing to `MatchupEvidence`, no analyst submission, no market mutation and no simulation request. The saved-input mode retains the existing source-bound brief and unsent-question handoff. Game/run changes remount the experience with current team names and reset incompatible selections.

The standalone **Matchup shape study** toolbar entry uses the same visual component, with an additional persistent illustrative label. Its first view remains an explicitly fictional trajectory placeholder. The older nine-coordinate fixture is retained for geometry and evidence-boundary tests only.

## Verification

`test/matchup_signature_test.dart` checks all 16 source bindings and the common ruler; corruption/run mismatch rejection; comparison/interpretation fallbacks; brief/analyst identity and unsent context; finite navigation, focus and mounted draft retention; active height; both directions; selection/replay; 320 px layouts with 1.7× text; reduced motion.

`tests/matchup-signature.spec.mjs` exercises the real browser renderer across view changes, preserves selected path/filter/domain and renderer ID, checks inactive-frame suspension and chart gestures, shared brief/draft behavior, unfinished market edits, game-switch invalidation, and the isolated study. Existing market, workspace, walkthrough and support-row suites cover neighboring interactions.

Completed checks: 9 matchup tests, 34 existing workspace/market/walkthrough/support-row tests, 13 renderer/contract checks, and 6 browser scenarios passed. The browser checks include desktop light, 320 px dark, the illustrative study, unfinished edits and game-switch invalidation. Scoped Dart analysis is clean and the release web build succeeds. Full-repository analysis also reports eight existing style advisories in `corner_column.dart` and `lean_room.dart`; those unrelated files were left unchanged.

The screenshot-led layout refinement was checked separately with all nine matchup tests and all four matchup browser scenarios (desktop, 320 px phone, the study, and draft/game identity). The geometry contract and exported records are unchanged.

The reference-composition checks also cover the default development preview, mechanism/direction state, switching between illustrative and verified content, and absence of the preview when development previews are disabled.

Reference composition validation: 12 matchup unit/widget tests passed, all five browser scenarios passed across the final runs, scoped Dart analysis is clean, and the final release web build succeeds. The browser check caught and fixed remeasurement after mechanism changes inside `AlignedWorkspaceRow`; the regression now has a dedicated widget test. Team-direction controls use naturally sized outlined buttons with radio semantics, so full names wrap inside their boundaries at phone widths and large text sizes. The actual LAN preview was also checked and captured at `/tmp/quantlay-actual-reference-layout.png`.
