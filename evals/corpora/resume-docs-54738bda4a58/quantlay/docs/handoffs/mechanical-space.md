# Mechanical field binding

The Field rendering is a connected, deformed grid derived from the exact R3 world used by the game page. Shape, Field, Bars and Numbers all read the same paired native responses. The existing theme supplies every UI colour.

## Source and identity

`export_mechanical_space.py` follows `assets/explorer/index.json` through the original UI binding to its admitted R3 world. It checks the original UI member, world document, population, tensor authority, release acceptance and trace digests. It does not use the older current-release pointer. `mechanical-space-export.json` records the release, traces, paired counts, independent selected-row examples and asset hashes.

The export verifies the full eight-dimensional law before displaying anything:

`M0 a = -K xi + N xi - C v + Omega v + H w + B u + f`

It checks all seven stored force terms, acceleration, the frozen reference response, paired contrast and next xi/v/w states. No model is fitted or rerun. The reference is the native mathematical compensator, not the opposing team or a historical forecast.

## Cohort and display

The bounded slice is native event 4 in every game, all seed blocks, only positive-clock interior rows, split by possession. Binary assets preserve float64 responses and the original global row ordinals. The active question filters those exact ordinals. Boundary/stopped rows are not assigned an invented interior state. The UI reports how many of the matching games have an interior state for the displayed side. Fewer than ten paired states retain exact numeric summaries but do not draw a smoothed field; zero has an explicit empty state.

Shape, Bars and Numbers show the same eight coordinate RMS response sizes. Field projects the same row-level responses through the model's existing fixed 2-by-8 display projection. This is model space, not a measurement of player locations, yards or where a pass rush occurred.

The mesh is a declared display interpolation, not a replacement equation of motion. A Gaussian weighted mean of the paired response differences is evaluated on a 25-by-13 lattice with bandwidth 0.24. Its reference P10-P90 window stays fixed while questions change. A single displayed gain limits displacement to 0.14 of the window and preserves cell orientation; exact numbers remain unscaled. No artificial pressure source or decorative dent is added. The small mark connects the reference centre to its displaced position.

Per-game rows load only when this view opens. Changing rendering uses the loaded rows and retains the same finding. The preference persists between games. Equal-height panels use a minimum height so asynchronous content and the longer Numbers table can remeasure the row.

## Reproduce

From the quantlay repository:

```sh
OPENBLAS_NUM_THREADS=1 [internal]/quantmodel/.v-qm/bin/python scripts/export_mechanical_space.py
node scripts/flutter.mjs test test/mechanical_space_test.dart test/game_spine_test.dart
```

The numerical tests compare selected ordinals, digests and all eight response coordinates against independently exported trace results; they also reject cross-world or altered binary input. Browser checks cover the field and Numbers switch on desktop and phone in both themes.
