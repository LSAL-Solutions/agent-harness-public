# Landing hero card

Reference: the Claude Design board **Quantlay Mobile Refined**, turn 4 ("The 1a hero card, without paths", option 4a: who wins, one number, one bar, three calls) and turn 5 (5a: 4a in dark; 5b: every condition).

The phone-in-a-phone beside the landing headline is replaced by one card, `HeroGameCard` (`lib/features/landing/hero_card.dart`). It keeps the board's width (390, at most 420 on the page) and bone paper (the dark card on carbon). From the top:

- **Scene.** `CardWeatherScene`: the featured game's own weather (`GameWeatherBuilder` and `FeaturedWeatherPlayer`, as every scene). The kickoff temperature and one conditions line sit on clean sky at the left ("61°", "CLEAR · WIND 6 MPH S"); the stadium and kickoff sit at the bottom right. A closed roof says "ROOF CLOSED · NO WEATHER" and gives no temperature, since no indoor reading is sourced. A missing reading prints the conditions line's own words. A forecast that turns during the game adds the quarter strip (see `docs/treatments/weather-scene-implementation.md`).
- **The scene follows the game.** While the game is in play (the feed's live score, fresh), the scene is the game's present: one sky, the stretch of the forecast the feed's clock is in, its temperature and conditions, and the game's own clock where the venue sat ("LIVE · Q3 · 12:15"). When the game reaches weather with different conditions, the old sky fades into the new over 1.6 s; a stretch that only changes the temperature or wind is silent. Before kickoff, and after the final, the scene is the whole game laid along its clock.
- **Team split.** Away and home on each team's field colour (`GameCardPigment`, the week carousel's).
- **Who wins.** The leader's win count in 100, counted in, and one bar: away, tie (when there is one), home. The leader's side takes the over colour and the other mineral. Before kickoff it reads "WHO WINS"; once the game starts, "WHO WINS · BEFORE KICKOFF", because the card is the pregame reading.
- **Likely score and total points.** `scoreMiddle`, leader first, and `total.middle` against the board's total line when the reading has one.
- **Tonight's strongest calls.** The reading's `featured` props, strongest lean first, filled from the strongest remaining props when fewer than three are featured. A close call (under 55) takes the site's ● and close colour, as every lean mark does.
- **Footnote.** "Counted across 8,192 simulated games." with the marks' key.

**The hero's entrance** (1a). The status rises, the headline's two lines ("Today's game," and "played 8,192 times.") slide up out of their own line boxes at 0.1 s and 0.22 s, the sims count up in the headline in the over colour, the lede and the actions rise at 0.35 s and 0.45 s, and the figures rise and count from 0.5 s. It plays once a session; under reduced motion the hero stands at its end. The headline is read whole by a screen reader.

On the card, motion comes from the numbers, on the board's timing: the bar grows from both ends from 0.3 s, the count runs from 0.3 s to 1.2 s, the tiles rise at 0.6 s and 0.7 s, and the calls at 0.9, 1.0 and 1.1 s. It plays once per game per session. Under reduced motion the card stands at its end.

The board's live (4b) and rotating-call (4c) options are not part of this change.
