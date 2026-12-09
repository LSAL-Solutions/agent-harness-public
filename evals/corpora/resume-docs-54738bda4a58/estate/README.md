# Estate console

The platform engineer's view of the estate: reads from your tools, writes only through pull
requests. A Flutter web app on Material 3 (`package:material_ui`), ported from the StateBlock canvas
board "Estate console — the platform engineer's view" and the eight "Systems, drawn as motion" boards.

## What is here

- `lib/theme/` — the Material 3 theme built from the board's tokens (ground `#fbfaf7`, ink `#2a2825`,
  the three accents), Archivo / Newsreader / IBM Plex Mono bundled under `assets/google_fonts/`.
- `lib/console/console_state.dart` — one state object: view, scope, region, search, layers, lens,
  filters, mode, time (240 steps a day, 90 ms ticks), selection per view, changes, the chrome.
- `lib/console/model/estate_data.dart` — the board's estate as fixtures (12 services, edges, fleets,
  SLOs, deploys, agents, crews, models, platform services, teams, policies, the briefing). Values are
  simulated, as every map caption says. Swap for live readers (Flux, k3s, GitHub) here.
- `lib/console/console_header.dart` — ESTATE · View group · Scope · Region · search · + New ·
  Changes · Briefing · alerts · SOURCES 8/9 · Share.
- `lib/console/rails/` — the left rails (layers, lens, filters, mode; platform lens, teams, policies;
  agents, needs you; deployments, catalog).
- `lib/console/maps/` — the maps as painters: the estate (symbols, readings, flows, boundaries,
  contours), orbits, agents, crews, the router.
- `lib/console/panels/` — the right rails: the service detail with its tabs and actions, the
  platform service or team, the agent or crew, the model.
- `lib/console/overlays/` — "Since you left", the quick-change sheet, the composer, the tray,
  sources, the permalink, the table view, the code view, the policy editor, the postmortem, logs.
- `lib/console/footer/` — time controls and the timeline per view.
- `docs/M3_CROSSREFERENCE.md` — how each board element maps onto a Material 3 component.

## Run

```
flutter pub get
flutter run -d chrome
flutter test
flutter build web --release
```

The stage is 1440×900 and scales to the window. With reduced motion the clock starts paused.

## Laws the shell keeps

Every write path creates a change and opens the tray with "PR #N opened"; stops and alert handling
are immediate and audited; actions show a dry run and need a change ticket; the permalink carries
scope, time, layers, lens and selection.
