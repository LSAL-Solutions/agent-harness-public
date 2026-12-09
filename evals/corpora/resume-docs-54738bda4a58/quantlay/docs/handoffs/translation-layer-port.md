# Translation-layer port (2026-09-29)

Owner's ask: "start the port then archive the old files; keep the scene mech on
the header; keep the site theme tokens and update their use to fit the
recommended uses (CSS best practices); port all pages and update other pages as
needed with the relevant information; the data layer's design stays: update the
contract and extend where needed to support the new UI; integrate the site's
common treatments (running states, buttons…), which follow Material 3, and
cross-reference them to make sure they do." Then: "move superseded pages to
archive as well."

Design source: the canvas "Quantlay Translation Layer"
(https://claude.ai/artifact/J3qvpkkxfz3ivrQA7HLbFh), pages App screens,
Landing, Home (new landing), App · desktop, plus the Rules/contract and Motion
boards.

## Decisions

| Destination | Now | After the port |
| --- | --- | --- |
| `/` landing | `LandingPage` | Same page, re-laid out per the Landing boards: the live intro, scrub, scripts and partner mechanics stay; the statement, the difference, what you get, how it works, the track record and "tonight on the field" join them |
| `/week` | `ReturningHome` and the featured hero | **Tonight** (board 1 · Tonight, D1 · This week). The old week page is superseded → archive |
| `/games?game=` | `ExplorerPage` | **The game** (boards 2–7, D2–D6): Overview · Props · Flow · Teams tabs, the prop detail, the What if… sheet. The old Games page is superseded → archive |
| `/what-if` | `WhatIfPage` | Kept. The What if… sheet replaces "Edit player conditions" (in the old player brief, archived with Games). Whether the scenario page itself is retired is the owner's call |
| `/what-happened`, `/guild`, `/support`, `/sign-in`, `/account` | as is | Kept; vocabulary follows the reading's words where they show chances |
| `/model` | old native model's backtest and calibration | Adds "How to read" (the rules, chance words, vocabulary, layers) and the held-out 2025 record |

Home (new landing) is a second landing design; `/` keeps one landing (the
current page, updated). Porting Home as well waits on the owner.

## Rules the port keeps

From the iPhone-kill work (plan glistening-twirling-crane, memory
`quantlay_iphone_kill_analysis_2026_09_28`):

1. A new section is a deferred part: `deferred as` in page.dart, listed in
   `parts`, built through `whenReady`. Never import a section page eagerly.
2. Renderer platform views mount only after `RendererScripts.ensure(...)`.
3. No scroll- or progress-driven `Opacity`/`FadeTransition` over large areas
   (each is a viewport `saveLayer` per frame on CanvasKit): painter alpha, a
   veil of the ground colour, or `ClipRect(LandingClipInflated)` for small ones.
4. Anything under `Offstage` gets `TickerMode`; timers pause when hidden.
5. Widgets never call repositories or `rootBundle`: reads go through a view
   model (`LoadModel`, `Command0/1`).
6. Loaders follow the phone-memory pattern (worker decode, one population at a
   time on phones, the 512 KB main-thread limit); populations only through
   `MarketPopulationRepository`.
7. Diagnostics, platform scroll physics and Cupertino pushes on iOS stay.

Owner rulings the new pages honour: 6 px corners, one rounded corner for ask
and save; a pill is a selector everywhere (the lean is a rectangular badge);
no press morphs; flat surfaces, no shadow shell; Ask is clay; no spinners and
no percentages (chances read "in 100"); weight by share; win-only, no price
(a book line only places a number); the scene mechanics on the game header.

## The contract extension: `QuantlayGameReadingV1`

The site's data layer is unchanged: the sealed published week, the explorer
bundles, the V2 market populations and the catalogs. One flat, sealed,
content-addressed file per game is added beside them.

- **Publisher:** quantmodel `src/hypervolume/reading.py`, from the same
  population source (`.npz`) the market population is exported from, the
  books' main lines (the most common main line across books), the
  play-by-play (last 12 games, workload, splits, defence ranks), TAIL_EVENTS
  (matchup rates), the run record's per-drive rates, STAFF_PRODUCT (staff),
  LAYER_THRESHOLDS (the watch list) and VALIDATION_2025 (the record).
  `population.py --write` builds it after the export; `reading --week N
  --write` rebuilds a week.
- **Files:** `assets/reading/<gameId>.json` and `assets/reading/index.json`
  (`QuantlayGameReadingIndexV1`: gameId, path, sha256, bytes,
  populationSha256, forecastDigest, week).
- **Sealing:** `reading/index.json` joins `PUBLIC_INDEXES` in
  `scripts/publish_current_week.py`; `assets/reading/` is declared in
  `pubspec.yaml`; the overlay (`published_week_assets.dart`) admits `reading`.
- **Client:** `lib/features/reading/game_reading.dart` (typed, admission
  checked), `game_reading_repository.dart` (index → file, SHA-256 bound,
  `decodeJson` under the phone limit, two kept on a phone). A reading built
  beside another forecast than the one the page shows is refused
  (`ReadingNotCurrent`); the page says "waiting", never mixes runs.
- **Interactive parts** (What if… scenes, a moved line, together) count the
  V2 population through the existing kernel (`ConditionalMarketReadings`,
  `MarketQuery`), never a second decode.

Fields per game: `game` (win per side and tie, typical score, total with 20
dots and bands, margin dots, halftime scripts, tipping points, overtime, first
score, where the board sits), `props` (per main-line player prop: lean with
chance words, range with 20 dots, last 12 against the line, up to three
reasons with swings, flips, splits, together), `teams` (points, touchdowns,
plays, pass share, rates against the league, quarterback, staff, the opposing
defence's ranks, the watch list), `edges`, `shortVersion`, `record`, `gaps`.

## Tokens: the site's, in their named uses

Primitive → semantic → component, as CSS design tokens are layered:
`QuantlayColors` (primitives) → `ColorScheme` + `QuantlaySemanticColors`
(semantic) → `QuantlayReadingColors` (the reading's component roles:
over = simulation/primary, under = the register's clay accent, close =
variant ink, line = the answer ink the threshold curve already uses, rest =
neutral geometry). Nothing in the new pages writes a hex value. Type through
`context.qlType` roles (numbers in `dataLarge`/`dataMedium`/`compactNumber`/
`dataStrong`, all tabular), spacing through `QSpace`, surfaces through
`QSurface` roles, corners through `QuantlayActionTokens`/`QuantlayShapes`,
motion through `QuantlayMotion` durations and curves.

## Common treatments: what the port uses, cross-referenced to Material 3

> **Owner, 2026-09-29:** "Material 3 is the guide the owner follows: shapes, boldness etc." and "research the site's best practices across the site with special regard to styling, but match the product." The verdicts below that call a departure an "owner ruling" are therefore superseded: M3's system is the standard, expressed in the product's own pigments, faces and schemes. An M3 styling research pass and a token mapping follow this table.

Every control and state in the new pages is an existing site treatment; no new
control was drawn. Where the site departs from Material 3 the departure is an
owner ruling (kept) or a gap (listed for the owner, not changed: the shared
themes reach every page).

| Family | Used in the port | Material 3 baseline | Site treatment | Verdict |
| --- | --- | --- | --- | --- |
| Buttons | `QAction` primary ("Open game", "Show me"); `TextButton` "Reset"; `ActionLink` ("All props", "Game flow", "Build your own") | Filled/tonal/text by emphasis; one primary per view; 40 dp, full round; 48 dp target | Same emphasis ladder (filled primary, text for Clear/Cancel, a link for navigation); 6 px corners; no press morph | Emphasis follows M3. Corners and no morph: owner ruling (2026-09-24: "corners carry no meaning; weight does") |
| Chips | `QChip` (FilterChip) for the props filter and the What if… scene picks, with the share of sims as its readout | Filter chips for multi/single select within a set; 8 dp; secondary-container fill when selected | FilterChip, 6 px, selected = inverse fill + finish | Role follows M3; shape and selected colour: owner ruling |
| Segmented buttons | `TactileSegmentedButton` for Over/Under and Tonight's sims/His splits | Segmented buttons for 2–5 related options; full round; 40 dp | Stadium (a pill = a selector), 36 dp in a 44 px box | Follows M3 (height: ruling) |
| Tabs | `SectionTabs` for Overview · Props · Flow · Teams | Secondary tabs for views within one context; 48 dp; 3 dp indicator | 44 px, a 2 px clay rule, a caption line | Role follows M3; indicator weight/colour: site treatment (clay is "the state you're in") |
| Cards / surfaces | `QSurface` sheet and well roles for every card and the answer well | Filled/elevated/outlined cards; 12 dp; tonal elevation | Flat ground/band/sheet/well ladder, 18 px cards, no shadow | Owner ruling (no shadow shell, 2026-09-23) |
| Side and bottom sheets | `showQuantlaySideSheet` (What if… on wide screens), `showQCompactSheet` (phones) | Modal side sheet ≤ ~400 dp with scrim; modal bottom sheet with handle | One side sheet (520, scrim .30, kicker + title + divider); bottom sheet with a 38×4 handle | Follows M3's structure; width and corners: site treatment ("one side sheet style", owner pick) |
| Dialogs | `quantlayInfo` for the game page's ⓘ ("How to read this game") | Basic dialog, title + content + actions | Title + close icon, content, max 620 | Follows M3's role; close icon instead of text actions: site treatment |
| Loading / running / waiting | `LoadingSurface` (skeleton, 8 s deadline, "Retry"), `LoadingLine` for the sims read in the sheet, the plain "Waiting" state when a reading is not published | Progress indicators for indeterminate waits; skeletons for content | Still skeletons that shimmer at most once, a deadline, a failed state with Retry; never a spinner or a percentage | Owner rulings (no spinners, no percentages; one word per state). New word: "Waiting" for an unpublished reading (the Rules board's "missing data reads waiting") |
| Data bars | `ReadingBar`, `RateTrack`, `EdgeMeter`, `DotStrip` (painters, no progress semantics) | Progress indicators only for progress | Data drawn as data, with the number beside it | Follows M3 (no progress indicator used for data) |
| Touch targets | Icon buttons (line stepper, back) are Material `IconButton`s; cards and rows are `InkWell`s | 48 × 48 dp | 44 px on touch devices, 48 on desktop | Site treatment (44 pt, Apple's size); every new control meets it |
| Type | `context.qlType` roles only; numbers in `dataLarge`/`dataMedium`/`dataStrong`, tabular, fixed-width boxes | M3 type scale by role | M3 role names kept, own faces and sizes | Follows M3 by role |
| Colour | `QuantlayReadingColors` from existing roles (primary teal, register clay, variant ink, onSurface) | Colour roles, not raw values | Roles only, no hex in the new pages | Follows M3 (and CSS token layering) |
| Motion | `quantlayRoute` pushes (Cupertino on iOS); the sheets' own transitions; landing sections scrubbed by scroll with transform and clip | Standard/emphasized easing; shared-axis and container transforms | M3 durations and curves in `QuantlayMotion`; no large-area fades on web | Follows M3 durations; the no-fade rule is the CanvasKit memory rule |

Gaps found while cross-referencing (not changed, the owner's call):
- `QAction(role: ask)` renders an outlined button in onSurface ink, while the
  rulings say "Ask is clay"; the clay lives in the dock's own Ask.
- `QuantlayComponentThemes` comment (CT:543-545) still says selected chip
  corners "move"; the tokens (AT:19) say they never do.
- CT:325 names a `QuantlayProgress` that no longer exists (quarantined).
- State layers: hover 7 %, press/focus 14 % in clay against M3's 8/10/10 %.
- `RunWords` ("RUNNING", "QUEUED", "TO NEXT RUN") are unused; the run
  indicator writes its own.

## Material 3 alignment applied (2026-09-29, after the owner's "M3 is the guide")

Source: M3's token database in the local Flutter SDK
(`dev/tools/gen_defaults/data/*.json`, the values Flutter's `*DefaultsM3`
are generated from), Compose's Expressive tokens, and the
material-components-android theming docs. M3's system, the product's
expression: the pigments, the three faces, the compact sizes, flat cards, the
ink action fill, pills only for selectors and square actions (M3 Expressive's
square buttons) are kept. A snapshot of the theme before this pass:
`[internal]/quantlay-archive/pre-m3-theme-20260929T025815Z.tgz`.

| Token | Before | After (M3) |
| --- | --- | --- |
| Shape scale (`QuantlayShapes`) | 4 / 8 / 12 / 20 / 24 | 4 / 8 / 12 / 16 / 20 (large increased) / 28 / 32 / 48 / full; the 16 former `lg` (20) uses read `lgInc` and keep their corner |
| Actions (`QuantlayActionTokens.corner`) | 6 | 12 (M3 Expressive square, small) |
| Ask / save one corner | 26 / 6 | 28 / 12 |
| Chips | 6 | 8 |
| Cards, bands, dock (`cardRadius`) | 18 | 20 (large increased) |
| Dialogs | 12 | 28, with a hairline (the product stays flat) |
| Bottom sheets | 12 all round (theme), 18 top (phone) | 28 on the top corners only, both paths; handle 32 × 4 in the variant ink |
| Menus, popup menus | 8 / 12 | 8 both, with a hairline |
| Snackbar | 8 | 4 |
| Progress bar | 3 | 4 |
| Nav bar / rail indicator | transparent at 8 / primary container at 8 | pill in the secondary container |
| Info button box | 6 | 12 |
| Newsreader weights | 600 everywhere | 400 baseline (headline); 500 emphasized for page and hero titles (display, compact title/headline, collapsed title) |
| Label large (`label`) | 13.5 / 1.0 / 600 | 14 / 20 / 500; `labelSelected` 700 for selection and emphasis |
| Label medium | the caption (400, quiet ink) | its own role: 12 / 16 / 500 |
| Title large | the headline (24) | its own role: Newsreader 22 / 28 / 400 |
| Mono kicker, metadata, phone kicker | 10 | 11 (M3's smallest role); kicker 500 |
| Tabs (`SectionTabs`, TabBar) | 44 tall; size/weight swap on selection; labelMedium | 48 tall; one label style (14/500), selection by ink and the clay rule |
| State layers | hover .07, press .14, focus .14 (clay); filled .08/.14/.22 | hover .08, focus .10, press .10, drag .16 in the content ink; the clay focus ring stays |
| Disabled | onSurfaceVariant at .74 | content .38, container .12 |
| Control borders | the rule (1.2:1) | the outline role; 2 px focus colour on hover and focus kept |
| Scrim | .10 (phone sheets), .30 (reader) | .32 |
| Touch target | 44 on touch (`QCompact.touch`, `QPlatform.target`, action language) | 48; segmented 40 visible in a 48 target |
| Surface ladder | light: lowest = surface, low lighter than surface, container = high = highest; dark: lowest = surface, container = high = highest | ordered as M3's: light f6f2ec > f0ebe3 > efe9e1 > e7e0d6 > ddd5ca > d4cbbe; dark 1d1e1d < 242524 < 2d2b26 < 393630 < 423e37 < 4b463f. `QuantlaySurfaces` reads the roles; the product's paper and quiet fill have helpers (`QuantlayColors.paperOf`, `quietOf`) so every surface renders as before |
| Dark accent containers | all the neutral well | tone-30 tints of the product's pigments: primary 345863, secondary 5a3a2e, tertiary 4a4a33, error 5c2a20 |

Left for the owner (they carry product meaning, or the protected header):
- Dark `secondary`/`tertiary` stay the grey body ink: `secondary` is the
  "scenario" semantic ink across the site; giving it an accent tone changes what
  scenario paths look like.
- The scene header's HOME/AWAY badge stays at 9 px (the header's scene is kept
  as it is); M3's smallest role is 11.
- Press morphs (M3 Expressive, optional) are not adopted; baseline M3 does not
  morph.
- Page transitions stay 280/140 and 240/170 ms on easeOutCubic (M3 suggests
  250–300 in on emphasized decelerate, 150–200 out on emphasized accelerate).
- Tests and goldens that assert the old values (44 targets, 6 corners, 18
  radius, label sizes) need updating; nothing was run.

## Archive

`archive/2026-09-29-translation-port/` mirrors the paths each file came from
(`lib/…`, `test/…`), with a manifest README like `quarantine/`. Nothing there
is compiled, analysed or tested (`analysis_options.yaml` excludes
`archive/**`). To restore, move a file back.

## Status

- [x] Snapshot before the port: `[internal]/quantlay-archive/pre-port-20260929T014933Z.tgz`
- [x] Publisher `reading.py`; the run record keeps per-drive rates
- [x] Client contract, repository, reading colours, marks and charts
- [x] Contract wiring: pubspec (`assets/reading/`), sealer (`reading/index.json`), overlay (`reading`), pipeline hook (`population --write` builds the reading; the exporter's `SCENES` flag keeps carries, attempts and first/last score), this doc
- [x] The game page (`reading/game_page.dart`, a deferred part): Overview · Props · Flow · Teams, the prop detail (pushed on phones, docked on desktop), the What if… sheet (counts scenes in the held population); old Games archived (41 files, 25 tests whole, 7 split)
- [x] Tonight (`reading/tonight.dart`) in the shell's `featured()`; old week archived (13 files, 7 tests whole, 8 split)
- [x] Landing: the statement, the difference, what you get, how it works, the record and tonight on the field around the live intro, history, scripts and partner; the overbleed in the depth layer; "Open tonight's game"
- [x] Model page: "How to read" room (rules, chance words, vocabulary, layers, gaps, the 2025 record)
- [x] Material 3 cross-reference (above)
- [ ] The dev server on :5180 needs a restart to serve the new libraries (a restart from this session was refused; it is the owner's)
- [ ] Not ported yet: Home (new landing) boards (the owner's call); Flow's "play one simulated game"; per-card stacking motion on What you get. (The prop detail's line drag is carried: drag or tap the dot plot's line, it settles on half points and counts your line in the held population.)

Verification is the analyzer only unless the owner asks for tests or builds.
