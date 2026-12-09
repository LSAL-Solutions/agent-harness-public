# Featured game horizon

The featured header keeps the previous compact stadium lockup between the team identities on desktop. The venue, city and sourced local kickoff time share the middle slot. Narrow layouts and enlarged text put that same lockup on the horizon below the teams. Both team crests remain visible on bone discs. Both full names disappear together if either would wrap; the abbreviations retain matching sizes. The repeated rounded `45 / 100` readout stays removed.

`FeaturedGameHeader` owns the native scene painting and uses shared type tokens. The hero uses matched top corners, with a flatter corner for a known closed roof. The outcome readout uses a soft radial fade in the strands behind the text. Weather paint stays inside the header and does not change the saved simulation, filters or probabilities. The compact layout leaves the complete hero above the floating toolbar at the checked laptop viewports.

## Game-day source

`GameWeatherSource` is shared by the weekly header and the game workspace. It first accepts a saved `KickoffWeather` receipt that matches the game ID, forecast digest, stadium and known kickoff. Otherwise it uses the existing Open-Meteo client with the scheduled kickoff from the app's game feed. The schedule must match the exact game, season, week and teams. Preview, ambiguous or postponed schedules cannot provide that clock. The model's issue date and the browser's current time are never used as substitutes for kickoff.

`OpenMeteo` requests dated hourly temperature, condition, wind, gusts, precipitation and daylight for the stadium coordinates. It chooses the nearest hour, at most 30 minutes from kickoff, and the temperature range from that local calendar day. UNIX timestamps plus the returned UTC offset keep midnight games on the correct venue-local date. Older games use the archive endpoint. Games beyond the forecast window remain unavailable. Source retrieval and the valid weather hour are recorded separately; retrieval is not presented as the model's issuance time.

The request/cache key includes the saved snapshot, stadium coordinates and kickoff; successful data is cached for 15 minutes. A schedule change reloads the reading and a late response from the previous game is ignored. The development launcher translates a loopback feed URL to the published LAN host so the Mac client receives the same schedule.

Source contracts: [Open-Meteo forecast API](https://open-meteo.com/en/docs) and [historical weather API](https://open-meteo.com/en/docs/historical-weather-api).

## Four-hour weather treatment

The updated treatment is `docs/treatments/Weather scenes — card top band@1x (4).png`. Hourly samples cover their nearest half-hour on either side, clipped to the first four hours after kickoff. Adjacent matching scenes are merged. A complete four-hour sequence is required; missing hours are never filled with invented conditions.

`WeatherTimeline` merges adjacent samples by sky class before playback. Wind fluctuations within a single night become one night stage, with the wind treatment retained when it covers at least half that stage. The underlying cloudy sky is retained when wind is an overlay. A new arriving class must cover at least 20% of the four-hour window to trigger animation; a short shower stays in the static time band and its tooltip. Similar overcast conditions do not trigger playback.

The `FIRST 4H` row contains blocks sized by real duration, with glyph weight increasing with that share. Stages covering at least a fifth may carry a text label when it fits. No hourly percentages are printed. Full conditions and duration remain in tooltips and screen-reader labels, including for small glyph-only blocks.

`FeaturedWeatherPlayer` waits for the header fonts and team images to load, 400ms without scrolling, and at least 60% of the band to be visible. It plays once per game in the session; revisits stay settled and replay is explicit. Each stage receives at least 600ms, with total duration increasing from 1.6 seconds for two stages to 2.4 for three, capped at 3.2 seconds. Sky movement, pattern boundaries and the card's top corners share one critically damped clock. Corners tighten from 30px in clear conditions to 24px when wet and 18px at night. Closed roofs remain square and never animate. Reduced motion goes straight to the final band and radius. The retained plot is a child of the animation builder so the simulation is not rebuilt on every weather frame.

Rain, snow, clouds, fog and wind use deterministic positions seeded by game identity. Atmospheric patterns feather across the weighted boundaries. The colored bands keep their original scene colors and widths: only the pattern is blended across transitions. Team and stadium ink follow the sky beneath them while crests retain their original colors.

## Team weight: option C

`docs/treatments/Team weight on the band@1x.png` uses option C. Two short, equally sized muted team-color caps identify the ends of the weather header. The horizontal weather scene continues to mean game time. The separate labeled win-chance bar carries the actual away/tie/home counts from all saved games; it never becomes a conditional 100% when a question is selected. Both team colors lose a third of their saturation so they stay behind the type. Stadium details remain compact and centered, with both crests kept.

## Scene precedence

- A fixed roof or sourced closed retractable roof uses the dome. Outdoor readings are not presented as indoor temperature or wind.
- Missing or mismatched weather uses the neutral band. An unconfirmed retractable roof stays neutral and labels any available conditions as outside weather.
- Rain, drizzle, thunderstorms and mixed precipitation use rain; snow uses snow; fog uses fog.
- Explicit wind or gusts of at least 20 mph uses wind. Declared units are required; this threshold selects a visual treatment, not a forecast effect.
- Explicit night hours use night lighting, including with wind or precipitation. The browser clock does not determine the scene.
- Clear daytime uses the warm sky and sun; clouds use the grey sky.

No forecast-impact delta or “no change” claim is fabricated. The source does not provide a controlled weather comparison, so that part of the reference remains absent.

## The conditions line

The board is "Conditions over the game — Say whether it holds, not how long we looked". One generator, `ConditionsLine.of` in `lib/features/venue/game_conditions.dart`, writes the sentence wherever it is printed: the wide header, the desktop strip, the phone band and the phone strip. Its words are in `lib/features/state/conditions_words.dart`. The line answers "does this hold?" in one of five states:

- Steady: "Open air · 70°F · clear throughout".
- One change: "clear at kickoff, rain from the second half".
- Drifting: "70°F at kickoff, 58°F by the final · wind 8 to 19 mph".
- Enclosed: "Roof closed · nothing to change". It carries no temperature, because no indoor reading is sourced.
- Window short: "… · forecast covers the first 2 hours". This is the only state that names the window.

**Game clock.** Moments are named on a nominal game: four 45-minute quarters and a 15-minute half-time, so the final comes at +3h15. Rows after the final are ignored. A change in the last 15 minutes of the game is not a change.

**Thresholds** (constants on `ConditionsLine`):

- **Sky.** Precipitation starting or stopping, rain turning to snow, or fog forming or lifting. Cloud coming and going stays "dry".
- **Temperature.** The kickoff and final readings differ by 8°F or more.
- **Wind.** Sustained wind at kickoff and at the final differs by 8 mph or more. A wind that holds at 15 mph or more at both ends is named: "drizzle and 24 mph wind throughout".

**Colour.** Only the transition phrase takes colour: the register accent (clay), stepped in lightness until it reads at 4.5:1 on the sky it crosses. It stays quiet under an unconfirmed retractable roof.

**Narrow rooms.** A line held to one or two lines drops "Open air" first, then the kickoff levels, then the context, and keeps the answer.

**The given withdraws.** A transition could split the saved games in two ("Only games where it stays dry" / "Only games where the rain comes"). That needs each saved game to carry its own weather. No population does, so no chips are drawn.

**Stage chips.** Stages exist only for a complete four-hour window, so the chips' caption and tooltips no longer name it. The caption reads "3 STAGES" instead of "FIRST 4H · 3 STAGES".

## Validation

Tests cover dated and archive requests, local-day selection, missing hours, cache/reschedule behavior, schedule identity, game-switch races, exact four-hour duration weights, playback/replay/reduced motion, roof precedence, wind units and all eight scene families. The featured-reader suite checks the compact central lockup, both crests, linked filters, the visible What to watch section, and full hero bounds across 12 viewport/text-size combinations.

Focused browser checks at 1512×860 and 1280×720 confirmed the complete hero clears the dock, with light and dark themes, real dated Open-Meteo responses, weather replay and in-place filtering. The two `horizon_*` golden boards use explicitly test-only weather; their readings are never written into the product feed.

The v4 follow-up also checks stable saved win shares under every quick question, the 20% animation threshold, merged night stages, resource/visibility/scroll gating and reduced motion. Browser checks retained the real 54.2% / 1.0% / 44.8% win split while the KC-by-seven answer showed 30.5%, and confirmed replay returns to the same settled sky.
