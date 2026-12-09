# Inherited spacing

`QuantlaySpacing` is a theme extension shared by the warm and carbon themes.
It defines eight named steps on a 4px base: hair (4), tight (8), snug (12),
base (16), roomy (24), section (40), band (56), and chapter (96).
Change the extension once to change the scale used by descendant layouts.

`QuantlaySpacingScope` sits in the app builder above all destinations. Desktop
windows at least 1000px wide and no taller than 1200px use compact density;
enlarged text retains comfortable spacing. Compact density moves vertical
spacing down one step. Horizontal spacing, typography, chart geometry, and
minimum control targets do not scale down. A local scope can explicitly choose
comfortable, compact, or inherited density.

Use `QColumn`, `QRow`, and `QWrap` to let containers own sibling gaps. Use
`QGap` for standalone spacing. These widgets read the same theme extension;
choose a named step instead of adding a viewport condition or another literal.
For example:

```dart
QColumn(
  gap: QSpace.roomy,
  crossAxisAlignment: CrossAxisAlignment.stretch,
  children: [heading, chart, explanation],
)
```

`Panel` and `WorkspacePanel` inherit shared card padding unless given an
explicit override. Material buttons, chips, and menus receive inherited
padding through the scope while preserving their other theme styles. Adaptive
changes update padding only, so localized text styles keep their inheritance.

The main Week, Games, What if, What happened, and Guild layouts, plus shared
highlights, news, and workspace panels, use these primitives. Specialized
chart coordinates, interaction geometry, and explicit component overrides
remain separate from the spacing scale. Existing page-width limits remain.

The Week sidebar keeps **What to watch** fully visible above **Quantlay’s
view**, including the explanation and score interval. Both section labels use
`FeaturedSectionLabel`, which owns their uppercase casing, font role, weight,
and tracking in one place. It does not collapse
that section to fit a short window. Both columns use natural page scrolling;
content below the initial viewport stays reachable without an inner scroll
pane or a fixed-height clip.

`test/spacing_test.dart` verifies propagation of a theme override, density
changes on resize, unchanged horizontal spacing and text size, preserved
48px buttons, and enlarged-text behavior. Featured-reader tests require the
editorial section to remain visible at every tested viewport.

Validation: the focused spacing, support, featured-reader, question, highlight,
adaptation, What if, Guild, and review checks pass. Changed-source analysis is
clean. Desktop browser checks at 1512×860, 1440×800, and 1280×720 verify the
visible editorial section, hero action, and access to the complete sidebar via
page scrolling. Compact-to-comfortable resize has no runtime errors.

An older explorer-companion tour test still expects the removed copy
“Every line, a possibility.” and fails at that assertion. The current invitation
flow and featured-reader tour checks pass; that legacy test was not rewritten
as part of this spacing change.

## September 21 layout update

Page margins now come from `QuantlaySpacing.pageMargin`: 16 / 24 / 40 at
mobile / tablet / desktop widths. The reading frame caps at 1280; grid column
counts and gutters are named alongside it. Rail, section, hero and sheet inset
specimens have names distinct from sibling gaps. Aspect ratios, plot minima,
fixed table rows and viewport-fit adjustments are valid component geometry;
they are kept in the corresponding layout class, not scattered as gap values.

`QPageMasthead` now owns Game of the week's title, kicker, controls and supporting
line, just as it owns Games and the other reader titles. Home's outer flow and
the results heading use the shared gap scale. The result field has zero inset
and no elevation/shadow; team pigment and still texture remain.

`GameFanLayout` is the single source of the fan/selection/shape/market rectangles
for both the live game and its skeleton. `QChartCard` supplies the same inherited
padding in both states. The scene and fan can each use one of the two available
shimmer slots. Reduced motion and below-fold loading stay still. Regression
checks compare the actual loading and populated card and plot bounds, including
320px and enlarged text. The mobile expansion reveal reserves the actual dock
footprint instead of a copied height.


The Guild's “Ways in” always uses four full-width rows, including within its
three-column desktop section. The shared inset panel, evidence card and surface
column components treat their surface role as an optional override and resolve
the default while building. This keeps default roles valid when an older
retained widget has no override. Both appearances use the same surface theme;
no page-local palette was introduced. Guild layout checks include 320px with
doubled text, and confirm all four rows retain the complete column width.
