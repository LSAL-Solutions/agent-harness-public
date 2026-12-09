# Games format restoration and mobile density handoff

The local debug site on port 5180 now reuses the production Games composition: fan and attached final-margin density on the left, selection and question rail on the right, existing companion panels below. The live state supplies the plot and rail inside that composition instead of replacing it with a standalone LiveGameCard. Both the archived uniform game and current Week-3 partial source use the same frame. The unified week-state notifier remains the only dev override. No production deployment or source/probability-law change was made.

## Verification

Scoped analyzer: pass. Five new regression checks: pass, covering uniform/partial authorities, desktop/phone state switches, unchanged saved probability scope, retained chart/rail geometry, and question-independent live support. Four existing focused test files produced 14 passes and one failure: the old 390px Create-view test expects a desktop-only control. The identical failure was reproduced against the pre-change explorer in an isolated directory; its source was not changed. Six local-browser checks passed for Week 3 and the supplied 2026_01_DEN_KC reference, including in-play, saved mode, reload persistence, and no separate Game dev menu. Page errors: none.

Evidence: [internal]/quantlay-world-operations/maintenance/20260924-games-format-restore-v1/ . Browser captures are local-current-{saved,live}.png and local-reference-{saved,live}.png. The original production reference is production-reference-top.png.

## New mobile rule and ownership

The operator subsequently assigned the phone change to the mobile/memory work: density inline; full-screen fan only for an explicit time-dependent read, density attached on its right; keep the same question and threshold on close; allocate no display sample, renderer, or hover index until requested. Desktop remains unchanged. The earlier phone-inline layout regression expectations are superseded by this new rule. This handoff does not claim the mobile rule is implemented.

The partial fan is not required for saved probabilities or the final-score density. GameCardRead and PartialCardSummary derive those from eventBounds/finalScoreMass and original weights, independently of display paths. Existing partial summaries do not supply arbitrary player distributions: those require their own authority, not a display-sample estimate.

Integration points:
- lib/features/explorer/game_outcome_projection.dart: _PublishedGameOutcome currently reads sample paths for highlights and domain extension before its responsive branch. _PublishedGamePlot uses CustomPaint and RecordedPathField; it is not a WebGL surface. Move these reads and construction behind explicit fan open. Density can render directly from sealed summary without these objects.
- lib/features/published_week/game_path_delivery.dart: accept() currently fetches and decodes the display file whenever the manifest count is positive (partial branch around lines 143–155; uniform branch later). Merely hiding the fan does not defer this. Keep manifest status/count/digest validation separate from on-demand sample materialization.
- lib/features/live/live_game_mock.dart: in-play dev preview currently chooses its mock state and support from display paths. Avoid invoking this sample-dependent preview until fan open, or supply an independent explicit dev-state fixture. Do not re-enable sample allocation to preserve the preview.
- lib/features/explorer/game_outcome_explorer.dart: full/uniform load() schedules market.load() on arrival. That is a separate eager population path to account for in the mobile memory boundary.
- Keep the ExplorerController question/threshold authority and GamePathActivity interaction/cutover hold outside the full-screen fan. Closing the fan must not reset selection or treat a fetched sample as forecast probability.

No further phone edits are being made by the Games-format task after this handoff.
