# Expressive matchup cards · Version 3

The whole matchup card is the shape. One continuous outer silhouette contains the two touching team fields and a smooth caption; a clear arch, an asymmetric cap or a soft chamfer gives the readable card its identity. There is no shaped panel around each team, no inset media frame and no second selection border. Version 3 makes the content fit that shape at ordinary card widths and hands every rail concern to the carousel handoff.

## One definition

`MatchupContour.readable(family, size, mediaHeight:)` in `lib/widgets/matchup_geometry.dart` is the recipe. The carousel arrives at it through `MatchupGeometry.outline(... openness: 1)`; the card draws it as `MatchupContourBorder` (`lib/widgets/matchup_scene.dart`), which is that same evaluation for the material box. Surface, clip, ink response, selected perimeter, focus cue and the shape-safe layout all use the one evaluated path; `test/matchup_shape_test.dart` asserts the card's path and the rail's endpoint coincide within half a pixel for all three families and both edge glyphs.

| Existing family id | Readable recipe | Starting geometry |
| --- | --- | --- |
| `offsetCap` → arch cap | equal top radii up to 0.5 × width, bounded by the media height; feet ≈ 20 | team identities sit under the crown's widest part |
| `roundOpposite` → asymmetric cap | one top corner 0.32 × width, the opposite lower corner 0.18 × width, others 16 | the team block is inset beside the large corner; every caption line is protected beside the lower one |
| chamfer | opposing cuts of min(0.12 × width, 44), joins softened, others 16 | cuts stay outside labels, marks and the last caption line |

The family assignment is Version 2's, unchanged: `FNV-1a-32(UTF8("2:" + canonicalGameId)) % 2`. The chamfer has a recipe and tests but no assignment; assigning it is a family Version 3. `recipeVersion` is 3. A compact rendition — the phone list row, the review strip tile — is the same recipe at `strength: .45`: every corner and cut shrinks in proportion, the family stays recognisable, and a full-height crown never sits over an 84 px thumbnail's marks. Previews and tests may pass `family:` explicitly; production never does.

## Shape-safe layout

Padding from the rectangle is not enough: a label 24 px from the box can still sit outside a curved corner. Content is placed from the path.

- `MatchupContour.safeRegion(size, y0, y1, clearance:)` gives the tightest horizontal interior over a whole vertical band. Within a corner's reach the inset only shrinks with distance from that corner's horizontal edge — an arc and a straight cut are both monotone there — so the band's top edge against the top corners and its bottom edge against the bottom ones is exact, not a midpoint estimate.
- `MatchupFieldFit.solve` measures each team's identity block at the real text scale (AWAY / HOME and the code; the banner's name and record) and its mark box separately, intersects the safe band with the team's own half and the centre-seam clearance, and lays the identity at the outer edge of what the path leaves with the mark toward the seam. Secondary metadata leaves as whole blocks — the name and record together, then the role label — and the code is never scaled, squeezed or truncated. A mark is whole or not drawn; without a vouched asset the code already names the team, so nothing else is drawn in its place.
- `ShapeSafeCaption` pads the caption from the standard inset outward wherever the lower corners reach into the caption's own band, so the last line clears an expressive corner without wrapping around it.
- `MatchupFieldFit.minReadableWidth` is the fit report a rail can size its readable slots from: the smallest width at which both codes and their roles fit whole for a family, band height, pair and text scale. The card does not resize its parent.

## Composition and hierarchy

Team fields touch at 50 % of the width and are equal before the outer clip; neither the seam nor the shape carries probability, possession or home advantage. The caption keeps the theme typography in this order: matchup title, saved snapshot date or status, one forecast readout with its real denominator, and the reserved selected-state line. No new football or model values enter for a visual change.

Selection adds the perimeter on the outer contour and the reserved label; it does not change the family, the media, the mark scale or the caption position. Hover and press are tones on the surface. Keyboard focus is its own cue on the outer box. Inside a rail the scroll owns the shape; the card runs no competing selection-shape tween anywhere, so there is nothing to reduce for reduced motion.

The featured banner reuses the recipe at its own bounds with `details: true`; at narrow widths and large text the name-and-record block leaves before the code does.

## Material

Fields wear the approved team plaster (`QuantlayTeamPlasters`), the ink chosen per surface, and the still `TactileFinish` grain that modulates the pigment's own lightness. Texture stays inside the team media and never spreads across the caption. See `docs/portola-palette.json`.

## Evidence

`docs/evidence/team-card/`: `matrix-frame-{1,2}x-{before,after}.png` (268 / 320 / 380, every family, long names, a missing mark, selected and unselected, 100 % and 200 % text, the phone row and the featured banner at 900 and 390), `matrix-rail-{1,2}x-before.png` (the carousel's readable item for comparison), `family-assignment-before-recipe-v3.tsv`. Before: identity squeezed to "AWA / D…" at 268 and 200 %, the code drawn twice when a mark was missing, and a different geometry from the rail. After: identity whole at every size, the mark dropped whole instead, one contour on every surface.

Tests: `test/matchup_shape_test.dart` (reproducible assignment, one definition, selection moves nothing, identity / marks / caption inside the path for all families at 268–380 and 200 %, keyboard activation, featured banner alignment), `test/tactile_visual_test.dart`, `test/team_card_matrix_test.dart` (capture only).

## Version history

Version 3 assigns the card to the team-card agent, adds shape-safe content geometry from the evaluated path, strengthens the readable recipes into arch / asymmetric / chamfer, removes the independent selection-shape morph, and moves rail allocation, X/O and scroll morph to the carousel handoff. Version 2 promoted the whole card to the expressive surface and introduced stable families. Version 1 proposed a selected inner-image corner morph.
