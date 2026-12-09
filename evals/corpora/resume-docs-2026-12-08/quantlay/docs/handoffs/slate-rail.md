# Calendar slate rail

The current landing page uses the [week results accordion](game-fan-and-week-results.md): kickoff groups and a separate surprise order, one open result, and probability-scaled spines. The older landing rail description below records its lineage; the interior rail and `SlateSchedule` contract remain current.

The original landing page used treatment A from `docs/treatments/Slate rail — segmented by day@1x.png`. Existing pigment cards sit in one chronological horizontal rail, divided at each kickoff time. Slot chips show counts and inherit population-weighted label typography. First tap jumps; second tap isolates that category; a third tap or All restores the complete calendar. The overview shows every game's tick and a draggable visible window. Narrow layouts replace the chip row with a clock rail.

Interior game pages use treatment C: `GameSwitcher` and `GamesBand` delegate to `SlateRail(density: SlateRailDensity.interior)`. Crests, abbreviations, calendar ordering, activation and keyboard navigation share the same implementation as landing. The current game remains in the strip and uses an ink fill. There are no filter chips, scrubber or full forecast cards in this density.

`SlateSchedule` takes the exact saved bundles and matched feed events. Kickoff dates must match season, week and both teams and include a timezone. Times are grouped/displayed in America/New_York (ET, including DST). Unknown, conflicting or postponed schedules remain available under Time TBC. Forecast issue time is never substituted for kickoff. The next-week selection still requires that week's saved paths; otherwise the current week remains.

Live-first is one shared session preference. Live games appear once at the front and return to their original scheduled slot when finished. Arrow keys browse games; Shift-arrow browses kickoff slots; Enter/Space opens the exact saved member. Browsing and scrubber dragging never activate a game. Landing opens at the start of the calendar; interior navigation reveals its selected game. Reduced motion skips scroll animation.

Verification: `test/game_switcher_test.dart` covers calendar identity/order, ET daylight saving, unknown kickoff handling, live transitions, both densities at four widths/text scales, jump/isolate/restore, scrubber browsing, keyboard activation and changed/disabled selections. The existing featured questions and pigment card tests also pass. Static analysis of changed Dart files is clean.
