# The public demo

The real app, on made-up content, open to anyone and embeddable in the live résumé:

| | |
|---|---|
| Production | https://axis-learning.app/demo/ |
| Lab | https://lab.axis-learning.app/demo/ |
| Locally | `ci/build_web.sh`, then `python3 -m http.server -d build/web-demo 5187` → http://127.0.0.1:5187/ (it is static files) |

Everything else on those hosts stays behind Cloudflare Access (see [Cloudflare](#cloudflare-the-owners-one-step)).

## What it is

`lib/main_demo.dart`, built to `build/web-demo` with `--base-href /demo/` (ci/build_web.sh) and served
by the study server at `/demo/`. It is the same app the family uses, every screen and widget, wired to an
in-memory study server (`lib/demo/demo_server.dart`) behind the app's own API client. Her answers save, she
turns guides in, a grown-up's review comes back with its hints, and a photo becomes a guide on her week.

- **Made-up only.** One student, Sam, grade 4, no photo; the grown-up is "Alex". The week (`lib/demo/demo_content.dart`)
  is two guides written for the demo (`assets/demo/guides/`): *Fractions on a Number Line* (half done, due
  Thursday) and *Continents and Oceans* (turned in, reviewed, two answers sent back with hints, due Wednesday).
  The three photos a visitor can try (`assets/demo/photos/`, drawn by `tool/demo/make_photos.py`) are a
  graded fractions quiz, a spelling list and a class newsletter, made for the demo: no real child's work,
  handwriting, face, name, school or place. Each becomes its own guide (`fix-fractions`, `spelling`,
  `water-cycle`). No real guide, answer, review or photo is in the app at all; tests read the repository's
  fixture from disk (test/flutter_test_config.dart).
- **Nothing kept.** Settings, answers, turn-ins, reviews and added guides live in the page's memory and are
  gone on reload. No accounts or sign-in, no cookies, no localStorage, sessionStorage, IndexedDB, Cache Storage
  or service worker, no analytics, no server writes, nothing fetched from anywhere but `/demo/` (fonts and
  CanvasKit included). The API client's address is `https://demo.invalid`, which never resolves.
- **No PIN** on the grown-ups area: reviewing is part of what it shows.
- **No tooltips.** The tour dims the screen but for what the step is about, which stays lit and working, with
  the step's words beside it (lib/demo/demo_chrome.dart).

## Deep links

The route after the `#`. Changing the `#` moves the running app there without a reload, so a stage steps
through them by setting the iframe's `src` to the same address with a new `#…` (a same-document navigation:
the app keeps running; a cross-origin page can't set `contentWindow.location.hash` itself):

| Link | Shows |
|---|---|
| `/demo/#/` | Her week |
| `/demo/#/guide/demo-fractions?q=q2` | The guide player on a question (a number line to mark) |
| `/demo/#/guide/demo-continents?q=q3` | An answer reviewed: **Try this one again**, with its hint (q2 shows **Got it**) |
| `/demo/#/materials` | Materials |
| `/demo/#/snap` | Add school material, with the demo's photos to pick |
| `/demo/#/snap?photo=quiz&step=check` | A photo being checked: "Does this look right?" (`quiz`, `spelling`, `newsletter`) |
| `/demo/#/snap?photo=spelling` | A photo being read, then checked |
| `/demo/#/progress` | Progress |
| `/demo/#/grown-ups` | Grown-ups: the week planner, reviews |

From a photo being checked, **Create study guide** puts its guide on her week (due Friday), and the toast
says so; it's on the week behind it.

## Embedding (the résumé's stage)

```html
<iframe src="https://axis-learning.app/demo/?embed=1#/guide/demo-continents?q=q3"
        title="Axis Learning, live" loading="lazy" style="border:0;width:100%;height:100%"></iframe>
```

`embed=1` drops the demo banner and the tour for a clean stage. The page may be framed only by the origins
its `content-security-policy: frame-ancestors` names: itself, `http://localhost:3000` (the résumé's dev
server), and the build setting **`DEMO_EMBED_ORIGINS`**, a
GitHub repository variable (Settings → Secrets and variables → Actions → Variables), e.g.
`https://leo.example` (space- or comma-separated). CI passes it to the build as SHA-256s (the tour's allow
list: an origin can carry a family name, and the demo build carries none) and to the image
(`AXIS_DEMO_FRAME_ANCESTORS`, the server's header); after changing it, run the workflow on
`development` (Actions → axis → Run workflow), then promote to `main` as usual. Nothing but `/demo/` may be
framed (`x-frame-options: SAMEORIGIN` everywhere else).

## The guided tour

Quantlay's contract, so the résumé links to both the same way:

```
https://axis-learning.app/demo/?demo=tour&from=resume&return=<the résumé page, URL-encoded>&step=<id>
```

- `demo=tour` starts it; `step` opens on one of `week`, `guide`, `feedback`, `photo`, `end`.
- `from=resume` names the sender ("Back to the résumé" on the last step).
- `return` is honoured only on an allowed origin (the list above); anything else and the button doesn't show.
  It is never an open redirect.
- Visitors can also start it from the banner (**Take the tour**). Each step dims its screen but lights one
  thing, scrolled into view with a ring around it (her next guide, the number line, the reviewed answer with its
  hint, the quiz photo), and a tap there works as usual. The step's words sit on the roomier side of it.
  **Try it yourself** lifts the dim and the banner offers **Continue the tour**. ← / → / Esc work too.
- A screen marks what a step can light with `DemoSpot('<id>', child: …)` (nothing outside the demo); the step
  names it in `DemoTour.steps` (`spot:`).

## What runs on sample content (don't tell a visitor it's live)

Live, in the visitor's browser: every screen, the guide player and all its parts (number lines, charts,
coordinate grids, maps, spelling read aloud by the browser's own voice), saving answers, turning in, a
grown-up's review and send-back, the week planner, the guide builder, study styles and guidance.

Sample content, not live:

- **Reading a photo.** The three demo photos have fixed results written for them; the camera and the photo
  library aren't used. At home the household's own model reads photos and writes the guide (docs/MODELS.md).
- **Guide writing** from photos, and the **answer checks** (complete, understanding, own words, the soft check
  before turn-in): off in the demo (`/api/config` says `writer: false, checker: false`).
- **The study server, Postgres, Supabase Realtime, Auth0, sign-in, pairing, live updates between devices**: not in the
  demo. Its "server" is the page's memory.
- A grown-up's **photo uploads** in the demo go nowhere.

## Cloudflare: the owner's one step

The demo route is public only when Cloudflare Access lets it through. In Cloudflare Zero Trust → Access →
Applications → **Add an application → Self-hosted**:

1. Name: `Axis Learning demo (public)`. Session duration: any.
2. Public hostname: domain `axis-learning.app`, path `demo` (add a second hostname
   `lab.axis-learning.app`, path `demo`, to open lab's too). Access matches the most specific path first,
   so this application wins over the site-wide one for `/demo` and everything under it, and only there.
3. Policy: action **Bypass**, include **Everyone**. Save.

Then check: `curl -sI https://axis-learning.app/demo/` answers `200` with the
`content-security-policy: frame-ancestors …` header, and `curl -sI https://axis-learning.app/` still
redirects to the Access login.

While there, keep the demo free of anything the app can't vouch for: zone features that add cookies or
scripts (Bot Fight Mode's `__cf_bm`, Web Analytics' automatic beacon, Rocket Loader, Zaraz) apply to
`/demo/` too; turn them off for the zone, or for `/demo*` with a Configuration Rule.

## Keeping it made-up

`ci/check_demo.py` runs after every build and stops the image if the demo carries anything real: the family's
names and places, the real guide's ids and pictures, any asset from `data/guides/`, a picture outside the
demo's own photos, a service worker, or a font fetch from Google. `test/demo_test.dart` checks the demo's
sources and assets the same way, and the deep links, the tour and its allow list. New demo content goes in
`assets/demo/` and `lib/demo/demo_content.dart`, made up, never copied from her work.
