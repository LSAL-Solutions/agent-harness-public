# Matchup rails · X/O edges and expressive tiles · Version 2

> Current product rows: The week and the game page both use `PigmentGameRow`
> and `PigmentGameCard`. `GameSwitcher` only adapts saved bundles to selection;
> `GamesBand` omits the current game and reveals its neighbour. Card layout,
> pigment, labels, finish, motion, and carousel spacing are owned by the shared
> widgets. The desktop band keeps its natural height above the scrolling
> reader; small screens keep it in the page flow. The weighted X/O rail below
> documents the earlier treatment, retained for sample cards and design studies.


The Saved games carousel and the game page's switcher draw one item per game
and let the slot decide how much of it shows: a chunky X or a thick O at the
trailing edge, a compact two-team tile in a middle slot, a readable card in a
wide one. The same game id, the same assigned contour family, the same X or
O, the same material throughout — openness changes what is shown, never
which game it is, and never selects it.

Version 2 retires the universal weight arrays for Saved games in favour of a
composition fitted to the measured rail, seats the edge glyph on the
media/caption boundary with its label on the captions' line, and consumes
the team-card agent's readable recipes and fit report. The game page keeps
its text title; the band beneath the live feed leaves the shown game out.

## What the audit found

- `CarouselView.weightedBuilder` hands every child tight constraints equal to
  its live extent (`_getChildConstraints` → `asBoxConstraints(minExtent:
  extent, maxExtent: extent)`), and those extents interpolate with scroll. A
  child's width is therefore continuous layout geometry, and each item reads
  its own openness from a `LayoutBuilder`. No SDK change was needed.
- The weighted carousel's finite end stops where its last item sits in the
  last slot, plus one edge slot (`extraLayoutOffset` is the sum of the
  trailing sub-maximum weights). With edge slots at the end of the profile,
  the last games could never scroll into a readable slot, and snapping pulls
  a clamped jump back. The rail therefore appends blank trailing
  allotments — as many as the slots after the last open one — so the last
  game can lead into an open slot. They draw nothing, carry no semantics or
  focus, and are not counted (`MatchupRailProfile.trailingSpacersFor`).
- The contour family assignment was already a versioned, salted FNV-1a hash
  (`QuantlayMatchupShapes.variantFor`, Version 2). It is kept exactly.
- The switcher rode a 400-lap ring so the row was never half empty. The ring
  is retired: the slate is finite and every game is reachable exactly once.
- No `quantlay-matchup-card-design.md` exists in this repository. The
  team-card agent working in the same tree owns `matchup_scene.dart`,
  `game_card.dart`, `matchup_row.dart` and their call sites; the shared
  contract is below.

## The card/carousel interface

| the carousel supplies | the card supplies |
| --- | --- |
| slot bounds and the live extent, from the carousel | `MatchupContour.readable(family, size, mediaHeight:, strength:)` — the readable outer-path recipe |
| `openness` 0…1 from the extent (`MatchupRailProfile.opennessFor`) | `MatchupContour.insetAt` / `safeRegion(size, y0, y1)` — the interior kept clear of the corners |
| stable `gameKey`, family (`matchupFamilyFor`), glyph (`glyphFor`), `selected`, focus | `MatchupFieldFit.minReadableWidth(context, family:, mediaHeight:, away:, home:)` — the smallest width at which both codes and roles fit whole |
| the X/O geometry, the intermediate path and the single morph (`MatchupGeometry.outline`) | the same evaluation at openness 1 for every card surface (`MatchupContourBorder`) |
| one activation callback per tap | — |

One evaluated path drives the surface, the clip and the selection perimeter.
The rail asks the card's fit once per band height and text scale for the
slate's widest pair of codes in each assigned family, and raises its floors
to it (`_GamesSectionState.minReadableFor`). Neither side crops identity,
squeezes type or enlarges a slot beyond the agreed range to fix a fit.

## One item, one variable

`MatchupRail` wraps `CarouselView.weightedBuilder` and turns each slot's
measured allotment into a presentation progress for its item:

    extent   = the item's width inside its slot (the gap lives in the slot)
    openness = 1 at ≥ readableExtent · 0 at ≤ edgeExtent
               through the compact anchor .55 at compactExtent, when there is one

Two readable slots of different widths are both readable; a token stays a
token however wide the window is; travelling between two edge slots keeps
openness 0. Reduced motion — Android's disable-animations through the media
query, iOS's reduce-motion from the platform (`railStill`) — keeps the
settled geometry: openness snaps to 1 above .78, to .55 above .28, else 0.

## Fitting the Saved games rail

`MatchupRailProfile.savedGames(width, textScale:, minReadable:)` fits the
actual rail after page gutters:

- Rail classes by width: wide ≥ 1100 (glyph 128, gap 12), medium ≥ 600
  (glyph 100, gap 12), narrow (glyph 64, gap 8). An edge slot is its glyph
  plus 8 px of clearance a side.
- Readable cards prefer 300–380 with a floor of 290 to admit one more
  neighbour and an ordinary cap of 400; beside an edge on a narrow rail the
  floor is 240. Floors scale with text (to 1.4×) and never fall below the
  card's reported minimum.
- Composition: readable neighbours at the preferred extent with one edge, or
  two edges on a rail that holds three or more neighbours; residual room
  within the cap goes to the cards; room beyond it seats a compact identity
  (136–180) before the edge; a narrow rail keeps one readable card beside an
  edge while the card can be read, then gives the whole rail to one card.
  The trailing remainder is whitespace after the last slot, whose glyph
  keeps to the start of its allotment.
- Weights are the slot extents plus gaps, rounded, so the carousel
  reproduces the fit; a short slate takes only its own room
  (`railWidthFor`), never wider cards.

Measured compositions are in the table below and in
`docs/evidence/matchup-rail/extents.json`.

## Geometry

Every contour is star-shaped about its own centre, so each can be written as
a radius at each of 96 fixed angles. Morphing blends those radii while the
centre moves from the glyph's square to the card's box — the same as
blending the two points on each shared ray — which stays star-shaped
throughout: no self-intersection, no inside-out frame, at any openness.

- **X**: a filled 12-vertex surface, not a letter. Its four recesses travel
  to their side midpoints over `smoothstep(0, .45)`, leaving a broad convex
  octagon. Joins are rounded by two passes of radial smoothing.
- **O**: a ring whose hole (.52 of the bound) closes over the same travel,
  drawn even-odd so the hole is genuinely empty — and still tappable,
  because the whole rectangle is the target.
- **Frame and contour**: the frame grows from the glyph's square to the
  whole slot over `smoothstep(.10, .55)` while the radii become the family's
  readable contour. By the compact anchor the tile is complete; from there
  only the slot widens and only the content changes.
- **Families** (`MatchupContourFamily`): arch cap, asymmetric cap, soft
  chamfer, from the card agent's recipes. Version 2's assignment maps offset
  cap → arch, opposite corners → asymmetric; the chamfer is ready for a
  versioned assignment.

## What shows when

| openness | outline | content |
| --- | --- | --- |
| 0 | X or O | the two-line label — `ARI` then `at LAC` — under the glyph; in Saved games the glyph's bottom sits on the media boundary and the label opens on the captions' own line |
| 0 → .45 | recesses open, hole closes | the label fades .35 → .50 |
| .10 → .55 | frame grows to the slot, contour becomes the family's | codes on their own fields fade in .45 → .60, marks with them when their room is there |
| .55 | compact tile | two pigments, codes at the outer edges, marks toward the seam |
| > .8 | | AWAY / HOME roles |
| .75 → .95 | | the readable caption, laid at a fixed `captionWidth` so it never rewraps while the shape travels |

Fit gates override the ramps: the code column is placed from the card's
safe region and scales down before it spills, a mark needs at least 24 px
beside the code, a caption needs the box to be taller than the band by 24.
Half a mark or half a word is never shown. Selection is one perimeter on the
outer contour that answers in 160 ms and changes nothing else; hover and
press add a 2.5% / 5% on-surface tone; keyboard focus draws its ring inside
the item.

## Stable assignment

- Family: `stableHash('2:' + id) % 2` — Version 2, unchanged, served.
- Glyph: `stableHash('glyph:1:' + id) >> 16` then `% 2`.

The glyph reads the hash's upper half on purpose. The low bit of an FNV-1a
hash is the parity of the input's odd bytes — multiplying by an odd prime
never changes it — so a low-bit glyph would have moved in lockstep with the
low-bit family whatever salt each carried. The first cut did exactly that and
the assignment test caught it. `recipeVersion` is 3.

## Profiles

| rail | width | composition | glyph | gap |
| --- | --- | --- | --- | --- |
| Saved games | any | fitted (see above and the measured table) | 128 / 100 / 64 | 12 / 12 / 8 |
| switcher (standalone, lead readable) | ≥ 1300 | 3 2 2 2 2 2 1 units | 44 | 12 |
| switcher | 900–1300 | 3 2 2 2 1 | 44 | 12 |
| switcher | 600–900 | 3 2 1 | 44 | 8 |
| switcher | < 600 | 4 1 | 40 | 8 |
| game page band | ≥ 1300 | 2 2 2 2 2 2 2 1 (all compact) | 44 | 12 |
| game page band | 900–1300 | 2 2 2 2 2 1 | 44 | 12 |
| game page band | 600–900 | 2 2 2 1 | 44 | 8 |
| game page band | < 600 | 2 2 1 | 40 | 8 |

A slate shorter than the profile keeps the profile's grammar: the leading
weights, never a reserved empty token slot or a repeated game.

## The game page

The title stays text (`Denver at Kansas City`), by ruling. The band beneath
the live feed is the other games: `GamesBand` leaves the shown game out, runs
the switcher with `leadReadable: false` (no other game has a claim to a
readable lead, so every tile is the same compact size) and opens on the game
that follows the current one in the week — or the one before it when the
current game is last — so the neighbourhood stays put when a game is
switched. An open conversation dims the band with the page, in the same
wash. The standalone `GameSwitcher` keeps the readable lead the brief
specifies.

The game tools are a Material 3 floating toolbar: three icon buttons (48 in
a 64 container, growing with text scale), names in tooltips and in the
accessibility tree, the open tool a selected toggle, elevation 3, on the
product's leaning container. Compact widths keep their labelled row of
actions in the reading flow.

## Selection isolation and activation

Browsing — drag, arrows, snapping, the re-seat on a new selection — never
selects. Activation is one `GestureDetector` over the whole rectangle
(`HitTestBehavior.opaque`, keyed `game-<id>` / `switch-<id>`), so the O's
hole and the X's recesses belong to the same target, and one tap calls the
existing callback once (`GamesSection.onOpen`, `GameSwitcher.onSelect`). If
the rail stays on screen, the activated game is brought to a readable slot
(280 ms ease-out; a jump under reduced motion). Paging clamps at the last
index that can lead, so the rail never rests between snap points.

## Material

The two pigments and their still `TactileFinish` are anchored at the top-left
of the slot and never scaled: the token reveals the same material the card
shows. Marks follow the field they sit on (`dark:` chosen by the finish's
ink, not by home or away); a team without a vouched mark is its code alone.

## SDK API used

`CarouselView.weightedBuilder(flexWeights:, itemSnapping: true, enableSplash:
false, itemClipBehavior: Clip.none, padding: EdgeInsets.zero,
backgroundColor: Colors.transparent, elevation: 0, shape:
RoundedRectangleBorder(), controller:, onIndexChanged:)`;
`CarouselController(initialItem:)`; `CarouselController.animateToItem(index,
duration:, curve:)` and `jumpTo` under reduced motion (the SDK asserts on a
zero duration). Flutter 3.47. Slot extents are read with a `LayoutBuilder`
inside each item.

## Files

- `lib/widgets/matchup_geometry.dart` — families, contours, corner insets
  and safe regions (shared with the card agent), the radial morph.
- `lib/widgets/matchup_rail.dart` — `railStill`, profiles and fitting,
  `MatchupRail`, `MatchupRailItem`, mark fitting.
- `lib/theme/quantlay_matchup_shapes.dart` — `MatchupEdgeGlyph`, `glyphFor`,
  versions.
- `lib/widgets/games.dart` — the Saved games rail, its fit request, pager and
  header.
- `lib/features/explorer/game_switcher.dart` — the finite switcher and the
  band.
- `lib/features/explorer/explorer_page.dart` — the band's place and dim; the
  text title.
- `lib/features/workspace/game_chat_sheet.dart`,
  `lib/theme/quantlay_component_themes.dart` — the floating toolbar.
- `lib/dev/matchup_rail_preview.dart` — the fixture (dev bar → Matchup rail
  fixture): both glyphs at five opennesses, a long title, an unvouched mark,
  two near pigments, a selection that starts off screen.

## Evidence

`docs/evidence/matchup-rail/`, rendered by the Flutter test renderer at
device pixel ratio 1 (viewport sizes are logical; the rail width is the
section's, after its 24 px gutters):

- `contours-dark.png` — three families × two glyphs × five opennesses as
  silhouettes.
- `ladder-{x,o}-{dark,light}.png` — one item at openness 0, .25, .5, .75, 1
  at the widths those imply on a 1232 rail; `frames/` and `morph-{x,o}.gif`
  — the same item at 21 steps, opening from the edge (rendered frames, not a
  live capture).
- `saved-{1848,1280,1024,390,320,844x390}-{dark,light}.png` (1848 gives a
  1800 rail), `saved-rail-{599,600,1099,1100}-dark.png` either side of each
  class, `saved-{320,390}-dark-200pct.png`.
- `band-{1440,844,390}-dark.png`, `band-1440-light.png`,
  `band-844-last-dark.png` (the last game shown: the band opens on the one
  before it).
- `page-1280x800-{dark,light}.png`, `page-390x844-dark.png`,
  `page-844x390-dark.png` (short window).
- `fixture-1280-dark.png`; `extents.json` (measured slots per render);
  `geometry-cost.txt`.

Tests: `test/matchup_rail_test.dart` (assignment stability and independence,
openness from extents, fitting across widths and text, no self-intersection
at any openness, the O's hole, the X's arms, three distinct recipes, settled
tokens, one activation per tap with no overlapping targets, browsing selects
nothing and the last game reads, one- and two-game slates, 320 px at 200%
text, boundary seating and caption-line alignment), `test/games_test.dart`,
`test/game_switcher_test.dart` (including the band leaving the shown game
out), `test/adaptation_test.dart`.

## Measured extents

| render | viewport | rail | media | glyph | fitted extents | measured slots (width @ openness) |
| --- | --- | --- | --- | --- | --- | --- |
| saved-1848-dark | 1848×560 | 1800 | 176 | 128 | 360 360 360 360 144 144 | 360@1.00 360@1.00 360@1.00 360@1.00 144@0.00 144@0.00 |
| saved-1280-dark | 1280×560 | 1232 | 176 | 128 | 295 295 295 144 144 | 295@1.00 295@1.00 295@1.00 144@0.00 144@0.00 |
| saved-1024-dark | 1024×560 | 976 | 160 | 100 | 400 400 116 | 400@1.00 400@1.00 116@0.00 |
| saved-390-dark | 390×560 | 342 | 140 | 64 | 246 80 | 246@1.00 80@0.00 |
| saved-320-dark | 320×560 | 272 | 140 | 64 | 264 | 264@1.00 |
| saved-844x390-dark | 844×390 | 796 | 160 | 100 | 322 322 116 | 322@1.00 322@1.00 116@0.00 |
| saved-rail-599-dark | 647×560 | 599 | 140 | 64 | 400 80 | 400@1.00 80@0.00 |
| saved-rail-600-dark | 648×560 | 600 | 160 | 100 | 400 116 | 400@1.00 116@0.00 |
| saved-rail-1099-dark | 1147×560 | 1099 | 160 | 100 | 312 312 312 116 | 312@1.00 312@1.00 312@1.00 116@0.00 |
| saved-rail-1100-dark | 1148×560 | 1100 | 176 | 128 | 303 303 303 144 | 303@1.00 303@1.00 303@1.00 144@0.00 |
| saved-320-dark-200pct | 320×760 @2× | 288 | 140 | 64 | 280 | 280@1.00 |
| saved-390-dark-200pct | 390×760 @2× | 358 | 140 | 64 | 350 | 350@1.00 |

## Limitations

- The end of the rail relies on blank trailing allotments inside the stock
  weighted carousel; a bounded layout adapter would remove them but was not
  needed for the contract.
- No on-device or browser scroll profile: the geometry costs 41.7 µs per outline on the host VM and nothing else runs per frame
  (material and marks are cached, no decoding, no rebuild of the analysis),
  but a device profile has not been recorded.
- The motion evidence is rendered frames assembled into a GIF, not a
  recording of a live gesture.
- The chamfer family has a recipe and tests but no assignment; assigning it
  means a family Version 3 and every game's contour may change.
- The token's label can lose its second word in a one-unit slot at 200%
  text; the accessible name is complete.
- Tiles narrower than about 150 px carry codes without marks.
- The floating toolbar is the one raised surface on a page of flat chrome.
