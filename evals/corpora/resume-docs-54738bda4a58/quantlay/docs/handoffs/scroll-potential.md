# Inherited scroll potential

`QuantlayScrollBehavior` is installed once on `MaterialApp.router`. New standard
scroll views automatically receive `QScrollField`; pages, nested vertical
panels and horizontal rails select their geometry by component and axis. A
`QScrollPolicy(kind: QScrollKind.sheet, child: ...)` on the shared brief host
gives every player, path, matchup and market sheet the sheet treatment.

`QuantlayScrollTheme` owns the band geometry. Compact pages use the panel-sized
band to preserve laptop chart space. A short rail always retains a 44px control
band. These are shared fit rules. The field has reserved space outside readable
content; it never takes pointer events or focus. Standard scrollbars, touch,
wheel and keyboard scrolling remain. The page clamps at its boundary; only the
field stretches, capped, and settles over 260ms. Reduced motion stays still.

Remaining potential is `(maxScrollExtent - pixels) / scrollRange`, clamped to
zero through one. No overflow produces no mark. The end is a flat field and
terminal node. Nested scrolls cannot overwrite a parent's distance. The painter
has no idle animation or polling.

For a known chapter layout use `QScrollPolicy(expression:
QScrollExpression.nodes, sections: actualSectionKeys, child: ...)` or the
`sections` expression for wavefronts. Counts are drawn only when every supplied
section has a measured position; a lazy or incomplete layout falls back to
remaining distance. Never estimate section count from pixels. PageViews retain
their full page footprint. Fixed clipping views with scrolling disabled also
retain their full height: a band must never create unreachable overflow or
clip a chart axis. Scrollable market rows keep their own measured field. The slate already owns a measured horizontal field
and opts out of the automatic copy. Explicit `QScrollField` wrappers consume
the automatic policy once, so they never produce duplicate bands.

`scroll_policy_test.dart` covers automatic adoption, nested independence,
end-state geometry, measured sections, no false end on a short list and full
page-card sizes. `shared_surface_test.dart` covers direct field measurements.

Automatic fields use clamped scroll physics. Overscroll leaves the page fixed;
only the indicator responds. A custom paginated control may keep its page
physics. The dense Games viewport explicitly includes the inherited page-band
extent in the same budget that already reserves its navigation and dock.
