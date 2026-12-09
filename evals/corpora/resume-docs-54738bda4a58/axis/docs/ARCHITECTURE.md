# How the app is built

The Flutter app (iPhone, iPad, Android, Mac and the web) follows Flutter's layered architecture: a **data** layer of
services and repositories, a **domain** of models and use cases, and a **UI** of views over view models. The look comes
from one place, the design journey, through generated tokens and one kit of components.

```
lib/
  main.dart, main_demo.dart     composition roots: build the services and repositories, run the app
  config/dependencies.dart      AppScope: the repositories every view model is built from
  data/
    services/                   stateless wrappers: the study API, live updates, sign-in, speech, the browser
    repositories/               state and its rules: study (guides, answers, reviews, checks, helper chats),
                                session (who is using the device), settings, stats, the sync coordinator
  domain/
    models/                     guides, work, households, study style and guidance, dates, helper chats, stats
    use_cases/                  rules over models: the week plan, answer text, the learning-stats sentences
  ui/
    app.dart                    the MaterialApp: theme, routes, deep links
    core/theme/                 the journey's tokens (design.g.dart is generated), AxisTheme, motion, ThemeData
    core/widgets/               the kit: frame, surfaces, buttons, labels, progress, controls, chat, charts…
    core/visuals/               a guide's real visuals: maps, charts, graphs, number lines, drawings, pictures
    core/view_model.dart        ViewModelBuilder: builds a view model once, rebuilds its view, disposes it
    features/<feature>/
      view_models/              ChangeNotifiers: read repositories, expose what the view shows, take its actions
      views/                    widgets: layout and motion only, everything else from the view model
  demo/                         the public demo: made-up content, an in-memory server, the tour
```

## Rules

- **Views are lean.** A view gets its view model in its constructor and shows what the view model exposes; it holds
  only UI state (an animation, a scroll position, a focused field). Anything a test should check lives in the view
  model or the domain.
- **View models are built from repositories** (constructor injection, from `AppScope`) by the route, through
  `ViewModelBuilder`, and they listen to the repositories they read.
- **Repositories are the single source of truth**: saved on the device first, synced with the server, and they
  notify. Services never hold state.
- **The domain is plain Dart.** Use cases read the repositories through small interfaces (`StudyRecords`), so they
  test without a server or widgets.
- **Remove what you replace.** A rebuilt screen deletes the one it replaces in the same change; nothing old is left
  to flash while data loads.

## The look

`docs/design/journey.html` is the design: every screen, the loop between the student's and the grown-up's devices,
and the motion behind it. `docs/design/journey.json` is its data, and `python3 tool/design/gen_tokens.py` writes it
into `lib/ui/core/theme/design.g.dart`:

- the 13 palettes' colour roles in light and dark;
- the learning roles (next step, got it, try again, soft tip, helper bubbles, chart colours) as aliases of those
  roles;
- the spring tokens, and which spring each named motion moves on.

`AxisTheme` (`context.axis`) carries the rest of the kit as tokens:

- sizes, radii and text;
- what changes with the study style: Explore's leaf panel and bold headline, Build's rounder panels and week strip,
  Focus's tighter radii and timetable;
- the comfort settings: calm motion, celebrations, easy-read letters.

A look changes in the tokens, never inside one widget.

The journey draws a few things as stand-ins: its world map, its number line, its sheets of paper. The app keeps its
real visuals (`ui/core/visuals/`) and fits them to the kit.

## Seeing a screen

```
flutter test tool/screens/journey_test.dart                              # → build/journey/<screen>.<style>.<mode>.png
flutter test tool/screens/journey_test.dart --dart-define=ONLY=s-week    # one screen
```

These tests draw the real app on the demo's made-up content, on the journey's 342 × 720 phone, in every study
style, light and dark. Each area keeps its screens in its own `tool/screens/journey_*_test.dart` on the shared
`journey_harness.dart`.
