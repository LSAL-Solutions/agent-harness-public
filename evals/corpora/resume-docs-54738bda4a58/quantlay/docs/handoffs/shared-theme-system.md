# Shared theme and reference treatments

The product consumes one public design system from `lib/design_system.dart`. The reference boards supply layout, hierarchy and interaction mechanics; the existing Quantlay palette and bundled faces supply appearance. `QuantlayColors` is unchanged. Guild frame/paper/rule colours are now shared surface roles rather than a second page-local palette.

This is a Flutter design-system library inside the application, not a separate package with copied dependencies. Both `QuantlayTheme.light` and `.dark` install its extensions. Standard Material controls inherit the same type, surface, focus and selection rules.

## Surface ownership

| Role | Use | Geometry |
| --- | --- | --- |
| Ground | Page title, tabs, introductory prose and related columns | Transparent, no border, no radius |
| Band | A section spanning its allotted grid width | The card radius, Guild frame tone |
| Sheet | An independent reader or card | The card radius (`QuantlaySurfaces.cardRadius`, 18px), shared paper tone |
| Well | Data or evidence recessed within a reader | 12px radius, one darker surface step |

`QSurface` paints without clipping data. Every card surface (sheet or band), the cards that paint their own Material (compact cards, section rows, heroes, explore and week results cards) and the scene headers read the theme's shadow shell, `QuantlaySurfaces.shell`/`shellBlur`/`shellLift` through `shadowOf(role)`. The shell is off (transparent) by ruling: cards keep their curved edges and carry no shadow; a tint on the token turns the soft outer edge on everywhere at once, never on the ground or a recessed well. `QSurfaceScope` turns a nested sheet into a well automatically. `QInsetPanel` defaults to a band with a paper inset and also accepts an explicit role. `QSurfaceColumns` places related instruments on a single band with responsive columns; the child instruments own no competing wrapper. The material theme uses the same ladder for cards, dialogs, inputs, menus and controls.

- Page mastheads sit on the page ground, with the existing inherited padding.
- Model instruments share column bands; their small fact tables are recessed wells.
- What if has one workspace band, a recessed baseline and one group for input explanations.
- Player dossier evidence is recessed inside the continuous player sheet.
- Account has an independent identity/navigation sheet, selected content and the preferences panel. Sign in is one independent sheet with two benefit columns.
- The Guild's ways-in columns no longer each claim a separate identical surface.
- Primary buttons use strong ink and inverse text; tonal peers use the well. Hover/focus edges, text selection and the secondary tab rule use clay. Dark switches have a visible quiet thumb when off. Data-population selection retains the site's existing light/dark chart treatment.

## Coverage of the ten reference boards

The attachment order is preserved below. Source boards also exist under `docs/treatments/` with descriptive filenames.

| Board | Shared implementation | Where it appears and what it means |
| --- | --- | --- |
| 1. Expression / drawing vocabulary | `QuantlayRenderPalette`, recorded path/distribution renderers, `NavigationField`, `QDistanceField`, mechanical views and threshold ladder | Game/Week show actual saved paths from a common start; Review marks an actual result only with a valid saved link. Navigation deforms from the actual selected/hovered destination. Run distance comes from the published interval and next time. Home/away use the same construction. Market gaps share one axis with a matching quote; missing quotes do not create a comparison. Mechanics projects retained measurements; discrete thresholds count actual integer outcomes. |
| 2. Scroll potential | `QScrollField`, `QScrollFieldPainter`, `QScrollChapters` | Model, Account and utility reading surfaces use measured sag. Guild registers its six real sections for counted arcs. The shared slate paints a horizontal fan from its actual offset and extent. At the actual end, the field resolves to a clay node. A node-rail variant accepts the same real section anchors; it is available for readers needing explicit chapter position, not added alongside another indicator. |
| 3. Typography | `QuantlayTypeTokens`, `QTypeRole`, `QProse` | Newsreader editorial, existing Roboto Flex interface, bundled IBM Plex Mono data. The shared 44/32/24/18/15/13/12/13.5/10 scale, line heights, tabular figures and variable-axis functions remain inherited. No extra family from the reference is installed. Prose can use the shared approximate 68-character cap. |
| 4. Spacing | `QuantlaySpacing`, `QSpace`, `QPageFormat`, `QColumn`, `QRow`, `QWrap` | Four-pixel base; 4/8/12/16/24/40/56/96 steps, shared card/control insets, page edges and gutters. Compact mode steps down vertical space only. Buttons retain at least 44px targets. Columns stack instead of shrinking type. |
| 5. Colour layering | `QuantlaySurfaces`, `QuantlayChartTheme`, `QuantlayRenderPalette`, `QuantlayRegisterTheme`, scene palettes | Existing carbon/bone/taupe and clay/teal roles in both appearances. Ground, section and evidence are distinct. Weather remains in the scene, team colours in identity, population in teal, actual/state in clay, and reference paths in neutral ink. No spec hex palette replaces the site. |
| 5a. Expression | `QuantlayExpression`, `QExpression`, `QExpressionMotion`, `QStepsCurve`, `context.qlExpression` | The drawn vocabulary's nine figures as one theme token. Components ask for the motion of the expression they are showing (`motionOf(context, QExpression.gap)` for a count beside a price, `QExpression.steps` for a dragged threshold) instead of choosing durations or curves; reduced motion returns the same shape with no time. Installed once in both themes, inherited everywhere. |
| 5b. Collapse | `QuantlayCollapse`, `QCollapseLayout`, `context.qlCollapse`, `QStickyHeader`, `QuantlayWorkspaceTheme.stickyHeaders` | One strip, three steps, one material. A titled `WorkspacePanel` pins its heading beneath the viewport's top while the card is in view and lets it go with the card's trailing edge, as the Games scene header does. As it pins the heading collapses by the theme's mechanics (rest 84, instrument 48, scene fade 120–200px of scroll), controls compact with it, type and ink never change, and the flow keeps the resting height so the body never jumps. A card heading stands at the token's extent for its point in the collapse: it begins at `headingStart` (phase two, two thirds of the way from rest 84 to instrument 48, so about 60 tall) and finishes at the instrument on scroll; `headerStart` overrides it per heading. Compact cards seat their headings through the same primitive (`QCompactCard`); a heading nested inside another pinned heading's body keeps the flow, and a heading on the page ground pins on the page background. Compact section rows keep their own pinned row headers. |
| 6. Carousel | `QuantlayCarouselTheme`, `QCarouselSurface`, existing hero/center/uncontained/multi-aspect layouts | The same interaction treatment applies vertically and horizontally. Radius is clamped from extent; hover/focus adds the clay edge within the slot. Selection changes corner/fill; no hover scaling, shadow or neighbour movement. 44px targets, 16px peek, 96px label threshold and one 180ms spring are shared. |
| 7. Shape budget | `QuantlaySurfaceShapes`, `QSurface`, existing chart safe areas and carousel geometry | Shape belongs to the container, identity or navigation. The plotted region stays rectangular and unclipped; grids/utility pages use ordinary bands and sheets instead of introducing a new expressive silhouette per card. Do not combine the optional scroll variants or add decorative science artwork. |
| 8. Hero arrival | `QuantlayArrival`, `QArrivalReveal`, `FeaturedWeatherPlayer`, `GameReaderScene` | The complete neutral card and crest wells exist at final geometry immediately. One 2.6s clock drives overlapping sky, identity, stage, drift, loop and seam tracks. Identity rises at most 4px; stage paints stagger 60ms. Entry waits for the scene to be in view and stable, runs once per saved scene in the visit, and settles on interaction. Grid entries run at half duration without loop ramping. Reduced motion uses a 200ms fade with no geometric rise or seam/loop ramp. Missing optional artwork settles the card rather than stranding its arrival. |
| 9. Slab stack / surface hierarchy | `QuantlaySurfaces`, `QSurfaceScope`, `QSurfaceColumns`, `QInsetPanel`, `EvidenceCard` | Ground → band → independent sheet → inset well. Headings no longer look like cards, nested evidence cannot become another raised sheet, related instruments share a band, and repeated rows use hairlines. Pages choose role rather than overriding colour/radius. |
| 10. Current Guild shading | `QuantlayRegisterTheme` now derives its frame/paper/rule from `QuantlaySurfaces` | The existing Guild is the pigment baseline, including the strong major statistic and honest missing values. Account, Model, What if, Review and the player sheet use that ladder in their own layouts. Dark mode uses the site's existing warm surface steps, not the reference's near-black palette. |

### Drawing and scroll boundaries

The nine drawing forms are vocabulary for an existing quantity, not a set of illustrations to place on every page. Saved outcomes and their full denominators remain the authority. A line's weight does not invent confidence; a comparison requires two compatible reads. No arbitrary atoms, orbit loops, blur, glow, or scientific words are added as decoration.

`QDistanceField` requires a finite remaining distance and known positive total. It draws nothing when the schedule interval is absent. Its five arcs divide a continuous scale; they do not stand for five runs. The forecast clock still states the exact published time and countdown. Inactive destinations pause its periodic UI updates.

Counted scroll variants instead take real `GlobalKey` section anchors. Their starts are measured through the scroll viewport after layout. Guild arcs represent the sections still beyond the visible fold. A node rail has one node per registered section and opens the spacing at the current chapter. Without mounted anchors, it falls back to the uncounted measured field. Normal scrolling, keyboard behavior and scrollbars remain intact. The field owns no gestures or timer. Overscroll stretches only the field, is capped, and releases over 260ms; reduced motion disables that stretch.

## Using the library

```dart
import 'package:quantlay/design_system.dart';

QSurface(
  role: QSurfaceRole.sheet,
  padding: context.qlSpacing.cardPadding,
  child: QColumn(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text('What this shows', style: context.qlType.headline),
      const QProse('Explain the evidence in ordinary words.'),
      // This becomes a recessed well inside the outer sheet.
      QSurface(role: QSurfaceRole.sheet, child: evidence),
    ],
  ),
);
```

Use `QSurfaceColumns` for related instruments and `QInsetPanel` for a labelled section. Use `QuantlayComponentThemes.tonal(context)` with a standard `FilledButton.tonal`; use `QAction` where a product action has a defined shape role. Secondary navigation uses `SectionTabs`, not a competing pill system. Add a shared role only when the existing scale cannot express the function; do not add a page-local colour or font-size workaround.

### One card format

Ruling of 23 September: every card across the site shares one format, on every page and every size. The compact This week cards are the reference. Mechanism, all in the theme:

- `QuantlaySurfaces.cardRadius` (18px) is the only card corner. `radius(role)` returns it for a band and a sheet alike (rank carries tone, not shape); the ground is flat and a well keeps its 12px inset corner. `QCompact.radius` reads the same constant.
- Every card site that carried its own radius (`qlShapes.md`, `qlShapes.lg`, a literal 12 or 20) now reads the token: Explore cards, the week results cards, chart cards, loading surfaces, the price comparison, the compact fan panel, the market picker and carousel leaves, the What if draft box, the composer, the checkpoint detail, the featured slot and the scene tops of the hero and the Games scene header.
- A pinned heading wears its card's top corners at rest (`QCollapseLayout.pinned` is false) and squares off once it holds beneath the chrome, so a `QSurface` card, which never clips its child, keeps the format without clipping its charts. The sticky header rebuilds once when the pin flips, never per pixel.
- Controls, chat bubbles, coach bubbles, focus rings, the navigation and the asymmetric rail cards keep their own shapes: they are not cards.

### The settled week leads on every size

Ruling of 23 September, from the board "The page, settled · 1440": when the week is settled (or its featured game has been played), the desktop This week page leads with the week, not the played game, through the site's own surfaces (`lib/widgets/week_settled_layout.dart`, hosted by `WeekResultsAccordion.settled` so it reads the loaded settlements):

- **Masthead.** The week's eyebrow ("Week 1 · 2026 · All final"), the recap's finding as the page title ("Eight of the sixteen finals landed inside the middle half of what we saved."), the next-week line at the end of the row. The block carries it in every state, so the page has a title while the saved week loads.
- **Results card** (the shared card sheet): "Week results" kicker in clay, the tag as an outlined pill, the story written from the counts, the week's share as one bar (middle half, toward the edge, outside nine in ten, the rest), the counts beneath it, the settlement worth opening, the seal line. Never a tile that reads zero of zero: the count tiles are compact's.
- **The finals as spines** grouped by kickoff slot: groups share the row, spines share their group, the tick is where the final sat in its saved games, the furthest-out final's tick in clay. Surprises-first is a sort the reader asks for (the segmented control at the row's end), never the default.
- **The rail, flat:** "Where the week landed" with the finding and one axis (a tick per final, P10/P50/P90 named once, the furthest-out marked in clay and named beneath), a hairline, the claims block with "Make a claim for week N →", a hairline, then the disclosure rows "See the core & tails" and "Source details" with inline chevrons.
- **Identity stays put.** Crests, portraits and the games bar are unchanged; the spines carry no team marks.

The compact form is unchanged; it was the reference for leading with the week. The shell reads the catalog on every size (the week's state comes from the catalog and the scores, and the dev override only applies once the catalog is known) and starts the saved-week load after the first frame when the settled block leads desktop.

### The hero cards take the theme's ladder

Ruling of 23 September: the Games page's hero cards are laid in the theme's own steps, ground → band → well, so the shading and the colour layering read on the page. The chart card (`QChartCard`) around the whole explorer stays the paper (the sheet). Inside it the two hero cards are the band step, one down from the page ground: the fan's plot frame takes the band as its tone (`QPlotFrame(tone: chart.frame)`), so the paths sit on the hero card itself, and the selection card is a `QSurface(role: band)` with its evidence recessed into a well one step further. The shape's dome and the market keep their places. Putting the band on the card around everything made one slab with white insets; the step belongs to the hero cards alone. A card tone within a step of the ground (the `surfaceContainer` shade behind the compact bar graph) does not read as a card on desktop; the band does.

### The Games scene header pins for the whole page

Ruling of 23 September: on desktop the scene header's section is the whole game, not the chart block. It compacts on the way in with the same ramp as before and stays pinned beneath the title bar until the page's content ends, where it leaves with the section as the theme's headers do. The blocks beneath keep their repaint boundaries inside the section.

### The live state, mocked (development only)

From the board "Support is a second axis, and it moves both ways" (23 September), which replaces "Two questions, so two counts". The read and its card live in `lib/features/live/live_game_read.dart` (`LiveGameRead`, `LiveSupport`, `LiveGameCard`).

- **Connected to the feed.** While the feed says the game is on (`LiveFeedRepository.scoreIsLive`: phase live, feed current, score fresh), the Games page's chart gives way to the live card built from the feed's own score (`LiveGameRead.fromScore`). The game's checkpoints are the cumulative score through each completed period from ESPN's linescores; the state conditioned on is the last completed one (none in the first quarter, the half at "Halftime" or any Q3 clock, and so on); the tick sits at the period and clock parsed from the status line ("Q3 · 6:14"); the card's last line names the source and the observation time. Before kickoff and once final, the standard chart returns (the settled treatment already covers a final game), so the solid tick at the whistle is not drawn yet. Sample feeds (preview) never drive it.
- **One development state across the site.** The existing "Dev · Week" menu drives both the week and game readers through `weekStateOverride`. "In play" builds the existing Q3 06:14 preview from a saved path; ahead, next week up and settled restore their existing non-live treatments; "live" follows the real schedule/feed. `liveGameReadForState` in `lib/features/live/live_game_mock.dart` applies the same choice to both pages and their loading shells. The former separate "Dev · Game" controls and stored game override are retired. Kickoff and rare-state read fixtures remain test helpers, not independent selected states. This supersedes the earlier separate week/game preview controls and remains inert in release.

- **Saved settles, live informs, support qualifies.** Saved · at kickoff is the retained count and what settlement scores against. Live · from this state is the weighted share of the paths that survive the game's last completed checkpoint. Its word says what the support is doing: "the same question, so the same answer", "weighted share of what survives", "limited support", "limited support · refilling". There is no card-level floor: the read always shows.
- **Three figures, not one count.** Candidate (the pool considered), compatible (the paths with any weight) and effective (the weight they carry) as three bars; the effective figure is the one a reader is owed. Support moves both ways: a refill or a reservoir switch raises it, drawn in clay with an arrow and the language of arrival, never of revision.
- **Every broadening step is visible.** The ladder is exact, cell (within 3), kernel (a neighbour's weight falls with distance; below a twentieth it is not counted), degraded (the tail reservoir, the quarter of the bank on the state's side, with a wider kernel). The first rung whose effective support reaches 5 % of its pool answers, and the lit chip names it: teal for exact and cell, clay for kernel and degraded.
- **Weight is opacity, not membership.** Every path is drawn at the opacity of its weight, in fifths; a path out of reach is a ghost; the density bars at the fan's end are weighted the same way. The game itself is ink to the clock with a hollow clay tick, hollow while the game is still deciding.
- **Mock, and says so.** The game is one saved path followed to the clock: at kickoff one that meets the claim, in the third quarter the first state above the middle of the bank where the kernel has to count, in the rare state the top of the tail. Support reads from the 512 shown paths and the card's last line says it is a mock. The copy for a live exact or cell match is the mock's own, since the board gives none. Not mocked yet: the per-read support status on the question list (LIVE, EFFECTIVE, PASS / LOW SUPPORT / WITHDRAWN) and the solid tick at the whistle; they wait for the live feed.

### The fan ends at regulation; overtime is a short stretch

Ruling of 23 September: the Games fan gave the stretch after Q3 almost twice a quarter's room because it carried two checkpoints there, the end of regulation and the overtime final, and every path ran to the last one with a flat tail. Now `trajectoryStations` (Dart) and `FAN_XS` (the web renderer) lay four equal quarters to the end of regulation at about 90 % of the width, then a short overtime stretch to the edge. A game that ended in regulation stops there: its last point repeats the regulation point in both renderers, so nothing is drawn past it; only an overtime path continues. The lane hit-tester takes the chart's stations (`RecordedPathLane(stations:)`), so hovers stay aligned; the recorded field on What happened keeps its own table. The axis reads Q1, HALF, Q3, FINAL at regulation, and a small OT mark appears only when a shown path went to overtime.

### The week strip says where it is through the rail

Ruling of 23 September: the week results strip on a wide page carries no scrollbar. The shared scroll field runs beneath it (sag for what remains, flat at the end, the site's `QScrollFieldPainter`), and the slot rail beneath that marks the slots the strip's viewport overlaps in clay (`WeekResultSlots(window:)`), so the timeline is the position. Compact keeps its own rail behaviour.

### Card headings pin beneath a pinned scene

Ruling of 23 September: a card heading inside a section whose scene header pins (the Games page, the Game of the week hero) pins beneath the pinned strip, not under it: `BoundedHeroHeader` lays a `QPinInset` of the chrome plus the strip's pinned extent over its section. The Games page's selection card seats its kicker row as a `QPinnedHeading`, so it holds until scrolled past like every other card heading.

### The Games page, rebalanced: remove the card, not the count

From the board "Giving the list its weight" (23 September), on the wide page:

- **The selection is one line** at the top of the rail: the name (the hover label while hovering), its count running to where it lands (the gap expression), "of 8,192", and the overflow dots. The card is gone; "Create a view · ⌘K" lives in the overflow menu. Narrow desktop keeps the card; compact is unchanged.
- **The list runs the rail's full height**, starting immediately under the selection line, the same height as the fan: chart and list side by side, neither subordinate. The rail is at least 380px wide so the table keeps its columns.
- **The shape is the fan's right-hand end, turned** (`_ShapeEndPainter`): the final margins of every saved game as bars on the fan's own margin axis, the selection's inside them, the claim's line carried across, labelled THE SHAPE on the axis row. The separate shape block leaves the wide page.
- **The conditioned column is the heavy one**: IF IT HOLDS in teal and strong, the ALL column quiet beside it. The header word is QUESTION, and the footer reads "38 questions · Quantlay counts · no verified prices".
- **The scroll affordance must be true**: the list wears the shared node rail (`QScrollField(expression: nodes, offsets:)`, one node per question at its row offset, so every node is real even for rows not yet built); the dark run is what is on screen, the lit node is the row driving the chart and holds its place when its row scrolls away; the native scroll stays underneath. One affordance per edge: the node rail, not the sag.

The shared scroll field gained `offsets` (counted sections for a lazy list), `lit`/`litInk` (the row driving the page), and `QScrollChapters.before` (the on-screen run). Without a lit node it keeps its earlier reading, filled to the current chapter.

### A tap on the games strip lands

Ruling of 23 September: a tap on the interior games strip (the team bar on every inner page, compact and desktop) is not a jump. The strip slides to the chosen game at the pace of the "Where it landed" expression (`QExpression.landed`, the theme's settle motion), and the selection mark moves to that game only once the slide has settled. The rail keeps the mark on the previous game while the landing is under way (`shownSelectedId` / `landing` in `lib/widgets/slate_rail.dart`); a newer tap supersedes the landing in flight; reduced motion lands at once. Components read the expression theme for the motion; the term never appears in the interface.

### Flat on purpose, but not undifferentiated

Restraint costs nothing until two unlike things end up identical; then the fix is a second shape, never a second weight. Rulings from the rail beside the What to watch headline (2026-09-22):

- **Different quantity, different shape.** A range (total points) keeps the box plot. A set of positions (margin percentiles) is one axis with a tick per percentile: `ScorePercentileLadder` in `lib/features/explorer/outcome_distribution.dart`. Same grey is fine; the same silhouette for two quantities is not.
- **A constant length is not a bar.** If only the tick moves, the track is decoration claiming to be data. Collapse it to one axis and put the ticks on it.
- **The selection reaches the rail.** Whatever chip is lit is marked on the axis in the site's clay (`QuantlaySurfaces.focus`) with the label "Your claim"; the caption says where the threshold sits in the middle 80%.
- **Say the axis once.** One caption names the unit ("LAC points ahead at the final"); values on the axis carry only the sign and the number.
- **Structure follows importance.** Disclosure rows are the least important content in a rail: one hairline above the group, nothing below, and the chevron follows the title (`QExpansionTile(inlineControl: true)`) so the row reads as a line rather than a bar.

### The scene strip shows the mark alone; the win bar wears the team fields

Rulings of 23 September:

- **The strip and the Games reader band are crest-only, three across.** Below the conditions floor (`WeatherSceneLayout.markOnly`), and on the Games page's reader band at every height, the identity row drops the team code and keeps the crest at the strip size, now the resting mark's 28 (`stripCrest`). A scrolling scene never shrinks its mark on the way there: mid-collapse the crest holds at the larger of the card and strip sizes, while the slate cards keep their 24. The crest carries the team's name for assistive readers. The row is laid three across (`_ThreeAcross`): the crests at the edges, the venue and kickoff on the band's own centre line (in the middle of the room left only when the symmetric band is under 200px), and the conditions control packed at the end beside the help and the home crest.
- **The hero's win bar carries identity.** "Saved win chances" fills each span with its team card's field (`GameCardPigment.forCode(...).field`); the tie seam stays in the ground (`QWinChanceTrack(sides: true)`). The default track stays neutral with end caps for every other use.

### A block arrives once, whole

Ruling of 23 September, from the settled week's block showing "1 finals" with one spine stretched across the row while the rest were still landing: a placeholder in the page shell does not give way until the block is stable, scrolling keeps working while it waits, and the handoff is seamless. This is one shared mechanism, `QArrivalGate` (`lib/features/loading/arrival_gate.dart`), not a fix on one block. The placeholder keeps the slot until the block's owner declares its data complete and the block's own layout has held still for three frames (at most 900 ms); then the slot animates to the block's height and the block fades in, in the same box (the theme's handoff, `QuantlayLoading.handoff`). A block is built once, laid out unseen beneath its placeholder while it settles, and never goes back to its placeholder. Reduced motion skips the fade and the size animation.

Every handoff is a crossfade, never an empty slot: the placeholder stays under the incoming block until the block's fade completes, so no frame shows the bare ground (the Games page showed one while its chart faded in from nothing). Applied to the saved week on every form (the desktop Games pane and the "Last week" block on compact and on the settled desktop page, `ready` once the week's load has started and finished, so its rows publish behind the gate), to the Games page as a whole (`'game-page'`: the loading card, with the scene header on desktop, holds until the saved game has landed and the page settles), and to every `DeferredSection` (approaching a block is a crossfade too). `LoadedSurface` is retired; `LoadingArrival` is now provided by the gate, so the fan's first draw still waits for the fade. The market curve panel (`MarketCurvePanel`, compact and desktop, and in its sheet) is gated on the retained population: its chart skeleton holds the slot until the population has landed or failed, so the panel never reads "No quoted lines on this curve" while it is only loading, and a failed load shows the error with its retry. The population's fetch, hash, decode and the batch evaluations already run in the forecast worker (the web has no isolates), and the main-thread hydration is sliced into 8 ms pieces, so the page stays scrollable while it waits. The week page's hero, forecast record, "What to watch", "Game updates" and "Saved comparison" blocks ride the gate too. Ruling of 23 September, from the week page showing two generic row skeletons: a shell is the component it stands in for. Every placeholder takes the layout of what fills it, in the same frame at the same height (`SkeletonLayout.prose` for a labelled read with its figure, `cards` for a carousel, `curve` for the market panel, `week` for the settled week, `strip` for a rail of games, beside the fan card, the hero, the scene, players and review), so the arrival changes ink, not shape; the Games page's shell is its whole block list (`_GamesShell`). Destinations crossfade: the arriving section fades in over the one leaving, which stays beneath it until the fade completes, so no frame between pages shows the bare ground. Still swapping in place without a fade: the review page's result and events panels.

### The players sheet is grouped, not sorted-and-labelled

From the board "A header that repeats is a list that was never grouped" (23 September). The sheet (`PlayerDirectoryList`, `playerSheet` in `lib/features/players/player_directory_data.dart`) has one group per team, away first because the title reads CLE at JAX; football order inside (quarterback, back, receiver, tight end, then the rest, a player without a position last), never alphabetical; within a position, depth (the saved-line count stands in while the roster's depth is unknown), then name as the stable last resort. The gap sits in the row and never sets the order: "By gap" is offered beside "By position" and, when chosen, sorts only inside a position. What is true of every row is said once in the sheet header: the count ("13 players · 8 with saved lines · all inside the usual range", or how many sit outside), and the synthetic-price flag, "Sample band", louder in clay with its sentence, because it qualifies every gap figure. Off the rows: "saved lines · in band", "inside P10–P90" (a notation a fan would look up; in words, a tail alone keeps "outside the usual range" on its row) and the repeated "sample band". Players without saved lines stay in their position, dimmed and numberless, so the count stays honest. The page's players panel keeps the gap-ordered `playerDirectory` for its three-a-side pick; only the sheet regrouped.

### The wordmark is drawn in the field, not on top of it

From the board "A mass that bends its field but not the letters in it is not a mass" (23 September). One falloff, evaluated from the node, bends the hover lattice and the letters alike (`scripts/export_brand.py`: `weight`, `sag`). The warp flows across the outlines: every point sags by the falloff where it stands, so the baseline is one continuous curve and no letter steps from its neighbour. The falloff is capped near the node so the u sits on the ceiling and stays a u; the gradient from the u (20.7 units, about 7 px at the splash) to the y (4.8) is the message; the tails ride the same field, anchored at the node, so the letters stay above them, and the boot page's images are stamped by content so no browser keeps an old mark. Baked, never animated: the ring flexing is the mark's only motion. Three optical cuts chosen by drawn size (`WordmarkCut.forWidth`): full for the splash and the resting desktop header, half for page headers and cards, none below 32 px tall (the board's 24 px app bar), where the zero cut is byte-identical to the unwarped lettering; the site's bars and drawer draw the lockup at 44 to 49 px and take the half cut. The outline warp stays a poster idea, not the mark. See `assets/brand/README.md`.

### The team bar goes to the game, on every page

Ruling of 23 September: a tap on the games strip opens the Games page for the tapped game from every page, the What happened page included, where it used to select the review in place. The review still follows the same game when the reader comes back to it (`reviewSelection`), and the strip's landing motion is unchanged.

### A page's selector survives compaction

Ruling of 23 September: the What happened page's game selector used to scroll away with the masthead once the page compacted, leaving the collapsed title bar with the title alone. The collapsed bar (`QCompactCollapsedTitle`) now carries a page's own control beside the title (`trailing`), and the review publishes its game menu into the shell's slot (`ReviewPage.collapsedControls`) whenever the game, the games on offer or the finals known change: the same menu, team codes for room, its own keys beside the masthead's copy.

### Shells match the state that determines the page

Ruling of 23 September: a shell that claims a layout the state will not render is a false impression. The week page's state (ahead, in play, settled, next week up) decides whether the Game of the week or the settled week leads, so the page draws no state-specific shell until the state is known, the catalog in and the feed's first answer given (`weekGate`); until then a neutral opening skeleton stands, and the state last read from real data is remembered (`quantlay.week.state.v1`) so the next visit draws the right shell from its first frame. The Games page's shell follows the game's state: a game that is on shows the live read's skeleton (`SkeletonLayout.live`) where the chart card would be, from the feed or the development toggle. The week's hero shows the live read for a game that is on, the same card the Games page shows, mocked by the same toggle.

### Released: compact-v4d (2026-09-23, 09:44Z)

Build 20260923094004, release `flutter-20260923094004-a1eb800eba47`, image `web@sha256:5b88bedb…`, on the live image `web@sha256:0ced2569…` (`flutter-20260923002741-3c000bf13b42`). Acceptance PASS, nine public hashes. Carries every ruling above from 23 September. Rollback: `flutter-20260923002741-3c000bf13b42`. Not in it: the client-caching work (content-stamped data URLs, a stamped CanvasKit directory, immutable headers), which is specified in memory and next.

## Continuity and verification

The shared shell, header and inner team bar remain mounted. Theme changes do not create a new route or a browser reload. The nine-destination browser check asserts that the original header element stays connected and `performance.timeOrigin` does not change for Games → What if → What happened → Guild → Support → Model → Sign in → Account → Week.

The player/chat transition now gives the retained conversation and inline brief stable sibling keys. Previously opening a modal removed the inline-brief slot and could reparent the retained conversation's keyed scroll subtree under a disposed semantics ancestor. The phone resize → edit → chat → reopen player → What if journey covers that failure. The exported player path query also preserves the original research denominator when the player is reopened.

Relevant checks:

- `test/shared_surface_test.dart`: light/dark surface rank and readable action tones, no clipping/elevation, actual remaining scroll distance, real section counts, unknown timing scale, overlapping hero tracks and reduced/grid motion.
- Existing carousel, weather, account, Model, Guild, Review, player, game clock and game-switcher tests cover integration.
- `tests/theme-system.spec.mjs`: nine destinations at 1440 and 390 in both themes, persistent shell, no framework layout exceptions; 36 screenshots.
- Account, Model and player-dossier browser suites verify their full layouts; player-analysis exercises retained context, expanded sheets, touch-width editing and chat/What-if handoffs.
- `QuantlayColors` has the same SHA-256 as before this work. Analyzer has no errors or new findings; existing repository lint findings are recorded separately.

Sign-in capabilities remain those documented in `account-pages.md`: the default build has no connected email/GitHub service. Disabled controls say so; the UI does not manufacture an account, access grant, plan or contribution count. This handoff does not change production deployment state.

Final evidence is in `docs/evidence/2026-09-21-shared-theme/`: 20 browser checks passed, including 36 page captures; the final targeted Flutter suite passed 41 checks, following the earlier 88-check integration suite (the suites overlap). The directory includes contact sheets, logs, palette verification and the tested compiled-app digest.

Ruling of 23 September, markets: every market the provider lists for an event is pulled and kept in the raw ledger (`data/odds/<season>/W<week>/raw/<gameId>.json`, the provider's own payload), so nothing offered is lost, and the same mechanism prices all of them: one question evaluated on every saved path. A species is either read from the retained score checkpoints (moneyline, spread, total, team total, the tie of a three-way line as a margin of exactly zero, odd or even, both teams to score, the exact score as home × 1000 + away, halftime and full time as a two-digit lead code) or from a measure the population serves (the player yardage and reception species, the yardage sums as the sum of their component measures). Species the retained populations already measure per path but do not yet serve (touchdown counts for the game and per player, pass attempts, completions, passing touchdowns, rush attempts) are catalogued and held with the honest reason until the runtime document serves the measure; what the populations do not retain at all (scoring order, per-period player stats, longest plays, touchdown yards, interceptions, kicking by kicker, sacks by player) stays in the ledger. A week that has kicked off is read from the provider's snapshot at each kickoff for the priceable and servable keys only, and only for the keys its ledger lacks, because a historical market costs ten times a live one. A catalog's `asOf` is the latest quote it holds, a book's main market wins a quote id over its alternate, and the feed serves an index in its envelope and a game's catalog on request, gzipped and immutable under its revision stamp. The market rows read one sorted column per ladder and count by binary search, so thousands of alternate lines cost one pass over the population per ladder.