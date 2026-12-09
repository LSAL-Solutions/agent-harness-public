# Game fan and week results

The game fan now occupies the opening laptop viewport beneath the persistent 64px navigation and 52px game strip. The existing site palette, team pigments, backgrounds and typography remain authoritative. Shared chart/carousel geometry carries the new layout; this is not a separate page theme.

## Game fan

The Games masthead now uses the shared `QPageMasthead` title role, with the walkthrough beside it. Its compact spacing is shared by the masthead primitive, and its controls retain the same footprint while loading. The title is part of the viewport budget and follows the shared left inset. The lower analysis band gives up market rows first while keeping its filter and chart axes visible; very short windows scroll that band.

The standalone question button row and Create view button have been removed from the chart. The fan keeps a 240px minimum plotting area, a selection summary, and a lower band containing the normalized distribution and market table. Chart padding stays 20px across and 18px down, with a 20px band gap. Below a 720px window the lower band scrolls instead of shrinking the plot or its padding. The mobile header starts compact.

Dragging creates a margin window snapped to Q1, halftime, cumulative Q3, regulation or final. The exact-range dialog provides a touch/keyboard equivalent. At most two windows are joined with AND. The condition is written in football language and saved against the exact retained run. Saved views, query clauses, selected counts and the displayed sentence use the same condition object.

Every count uses the full retained population. The drawing sample only controls paths on screen. The persistent analysis worker evaluates selected markets together and returns compact counts. Results are cached by snapshot and conditions; failed rows retry individually. Conditional results below 200 eligible games say “Too few” with their count.

The lower table has 36px ruled rows and its own vertical carousel. It can show game, team or player markets. Priced markets sort first; conditional probabilities are never sorted by an apparent edge or compared with the kickoff price. A wholly unpriced group omits price/gap columns. Mixed groups say “no price” in the appropriate cell. The population curve always remains beside the selection curve, each normalized to its own total.

## Week results

The week block is the week cutover strip (`lib/widgets/week_cutover_strip.dart`, 2026-09-24). It replaced `WeekResultsAccordion`, which is removed together with its settled layout (`WeekSettledLayout`), its recap builders (`WeekSummaryCard`, `WeekCountTiles`) and the result ordering it alone used. It sits directly under the hero card on every size. The What happened page keeps the two painters it shared (`ResultSplitBand`, `MiniDistribution`, now in `lib/widgets/result_split_band.dart`).

The strip is one dark card for the week the slate is on:

- **Title and tag:** where the week is (`Week 3 · THU 8:15 PM`, `In play · 4 LIVE`, `What happened · ALL FINAL`).
- **Bars:** one per game in kickoff order, with a wider gap between kickoff slots. A bar rises as its game is played (to come, in play, final), so it reads without colour. Live is the live colour. Clay means only could not link. Hollow means nothing saved, or a reading. A linked final outside nine in ten of its saved forecast carries a bone cap: where the outliers sit.
- **Sentence:** the week in words, only what is on the strip.
- **Readout:** the selected game's two small crest marks (identity in a small mark, never a field of club colour), where it stands, and the way in. "Open game" goes to the Games page; "What happened" goes to a final's settlement.

Tap a bar, run a finger along the strip, or use the arrow keys to read a game; open it from the readout or with Enter. Nothing scrolls inside the card, and it sizes to its text.

It renders from the feed's week entry (see `docs/handoffs/live-feed-and-header.md`, "Week cutover"). While the feed serves none, it renders the page's own reading of the scoreboard: the published week, else the latest saved week. The reading's tag says FROM SCORES, its spines are hollow, and it never claims a link. A fallback that cannot be seen is a substitution.

## Data boundary

The shipped `assets/briefing/review_receipts.json` remains empty. Its existing contract requires verified event identity and pregame publication evidence, not an issue timestamp alone. Until those receipts are imported, production finals can show the result and saved forecast split, but cannot claim a verified pregame percentile or settled claims. Tests supply explicitly labeled receipts; these fixtures are not shipped as production evidence.

## Verification

Native checks also assert that the initial card is open, that resting columns fill the container evenly, that all settlement facts fit at the default size, and that the Games title inherits the shared font and size. They cover full-population ranking, default selection, kickoff order, marks, fixed row geometry through hover, short unlinked cards, mobile paging, saved views, conditional markets, worker arithmetic, hero viewport sizing and existing interior rails. Browser coverage exercises laptop/phone, light/dark, animated/reduced motion, kickoff and surprise modes, and settlement navigation without a document reload. The 102 native checks passed; the 18 affected viewport/fan checks passed again after the final title alignment and short-panel adjustment. Four results-strip browser journeys and three fan browser journeys passed, and analysis is clean. Screenshots are preserved under `docs/evidence/week-results-2026-09-21/` and `docs/evidence/game-fan-2026-09-21/`; logs remain under `/tmp/quantlay-*`. This change is prepared locally; it does not publish a new production release.
