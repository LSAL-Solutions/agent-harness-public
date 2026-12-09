# Quantlay

A responsive Flutter / Material 3 development starter based on the supplied [Quantlay v2 Figma design](https://www.figma.com/design/A45tZphFMYfsSvvO9xpXBu/Quantlay-v2?node-id=0-1). The V2 visual system uses carbon, warm bone, taupe, and semantic mineral/clay accents, with Archivo for product text. All styling flows through one Material 3 theme package. The featured game comes first, followed by the games grid.

## Shared design system

Use `lib/design_system.dart` for new and updated pages. The site owns its existing light/dark palettes and bundled fonts; reference boards own layout and interaction mechanics. Surface roles, control states, type, spacing, carousel geometry, measured scroll fields and hero arrival are shared. See [the verified mechanics coverage](docs/evidence/site-mechanics-coverage.md), [the typography role matrix](docs/evidence/typography-coverage.md), [the theme coverage and usage guide](docs/handoffs/shared-theme-system.md) and [Sign-in and Account](docs/handoffs/account-pages.md).

## Start development

Requires Flutter 3.47.4 or a compatible newer stable SDK, plus Node.js 22+ for the convenience scripts.

    npm install
    npm run dev

The script finds Flutter on PATH, through FLUTTER_SDK, or at ~/.local/share/flutter. On this machine the SDK is installed at [internal]/.local/share/flutter.

Open **http://localhost:5180**, or **http://[internal]** from another device on the same network. The server binds to 0.0.0.0. A development-only refresh channel uses port 5280 (app port + 100; override with DEV_RELOAD_PORT). Its LAN address can change with DHCP; the launcher prints current network addresses.

Saving Dart files under lib/ automatically requests a Flutter hot reload in connected browsers. Renderer edits rebuild the local Three.js bundle; renderer, web and asset edits update Flutter’s served bundle and refresh the browser. Dependency changes and unsupported structural changes require restarting npm run dev. The first launch compiles the app and takes longer than subsequent reloads. Use PORT=5181 npm run dev to select another port.

You can also run Flutter directly, with manual reload from the terminal:

    npm run build:explorer
    flutter run -d web-server --web-hostname 0.0.0.0 --web-port 5180 --no-web-resources-cdn

## Layout and interactions

- One centered header column: logo group, descriptor, a single context line, the navigation, then the promise line.
- The Games destination opens the selected-game workspace: trajectories, conditions, matched odds, team observations, players, and Ask Quantlay. Desktop uses aligned content-height rows with consistent 16px gutters. A shared scope + Ask dock grows upward into conversation, with Builds and Saved after a divider. It stays bottom centered on desktop and meets the bottom edge on mobile. Closing preserves drafts, replies and work in progress. The week, Games, What if, What happened and the Guild use the same [chat treatment](docs/chat-dock.md). Player cards open a dedicated detail sheet.
- Saved games keep the 88px Material multi-browse carousel and its weighted slots. The hero, homepage carousel and explorer strips share equal tactile team-color fields, inward imagery, a narrow divider and a six-pixel outline. Selection uses the stable clay/coral edge; chart and masthead geometry retain their own meanings.
- Team imagery lives in `assets/teams/` with a provenance manifest (`assets/teams/index.json`) copied from the media index in state-trace-sports: light and dark logos for all 32 teams, digests verified on copy, carrying that index's licensing note. Nothing is referenced outside this repository.
- No panel on the game workspace or the explorer grid carries an outline any more. Blocks are filled surfaces on Material's corner scale, and the venue pair carries the structure through contrast: the weather keeps its squared card while the stadium sits in a round porthole beside it, the tension Material's shape principles ask for.
- Kickoff conditions read a sourced forecast saved with the snapshot when one exists, and otherwise a live forecast from Open-Meteo, a free source with no key that answers the browser directly. The live reading arrives as a full-provenance `KickoffWeather` (source, request URL, observation time) so the weather surface draws it unchanged; it is never an input to the saved simulation. Source credits (Open-Meteo's CC BY attribution, OpenStreetMap's tile attribution) are not captions on the panel; they belong to the data-provider section, read from each reading's provenance. `lib/features/venue/open_meteo.dart` maps WMO codes to the surface's condition codes and is tested against a saved reply in `test/fixtures/`.
- The stadium map is a fixture rather than an instrument: no zoom controls, no drag, clipped to a circle. Its attribution is not a caption on the panel; the data-provider section carries it. "View venue" is gone; the map is simply there.
- The venue dialog uses native `flutter_map` with an OpenStreetMap basemap, venue marker, zoom/reset, and attribution. It shows the static home-venue reference; it does not invent a travel itinerary. The map adopts the app's surface and ink tones.
- Weather uses the actual Tool UI atmospheric runtime, bundled locally and hosted through a lifecycle-managed Flutter web surface. It shares Roboto Flex, sizing, corner radius and reduced-motion preferences. `assets/homepage/weather.json` is empty until a sourced, snapshot-bound forecast is connected; no illustrative weather enters the production feed. The bridge hoists Tailwind's `@property` registrations out of the widget's shadow root into the document: browsers ignore them inside a shadow tree, which left the sky gradient invalid and the card blank. Live readings carry a precipitation intensity band (`none`, `light`, `moderate`, `heavy`) from the preceding hour's measured fall and the present condition, never a rain chance, so the scene rains as hard as the reading says.
- Ask Quantlay resolves supported questions against saved results. “Show Seattle wins” links the answer and paths; an explanatory question preserves the chart. Exact market follow-ups, player context, history, pins, stop/retry and stale-answer protection share one conversation. No general-purpose LLM is connected. See [selected-game workspace](docs/selected-game-workspace.md) for the result contract and widget choices.
- Page order: the lead game with its two companions, the saved weekly games, then the three analysis positions.
- The lower row has its own preference: “Three ways to explore” offers a real retained margin question, total-score question and percentile range. Seeing the row records it for the next visit without replacing it now. “Show latest” deliberately opens historical matchup/role analysis and an honest conditions state; “Explore the basics” replays only the row. No controlled scenario or verified final-result pair is invented.
- The previews sit in expressive frames, arch, slanted and clamshell, which open on hover and focus over 200ms. The chart draws inside the safe area each frame leaves free, so no mark is clipped while the shape morphs, and the headline, excerpt and action stay in a stable reading area below.
- Featured game first. Matchup cards use the shared carousel geometry and state treatment. Hover/focus changes corners and the clay edge inside the existing slot; it does not scale the card or shift its neighbours. Data plots retain a rectangular safe area.
- This week's games are the same carousel in both directions: a vertical band of three compact rows plus a glimpse on a phone, and a horizontal row of uniform ~320px cards above 600px. Either way it holds all sixteen games and snaps, so the phone keeps its page short instead of stacking sixteen rows. SEE ALL 16 switches the wide view to the full grid; the phone has no expand control because the band already reaches every game.
- Team portraits are not supplied yet. Each team carries its published colors and mark in `lib/theme/quantlay_team_identity.dart`, and the matchup scene draws that pairing as the documented fallback. Adding a helmet image per team is a data change, not a layout change: set `asset` and `focal` on the identity and declare the folder in `pubspec.yaml`.
- The retained Game explorer links its discrete distribution, path selection/pinning and quarter summaries. One 400 ms clock coordinates the optional introduction, explanation and odds marks. KC by 7+ is 2,500/8,192 (30.5%, +228 equivalent odds). No sportsbook price is prefilled; an entered example is explicitly hypothetical. Returning visits show the saved-game hero and five supporting positions. Game of the Week ranking is gated on an admitted weekly comparison.
- All 16 carousel games open their exact retained world and show real counts. The separate development Game reference remains illustrative. Ask Quantlay prepares supported, source-bound questions and does not fabricate free-form answers.
- Persistent geometric navigation uses clay selection, keyboard focus and accessible destination names. Desktop icons sit above their labels over the measured navigation lattice. Mobile opens the shared shaped drawer. The inner team rail stays mounted while destination content changes.
- Destination loading uses fixed-layout `LoadingSurface` skeletons. Only visible blocks shimmer, pending panels resolve independently, and errors replace only the affected panel with a retry. The legacy `QuantlayProgress` specimen is not used for page loading.
- Before Flutter mounts, `web/index.html` shows the site ground and actual brand position. Flutter creates the persistent shell on its first frame; data fills inside that shell without a second page load or a whole-page transition.
- Native Material dialogs, keyboard focus, safe-area handling, reduced-motion support, and bundled fonts.
- Debug toolbar: Grid, Regions, Preview sizes, Masthead lab, Game reference, Visual system, Appearance, and Breakpoints. Preview sizes render the actual Flutter page with independent logical viewport dimensions.
- Debug controls are omitted from production builds.

| Material class | Logical width | Starter columns |
| --- | --- | --- |
| Compact | under 600 | 4 |
| Medium | 600–839 | 8 |
| Expanded | 840–1199 | 12 |
| Large | 1200–1599 | 12 |
| Extra-large | 1600 and above | 12 |

The [Material breakpoint thresholds](https://m3.material.io/foundations/layout/breakpoints/overview) inform the adaptive layout. Column counts, gutters, and margins are Quantlay choices. Content is capped at 1600 logical pixels, with 24px gutters (16px on compact screens).

## Check and build

    npm run analyze
    npm test
    npm run build

The web bundle is written to build/web with its rendering resources hosted locally. Serve that directory through any static HTTP server.

Flutter checks cover responsive layouts, navigation, themes, the retained population and receipt contracts, tutorial persistence, and Game read/pin/detail interactions. The 40 deterministic visual goldens include retained explorer states, returning layouts, real analysis previews, dark/light Game, Week, contextual specimens, wordmarks, mobile layouts, and the selected-game workspace/analyst. Run `npm run test:renderer` for the retained Three.js projection and weather contract checks.

    npm run test:goldens

After deliberately reviewing a visual change, update its baselines with `npm run test:goldens:update`.

Browser checks build a separate Flutter debug bundle and serve it on port 5181. This avoids running two Flutter dev compilers in the same workspace:

    npx playwright install chromium
    npm run test:browser

Use `BROWSER_TEST_PORT=5197 npm run test:browser` for a separate test port and build folder.

## Files

- lib/page.dart: responsive page, dialogs, and development inspector.
- lib/theme/: authoritative ColorScheme, TextTheme, semantic extensions, component states, renderer palette, and light/dark/system support.
- lib/features/game/: the interactive Game reference and explicitly illustrative path fixtures.
- lib/features/explorer/: verified retained bundles, state, workspace layout, linked charts and the Three.js bridge.
- lib/features/workspace/: source-bound team/player panels, analyst controller, controlled answers, and shared composer.
- lib/features/venue/: native stadium map, kickoff forecast contract and the Tool UI weather bridge.
- lib/features/introduction/ and lib/features/briefing/: visit preferences, walkthrough and attributed briefing contract.
- renderer/: locally bundled Three.js adaptation of the original retained Game fan.
- assets/explorer/: 16 digest-pinned saved populations; re-export with `npm run export:explorer`.
- docs/explorer-card-implementation.md: identity, semantics, lifecycle and briefing integration.
- lib/dev/visual_system.dart: wordmark alternatives, contextual studies, and component review gallery.
- lib/data.dart: sample fixtures and breakpoint metadata.
- lib/widgets/: navigation, artwork, games, composer, and shared controls.
- lib/widgets/pigment_game_row.dart and pigment_game_card.dart: the shared saved-week carousel and card treatment used by The week and the game-page switcher.
- assets/figma/: original Figma SVG exports, unchanged.
- assets/fonts/: bundled fonts and their OFL licenses.
- scripts/dev.mjs: LAN dev launcher and save watcher.
- docs/design.md: design sources and adaptation choices.
- docs/visual-system-v2.md: theme roles, implementation contract, and verification policy.

The application is Flutter. package.json supplies development/check shortcuts, browser testing and the local Three.js renderer bundle. The previous React source is preserved locally in the ignored .migration-backup/react directory.

## Review the V2 theme

Open **Game reference** in the development toolbar to review the illustrative theme reference. Try All paths, a selected read, Both conditions, the path selector, Pin path, and the five-step Guide. Use **Appearance** to choose Dark, Light, or System. The current Game state remains in place, and your appearance is remembered across browser reloads. The page stays smooth; a static tactile finish belongs to selected navigation shapes, selected chips/segments and team media, including player cards. See [tactile navigation and matchup media](docs/tactile-navigation-matchups.md).

Open **Visual system** to compare the selected fan-tail wordmark, its aperture Q at small sizes, the four earlier classifier studies, context temperatures, and component states. The production wordmark uses an outlined Newsreader serif and a Q that opens into three restrained paths. Player, Scenario, Market, Universe, Team, and Research remain review specimens until the Game direction is accepted; they are not newly implemented product destinations.

See [Visual system V2](docs/visual-system-v2.md) for the authoritative tokens and renderer bridge.

## Data and repository status

The hero now supports questions in place, with side-specific saved paths and a linked forecast record. The week row advances only when the next scheduled week has its own admitted paths; otherwise it retains the current week. See [hero questions and week selection](docs/hero-questions-and-week.md).

The homepage and games carousel use admitted Week 1 populations from `state-trace-sports`: 8,192 retained paths per game, 512 displayed. Their 1 September 2026 source time, fixed-personnel scope and identities are visible. Historical charted context is explicitly labeled 2025. The static masthead and tensor lab use a verified Quantmodel excerpt. Development reference screens remain labeled fixtures. No live sportsbook/news/score feed, live schedule, account service, free-form AI or model execution is connected. Venue weather can use Open-Meteo with its own source time; it is a newer reading, not an input to the saved simulation.

The briefing source contract is implemented, but its production feed is empty until attributed reporting exists; input inclusion additionally needs fact-level receipts. The returning hero uses a saved-game fallback until an authoritative weekly deformation comparison is supplied. See [homepage revision 5](docs/homepage-revision-5.md) and the [source audit](docs/explorer-card-implementation-audit.md).

The Flutter source is maintained in this local workspace. Production is [quantlay.world](https://quantlay.world), served by the existing Quantlay cluster deployment. See [production publishing](docs/handoffs/production-publishing.md) for the build, state snapshot, and rollback process.

## Header and live updates

The large masthead appears on the first visit, then settles into the persistent app bar on scroll. The shared feed sits directly below navigation, aligned to its divider. **Live feed preview** in the debug toolbar uses isolated sample data; it is not a connected source and is absent from release navigation. The optional normalized feed endpoint, queue behavior and source requirements are documented in [Live updates and the shared header](docs/live-feed-and-header.md).

- The backend that fed live scores, the shadow queue's state and boot diagnostics (the feed, the data service, the sealer and the odds poller) was sunset on 2026-10-12 for a rewrite: Supabase (Postgres, PostgREST, Realtime) read directly by the app, with Python workers writing to it. See `docs/backend/`.


A game's "Availability and updates" card is the same feed component as the game panel, fixed to the two teams playing: this game's own reports plus any report that names either side. It has no scope control — a Material tab row picks All, the away team or the home team, with one short fade between them — and its header carries the source's own state and last checked time. A report belongs to a team because the feed says so: `teams` are declared league codes and `kind` is one of a closed set, so nothing is sorted into a side or a subject by reading its headline. A report naming neither side never appears, and the card shrinks to its content rather than filling a quiet state.

## Brand and retained masthead lab

The public identity is static: a serif **Quantlay** wordmark with an aperture Q whose tail opens into three fan strokes. Letter outlines come from the bundled OFL Newsreader, and the ink and strokes resolve through the current theme. The standalone Q omits its origin dot below 20 logical pixels and uses thicker strokes. Tight headers use the mark alone; browser tabs and app icons use the same simplified Q. See [the vector sources and regeneration commands](assets/brand/README.md).

The first-scroll masthead collapse and its geometric navigation are retained. The curved rule follows the selected destination; news lives in the page instead of the header. The earlier tensor identity remains available in the development lab and Universe study, with its original source data and replay behavior.

In development, **Masthead lab** keeps the verified mechanics available for inspection. It replays eight retained DEN–KC Week 1 paths across 28 saved native intervals, with all 28 principal contours, a timeline, playback speed, acceleration and damping readings, and source identities. Interpolation is explicitly a display choice; no force constants or replacement physics engine are introduced. Playback stops offscreen, in the background, or when reduced motion is enabled.

The app ships with the 24 KB display excerpt at `assets/model/masthead.json`; it does not require access to Quantmodel at runtime. The full research traces remain outside the web bundle. Source hashes and the bounded replay checks are retained in `docs/masthead-export-receipt.json`.

Its exporter (`scripts/export_masthead.py`) was retired with the old backend on 2026-10-12; the shipped excerpt stays. The exporter verified the native force law and saved recurrence before writing the display artifact. See [the tensor analysis](docs/masthead-tensor-analysis.md) for the exact combination and corrected gyroscopic sign.

The revised homepage has separate first-use and returning presentations, real retained-data previews, a grounded **Ask Quantlay** entry point and independent lower-row preferences. `npm run export:homepage` reproduces the historical context export from the read-only source app. See [homepage revision 5](docs/homepage-revision-5.md) for source bindings, the market settlement contract and the explicitly pending Game of the Week ranking/news/weather inputs.

### Completed-game review and shared guidance

**What happened** now has its own responsive review route: sourced final, full retained distribution with P10/P50/P90 and an actual marker, frozen pregame event chances, and reconciled quarter detail. Production pregame publication receipts are not yet connected; finals remain readable without inventing a forecast match. See [the review contract](docs/what-happened.md).

The homepage lesson and optional **Show me around** game tour share versioned guidance state. The tour operates the actual filter, chart, shared brief, attack chapters and composer. Next/Back never change a query or select a path. Web accessibility defaults to inline guidance, with an explicit spotlight option. See [the walkthrough and motion audit](docs/walkthrough-and-motion.md).
