# Inherited type and action families

The application keeps its existing light/dark palette and bundled faces. `QuantlayTheme.build` installs one `QuantlayTypeTokens` instance and derives Material's `TextTheme` and control themes from it. Product widgets read the same instance through `context.qlType`.

## Type roles

Change a role in `lib/theme/quantlay_type_tokens.dart`, rather than setting font sizes or families at each use site.

| Role | Family | Size / line height | Use |
| --- | --- | --- | --- |
| `displayLarge` | Newsreader | 44 / 1.05 | Page title |
| `displayMedium` | Newsreader | 32 / 1.1 | Editorial section heading |
| `headline` | Newsreader | 24 / 1.15 | Card or matchup title |
| `finding` | Roboto Flex | 18 / 1.35 | Sentence explaining a finding |
| `bodyLarge` | Roboto Flex | 15 / 1.5 | Reading prose |
| `body` | Roboto Flex | 13 / 1.5 | Interface text |
| `caption` | Roboto Flex | 12 / 1.5 | Notes and provenance |
| `label` | Roboto Flex | 13.5 / 1 | Buttons and toggles |
| `kicker` | IBM Plex Mono | 10 / 1.2 | Uppercase eyebrows |
| `dataLarge` | IBM Plex Mono | 44 / 1 | Main count or percentage |
| `data` | IBM Plex Mono | 13 / 1.3 | Counts, units, timestamps |

The mono face's Flutter name is `QuantlayMono`. All roles enable tabular, lining figures. Interface labels stay sans serif. Brand artwork and chart coordinates are independent of the text hierarchy. Team abbreviations may still fit their shared measured identity slot; both sides scale together.

`QSectionLabel`, the compatibility name `FeaturedSectionLabel`, and `Eyebrow` use the same kicker. Consequently **What to watch** and **Quantlay's view** cannot acquire separate typography. `QSectionHeader` places a title and its control in one content-sized row, wrapping when their actual width or text scaling requires it. Explore Quantlay uses it. Quantlay's view is now a read-only percentile summary; its former selector and team toggles have been removed so the hero alone drives its selection.

`QuantlaySupportType` delegates to these same Material roles instead of maintaining a second scale for support panels. Existing Material text consumers inherit the new defaults; remaining specialized chart/identity geometry does not become a typography role.

## Actions and selections

`lib/theme/quantlay_action_tokens.dart` owns the action outlines. `QAction` supplies the shared label, spacing, target size, keyboard behavior, and state colors through `QuantlayComponentThemes.action`.

| Role | Outline | Examples |
| --- | --- | --- |
| Primary | Modest square corners | Explore this game, evaluate |
| Ask | Arch | Ask about this game, result, player, or build |
| Pin | Beveled sides | Pin / unpin path |
| Save | Soft rectangle | Save on this device |
| Dismiss | Circle | Standard icon controls |

Product-specific actions retain words alongside any icon. All actions keep a minimum 48px target. Shapes leave a rectangular safe area for the label, including enlarged/wrapped text. Charts never inherit these shapes. Press feedback changes the primary action's corners; selected filters change shape and fill without changing their label size.

Segmented controls share their padding, type and stadium outline. Choice and filter chips share selected/unselected shapes and state-dependent ink in both appearances. The optional tactile finish clips to the inherited outline.

`QPopulationLabel` pairs an exact visible count with a label whose weight and width come only from `count / total`: weight 200–800, width 78–118. It is used in the hero question menu with the bundle's actual counts. Only the axes settle over 400ms; the number updates immediately. Reduced motion disables that transition. No timer invents simulation progress or changes forecast data.

## Verification

- Inheritance checks override one role and confirm it reaches both section labels, repeated actions, and standard Material buttons.
- Header checks cover a same-line selector and wrapping at enlarged text sizes.
- Action checks ensure labels remain inside the outlines with 200% text and retain full touch targets.
- Existing featured-reader checks retain the hero's bounds, visible What to watch section, and linked chart selection across 12 viewport/text-scale combinations.
- Selected chip ink is checked in both appearances; population labels retain exact counts during transitions.
- The legacy research-build UI suite still looks for a `Builds` text widget outside its current toolbar host. Its missing-target failure was reproduced in an isolated copy of the pre-change files; it is unrelated to these families.

## Score distributions

The same `OutcomeDistribution` supplies the core, tails, and percentile ladder on the week and game pages. The ladder replaces the histogram in a narrow host, with the core and tails available in a labelled disclosure. Wide hosts show all three reads. Its bounds and named score labels come from shared distribution helpers, not page-specific formatting.

P10/P25/P50/P75/P90 describe the exact matching population selected in the hero, with home/away abbreviations beside point margins and `pts` beside totals. An empty selection has an explicit empty state. The core provides the full saved forecast as context, trimming its axis to P5–P95, shading P10–P90, and retaining the question's highlight. Counts, bounds, and discarded-axis tails are always disclosed. Score ties can put more than the nominal percentage inside an interval. These are score percentiles, not uncertainty bounds on a probability.

The shared `dataMedium` role (24 / 1.15, mono) is for counts in question cards. Other text uses the existing finding, label, body, caption, kicker, and data roles. Card padding, gaps, selector shapes, and both appearances come from inherited tokens.

The Win/Spread/Total selector and DEN/KC-style team toggles remain absent from Quantlay’s view. The hero remains the primary question selector; choosing a tail or exact histogram score filters those same paths. See [distribution treatment](distribution-treatment.md) for data and interaction details.

## Shared reader headers and enforcement

`QPageMasthead` carries a mono scope line above the page title, with optional controls to the right or wrapped underneath. What happened uses the selected version A treatment; What if, the Guild, brief readers, notebook and support inherit its padding, surface and adaptive title role. `QPageFrame` supplies their common page edges.

The remaining component-local font sizes, weights and tracking have been removed. Scene contrast weighting lives in `QuantlayTypography.onScene`; its caller still supplies the existing scene ink. Portrait fallback initials fit a shared data role inside the artwork, without changing the portrait card. Chart labels and counts select inherited roles. A source guard rejects future typography overrides outside `lib/theme`, and inheritance checks confirm a token override reaches Guild labels and reader headers as well as Material controls.

Additional roles are `metadata` (10 / 1.3 mono), `dataMedium` (24 / 1.15 mono) and `score` (16 / 1.3 mono). Settlement emphasis changes only the permitted variable axes through the shared `settlement` policy; font size and family remain inherited. No site or scene palette was replaced by reference colors.

The public-register surface family is centralized in `QuantlayRegisterTheme`. Guild, support and What happened share this role without replacing the global site palette or weather scenes. Warm/light and dark variants retain distinct frame/paper/tile steps and tested label contrast.

## Navigation and brand pigments

Navigation labels, selected silhouettes, hover and focus use the register’s clay
accent with warm neutral supporting ink. Dark mode uses the lighter peach and
neutral counterparts. Desktop destinations, the mobile menu, support/sign-in
utilities and the floating Ask dock share these roles. The SVG wordmark keeps
its original teal fan tails alongside neutral letters and a clay origin. A deformed
clay lattice appears only on wordmark hover, curving outside the Q with a soft clearing around the text.
The navigation field carries selection and hover continuously; the wordmark layout bounds and vector letters
are unchanged. The small aperture mark keeps its original teal tail.
