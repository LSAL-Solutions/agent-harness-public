# Game page evidence treatments

These changes follow the expanded-market-row, “The read”, and three-players-per-side boards. Existing page grounds, chart geometry, and player portrait styling remain in place.

## One game field for every question

The question rail, saved/combined views, market filters and player-market rows all keep the same final-margin path field and linked “Where they land” marginal. Selection changes matching game IDs and exact counts; it never swaps the hero to another measure or chart. Player statistics remain filters on the saved games, not invented player trajectories. The obsolete `population_rendering.dart` distribution replacement has been removed. Expanded market rows retain their own histogram/curve treatment.

## Expanded market row

Only opening a threshold row mounts `MarketRailExpansion`. It draws a 110px histogram touching its 56px empirical count curve on a shared linear x axis. Both use the row's full retained population. The sizes live in `QuantlayChartTheme`; text and insets use inherited roles.

The marker selects the same exact question as the explorer. Player yard lines move in half-yard increments; points and reception counts use whole increments. Pointer movement snaps immediately, arrow keys step, Shift moves five steps, and double press restores the opening contract (including a book's half-point line). Movement stops at the realized support. Strict/inclusive comparisons and push rules are preserved.

The row remains in its original place while its label, model count, gap, histogram split, curve dot and caption update. The book dash keeps the original line and probability. Its source, line and margin-removal status remain explicit; a moved threshold does not acquire the opening quote. There are no family switchers or additional controls in the expansion. Boolean markets retain a static count instead of inventing a movable line.

## Rates, Zones, and the read

`AttackMatchupPanel` lays both states in the same `IndexedStack`, so their outer surface uses the larger natural extent in either state. Hidden content is not exposed to accessibility. Existing run/pass chart positions and data are unchanged. Their paired containers use the same surface step and hairline, with the shared 24/8px axis-origin corner treatment.

`AttackReadData` receives only the recorded attack evidence already drawn in Rates. It deterministically names the largest run lane, largest passing band and smallest displayed attack share, with exact percentages and a sample count when below sixty observations. It neither reads the simulated population nor infers future play. Every figure carries its table-cell numerator, denominator, channel and side. A paragraph longer than ninety words, incomplete comparisons, or samples below sixty are omitted in full.

The aside sits below both charts and above Sources. It uses the shared `read` type role (15px / 1.62), shared spacing, and the lower-left axis-origin shape. Dotted figures show their receipts and highlight the corresponding existing bar; Check every figure steps through the bindings. Ball-side changes rebuild the read from that side's exact tables, not the illustrative numbers on the board.

## Players and the connected sheet

`playerDirectory` is the shared ranking for the page and existing `GameBriefSheet`. Each player has one representative saved line: prefer an in-band line, then absolute disagreement, with deterministic ties. The page shows at most three qualifying players per team. Fewer qualifiers remain fewer cards. No carousel or nested list scroll remains on the page. Below 900px the sides stack. The original photographs, arch geometry and card labels are preserved. Portrait backgrounds inherit the existing pale team companion in light appearance and the standing team pigment in dark appearance, both with the existing trowel texture. Probability arcs use the team’s secondary identity color, adjusting only its lightness when needed for contrast against the textured ground. The page cards and connected player sheet resolve through the same `PlayerPortraitColors` and `QuantlayMatchupStyle` helpers.

All N players opens `GameBriefMode.players` in the connected sheet. Search stays pinned, ranked rows retain team/status labels, and sticky team headings follow the ranked groups. Tails, saved lines with unverified bands, recorded-workload-only players and roster-only identities continue in the list. Sample calibration remains labelled; unverified lines never earn page cards.

A card or list row opens the existing `PlayerBrief` detail state, using its exact representative line. Back always reaches the list, including when detail was opened directly from the page. Search and scroll position survive the round trip; changing games clears them and disposes the old player analyses. No second player sheet or route was added.

## Shared hero header and viewport

`QuantlayHeroHeaderTheme` owns the header geometry, text roles, stage transition width and sky-derived control shade for both the landing and game pages. The game reader uses a compressed 120px desktop header (180px on narrow screens) while preserving the established 38px identity, crest sizes, centered conditions, weather icons and scene palette. Landing retains its larger scene. Both collapse through the same renderer; landing's pinned header is bounded by its own hero and leaves before Explore Quantlay.

The desktop opening chart uses the measured space remaining below navigation and the game header. It reserves the visible dock plus inherited bottom spacing, measures the footer and hit targets, and gives the remaining height to the existing final-margin field and its marginal. Taller windows can grow the plot to 520px. Large text and narrow layouts retain natural scrolling rather than shrinking their labels.

The same `WeatherStageAxis` carries actual forecast time shares into the seam and smooth sky transitions, including very short stages. Adjacent sky colors ease across 8% of the width; daylight before a night stage draws a twilight companion from that forecast's actual palette rather than the card's paper. Controls take a darker shade of their local sky. The dark dome palette uses warm charcoal and quiet roof marks from shared hero color tokens; its header geometry is unchanged. None of these rules name a matchup. Multi-stage forecasts add the same one-time second walkthrough step on each page: “The sky moves left to right through kickoff.”

## Checks

Opening-header checks cover 1280×720 through 1920×1080, card/dock clearance, preserved text sizes and all 32 teams’ portrait palette/marker contrast. Focused Dart tests cover exact counts, threshold snapping/reset, fixed quote references, shared type inheritance, portrait preservation, ranking, sheet search/scroll restoration, recorded figure receipts, and stable Rates/Zones extents. Browser checks cover both themes on 1512px desktop and 390px phone layouts. Evidence screenshots are in `/tmp/quantlay-hero-palette-review/` for this session.
