# The Guild: public register and support

The Guild keeps the site's five destinations, team bar, light/dark palette, and bundled Newsreader / Roboto Flex / IBM Plex Mono families. Its overview now follows the register composition in the supplied reference. The reference's specimen counts, publication claims, and design commentary are not product data.

## Composition

Every textual reader uses `QPageMasthead` and `QPageFrame`, sharing the What happened / What if title hierarchy, surface, page edges, padding and gaps. The Guild, project briefs, notebook and support page all use these primitives.

The Guild opens with a purpose statement and two working actions beside six unequal status tiles. The next row is a 4:3 pair: question table on the left, project brief list on the right. Both panels share their natural maximum height. The lower row contains ways in, contribution terms, and links to inspect the work. It stacks on narrow screens or enlarged text without nested scrolling. Desktop queue columns are question, asserted by, status and updated; narrow rows retain every field with their labels.

Questions and briefs both open the existing project reader. Reading and local drafting remain available. The old category carousel and decorative feature panels have been removed. Back preserves the overview scroll position and project draft. The underlying category in older saved drafts is retained for compatibility.

## Content and limits

`guild_content.dart` contains eight public project summaries from the 18 September 2026 handoff. They are directions and questions, not verified deployment receipts or released research results. Their actual stages and source date remain visible. The notebook retains its three dated interface notes.

The register derives its question and brief counts from this content. Assertion totals, contributor counts and negative research results are not available, so their tiles and cells say so. A dash never represents a zero or fabricated activity. No sample 14/212-style metrics from the reference are published as real.

The existing local contribution editor opens from a question or the “Draft a question” action. Public submission and contributor access remain unavailable. Drafts keep object ID, dated version, intended action, topic, sport, text and return position. Saving persists only that object on this device; exporting retains `local-draft-not-submitted` and `requiresSubmissionConfirmation: true`. Storage failure preserves the text and never claims a save.

## Support the work

`GuildFundingPage` is the public support reader. A quiet text entry appears beside settings and sign-in on desktop. On compact screens it is a housekeeping row beneath a divider in the existing navigation menu, outside the five product destinations. The page does not repeat that entry or require sign-in.

The funding reader retains the actual three directions: tracking data, historical market data and compute/storage. Neutral tracks explicitly say that targets are not published; they do not show percentages, zero balances or animated progress. Costs and reporting requirements sit beside each goal. Payments remain unavailable and no checkout action is shown. Support does not grant earlier numbers, private forecasts, research access or favourable results.

All nested readers inherit the game navigation scope. Selecting a game closes the pushed reader and opens the selected saved game, rather than changing an obscured page behind it.

## Verification

Widget coverage checks device saves, storage failures, register-to-detail return position, public support access, complete rows at 320px and 200% text, inherited type roles, and shared header/chart viewport bounds. Browser journeys cover both appearances at desktop and phone widths, including reading, topic selection, saving a local draft, Back, public support, and opening a game from its shared team bar.

## Shared shading

The Guild and support reader opt into `QInsetTreatment.register`. `QuantlayRegisterTheme` supplies a warm frame, pale inner paper, distinct small and strong metric tiles, a dark lead tile, clay section labels, and subdued green/clay status washes. Dark appearance uses the existing dark ground with equivalent tonal separation. Tiny status labels are checked at a minimum 4.5:1 contrast. This fixes the former flat tiles caused by several Material surface roles resolving to the same color. What happened now uses this same treatment.

Latest checks: the combined Guild, typography and settlement suite passed 32 tests; scoped analysis found no issues. All four Guild browser journeys passed (light/dark, 1440px/390px), covering the queue, local draft save, Back, public support and opening the selected game from its shared team bar.
