# Live updates and the shared header

18 September 2026. This records the final layout decisions after the two standalone handoffs.

A first-time visitor sees the large Quantlay identity. The first scroll beyond 24 logical pixels settles it into the compact app bar in 280ms. `quantlay.brandImprinted.v1=yes` remembers that transition on this device: scrolling back and subsequent visits keep the compact bar. Reduced motion goes directly to the settled layout. The tensor mark itself stays static.

The compact bar places the brand, geometric navigation, and Settings/User actions across one flat surface. Updated 24 September 2026: navigation retains all five marks as space narrows. The connecting tail leaves below 900 logical pixels, then inactive labels below 760 (or earlier if measured labels cannot fit the available row); the active destination keeps its complete name. Below 600 the marks are 22 pixels, with targets at least 44 pixels. Compact headers keep the five marks too, whether a bottom dock is present or not. They share the wordmark row when there is room and sit immediately below it otherwise. A narrow desktop window therefore never loses its header navigation. An exceptional large-text or physical constraint opens an anchored dropdown named by the current destination's mark and word, never a hamburger. Its rows retain the five shapes; selection, outside tap and Escape dismiss it, and keyboard focus returns to the trigger. These dimensions come from `QuantlayNavigationLayout`, registered in both site themes and consumed by the shared header/tray component. See [verification](../evidence/responsive-navigation.md).

The single navigation divider also defines the live strip's width. The strip sits immediately beneath it on both Week and Game. On small screens it uses the available header width. The game carousel retains its existing dimensions beneath that shared header. The workspace measures ordinary panel children onto shared tracks, then applies equal heights. It does not expose these reading panels as a data table; resizing retains the chart and market controls without generated table-cell semantics.

## Reading behavior

- Score chips update in place. A visible, current score change briefly changes the chip's corners, then settles. Delayed scores are labeled; the client does not invent a running clock.
- A slow 12-pixel/second sweep clips the strip at its edges and rests before reversing. Hover, keyboard focus, touch, pause, an obscuring route, backgrounding and reduced motion stop it. Touch requires explicit resume. There are no duplicated headlines for a looping marquee.
- Newly arriving reports queue behind an update count. Acknowledgement reveals them once; a correction updates its existing report and a retraction removes it from the reading list. Reports remain source-attributed.
- “All updates” opens the shared league list. The returning hero's Game updates panel can filter by exact saved game and season or show league reporting. First-use explanation remains in place until the introduction is completed.
- A quote appears beside Quantlay equivalent odds only if game, outcome, line, settlement, overtime rules, population and saved forecast digest match. Last-known quotes are labeled. The model estimate still uses the full retained population, not the displayed path sample.
- News and scores never silently change the saved forecast. A report is “Report only” unless an exact forecast digest and input receipt explicitly establish inclusion.

## Source connection

`scripts/feed_server.mjs` is the app-owned backend the contract describes: it
resolves a provider, normalizes it, and publishes one envelope. Run it beside
the dev server and point the app at it:

```sh
npm run feed                                             # http://localhost:8788/
QUANTLAY_FEED_URL=http://localhost:8788/ npm run dev     # the client reads it
```

`QUANTLAY_FEED_URL` is a compile-time define, so the dev server has to be
started with it; a running instance cannot be pointed at a feed afterwards.
`FEED_PORT`, `FEED_POLL_SECONDS` and `FEED_FRESH_SECONDS` override the
defaults, and `node scripts/feed_server.mjs --once` prints one envelope and
exits.

What it connects, and what it does not:

- **`scores`** are observed from ESPN's public scoreboard, one record per
  saved game, in this product's own game identity and team codes. ESPN
  abbreviates two clubs differently (`LAR`, `WSH`); those are aliased to `LA`
  and `WAS`, and any other unknown code leaves the game unresolved and
  dropped. A status this product does not model, and a live game without a
  score, are dropped the same way. The source is an external observation and
  never a probability or market authority — the same stance as quantmodel's
  `ESPN_LIVE_PBP_SHADOW_ADAPTER_V1`, which is where to look when the envelope
  needs drives and plays rather than a scoreboard.
- **`reports`** are ESPN's public NFL news (`scripts/espn_news.mjs`, chosen by
  the user on 2026-09-24): the league's page and each club's in rotation,
  every `FEED_NEWS_SECONDS` (300), from the same host as the scoreboard. A
  story keeps ESPN's headline, description and link and names ESPN as its
  source; ESPN's type decides what is news (stories, headlines, previews,
  recaps; video clips are left out), and nothing is sorted into a subject on
  its wording, so every story is kind `report`. A story ESPN ties to a
  published game (its event category) is that game's (`exact`), which is what
  "This game" reads; every other story is the league's with the clubs ESPN
  tags, which a game's "Since this forecast was saved" reads through its two
  teams. The feed carries the last week's stories: the league's newest 40,
  each club's newest 5, every story tied to a game, at most 150. Reports are
  never model inputs. **`prices`** stay empty.
- Before the first successful observation the backend answers `503`, so the
  client shows its offline state instead of an envelope with nothing behind
  it. A failed poll keeps the last content and flips `healthy` to false.

`tests/feed_server.test.mjs` normalizes a saved ESPN reply offline, and
`test/live_feed_test.dart` feeds a real published envelope through
`LiveFeedRepository.accept`, so neither half of the contract can drift alone.

The news provider is ESPN's public site API, normalized on the feed backend (release `feed-20260924-60be4c8e5f8f`, prepared 2026-09-24, not yet applied); no sportsbook price provider is connected. Provider normalization and credentials belong on a backend, not in this Flutter bundle.

`LiveFeedRepository` is app-owned and shared through `QuantlayLiveScope`. It polls an optional normalized endpoint every 30 seconds, permits one request at a time and times out after 12 seconds. It retains accepted content after an outage, marks it offline/delayed, rejects older snapshots, and measures freshness from content time rather than the last attempted request.

For development, set the endpoint before starting the server:

```sh
QUANTLAY_FEED_URL=https://your-backend.example/quantlay/feed npm run dev
```

For a release build pass `--dart-define=QUANTLAY_FEED_URL=...` to Flutter's web build. A cross-origin endpoint must allow the application's origin. Do not embed a provider secret in the URL or build arguments.

The endpoint returns one `QuantlayLiveFeedV1` JSON envelope:

| Field | Meaning |
| --- | --- |
| `lastSuccessAt` | UTC timestamp of successfully normalized source content |
| `freshForSeconds` | Freshness interval, bounded to 30–300 seconds |
| `healthy` | Boolean indicating the upstream connection's current health |
| `reports` | Reports with stable `id`, `developmentId`, monotonically increasing `revision`, title, summary, publisher `source`, HTTPS `url`, publication/ingestion timestamps and association |
| `scores` | Exact `gameId`/`season`, away/home codes and scores, phase, status, source URL and `updatedAt` |
| `prices` | Exact game/question, American price, source, `quotedAt`, `forecastDigest`, and complete market `definition` |
| `weatherIndex` | Optional. One entry per published game the feed holds kickoff weather for: `gameId`, `revision`, `kickoffAt`, `retrievedAt`. The reading itself is served at `weather/<gameId>?v=<revision>` (immutable at that revision) |

Association is `exact`, `league` or `unresolved`; exact reports also supply game ID and season. Reports may include `eventAt`, `corrected`, `retracted`, `forecastDigest`, and `inputReceipt`. Score phase is `pregame`, `live`, `finalScore` or `postponed`. Market definitions use the existing `ExplorerMarketDefinition` contract. The repository validates each snapshot before publishing it; tests cover malformed input, queueing, freshness, exact game/market binding and score motion.

## Kickoff weather

Weather is a property of the game (its stadium and its kickoff), not of a saved forecast. The feed takes it; the app reads it.

**Feed.** After each scoreboard poll, and never in front of it, `scripts/feed_server.mjs` brings a kickoff-weather reading up to date for every game in the published week. It makes one Open-Meteo request per game on the feed's own clock (default every 30 minutes, `FEED_WEATHER_SECONDS` from 600 to 21600) while the game is ahead or under way, and again whenever ESPN moves the kickoff. Four hours past kickoff a game keeps its last reading. A failed request keeps the last good reading, with its own `retrievedAt`, and waits five minutes before trying again. Games that leave the published week leave the store, so the weather follows the week with no restart.

The reply is normalized in the feed into the app's `QuantlayKickoffWeatherV1` reading: the same fields `open_meteo.dart` builds, the nearest hour within 30 minutes of kickoff, the local game day, and the first four hours split at the sourced sunrise and sunset. The reading's `forecastDigest` is empty: it is bound to the game, never described as a forecast input. Venues come from `assets/venues.json`, exported from `lib/features/venue/venue.dart`; `tests/feed_server.test.mjs` fails if the two drift. Without that file the feed serves no weather and says so in its log; it never guesses a location.

**App.** `GameWeatherSource.load` asks, in order:

1. the saved receipt in `assets/homepage/weather.json`, for a game with a saved forecast;
2. the feed's reading, bound on arrival to the forecast the page shows;
3. Open-Meteo directly from the browser, for development without a feed or a feed that has no reading.

`GameWeatherBuilder` asks again when the feed's revision for the game changes, when the kickoff moves, and every quarter hour. A reading may carry an empty digest, meaning it is bound to the game: `KickoffWeather` and the renderer's `weather_contract.mjs` both accept that, and still refuse a malformed digest. Published games carry no saved-forecast digest, so before this change every one of their readings was refused and the header read "Weather unavailable" from week 2 onward.

**Where the game is.** Weather is taken where the game is played, not at the home club's address. The season schedule (`assets/explorer/schedule.json`) names each game's stadium. `Venues.at(stadium, home)` in the app and `loadVenues().at` in the feed resolve it the same way:

- the home club's ground;
- the same ground under an older name the schedule still uses (Reliant Stadium is NRG Stadium; GEHA Field at Arrowhead Stadium is Arrowhead);
- one of the neutral sites abroad (Madrid, Mexico City, Munich, Rio de Janeiro, Melbourne, Saint-Denis and two in London).

A stadium neither table knows is no venue at all, never the home club's address in its place. The header's venue line and kickoff clock, the conditions panel and the density card's clock all follow the resolved venue. The feed tests fail if the schedule names a ground the tables cannot place.

`FEED_CATALOG_URL` treats a reply that is not JSON (the site's own fallback page) or an unreachable web container as "not published": the feed keeps its saved catalog and follows the week as soon as the site serves it.

**Production.** The feed container needs three things the 2026-09-19 image does not have:

- `assets/venues.json` copied beside `feed_server.mjs` and `assets/explorer/index.json` (`deploy/Dockerfile.feed`);
- `FEED_CATALOG_URL=http://127.0.0.1:8080/current_week/`, so the feed reads each week's publication from the web container in the same pod rather than the week-1 index baked into its image;
- outbound HTTPS to `api.open-meteo.com` (the scoreboard already needs `site.api.espn.com`).

A release carrying all three, and the week entry below, is prepared, not deployed: `feed-20260924-03ba0d5f3246`, image `[internal]/quantlay/feed@sha256:980a21be…`. It lives in `[internal]/quantlay-releases/2026-09-24-feed-week-v1/` and is staged on spark1 under `~/quantlay-production/releases/`. The image is pre-pulled there and its server dry run printed `PREPARED`. It supersedes `feed-20260924-567edfa29765` (weather only, never applied; its script is renamed `deploy-feed.py.superseded`). `deploy-feed.py` changes only the feed container: its image, `FEED_CATALOG_URL`, `FEED_SITE_URL` and `FEED_WEATHER_SECONDS`. With `--apply`, run detached (`nohup python3 deploy-feed.py --apply > deploy.log 2>&1 &`), it:

- quiesces and snapshots state, then applies;
- runs the existing acceptance and the feed checks, which now require the `week` field;
- rolls back on failure.

Weather now also follows the week the slate is on, read from the site's schedule. The live site not serving `/current_week/` no longer holds the feed on week 1; it only leaves the week's headline game unknown to the feed. One thing still stands before a full `release.py` run: it rebuilds the feed from the production repository's vendored `deploy/feed/`. That copy must be replaced with `feed_server.mjs`, `week_entry.mjs` and `assets/venues.json` first, or the run would bring back the old feed.

Until the feed image is rebuilt, a web release with this app still shows weather: step 3 covers it. Open-Meteo's free API is for non-commercial use, about 10,000 requests a day. The feed makes one request per game per half hour, about 770 a day for a 16-game week. Browser calls are one per visitor per game per quarter hour, and they stop once the feed serves readings.

## Week cutover

The envelope's `week` is the entry the client reads (`QuantlayWeekEntryV1`, `scripts/week_entry.mjs`): one entry for the week the slate is on. Data advances the week, never a date.

| Field | Meaning |
| --- | --- |
| `season`, `week` | The week the slate is on: the earliest week with a saved forecast that has not settled, else the latest such week. |
| `state` | `ahead` until the scoreboard has a game under way (a delayed start moves with the game, not a timer); `in_play` until every final has linked or could not link; `settled` until next week has a saved forecast, when the entry names that week, `ahead` again. The advance (next week up) is immediate. |
| `finals` | `{linked, of}`: finals attached to their saved forecasts, of the games still counted. |
| `could_not_link` | Games counted out, out loud. A final with no saved forecast is out at once. Anything unlinked, played or not, is out 72 hours past the last kickoff (`ceiling_at`), and the week settles saying so. |
| `unlinked_since` | When the earliest final still waiting on a link was first seen. |
| `next` | `{week, state: none/saving/saved, saved, of}`. |
| `previous` | The week before, still reachable in What happened. |
| `hero` | The game the hero slot follows and its label. |
| `games` | Per game: `state` (to_come, in_play, linking, settled, could_not_link), `saved`, `final`, and the `label` it earns in the hero slot. |

**Hero labels.** Precedence runs in play (anything live; the headline game if it is the one live, else a saved game), then game of the week (the published headline on its own Eastern day, none live), then just settled (a final the feed saw go live and then final within six hours), then tonight (one game alone on today's Eastern calendar), then next up (the next kickoff, this week's or next week's). A game's own label is `final` once its result is older.

**A link** is the app's own rule mirrored (`ReviewForecastReceipt.eligible` and `CompletedReview.matched`):

- a verified pregame receipt for the event, published before kickoff;
- the information cutoff at or before publication, with https evidence, not retrospective;
- no conflicting officials;
- naming the saved forecast the product holds.

The shipped receipts are empty, so today every final reads linking until the ceiling.

**Sources.**
- **Development:** the feed reads `assets/explorer/schedule.json`, `web/current_forecasts/`, `assets/briefing/review_receipts.json` and `assets/explorer/index.json` from the checkout.
- **Production:** with `FEED_SITE_URL=http://127.0.0.1:8080/` it reads the same files from the web container beside it (`assets/assets/…`, `current_forecasts/…`). Each publication therefore reaches the entry with the site and needs no feed rebuild.
- **Scoreboard:** the feed asks it for every saved week not long past its ceiling, and resolves every scheduled game of those weeks.
- **Memory:** the feed keeps finals first seen and every saved forecast seen, so a week keeps its slate after its forecasts leave the directory. A restart starts that memory again from the site.

**Client.** `LiveFeedRepository.week` parses the entry (`lib/features/live/week_entry.dart`). The home page:
- takes a new week, and a new game for the hero, only on load (until the feed first answers) or on a return to the page. It never cuts over mid-read; updates to the same week come through as they land;
- shows the hero in every state and names the slot for the game in it;
- puts the strip directly under the hero card.

Tests: `tests/week_entry.test.mjs` (node), `test/week_cutover_strip_test.dart`.

## Development preview

**Live feed preview** appears only in the debug development toolbar. It creates a separate repository with conspicuously labeled sample data. Its score, queued-report and delayed-source controls cannot alter the app's production repository. The preview is for reviewing visual states; it is not a live provider or a public product destination.

## Verification

The 169-test Flutter suite passes against the reviewed golden baselines. Static analysis and the production web build pass. Focused browser checks cover desktop/phone appearance and draft retention, game switching, chat scroll dismissal, player details, the shared header's exact alignment, first-scroll persistence, resize and Escape/focus restoration, sample update acknowledgement, and weather view disposal. The debug preview label is absent from the optimized release bundle. The LAN launcher binds to `0.0.0.0` and reloads saved code.

## Flat feed surfaces

The score chips in the header strip are flat: the page's `surfaceContainerLow` tone with no plaster texture. Texture stays with the selected navigation shape and the team imagery, as the tactile handoff scopes it; the feed reads as information, not material.

## Sample stories for the support row

The game page's support row (`docs/design.md`, "The support row") reads the same feed repository as everything else, which now carries ESPN's news. For reviewing the row with fixed content there are two fixtures, both conspicuously labelled:

- The development toolbar's **Live feed preview** builds its own isolated repository with four stories to read and two that queue behind the count.
- `npm run feed -- --sample[=gameId]` serves the same stories from the development feed server, for one saved game (the first in the catalog unless named), with two more joining after 90 seconds so the queued count can be reviewed in the running app. Every source is named as a sample, no athlete, quotation or model result is claimed, and the times are the server's own start, not a fetch. Without the flag `reports` carries ESPN's news.


The game workspace now uses those same four sample stories whenever its real team report list is empty. The feed panel says **Sample updates · Preview**. Its repository is local to the report panel: it supplies no header reports, scores, quotes or forecast inputs. Real reports replace the samples automatically. The three original support components remain separate, with Updates following the wider analysis column.

## Shadow run state

A shadow queue (a candidate population run beside the served one, never a
forecast) tells the site how far it has come through one file, and the site
reads it through the feed. Before any of this, the site had no source of queue
state.

**The source.** The queue writes `shadow_state.json` and nothing else:

```json
{
  "run": "week3_shadow_v1",
  "kind": "shadow",
  "unit": "games",
  "done": 6,
  "target": 16,
  "current": "2026_03_LA_DEN",
  "games": { "2026_03_ATL_GB": "ready", "2026_03_LA_DEN": "building", "2026_03_CIN_PIT": "converging" },
  "updated": "2026-09-24T06:12:04Z",
  "publish": false
}
```

The queue owns it. It is written after each unit completes, never on a timer,
so the count only changes when something actually finished. One unit is
declared (`games` here) against a real target, the published week's games. It
is written to a temporary name and renamed over the target, so a reader never
sees a half-written file. `updated` is the writer's own clock, which is how a
finished queue is told from a dead one. `publish: false` means a shadow: the
client never treats its output as a forecast.

The writer and the queue runner live in the model repository,
`quantmodel/scripts/shadow_state_v1/` (`write_shadow_state.py`, `w3_queue.sh`).
The writer derives every number from the saved run directories. On this box
the file lives at `data/shadow/shadow_state.json` in this checkout, git-ignored
beside the pulled odds.

**The feed.** `scripts/feed_server.mjs` serves the file at
`/shadow_state.json` (also under the `/feed/` prefix): read on request, the
queue's bytes as written, `cache-control: no-store`, 404 when there is no file
or the file is not a state file (`loadShadowState`). The path comes from
`--shadow-state=<path>`, else `FEED_SHADOW_STATE`, else
`data/shadow/shadow_state.json`. A feed started before this route needs a
restart to serve it.

**The client.** `ShadowRunRepository` (`lib/features/shadow_run/`) resolves
`shadow_state.json` against `QUANTLAY_FEED_URL`, reads it once a minute while
the page can be seen (paused with the live feed on hidden, resumed without an
extra read inside the interval), and shows nothing when the file is absent,
unreadable, or its `updated` is older than fifteen minutes. The value steps
only when a read lands: nothing is interpolated between reads and nothing is
derived from elapsed time. `ShadowRunScope` exposes it to the tree.

**The UI.** Per game, `ready` / `building` / `converging` map onto the
trajectory catalog's delivery statuses (`ShadowGameStatus.catalogStatus`):
ready, or building with nothing landed, which the card readout says as
converging; never unavailable. One count under the week rail, `ShadowSlateLine`
in `SlateRail`'s landing density: "Shadow paths saved for 6 of 16 games." It is
the running readout's fourth use (`lib/widgets/running_readout.dart`, the
breathing word beside a counting numerator against a declared target, shared
with `PathDeliveryReadout`): the word shadow breathes while the queue is on a
unit and holds still once every unit is saved; under reduced motion it holds
the heavier weight. No per-chip badges, and the slate never reorders by
readiness. The line appears only when every game the file names is on the
rail.

**Production.** Not served today: the feed container reads its baked assets
and the web container's published week, and no live file reaches it. The count
is a development-feed surface until the feed container has a live source.

Verification (written, not run): `tests/shadow_state.test.mjs` (the feed's
loader) and `test/shadow_run_state_test.dart` (parsing, the reader's rules,
the slate line).

## Boot diagnostics

Safari exposes no heap to a page, and what a killed page held in memory dies
with it. So the boot diagnostics report the allocation instead of sampling
the heap: the counts the app already knows are written to storage as they
happen, the next boot packs the dead session's tail into one payload, and the
app carries it off the phone to the feed. None of it needs a cable or a
profiler.

**The counts.** At the moment of each decode the app writes one line through
`bootTrail` (`lib/platform/boot_trail.dart`, the page's `window.quantlayTrail`)
naming what it built. These are counts, not measurements; the footprint is
computed from them on paper. Thousands take commas, fields are separated by a
middle dot, and the shapes are fixed:

```
catalog 2026_03_LA_DEN: 3,227,470 bytes -> 6,431 offers · 6,449 quotes · 35 identities
population 2026_03_LA_DEN: 8,192 paths · 117 measure columns · 1,234,567 bytes wire · 9.3 MiB typed
market rows: 50 questions · 61 ladders · 499,712 ints
game 2026_03_LA_DEN: delivery accepted · 64 paths · 123,456 bytes
```

The catalog line is written by `LiveFeedRepository.catalogFor`
(`lib/features/live/live_feed.dart`) once `MarketCatalog.fromJson` returns:
the source bytes it read, and the offers, quotes and player identities it
holds. The population line is written where `MarketPopulation` hydrates the
worker's columns or decodes on the main thread
(`lib/features/markets/market_population.dart`): `typed` is the sum of the
typed columns' `lengthInBytes` (`ForecastColumns`: margins, totals,
`values16`, `values32`) when the population carries them, else rows times
columns times the element width, and the line says which it used. The rows
line comes from `gameMarketQuestions`
(`lib/features/markets/market_question_families.dart`): the question
families, the ladders cached for the population and the ints they hold, four
bytes each. The delivery line brackets `state.accept` in
`ExplorerController.load` (`lib/features/explorer/explorer_controller.dart`).

On paper, under dart2js every list slot and object field is eight bytes of
JavaScript heap. A catalog is one object, two strings and a
`MarketDefinition` (six strings, four enums, a line) per offer; one object,
three strings, a `DateTime` and an int per quote; two or three strings per
identity; the lazily built `MarketCatalogIndex` (three list entries per offer
and two per quote across five maps); and the decode's own peak on the main
thread, which is the bytes, the decoded string and the whole JSON tree before
any Dart object exists. `LiveFeedRepository` keeps two decoded catalogs, and
`MarketFilterController` keeps every offer and quote it has seen for the
game. A population's typed bytes are what its line says: each path adds
three small objects over them and no typed copy, and the worker keeps its
own copy of the columns (one per side, one population per side on a phone).

**The tail.** `web/index.html` keeps the trail in `localStorage`, written
synchronously on every step, so a kill destroys memory and not the record:

- `quantlay.boot.trail.v1`: the steps, each `[step, ms]` since the session's
  time origin, the last 200 kept (rolling).
- `quantlay.boot.beat.v1`: the heartbeat, one number, rewritten every second.
- `quantlay.boot.gauge.v1`: off quantlay.world, one reading a second of what
  the page holds (CanvasKit's heap, the JavaScript heap where the browser
  exposes one, elements and canvases, the app's own gauge of images and
  frames), 150 readings with the first kept.
- `quantlay.boot.origin.v1`: the session's `performance.timeOrigin`, its id.
- `quantlay.session.v1`: the clean-exit marker, `open` while the page runs
  and `clean` on `pagehide`.

The page's watchdog worker keeps the main thread's last answer, the last
frame and its own last tick in IndexedDB (`quantlay-watch`), which is how a
page that froze reads apart from one that was closed while it ran.
`quantlayTrail` cuts a step at a fixed length; the counts lines are meant to
fit under it, so a line that arrives cut short is a cap to raise, not a
count to trust.

**The payload.** At boot off quantlay.world, when the previous session did
not end cleanly (the marker still says `open`, or a session left a trail and
no marker), `web/index.html` writes the dead session into one key,
`quantlay.boot.lastSession.v1`, before it resets the new session's keys:

```json
{
  "version": 1,
  "origin": 1758700000000,
  "ended": "killed",
  "userAgent": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_6 like Mac OS X) ...",
  "url": "#/games",
  "trail": [
    ["page script", 3],
    ["dart main", 812],
    ["catalog 2026_03_LA_DEN: 3,227,470 bytes -> 6,431 offers · 6,449 quotes · 35 identities", 9410]
  ],
  "beat": 12104,
  "gauge": [
    [1002, "wasm 32MB · dom 1132 · canvas 0"],
    [12002, "wasm 32MB · dom 1268 · canvas 1 · img 6MB/41 live 12 · 31 frames"]
  ],
  "watchdog": { "main": 1758700012100, "frame": 1758700012088, "worker": 1758700012350 }
}
```

`ended` is `killed` when the marker still said `open` and `unknown` when a
session left a trail and no marker; a clean exit leaves no payload, so
`clean` is a value the feed accepts but the page never writes. `trail` is the
last 64 steps; `gauge` is the first reading and the last 24; `watchdog` is the
worker's record in epoch milliseconds, or null when there was none; `url` is
the hash this boot opened on, which is the dead session's when Safari reopens
the tab it killed (it keeps the tab's URL) and this boot's own start when it
was opened from another tab or a bookmark; the trail's `page` steps say where
the dead session went. Before the page starts the app it asks any other
open tab whether it is alive, whatever the marker's age, and removes the
payload when one answers: a live tab's trail is not a session to carry off.
The recovery page renders the same data as it does
today: "Before it closed", "What it held", "Watchdog", and a button that
copies it. Web Inspector over a cable still gives the console for the live
case, which survives a reload but not a kill; the stored tail is the only
view of the moment before one.

**The client.** Once the live feed has started, `main.dart` hands the feed's
endpoint to `BootDiagnostics` (`lib/platform/boot_diagnostics.dart`), which
posts the payload once to `<QUANTLAY_FEED_URL>/diagnostics` as
`application/json` (body at most 256 KB, cut to the recovery page's own tail
when the whole payload is over that, 12 s timeout). Any 2xx removes the key;
a failure keeps it for the next boot; a payload whose `origin` is more than
seven days old is dropped unposted. There are no timers and no retries
within a session, and without a feed endpoint nothing is posted and the key
stays.

**The feed.** `scripts/feed_server.mjs` accepts `POST /diagnostics` (also
under the `/feed/` prefix; the OPTIONS preflight allows `POST` and
`content-type`), checks `version` 1 and the shape loosely (a trail array, a
gauge array), appends one JSON line to `data/diagnostics/boot_sessions.jsonl`
(created on demand, git-ignored, the last 200 lines kept) and prints a
compact summary to its console: the last eight trail lines, the last four
gauge readings, the watchdog line and the user agent. It answers 204, 413 to
a body over 256 KB and 400 to a malformed one. The directory is
`data/diagnostics` under the feed's root; `FEED_DIAGNOSTICS_DIR` overrides
it. A feed started before this route needs a restart to serve it; the one on
:8788 answers 405 until then, and the app keeps the key.

**The comparison first.** Before any count is read, the release build is
compared with the dev server: the dev server is a DDC debug bundle, a
different heap regime entirely, and a release build that survives the same
catalog means this was never a product problem. It is free, and it may end
the investigation. On the owner's go-ahead, on this box:

```sh
scripts/release_lan.sh                  # refuses under 40 GiB MemAvailable
# builds a release with QUANTLAY_FEED_URL=http://[internal]/ and the
# frame readout, then serves it: http://[internal]/#/games on the phone
```

The script rebuilds the renderers and the forecast worker first (a stale
worker falls back to decoding on the main thread, which is not the
comparison), builds with `--release --no-web-resources-cdn
--no-wasm-dry-run` into `quantlay-releases/<date>-release-lan-v1/build/web`,
and serves that directory through `scripts/static_server.mjs` bound to
`0.0.0.0` on port 5290 (`RELEASE_LAN_PORT`, `RELEASE_LAN_HOST` and
`QUANTLAY_FEED_URL` change the port, the printed address and the feed). It
runs nothing else and packages nothing. An earlier release build served from
a scratch copy on 24 September also died in use, at about 70 s against the
debug build's 23 s, before any count was logged; this pass repeats the
comparison with the counts in hand. If the release build dies too, the next
step is the one the question crawl already took from the other direction:
the catalog goes through the worker like the population, and the page keeps
only the rows in view.

**Production.** quantlay.world writes the trail and the beat like any host,
but records no gauge, runs no watchdog, shows no readout on its recovery
page and writes no payload (`diagnose` in `web/index.html` is off there), so
nothing is posted from it. Its feed container could not take one yet either:
a POST to `https://quantlay.world/feed/diagnostics` answers 405 until the
image carries the route (it is built from the production repository's
vendored `deploy/feed/`).

Verification (written, not run on this box): `tests/memory-recovery.spec.mjs`
keeps the recovery page's buttons and its no-engine-before-a-choice rule; the
feed's node tests run under `npm run test:renderer`.
