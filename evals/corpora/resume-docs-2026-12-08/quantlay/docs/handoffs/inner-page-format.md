# Shared page format and game reader — 2026-09-20

Local implementation only. The live server stays running; no deployment or commit. The user reviews the interface.

## Shared format

`lib/layout/page_format.dart` owns the page width, responsive insets, title choice, compact chart sizing and 2:1 supporting columns. The landing page's `FeaturedLayout` is now an alias to that format. Game, review, guild and what-if readers use the same frame/typography system. `GameHeroCard` holds the landing hero's shared weather/material shell; `GameQuestionControls` holds the reusable compact quick-filter family.

## Game header and chart

The latest user follow-up removes the duplicate matchup title, question chip, count and share bar beneath the weather band. `GameContextHeader` contains only the compact 84px venue scene. It fades and shrinks between 120–200px of page scroll, leaving no sky sliver or replacement dark strip. The team logos, abbreviations and centered stadium/kickoff reuse the landing scene painter and kickoff-bound weather source.

`GameOutcomeExplorer` sits above the supporting columns, across the available page width. It presents questions in a 260px rail, retained paths in the middle and a final-margin histogram on the same vertical axis. The two plotting areas now divide the available width 8:5, excluding the axis labels and gutter; both are 360px tall on desktop and centered alongside the question rail. The side-chart title occupies its own row below the hover hint. `QuantlayChartTheme` owns these dimensions and the shared chart palette, and `QChartCard` owns one warm paper surface with zero elevation. The scene and card share outer edges, a square join and one 1px hairline; only their external corners round. The scene paints an opaque lower edge, with no transparent fade landing on a separate card. Narrow layouts use a horizontal question rail and put the histogram below the paths. Shared role tokens supply typography, spacing and action shapes. Carousel navigation sits below the chart rather than occupying its heading area.

Hover/focus previews the question without changing committed counts. Clicking commits. Combining two questions applies an actual intersection through the existing market-query engine. All questions, histogram bins and conjunction counts use the complete retained population; only the path drawing uses the stable 512-path display sample. Overtime is a full-game boolean question based on the retained regulation-tie flag. No invented joint probabilities or new sportsbook settlement claims.

Selected path navigation, pinning, opening the quarter summary, checkpoint controls, the matchup carousel, advanced market filters and walkthrough anchors remain connected. Weather details use compact text from the same kickoff source rather than the oversized weather tile/map.

## Scene text and clocks

The scene uses shared legible text/backing, tinted condition segments and a bounded replay icon. The user accepted the updated colors. The shared text shelf uses 4px bottom padding so the landing hero still clears its dock at the tested laptop sizes.

`GameClock` formats kickoff in the stadium's IANA time zone, using a 12-hour clock and the date-specific abbreviation (for example `Mon Sep 14 · 7:15 PM CDT`). All 32 home venues declare a zone, including Arizona's non-DST zone. Display no longer depends on the weather API's GMT metadata or on whether the weather has finished loading. The slate remains explicitly Eastern and shares the same clock formatter. Stored event timestamps and weather-hour selection are unchanged.

## Shared carousel treatment and chart help

The existing slate cards, quiet game chips, player strip and question controls inherit `QuantlayCarouselTheme` and the shared carousel geometry/motion. The edge is a darker version of the page background, identical for hover and focus. Rounded hover corners, the selected leading arch and the outer focus contour distinguish states. Existing team pigments, portraits and chart selection colors stay intact. There is no extra card, elevation, drop shadow or hover scaling.

Partially visible slate cards now resize their existing artwork instead of substituting a blank block or mounting a second card. Captions reserve their original height as they retire, so the rail does not jump during a transition. Quiet chips center their contents vertically and horizontally; narrow previews retain the team crests while text only appears when the complete matchup fits. Both the calendar and its keyboard focus order keep one widget per game.

The chart footer now has one **Show me around** entry point. It combines reading the paths/counts with the existing controls walkthrough; the separate **How to read this** button is removed. Its path anchor is the bounded plot, and tooltip placement reserves enough height for the guide controls on small screens.

## Verification

Latest carousel/help follow-up: 38 targeted nonvisual checks pass across the carousel, slate, outcome chart, workspace, existing card interactions and combined desktop/phone tour. Static analysis of the 15 affected files reports no issues. The chip-center checks cover 1440, 834, 390 and 320px layouts, including 2x text. Previews retain two team images, the same pigments, one card per game and a stable rail height. The running local server accepted the latest save (`Reloaded application in 752ms`). No browser or visual comparisons were run for this follow-up.

- Static analysis: 19 affected files, no issues.
- Targeted nonvisual tests cover chart dimensions and 8:5 alignment, query/hover/conjunction behavior, header collapse, laptop hero fit, workspace layout, slate calendar, game-day weather and venue-local time including DST and GMT API metadata.
- Before the latest chart/scene refinements: 81 targeted tests and 38 review/guild/what-if/walkthrough tests passed.
- Visual-test note: an earlier combined command inadvertently ran two existing scene golden comparisons and reported mismatches after the header changes. No golden baselines were updated and no further visual tests were run. No browser preview was opened.

## Live reload correction

The user still saw the old 200px side graph because Flutter had rejected removal of public constants on `QuantlayChartTheme`. Deprecated compatibility constants remain declared, but rendering only uses `marginalWidthFor` and the 8:5 ratio. The running local server then reported `Reloaded application in 4,031ms` and `Reloaded.` No server restart was needed. The scene-to-chart join and the proportional plots are covered by the 21 passing game-explorer/workspace tests; static analysis of the eight affected files passed.
