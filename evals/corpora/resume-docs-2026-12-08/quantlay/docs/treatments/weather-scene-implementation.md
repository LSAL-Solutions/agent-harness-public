# Weather scene, card, and page ground

## Scene board

Reference: the Claude Design board **Quantlay Mobile Refined**, turns 5 ("Weather scenes: dark mode + every condition", 5b: all six conditions, light and dark) and 6 ("Weather that changes during the game + calmer motion"). This supersedes the value bounds and marks of the earlier sheets below. The card, seam, stage and chip rules stand.

**Six skies.** `SceneRamp` (`lib/features/venue/scene_ramp.dart`) holds the board's ramps, top, middle and stop, then horizon:

| Condition | Light | Dark |
| --- | --- | --- |
| Clear | 9FC0C9 · C9D8D3 55% · ECDCC3 | 1D2A30 · 34484C 55% · 6B4A3A (dusk) |
| Cloudy | B9C0BD · D4D2CA 60% · E2DCCF | 2D3032 · 393836 60% · 423E37 |
| Rain | 7F9196 · A6B1B0 70% · C2C4BD | 1B2224 · 2A3133 70% · 34393A |
| Snow | BFCBCD · DFE2DC 70% · F0EBE3 | 232B2F · 36403F 70% · 4A4F4C |
| Night | 25343A · 345863 75% · 4B6F6B | 121617 · 1D2A30 70% · 25343A |
| Roof closed | DDD5CA · E7E0D6 | 2D2B26 · 393630 |

Wind is drawn on the sky it blows across (clear, overcast or night) and fog on the cloudy sky. Weather after dark sits 80% of the way to the night ramp and keeps its own marks. Night is a night sky in both themes, so its type is light. The dark theme's clear sky is dusk only as a picture: no caption calls it dusk.

**Marks.** The sun sits still: a pale disc with a warm glow on cream, a low clay glow at dusk on charcoal. Clouds are soft three-lobed blurs. Rain is thin slanted streaks that lean with the recorded wind. Snow is the board's two-layer lattice. A clear night has nine stars and a still crescent, and stadium light warms the bottom of any sky after dark. A closed roof draws its ribs and seams.

**Motion rules (6c).**

1. One moving layer per scene: falling weather first, then wind, then cloud, then haze (`WeatherMotion`). The sun and moon never move; only three of a clear night's stars breathe.
2. Text sits on clean sky. Falling and drifting weather is masked out from behind the words: the left 150 px (feathered to 230) on a card scene, and the centred venue block on the game header and the phone band. The lights sit where no identity is, between the codes on the phone band and low at the right on the desktop header.
3. Slow is honest. Rain falls by the source's precipitation band (`precipitationLevel`, or the stronger of the measured fall and what the condition implies): light 2 s, moderate 1.4 s, heavy 0.9 s per 96 px, with streaks 32, 22 and 15 px apart. Snow drifts down 96 px every 14 s; gusts push it sideways. Cloud is 2.6× slower than before. With neither a band nor a measured fall, the rain stays still.
4. Stop when not seen. `SceneMotion` pauses off screen, in a background tab and under reduced motion.
5. Only the hero moves. Scenes under the loops floor and the phone's pinned strip hold a still frame.

**Weather that changes during the game.** Before kickoff the sky is the game clock, as before: the stages lie left to right, and rain falls only on the part of the game it affects. On a card scene (`CardWeatherScene`), a forecast whose conditions line names a turn also prints the quarter strip (KO, Q2, Q3, Q4 on the nominal clock: 0, 45, 105 and 150 minutes) with each quarter's temperature and an umbrella or snowflake where it is wet, and a badge with the line's own turn ("RAIN FROM THE THIRD QUARTER"). No rain chance is printed: the source gives none. A steady forecast shows the single scene.

During the game, the card scene is the game's present: the stretch of the forecast the feed's clock is in, with the live clock in place of the venue, fading to the next stretch when its conditions differ. On every scene, a fresh reading that changes the conditions crossfades the old sky into the new over 1.6 s (`SkyCrossfade`), and that is the only motion. A reading that changes only the temperature or wind is silent, and reduced motion cuts. `GameWeatherBuilder` keeps the last reading for the same game and kickoff while it asks for the new one, so the scene no longer blanks to the neutral band between them. A different game or a moved kickoff never keeps it.

The "What moved" note the board suggests ("Rain started · Q3 12:15") is not added: it needs a rerun to say whether the change moved any props, and the feed does not carry that.

## Earlier sheets

Reference: **Weather scenes — card top band@1x (8).png**, including “Dark scenes on light” and its correction to the strip below the sky.

The page ground stays fixed in the selected theme. Weather does not recolor it.

The sky and the card have different value rules. The sky is the scene board's (see **Scene board** below): each condition has its own three-stop ramp in each theme, mixed only from the site's palette. The card keeps the rule below. A reading with no bound sky keeps the quiet neutral band: between 55% and 88% lightness on cream, a ladder step under the page on charcoal. Both themes retain the same measured density, direction, speed, and game-time proportions.

The card is derived from the actual page, **not from the band's lightness or a fixed card token**. The page supplies value and chroma; the scene supplies the full hue direction. The updated rule supersedes the sheet's fixed F4F2ED example.

```text
card.L = page.L + ΔL                  light +0.025; dark +0.040
card.C = page.C × 0.55 + addition     light +0.030; dark +0.020
card.H = sky.H
```

L and C use the scene renderer's normalized HSL lightness and saturation channels; H is the full hue angle. The existing page grounds remain F0EBE3 and 242524. Scene-dependent hue changes never retheme the page.

During the one-shot sequence, lightness may drift ±0.015 on light or ±0.025 on dark, with a hard minimum separation of +0.020 from the page. The same spring carries that drift. It settles at the base offset with the time-weighted sky hue. The chart and the body below the scene use that single flat fill.

The header keeps each scene's own sky gradient. There is no shared grey endpoint, added texture mask, or rectangular text shelf painted over it. Full team names and the conditions block stay in the header on the flat card surface, 16px below the scene’s deepest trough. Their ink is measured against that surface. On narrow screens the stadium and kickoff stay in that same sky. The icon row starts 8px under the conditions. Chips are 28px on 44px targets, with 8px corners and a 14px leading arch for the current stage. Quiet filled past stages, dashed future stages, and an outlined unknown state remain legible. Chevron joiners are 13px at 40% opacity; only the current stage prints its 13px sentence. The window and stage count align right on wide screens, then move below that sentence on phones. At most three display stages appear. Adjacent minor intervals merge once for the controls, sky and seam together; their exact durations add, measurements are time-weighted, and every source interval remains available in the chip tooltip. A daylight change within the same weather merges first, retaining the arriving state. The card’s settled hue still uses all original intervals. Press holds a stage, press again releases it, and arrow keys move focus and selection. Unknown stages explain the missing data on press. Reduced motion cuts directly to a held stage and hides replay. A fresh live feed moves the current chip with the game clock and places the live pip on that chip. Replay is a 30px control on a 44px target at the scene’s bottom right, with a 34% backing and hairline. The gradient ends at the scene; the card below stays flat. Copy is measured on its actual surface, and a single hairline marks the join without a shadow.

The four-hour window starts at the scheduled kickoff in the venue's time zone. Source sunrise and sunset split the hourly intervals. Adjacent equal skies merge before playback. A meaningful incoming stage must occupy at least one fifth of the window. One clock carries sky, edge, and radius through the sequence, once per game, then retains the chronological weighted band. Replay is explicit. Reduced motion keeps the final band and static marks; a dome has no motion.

## Forecast seam

Reference: **The seam curve@1x.png**. This supersedes the straight join, not the approved palette, page ground or icon treatment.

The sky and flat card remain one object. A single open cubic edge defines the downward fill, hairline and following bottom scrim. There is no overlapping card, shadow, or second competing curve. Each cubic’s inflection sits at the same cumulative time fraction as the painted stage boundary. Blocks below the edge retain straight grid lines.

Depth comes from a shared normalized weather severity in `WeatherMotion`: declared-unit sustained wind and gusts, precipitation rate and recorded cloud cover, with a quiet base for clear weather and condition-derived bases for rain, snow, fog and overcast. Daylight alone adds no severity; missing wind units contribute no wind depth. A dome or unavailable forecast has no curve. This is visual weather depth, not a new forecast probability.

Amplitude is capped at 16px from the baseline to the deepest trough at 1440px and above, narrows to 6px below 900px, and is zero below 480px. A calm forecast is nearly flat; a dome is exactly flat. The scene’s layout includes the deepest trough, and the first content below it starts 16px later. Replay remains completely inside the sky.

Forecast-time boundaries stay fixed even during a hold or transition. Interrupted chip presses capture the current presentation so the curve does not jump back. One 200ms spring moves the sky and edge; the flat card drift follows the same response 60ms later. All three settle together before the next 600ms minimum hold ends. Reduced motion cuts directly to the final geometry, and the compact reader strip keeps its straight edge.
