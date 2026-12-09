# Quantlay visual system V2

Material 3 supplies the implementation contracts. Quantlay’s identity comes from the type, restrained pigments, generous spacing, and model geometry.

## Authority and rollout

`lib/theme/quantlay_theme.dart` is the only theme factory. It exposes `QuantlayTheme.dark` and `QuantlayTheme.light`. `MaterialApp` owns `ThemeMode.dark`, `light`, and `system`; the Appearance menu updates the existing app and retains page state. Dark is the initial mode. Theme transitions take 200 ms and honor reduced-motion settings. Appearance offers only System, Light and Dark. Retired page-material preferences migrate to the corresponding smooth theme. Static local finish tokens live in `QuantlayTactile`, independent of scientific colors; see [the component handoff](tactile-navigation-matchups.md).

Game is the reference implementation. Open **Game reference** from the development toolbar, or open a game in the games grid. It implements default, selected, and joint reads, path selection and pinning, a path signature, a contextual inspector, and a five-step inline guide. Its 16 deterministic paths are explicitly visual fixtures. They are not forecasts or a new Quantmodel simulation.

**Visual system** opens the review gallery: Game states, four wordmark studies, contextual studies, and component/state samples. Player, Scenario, Market, Team, Research, and Universe are development specimens, not newly shipped product pages. Extending their composition into product destinations waits for Game acceptance. Existing Week content uses the common theme; its separately approved geometric navigation is preserved.

## Theme package

| File | Responsibility |
| --- | --- |
| `quantlay_colors.dart` | Source pigments and full light/dark Material ColorSchemes |
| `quantlay_typography.dart` | TextTheme roles, variable wordmark, classifier, numeric/code styles |
| `quantlay_extensions.dart` | Semantic colors, shape scale, `BuildContext` accessors |
| `quantlay_component_themes.dart` | Material components and WidgetState resolution |
| `quantlay_render_palette.dart` | Immutable theme snapshot for Canvas/SVG renderers |
| `quantlay_theme_mode.dart` | App-controlled light/dark/system selection |
| `quantlay_navigation_colors.dart` | Retained geometric navigation roles and state colors |
| `quantlay_theme.dart` | Composition of the authoritative ThemeData |

`lib/theme.dart` is an export barrel. The former static `Q` palette/style factory is removed.

Use `context.qlScheme` for Material surfaces and text, `context.qlText` for type hierarchy, `context.qlColors` for Quantlay meaning, and `context.qlShapes` for radii. Painters receive `QuantlayRenderPalette.of(context)`; they never define their own palettes.

## Material surfaces

| Role | Dark | Light | Purpose |
| --- | --- | --- | --- |
| surface | #242524 | #EEE8DE | App ground |
| surfaceContainerLowest | #1C1E1D | #F5F0E8 | Deepest/recessed area |
| surfaceContainerLow | #2A2C2C | #E8E1D6 | Quiet contextual region |
| surfaceContainer | #303233 | #E0D7CA | Selected/contextual inspector |
| surfaceContainerHigh | #383B3C | #D8CDBD | Temporary focus, menus, guide, dialog |
| surfaceContainerHighest | #414244 | #CDBFAE | Strongest tonal lift |
| onSurface | #EEE8DE | #242524 | Main product text and brand |
| onSurfaceVariant | #CFC5B8 | #574F45 | Secondary product text |
| outline / outlineVariant | #A89B8C / #54534F | #827567 / #B9AD9E | Focusable boundaries / quiet dividers |

Permanent panes have zero elevation. Menus, sheets, and dialogs use only a small elevation; conventional shadows and automatic surface tint are suppressed. Tonal separation carries the depth.

## Quantlay semantic roles

| Role / conceptual alias | Meaning | Dark foreground | Light foreground |
| --- | --- | --- | --- |
| simulation / ql.current | Current simulation read | #8DB8BE | #365F69 |
| realized / ql.realized | Observed or realized result | #B4B793 | #4C583B |
| market / ql.external | External market/reference | #D59662 | #885033 |
| scenario / ql.scenario | Intervention or what-if | #C28F8A | #80504D |
| neutralGeometry / ql.geometry | Unselected structure | #A89B8C | #6E6153 |
| evidence | Retained supporting context | onSurfaceVariant | onSurfaceVariant |
| attention | Context that needs attention | tertiary | tertiary |

`simulationSoft`, `realizedSoft`, `marketSoft`, `scenarioSoft`, and `neutralGeometrySoft` are backgrounds/decorative structure, not text foregrounds. The lighter mineral in dark mode and deeper pigments in light mode preserve readable contrast.

| Render role | Meaning |
| --- | --- |
| pathDefault | Informative unselected geometry; contrast-adjusted opacity per mode |
| pathSelected | Simulation emphasis |
| pathPinned | Strong ink outline, with simulation core; label and pin icon accompany it |
| pathDimmed | De-emphasized paths outside the current read; decorative at this state |
| teamBodyPrimary / teamBodySecondary | Mineral / forest-related body distinction |
| propagatorSource / propagatorLanding | Source ink / simulation landing |

Contextual temperatures reuse these fields: Game is mineral; Team adds forest; Player brings taupe/rose; Scenario uses rose and its clay-tinted container; Market uses clay/sunset; Research uses mineral and technical metadata. No per-page ThemeData is created.

## Typography and identity

Roboto Flex is the human/product face. `TextTheme` defines display, headline, title, body, and label roles. Normal body copy is 15px; explanatory copy is 17px; compact copy is 13px. Scientific micro-labels use 10px. `QuantlayMono` (bundled IBM Plex Mono) is reserved for identifiers/code-like values; ordinary text remains proportional. Numeric readouts may use tabular figures without changing font families.

The chosen mark is **A / exponent**: title-case `Quantlay` with a small upper-right `SPORTS`. Weight 540, tight optical spacing, and width-axis contrast (88 for `Quant`, 96 for `lay`) preserve the previous controlled distortion. Desktop brand sizes are 104–118px; medium/compact treatments scale to fit. The classifier remains small, letter-spaced, and neutral. The upper-right, vertical, and slash alternatives appear only in the development wordmark gallery.

The fine-line tensor stays static. Its shape comes from Quantmodel’s actual eight-dimensional inertia tensor projected through the retained 2×8 display projection. Six principal sections keep the public mark legible; the developer tensor lab retains all 28 sections and the verified motion excerpt. Theme changes affect drawing pigments, not geometry, tensors, or retained numerical values.

## Components and interaction

The shape scale is 3 / 6 / 8 / 12. Controls normally use 6px; panels/inspectors use 8px. Full pills are reserved for compact filters/statuses. Cards, dialogs, sheets, inputs, tabs, navigation, tooltips, chips, sliders, icons, and all button families are centrally themed.

Filled primary controls use ink on the inverse neutral fill rather than blanket primary-color fills. Secondary actions use quiet outlines/text. Selected filters use the mineral container. WidgetStateProperty resolves disabled, hovered, pressed, selected, and focused states. Press/hover/focus overlays remain subtle and keyboard focus gets explicit edge emphasis. Shared action-link layout is a named component-theme variant.

The user explicitly chose to preserve the concurrently developed geometric navigation: five distinct silhouettes, warm coral/clay selection, and restrained labels. Its own ThemeExtension keeps those approved navigation roles centralized; it does not introduce feature-local color literals. Material ink, WidgetState handling, focus, and accessible destination names remain underneath. A compact bottom bar and large-text Sections fallback retain access to all destinations. The former `Medel` typo is corrected to `Model`.

The guide is an inline Quantlay coach mark with progress, a short explanation, a connector toward its contextual control, Next/Done, and Close. It moves through the read controls, world, pin control, and signature. It uses Material interaction mechanics without a full-screen modal barrier or AlertDialog.

## Style-debt audit

- Product color literals formerly in `Q` are mapped into ColorScheme or semantic extension roles.
- Widget-local font sizing/weight/tracking is replaced by TextTheme or centralized brand/code variants.
- Widget-local button `styleFrom` calls are removed; native components resolve central themes.
- All CustomPainters consume QuantlayRenderPalette, including model geometry, Game paths, signatures, coach connectors, and the development grid.
- Original Figma SVG bytes and bundled font/license assets are retained; rendering tints come from theme roles.
- The pre-Flutter HTML loader mirrors the Carbon/Bone tokens so initialization does not flash the old palette. This is the documented bootstrap boundary outside Flutter’s widget tree.
- No product Dart color literal exceptions remain outside `lib/theme/`.

A test rejects reintroduced feature color literals, raw font size/weight/tracking, legacy `Q` styling, and individual button `styleFrom` calls.

## Verification and golden policy

Text contrast is checked at 4.5:1 across actual product surface pairs. Informative default geometry and keyboard focus target at least 3:1. Disabled controls, although exempt from normal text requirements, retain a 3:1 readability target. Muted/dimmed decorative paths are not used as label colors. Color is accompanied by selected states, checkmarks, labels, pin icons, and explicit read counts.

24 deterministic Flutter goldens cover dark/light Week, default Game, selected read, joint read, pinned path/signature/inspector, Player, Scenario, Market, Universe, Tutorial, and four wordmark studies, plus mobile Week and Game. Fonts, fixtures, dimensions, and reduced motion are fixed. Golden cases containing the tensor require the actual glyph to be present before capture. Context goldens cover review specimens, not nonexistent product screens.

```sh
npm run analyze
npm test
npm run test:browser
npm run build
npm run test:goldens
```

Update baselines only after a deliberate visual review:

```sh
npm run test:goldens:update
```

API references: [ThemeData](https://api.flutter.dev/flutter/material/ThemeData-class.html), [ThemeExtension](https://api.flutter.dev/flutter/material/ThemeExtension-class.html), [WidgetStateProperty](https://api.flutter.dev/flutter/widgets/WidgetStateProperty-class.html).
