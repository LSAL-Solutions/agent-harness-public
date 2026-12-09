# Selected game workspace: read, ask, explore

The selected-game route follows the September 18 annotated workspace brief, independently of the homepage's Game of the Week presentation.

## Layout and context

A persistent header names the selected game, saved forecast time and current outcome. Switch game opens the existing admitted catalog. Desktop has trajectories at left and conditions/market at right. The next row holds two wider team cards and Players; matchup context, updates, and supported outcome questions fill the last row. `AlignedWorkspaceRow` shares the same column tracks and 16px gutters, measuring the tallest content before stretching each panel to a common bottom edge. Asynchronous weather and player-tab changes invalidate the containing row so it remeasures before fitting the cells. Text remains unrestricted in height; there are no fixed card heights or internal reading scrollbars.

Game tools use the shared [conversation dock](chat-dock.md): the named game and Ask first, followed by Builds and Saved. The dock expands in place, above the bottom edge. The navigation stays available, and no page content is moved to make room for chat.

The focused composer is compact. Answers can use up to half the viewport; Expand opens a full-height sheet inside the page body, with a back affordance. Keyboard and large text use the available body height. The response scrolls independently above the composer. The last answer or pending work remains accessible as a trace chip after closing.

A deliberate outside vertical scroll, outside click, Close, Escape, Back or destination change collapses the surface without canceling a pending answer. Blur alone does not close it. The mounted thread retains its draft and reading position. New answers reveal their beginning when following the conversation; older reading positions remain undisturbed. Saved answers retain their game and forecast identity.

The old floating welcome/context card is removed. Empty chat offers two small suggestions that populate the input. Player cards open a dedicated right-side detail sheet (full width on phone) showing the original player identity, historical workload and source. They do not select chat context, change the draft, or modify the selected game outcome. Surface and interaction styling come from the Material theme and `QuantlayChatTheme`; the surrounding page remains smooth.

Reference mechanics: [Material bottom sheets](https://m3.material.io/components/bottom-sheets/guidelines), [Flutter BottomAppBar](https://api.flutter.dev/flutter/material/BottomAppBar-class.html), [Flutter BottomSheet](https://api.flutter.dev/flutter/material/BottomSheet-class.html).

## Widget choices and the web boundary

- **Map:** native `flutter_map` 8.3.2 with `latlong2`. This supports the relevant Tool UI map behavior without an embedded DOM map: venue marker, pan/pinch, explicit zoom/reset, attribution, and an honest tile failure state. The full map opens through View venue. It marks the static home-venue reference rather than inventing a trip or claiming that venue geography proves a particular kickoff/roof configuration. OpenStreetMap is the development tile source; an app-specific provider can be substituted in `stadium_map.dart`. Surface and labels inherit the Flutter theme. Legacy Leaflet template files remain for their pre-existing consumers.
- **Weather:** actual Tool UI Weather Widget, vendored from its public registry. Its atmospheric WebGL treatment is a closer match to the supplied reference than the native `weather_animation` package's illustrative scenes. The upstream runtime is bundled with React and Tailwind; the Flutter `WeatherSurface` owns mounting, updates and disposal. A shadow root isolates CSS. Roboto Flex, theme ink and the app's corner radius cross explicitly. Flutter fixes the 4:3 layout so no iframe sizing or second scroll surface competes with the grid. Reduced motion disables atmospheric effects. Hidden/inactive surfaces stop effects; a native data fallback remains available if the bridge fails. Weather quantities and scene colors belong to a sourced observation, not the product's outcome palette.
- **Composer:** native Flutter `TextField`, focus/shortcuts, send/stop and the application theme. This follows assistant-ui's interaction pattern without embedding a second chat runtime. Enter submits; Shift+Enter creates a new line. Ctrl/Cmd+Enter also submits. Sending is gated on nonempty text and loading state. Attachments and a general LLM service are not connected.

References: [flutter_map](https://pub.dev/packages/flutter_map), [native weather scenes considered](https://pub.dev/packages/weather_animation), [Tool UI weather](https://www.tool-ui.com/docs/weather-widget), [Tool UI geo map](https://www.tool-ui.com/docs/geo-map), [assistant-ui Composer](https://www.assistant-ui.com/docs/primitives/composer).

## Source contract

`scripts/export_homepage.mjs` extends the existing digest-bound context export with source lane medians, matched-direction opponent observations, and identity-checked player headshots from the source media manifest. Both source repositories remain read-only. Counts and medians are copied, not recomputed or inferred. Unlisted rushing attempts remain in the share denominator. New England's middle lane is 143 of 500 recorded rushes (28.6%), with a 3-yard median; Seattle's is 151 of 564 (26.8%), also 3 yards in this source. All remain explicitly 2025 historical observations.

Receiver target counts remain attached to the named 2025 team(s), especially for players moved by the saved September 1 roster bridge. A roster bridge is not an availability receipt. Images are keyed by GSIS identity and verified against their source hashes before copying. The upstream media licensing/status is carried in the context export; no new imagery rights are asserted. Where position is absent, the card says Receiving role instead of inventing a position. Missing images have initials fallbacks.

No comparable forecast pair, verified availability feed or controlled wind/lineup scenario has been added. Those panels give an accurate status and a supported saved-game action. The selected game does not inherit an unrelated Game of the Week badge.

`assets/homepage/weather.json` intentionally has no readings. A reading must name game, forecast digest, venue, source URL, issue time, valid kickoff time and a complete Tool UI v3.1 payload. Newer weather is labeled as an update; it is never described as incorporated into the saved forecast. The forecast's timestamp is not used as the kickoff time. The atmospheric browser fixture is explicitly illustrative and exists only in the test, not in the product feed.

## Analyst result contract

`WorkspaceAnalyst` implements a small local resolver for supported saved questions, not general-purpose generated football claims. A future model adapter can select `AnswerSelection(kind, resultRef)` through `AnswerResolver`; it cannot supply chart arrays or arbitrary probabilities. The application resolves a known result reference and derives the sentence, chart, source and actions from the same saved data. Unknown references fail closed, preserving the previous valid answer.

Implemented answer kinds are Finding, Outcome distribution, Market comparison, Team observations, Player observations and unavailable. A wind or lineup what-if remains unavailable unless the corresponding scenario result exists. Explanatory questions preserve the chart; an explicit “Show Seattle wins” selects that reversible outcome view. A market follow-up uses the answered outcome, exact settlement definition, forecast identity and its own quote time. The home-win outcome counts only positive final home margins; ties are nonwins.

Every answer captures its game, snapshot, outcome, source and result reference, with player/market identity when relevant. Cancellation tickets reject late answers after stop or game switches. History and pins preserve the original answer object. An old answer can be read without changing the active game; its chart action stays disabled until Open this saved context explicitly restores that saved forecast.

No forecast is resimulated by a selection or decorative morph. The graph keeps its existing finite ExplorerMotion authority. Chat messages use a stable reading surface; sheet movement and focus transitions honor reduced motion.

## Checks

Meaningful unit/widget checks cover exact historical denominators, Seattle-win counts, result admission, explanatory-versus-view-changing intent, market follow-up, stale responses, stop, pins, player context, missing weather and mobile keyboard insets. Visual goldens cover desktop dark/light, phone, chat, player details and local tactile media. Alignment assertions check common row edges, tracks and gutters; draft and keyboard checks cover closed/open chat, outside-scroll dismissal, independent message scrolling, reading position, delayed replies, Back/Escape, resize and player navigation. Browser checks exercise real retained WebGL, player interaction, conversation history, native venue maps, the actual Tool UI weather shader, reduced motion, validation and disposal.

Checks include 200% text, 300px keyboard insets, floating dock width, side margins, and the sheet-to-dock gap. Atmospheric browser images use the explicitly labeled fixture above.

The composer remains a TextFieldTapRegion, so clicking its empty space focuses the field and pressing Send does not discard focus. The source disclosures have separate PageStorage keys from the thread's scroll offset. Carousel contents stay within their shrinking slots and expose an explicit semantic tap action.
