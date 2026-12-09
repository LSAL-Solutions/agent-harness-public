# Create view — 20 September 2026

The game explorer now uses one solid **Create view** action in place of the dashed combine row. The existing chart, carousel artwork, spacing and typography families remain the basis of the treatment.

## Treatment refinement

The repeated reference is now reflected in the component hierarchy: two aligned inset menu columns come first, the editable sentence sits directly below, and the live count, reading and Preview / Add actions share one desktop row. Search follows the bounded list. Menu selection uses a quiet tone. Following the later background-tone correction, every vertical carousel state derives its fill and contour from a darker shade of its own background; selection, hover and focus differ by shape and keep the normal text ink. The data slice remains a chart measurement. Resting rail rows can use a hairline through the shared carousel surface without changing hover/focus geometry or adding shadows.

All new gaps and padding use the inherited spacing scale. The creation heading uses the common kicker, and the prose uses the shared body role. Menu counts describe each offered question within the current population and slice; the combined live count changes with AND, OR or WITHOUT.

## Interaction

- Combine, Slice, Compare and Ask edit the same sentence: population, question, optional and/or/without question, and period. Menus offer no more than six candidate questions plus search, ranked by change in matching count.
- Counts update against all retained rows before committing. Zero stays visible. Preview highlights the draft without changing the committed question; Add to rail applies it. A sheet preview returns to the chart with Review & add / Cancel preview actions.
- Saved rows support edit, rename, share and remove. Edits preserve row and scroll position. Six custom views are allowed per saved forecast; a seventh requires choosing a replacement.
- A saved view can use one other saved view as its population. Its parent sentence stays visible; deeper nesting is not offered.
- Cmd/Ctrl+K opens the builder. On narrow layouts, the builder uses one scrolling sheet with its live count pinned above the choices.

## Meaning and data

`GameView` is an immutable sentence bound to a `ViewSnapshot`. It compiles into `MarketQuery`; AND, OR and WITHOUT operate on the same retained rows and retain the existing unknown/void/push coverage rules. Parent matching rows form the child denominator. No marginal probabilities are multiplied.

Slices use saved quarter score checkpoints: quarter deltas, first/second half, regulation, final including overtime, or the overtime increment. Final player measurements remain full-game only. Unsupported play-level states are not invented or presented as available slices.

Ask resolves supported exact team, margin, total and named player-stat sentences to the same definitions as the menu. It supports one join and a period suffix, and leaves unsupported prose uncommitted. It is not an unconstrained language-model query service.

Compare adds the selected cohort's typical score path and the saved baseline's typical path without changing the count. A market-line comparison is available only for a supported, exact matching active quote; unavailable quotes are not synthesized. Hovering another rail question uses that question's own comparison state.

Saved views persist locally. Share links encode the sentence, optional parent and snapshot; opening a link loads and validates that exact forecast before applying it. Newer forecasts do not silently replace the shared population.

The older ResearchBuild export remains AND-only: conjunction views export their parent as givens and current clauses as outcomes. OR/WITHOUT views cannot be flattened into a different build; their Add to build action is disabled.

## Verification

Focused unit and widget interaction checks cover exact and/or/without counts, parent denominators, period deltas, legal suggestions, typed sentence equivalence, zero counts, explicit replacement, share-token round trips, preview/add behavior, editing, comparison count invariance, and the narrow sheet flow. Market workspace, workspace and what-if regression checks also passed.

No browser, screenshot, golden, or visual checks were run for this change. The user's existing live server was not restarted. Changes remain local for live review.
