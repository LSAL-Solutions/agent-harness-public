# Design notes

## Sources

- [Quantlay v2](https://www.figma.com/design/A45tZphFMYfsSvvO9xpXBu/Quantlay-v2?node-id=0-1).
- Desktop frame 2:2, 1440 × 2020; mobile frame 5:2, 390 × 1606.
- Updated navigation: node 29:241, Navigation Bar: Horizontal items, 741 × 64.
- [Material foundations](https://m3.material.io/foundations) and [window size classes](https://m3.material.io/foundations/layout/breakpoints/overview).

## Current direction

The user’s Visual System V2 brief supersedes the earlier neutral-only direction. Material 3 is the implementation foundation; the identity is editorial: carbon ground, warm bone type, taupe geometry, and restrained mineral, rose, forest, and clay accents with semantic roles.

The authoritative implementation and token roles are documented in [Visual system V2](visual-system-v2.md). `QuantlayTheme.dark` and `QuantlayTheme.light` supply the entire application. Features use ColorScheme, TextTheme, ThemeExtension fields, and an explicit renderer palette. Product widgets do not carry separate color or font systems.

Game is the first complete reference: default world, selected and joint reads, a pinned path, path signature, contextual inspector, and a five-step inline guide. The 16 deterministic paths are labelled design fixtures. Contextual Player, Scenario, Market, Universe, Team, and Research studies live only in the development gallery pending Game acceptance.

## Flutter adaptation

LayoutBuilder selects the Material window class; SafeArea reserves system insets. The featured game remains first, then the three positions, then this week's games at the bottom.

### The support row: three panels, 3 : 8 : 5

The support area keeps three separate cards with the original 3 : 8 : 5 hierarchy: compact saved forecast, largest updates feed, and medium report follow-ups. In the game workspace, Updates follows the wider analysis column and keeps exactly the same left and right edges. The 5-share follow-ups and 3-share forecast use the narrower column, side by side when each has enough reading room, or stacked. This carries the existing column grid through every layout instead of creating a new set of edges below it. Each column advances by its own content height; panels have natural heights and no artificial offsets. At compact widths, Updates, follow-ups and forecast stack at the full available width. These remain three cards even when the feed has no reports; the previous compact combined strip has been removed. (`GameSupportRow`)


- **In this forecast** (small, 3) is the compact context: the saved date as ordinary text with its time smaller beneath, the one relationship that matters — news can be newer than the game being explored, and the forecast is fixed — and `See inputs`, a borderless row that opens the real saved inputs and their provenance. A comparable reference forecast is not connected, so there is no measured comparison to show.
- **Around this game** (large, 8) is the feed. The stories are read in a vertical adaptation of Material's uncontained carousel: one full story and the edge of the next — the peeking story is masked at the boundary, never shrunk — finite, snapping, never advancing on its own, on a transparent carrier so the stories' 8 corners and the panel's 12 never nest as borders. New reports wait behind a count until asked for. `View all updates`, previous/next and a readable position sit under the browser; at large text the stories become an ordinary growing list. Four quiets are told apart: no source, connected and quiet, not current, filtered to nothing.
- **What could this change?** (medium, 5) follows the selected report into analysis: up to three concrete follow-ups from the report's declared kind — never its wording — each a complete clickable row on the panel's own inset, a question and a small arrow in its own target, no resting outline. A follow-up prepares a draft in the conversation's composer, tied to its report; it never sends, changes a filter or runs a simulation, and a draft someone is already editing is kept. `Is it in this forecast?` is answered from the record. An action that would need missing data is left out rather than shown disabled.

The content sits on one rectangular grid (`SupportGrid`): 32 between panels (40 when there is room, 24 between stacked panels), with the shares taken after the gaps and the row keeping the content's own margins; 32 inside every container on a roomy desktop and 24 when constrained; headings, metadata, controls and story text on one left inset; 12 from a heading to what supports it, 24 from a header to its tabs and 16 from the tabs to the stories; stories with 24 inside and 16 between, each story's height measured from its own text so the tallest sets a frame that stays put while browsing; 16 of vertical padding on every follow-up row. The type follows the shared hierarchy (`QuantlaySupportType`): the panel title 24/32, the right panel's 20/28, a story headline 18/26, summaries and questions 16/24, actions 16/22, secondary context 14/20, metadata 12/18 and eyebrows 12/16.

### Softer corners on the square shapes

The corner scale every rectangular surface draws from is softened: controls and story cards at 8, panels and support containers at 12, sheets and the tools at 20 (`QuantlayShapes`). The expressive shapes — arch, one broad corner, the lean, the weather's outline — keep their own geometry; it is the plain boxes between them that lose their edge.

### The weather wears its condition

The kickoff weather takes the outline its condition suggests: a sun's scallops for clear, a cloud's few billows for rain, six arms for snow. `WeatherBorder` is one shape with three knobs — how many lobes, how deep, and whether they gather on top — and `forCondition` maps the surface's own condition codes onto them. An unnamed code keeps the resting square rather than guessing. Hovering settles the lobes to zero, so the card becomes a plain rounded square while a reader is actually reading it, and the card is square because these outlines are radial: stretched into a 4:3 field a flake stops looking like a flake.

Two rules keep the shape from eating the reading. The lobes only ever bulge **outward** from the resting radius, which bounds how far the outline can ever intrude. And they fade to nothing in the direction the reading occupies — the top-left corner — with the room they need taken only where one actually grows. A uniform inset for the deepest lobe would pull the whole outline in, including the corner the words sit in, and clip text with a shape that never touches it.

A matte film sits over the scene — the page's own surface at about a quarter, painted inside the scene's own document so it covers the widget and nothing else — so the sky reads as material rather than a lit screen, and the numbers stay the brightest thing on it. It is informative, not a display: the intensity is turned down on purpose. A Flutter layer over the platform view was tried first and floods past the outline, because platform-view overlays are composited outside it. The vendored widget is a 4:3 card capped at a reading width; inside the outline it is made to fill the whole square field, so no blank band is left beneath the scene for a film to sit on. The scene stays mounted while the page is on screen: gating it on the route being current or the card being in view remounted the WebGL scene — a fresh context and a black warm-up — on every dialog and every scroll past the card, which read as the weather going black. Only a hidden tab drops it. The outline's lobes scale with the card, from their stated depth at 320 across to twice that on the largest cards, so the condition reads the same size it is drawn at.

The venue holds the other half of the pair. It does not change, so it takes the steady form: one elongated rounded block beside the shifting one. That is the tension Material asks for — a shape that moves against a shape that does not.

### A hover lights the shape you are pointing at

Navigation highlights are the destination's own silhouette, drawn as a soft shadow the mark sits in: hovering the capsule lights a capsule, the circle a circle, the hexagon a hexagon. The halo is clearly larger than the mark — the same shape scaled by one factor on both sides, so a square never becomes a rectangle — filled in the hover tone and feathered outward by a shaped blur. A rounded box around the icon and its label would be a different shape from the one under the pointer. It lives inside `ShapeMark`, so every arrangement that draws a mark highlights the same way: the tray, the compact header row, and the overflow list. It is positioned rather than laid out, so it can sit outside the silhouette without ever moving a label when a pointer arrives.

### The tools lean

Historical treatment: the live build selected by the user on 24 September 2026 uses the rounded neutral chat treatment described in [chat-dock.md](chat-dock.md). The lean below remains an optional shape helper, not the current chat default.

The game tools wear Material's slanted shape: a rounded surface sheared about its own centre, so its ends lean instead of standing upright — softened to a lean of about a third of the bar's height at each end, enough to read as leaning and no more. `SlantBorder` states the lean as a fraction of the shorter side, which is what makes it read the same on a shallow bar as on a square card — a lean measured against height disappears on anything wide. The corner radius follows the reference's proportion, about three tenths of the short side; more than that and a bar this shallow just reads as a pill. The open tool takes the same lean, so the fill inside the bar agrees with the bar.

Two implementation notes worth keeping. A `BottomAppBar` cannot carry this: its shape exists to cut a notch, and its own fill stays rectangular whatever outline it is given, so the bar is a shaped `Material` instead — nothing here has a notch. And the shear moves the top and bottom edges apart horizontally, so the path narrows its body by that much first; otherwise the leaning ends would fall outside the room the bar was given. `SlantBorder.insetFor` reports that room back, and the tool row keeps clear of it.

The lean carries no meaning. It is not direction, state, or confidence, and the marks and labels inside a leaning surface stay on the upright axis.

### The tools leave for the conversation

Opening the conversation does not stack a sheet on the tools bar; the bar leaves by the foot as the sheet rises, and the sheet stands where the bar stood, with the bar's own margin. Closing the sheet — by scroll, escape or its own control — brings the bar back the same way. Inside the sheet, the composer is upright at rest and morphs with focus: a slight lean, the tools' form at a fraction of their angle, edge and shape moving together (`composerLean`), settling back when focus leaves. The text keeps clear of the leaning ends throughout; `LeanRoom` lays it out against the lean at the composer's own height rather than a guess.

### One foot, every page

The page foot is the same everywhere: `Track record`, `Model`, `Support`, the appearance menu, and the line that says what the product is. It owns its own explanations rather than taking callbacks, so a route only has to place it, and the one link it leaves out is the page you are already reading — the game page does not offer "Game explorer". It scrolls with the page and, on a game, ends clear of the floating tools.

### Dim, not a barrier

Opening the conversation dims the game behind it — the whole screen, header and band included, in the same wash the player and brief sheets lay over the page (a Material scrim at .28 in both themes), so a game page has one dim. It never takes a pointer. That matters: the sheet is non-modal, and scrolling the page is how it is dismissed, so a barrier would break the gesture that closes it; the navigation stays available under the wash. The walkthrough's spotlight scrim is its own and is not this dim.

### The card that answers "who is available"

The game page's availability card is not its own design. It is the feed component the rest of the product uses, fixed to one matchup: this game's reports, plus any report naming the away or the home side. Because the scope is fixed, there is nothing to pick between at the panel level, so the card spends that room on a Material tab row — All, away, home — and one short fade between sides. The header carries the source's own state and the time it was last checked, which is the only honest thing a feed can say about itself when it is quiet.

What it will not do is guess. A report is a team's report because the feed declares the team, and an availability report because the feed declares the kind; neither is inferred from wording. A quiet card says so once, in one line, and shrinks to its content — the old arrangement spent most of its height on an icon, a paragraph and a generic action, which is a lot of room to say nothing.

### Familiar conversation controls

The game chat and What-if are conversations first: one composer, answers on the reading surface, results in containers only when they need a boundary. The composer is native text editing — Enter sends on a keyboard, Shift+Enter breaks a line, an input method's composition is never sent mid-way, a touch keyboard's Enter is a newline and the visible Send action submits; an empty draft cannot send. The draft survives closing the sheet, changing route and an edit, and a suggestion goes into it without displacing what was already written.

Every turn is pinned to the scope it was answered in — game and saved forecast, the question in view, any player, build, matchup or attack brought to the chat — and says so in a small line above the answer; changing the page afterwards never rewrites it, and a turn from another context is marked as such with a way back. Above the composer the same line says what the next question will be answered in. Each answer carries its actions in the flow, reachable by keyboard and touch: copy as plain text, edit the question (an explicit state; the submission is a new turn that names the original, and the original keeps its result), regenerate (the same pinned scope narrated again, never a replay of what the page did), pin. A new conversation starts a fresh scope and keeps both the draft and the earlier turns, which the history dialog lists by conversation and where the surface says plainly how long they last. Display history lives in the interface; durable records belong to the owner and are reached by reference through the StateBlock virtual backend, a read-only metadata boundary that admits reference manifests and never bodies. No transport for it is accepted in this build, so the conversation is held for the visit and says so rather than writing a private copy. A result can be asked about from where it stands: the game page's distribution and a What-if result each put the question or a reference into the draft and open the conversation, and nothing runs until the person sends. Stop means the answer stops; there is no server job to cancel and none is claimed. The guide is a fixed phrase set today and the transcript says so; the composer, turn identities and result identities are ready for a streaming assistant and typed tool calls without changing shape. Capability map: [conversation-capability-map.md](conversation-capability-map.md).

### The bar carries the colour, the chat stays quiet

Historical palette: the current chat inherits neutral site surfaces, matching deployed build 20260924012146. The Roman Clay description below is superseded for chat; see [chat-dock.md](chat-dock.md).

The game tools bar contains Builds, Chat and Saved. On phones and compact iPads it spans the bottom edge of the viewport, with three equally sized, labeled actions. It stays visible while the page scrolls and uses the same clay fill, foreground and selection colors as the desktop toolbar. The page reserves space for the bar and its safe inset. Large text increases its height so labels remain readable.

Roomy desktop windows retain the floating toolbar and its leaning outline. Both presentations use targets of at least 48 logical pixels at elevation 3. Opening a full-screen tool or the conversation replaces the bar; closing it restores the same actions. Game selection and guidance remain in the page without duplicating Builds, Chat and Saved.

The tone is plaster, not paint. Both themes take it from Portola's Roman Clay collection, sampled from the centre of the official digital swatches and recorded in `docs/roman-clay-palette.json`: **Society** over bone, **Poe** over carbon, each with the next step of the same plaster — **Sebastian**, **Meritage** — behind the open tool and along the bar's edge. Two rules keep it calm, and `test/theme_test.dart` holds them: the fill stays under about a fifth of full chroma, and it sits a clear step in lightness away from the surface behind it. A bright tint at the surface's own lightness is exactly what vibrates; the earlier dusty rose sat four points of lightness from bone at twice this chroma. The chat sheet is neutral throughout: the composer is the lightest surface on the sheet with a plain edge, the user's messages sit on a neutral tone, and the only accent inside the conversation is the send action. Colour marks where to act, not where to read.

### Tension, not outlines

Panels no longer carry borders. Each block is a filled surface on Material's corner scale, and structure comes from spacing and from the shapes themselves. The venue pair is where the tension lives, in the sense of Material's shape principles: the weather keeps its squared card, and the stadium sits in a round porthole beside it. Round against square is the whole statement, so nothing else in the panel competes with it.

The porthole is a fixture, not an instrument. It has no zoom controls and does not drag; it frames the venue and holds still. On narrow widths the two stack, weather first. Neither shape carries a caption: source credits live in the data-provider section, not on the panel.

Kickoff conditions come from the sourced forecast saved with the snapshot when one exists, otherwise from a live Open-Meteo reading carrying its own provenance for the data-provider section to credit. Neither is an input to the saved simulation.

### Switching games

Above the grid, the saved games use the existing Material multi-browse carousel: 88px strips, the same weighted slots and snapping, opening on the active game. Each strip uses the hero's two team-color fields, inward imagery, outer codes and Away/Home roles. The shared six-pixel outline and a stable clay/coral selection edge keep the hero, homepage carousel and explorer carousel consistent. No matchup shape is presented as a team tensor projection.

Each slot now draws one item whose presentation follows the room it has (`MatchupRail`, [matchup rails](matchup-rail.md)): the game's own chunky X or thick O at the trailing edge — assigned from its id, carrying no meaning — a compact two-team tile in a middle slot, the readable card in a wide one. The weighted carousel hands each child its live extent, so the item morphs continuously as the row scrolls, and reduced motion resolves it to one of the three settled forms instead. The same rule runs the homepage's Saved games row, with readable cards, and the game page's band.

Team media remains local, with source and digest recorded in `assets/teams/index.json`. The shared component uses verified season-specific helmets when available and the admitted dark-field team logo otherwise. Missing images retain the team code. See [tactile navigation and matchup media](tactile-navigation-matchups.md) for scope, missing-data behavior and asset requirements.

The row is finite. It used to ride a ring so the strip was never half empty; the weighted carousel lets the last games expand instead, so every game is reachable exactly once, and a short week takes the leading weights only — never an empty token slot, never the same game twice.

### The title is the list

On "What happened" the game's headline is the picker. It anchors a Material menu — a quiet raised container with small corners, the week's games one to a row with their finals, the open game marked with a check, eight and a half rows before it scrolls — and a small arrow beside the title says it can be changed. The labelled, outlined field that used to sit above the title is gone: the title reads as a title. (`_GameTitleMenu`; `menuTheme` and `menuButtonTheme` carry the container and row styles app-wide.)

### The games stay with the header on a game

On a game the saved-game strip is a band of the header beneath the live feed (`GamesBand`): what scrolls goes under it, so the strip is never lost to the page it switches, and its height is fixed so the page keeps the room before the catalog has been read. The week does not carry the band — its games section already lists the same games at full size, and a second copy under the header was redundant.

The band is the other games. The title already names the game being shown, so that game is left out of the strip, every tile is the same compact size, and the strip opens on the game that follows the current one in the week so the neighbourhood stays put when a game is switched. An open conversation dims the band with the page. The Saved games row on the homepage is fitted rather than proportioned: readable cards of 300–400 with as many neighbours as the rail holds, then edge tokens whose glyphs sit on the media boundary with their labels on the captions' line ([matchup rails](matchup-rail.md)).

### The explorer grid

The explorer page is a grid of bordered blocks rather than one column. The trajectory is the hero in the top left, in the same format the lead card uses. Beside it are the venue blocks, then the questions and the counts; beneath are the distribution and the path controls. The grid engages at 900 logical pixels and the stacked column serves narrower widths. There are no side rails.

Two blocks come from the tool-ui templates. The weather widget keeps the template's regions, a header with the location, the current conditions with one of thirteen condition codes, a one to seven day forecast strip, and the reading's own metadata. No forecast source is connected, so it says so and shows the venue's exposure instead, because a fixed roof decides whether a forecast bears on play at all. The geo-map runs Leaflet, the library the template is built on, bundled locally beside the Three.js renderer and hosted through the same interop seam: `renderer/venue_map.js` exposes mount, update, resize and dispose, and the Flutter side sends markers, routes, viewport, zoom control, basemap URL and the theme's colours as JSON. It plots the home stadium and the visiting city with the trip drawn between them, over a themed CARTO basemap that follows the app's brightness. Off the web, and if that bundle cannot start, the same state renders as a graticule with the markers projected onto it, so the pane never goes blank. Venue coordinates are published geography held in `venue.dart`, not model output.

### The three positions

Below the lead card sit three positions that change with the visit rather than three fixed product panels. On a first visit the section is "Three ways to explore" and each card is one thing worth trying: ask a football question, change one assumption, see where the result landed. Each card is a chart preview in an expressive frame, then a stable reading area with a headline, a one-line excerpt, and an action that opens a prepared question, a supported scenario, or a completed game.

Once the introduction has been seen the heading becomes "Latest from Quantlay" and the same three chart formats carry current analysis, with "Explore the basics" available to replay the examples. The visit decision comes from the introduction controller, so it holds for a whole session.

The chart formats are a distribution with the matching outcomes highlighted, a baseline and a what-if distribution on one scale, and a pregame range with the actual result marked. The highlighted band uses the coral selection accent, the what-if uses the scenario role, and the result marker uses the realized role, so the marks inherit the product's existing meanings. A radar chart was considered and rejected: these three questions are explained by distributions and result markers.

Frames are this product's reading of arch, slanted and clamshell, not geometry quoted from Material. Each frame reports the inset its curves consume and the chart draws inside it, so every mark stays visible while the shape opens on hover or focus. The reading area never moves.

Where a source is missing, a card says so rather than showing a finding it cannot support: the scenario card states that a comparison between forecast updates is not connected, and the result card states that no completed game is connected, keeping its pregame range with no marker. The preview series is a deterministic sample and every card's description says sample.

### Progress

Loading uses one indicator rather than the stock spinner: a coral arc that travels all the way around a muted track, with the five destination silhouettes cross-fading at its centre, so a load reads as this product arriving. The arc opens and closes as it travels while indeterminate; with a known value it holds still at that value. Below 48 logical pixels the ring appears without the mark. Reduced motion holds both still, showing a quiet track and one silhouette. The indicator carries the label of whatever is loading, and its percentage when known.

The same treatment covers the web boot screen, before any Dart runs: `web/index.html` draws the ring and the two custom silhouettes as inline SVG with CSS animation, from geometry generated to match the Dart borders, over the same charcoal ground with the coral accent. It stays dark because the app opens in dark mode, and it respects `prefers-reduced-motion`.

### Players in this view

The featured banner no longer strands its two marks at the seam. Each half opens with its mark beside its code, name and role, high in the field where the arch still leaves room, and beneath them sit the players in this view: one featured and two quieter portraits per team, each with one figure. The figures are the product's own — the simulated chance of clearing a referenced receiving-yards line, the simulated touchdown chance, the recorded 2025 targets — read from the saved population and the recorded workload (`PlayersInView.resolve`), and they follow the selected market: a receiving line features its player and turns both halves to receiving lines; a touchdown market turns them to touchdown chances. A sportsbook price, when a verified quote exists, sits on its own line marked `book`; it is never folded into a chance. Icons carry meaning, not decoration — a target for involvement, a rule for a line, a football for a touchdown — and there is no lock, because this view has no coverage data. `Record —` is gone until there is a record to display. Everything is laid from the card's path (`MatchupHeroField`): the identity high in the field, the strip on its floor under a small `PLAYERS IN THIS VIEW` eyebrow, and a half that cannot hold a portrait with its two lines keeps the identity and leaves the strip whole; a full name shows whole or not at all. Fixtures use sample values that say so above the strip (`SAMPLE VALUES · NOT A FORECAST`) and in every accessible name.

### The matchup card

Each matchup is a small editorial cover rather than a repeated trajectory fan, which is what made the row hard to read: the full trajectory visualisation belongs in the game explorer. The top of the card is a tightly composed image, its two sides facing inward, each over the Portola pigment that team is laid in — chosen so its hue stays within 12° of the team’s published colour and so the tone is not one the site chrome already wears — with the secondary colour kept to a 2px accent. All text sits beneath the image on a solid surface, so a title stays readable across any team's photography.

Starting tokens: 6px shared outer corner, thin neutral outline, 12px image inset, a 1.6:1 image area, 20px of horizontal content padding, 16px between image and title, a 22px title allowed two lines, 13px supporting text, and a 16px gap between cards. The card's height is measured from the longest matchup in the row so neighbouring image areas stay aligned and a wrapping title never shifts its neighbours.

The media uses the hero outline at each existing size. A selected edge, label and keyboard focus ring provide emphasis without changing the silhouette, crop or slot. Navigation retains its independent geometric destinations and brief press-and-settle motion.

Tapping a card opens that game, which is what this product's cards have always done, and also marks it as current. There is no first-tap-select, second-tap-open behaviour.

Verified helmet portraits and saved-season records are not supplied; the scene uses sourced team logos and an explicit missing record. Identity colors come from `quantlay_team_identity.dart`, imagery and full names from the shared media manifest. That section is one carousel in two directions. On a phone it runs vertically: a band of three uniform rows and a glimpse of the next, snapping inside its own height so sixteen matchups do not stretch the page, with no expand control because the band already reaches every game. Above 600 logical pixels it runs horizontally as cards. The partly shown row keeps its full layout and is clipped rather than squeezed, and row height is measured from the longest matchup so the band has one snap distance. The carousel's item extent targets 320 pixels and divides the available width, so the number of cards on screen follows the space with a 64px glimpse of the next. Rows carry the same thumbnail, title, kickoff, readout and selection language as the cards, with the same hero outline. The full grid remains available on the wide arrangement. Navigation and component styling resolve through central theme roles. No Figma files were changed.

All original SVG exports retain their bytes in `assets/figma`. Flutter rendering tints come from the semantic theme palette. Game charts remain illustrations, not live model outputs. A model or data service is required before sample copy and fixtures can become actual forecasts.

The development inspector uses Flutter logical pixels. Preview sizes contain the actual page under separate MediaQuery constraints. The grid overlay and region outlines do not intercept input. Appearance supports dark, light, and system; Visual system exposes the reference states, selected fan-tail wordmark, aperture mark sizes, and four earlier wordmark studies.

Roboto Flex is bundled locally from the [official Google Fonts source](https://github.com/google/fonts/tree/main/ofl/robotoflex), with its SIL Open Font License in assets/fonts/RobotoFlex-OFL.txt.

## Static publication identity

The public identity is a static serif **Quantlay** wordmark. Its Q is an aperture with an origin dot and three outgoing fan strokes. The letters are outlined from the bundled OFL Newsreader, so the lockup keeps its geometry as it scales and never waits for a font. Ink uses the navigation’s warm neutral; the strokes retain the original `primary` teal and the origin uses clay. A separate clay lattice appears only on wordmark hover, bows around the Q and fades around the text. The persistent lattice now belongs to navigation: it bends toward selection, leans temporarily toward a hovered destination, and clears the icons and labels. Carbon and warm parchment keep their existing theme roles.

The shared header shows the full lockup when its brand slot has room. Below 120 logical pixels of brand space it uses the standalone aperture Q. The standalone mark loses its dot below 20 logical pixels and gains slightly heavier strokes. Browser tabs and app icons use the same simplified Q on a mineral tile. The loading screen uses the full wordmark. See [the brand assets](../assets/brand/README.md) for vector sources and regeneration commands.

The logo is static identity art, not a model visualization. The earlier Roboto Flex classifier studies remain in Visual system. The retained tensor object remains in Masthead lab and the Universe study, where it is explicitly tied to its source data rather than paired with the public wordmark.

The original globe SVG is preserved. Developer-only Masthead lab retains all 28 principal sections and verified native motion for inspection, with separate display scales for the velocity-space glyph and state trajectory. Its source readout documents that saved endpoint interpolation is a viewing choice.
