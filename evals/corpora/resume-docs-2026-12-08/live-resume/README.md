# Live Résumé

Leo Coleman's live résumé: one agent harness and the five platforms built on it. Ported from Claude Design: the landing
from `Portfolio page-html/Main.dc.html`, and the animation behind "Watch the build" and the Ask palette from the "Harness
Build" project (the files are in [`specs/`](specs/)), each with its markup, styles and behaviour as the design has them.

Flow: an outreach message or a direct link lands someone on the landing → they read the five builds and the notes on the
harness, checking the live work → they ask Leo's agent → they reach Leo directly or forward the page to a hiring manager.

## Stack

[Astro](https://astro.build) with the Node adapter (standalone). Pages prerender to static HTML; Ask, TestFlight access
and the console's visitor view run on the server. The landing uses no UI framework. React is scoped to
`src/components/harness-build/` (`astro.config.mjs`): the animation and Ask.

## Routes

| Route | What |
| --- | --- |
| `/` | By host. On `myliveresi.com` (and `www.`), the Live Résumé product's landing; on every other host, `lcoleman.myliveresi.com` included, Leo's portfolio: `Portfolio page-html/Main.dc.html`, five platforms on one agent harness, with the notes on the harness and an Ask my agent drawer. Rendered per request so the root can choose (`src/lib/hosts.ts`). |
| `/live-resume` | The Live Résumé product's landing ("Live Résumé Landing", its Landing frames), on any host, to preview it; `myliveresi.com`'s root serves it. |
| `/build` | The animation: Harness Build (`specs/Harness Build.dc.html`), the five builds on one site plan, scrolled or played, with Ask. The landing's "Watch the build" links open it. It is only the animation: its buttons open the live work or the landing, never other pages of this site. |
| `/testflight` | Ask for TestFlight access to the Field App, Axis Learning and Quantlay builds (`src/pages/testflight.astro`). Not in the design: added beside the landing, in its styles. Off until the App Store Connect key and groups are set (`docs/DEPLOY.md`). |
| `/api/testflight` | `GET`: whether TestFlight access is on and for which apps. `POST`: add the visitor's email to the chosen apps' external TestFlight groups (`src/lib/app-store-connect.ts`, `src/lib/testflight.ts`). Nothing is stored. |
| `/api/ask` | Ask: the conversation and what the visitor is looking at; the notes stay on the server (`src/lib/ask-notes.ts`). |
| `/api/agent/*` | Ask on the estate's agent server (`src/lib/agent-server.ts`): the LangGraph SDK routes the chat uses, as the visitor, with the résumé's key added on the server. Off until `AGENT_SERVER_URL` and `AGENT_SERVER_KEY` are set; Ask then uses `/api/ask`. |
| `/console/*` | The estate console's read-only visitor view (see `docs/DEPLOY.md`). |

The case studies (`/case/*`) and the old résumé's addresses that redirected to them (`/harness`, `/quantlay`,
`/quantlay/ask`, `/quantlay/models`, `/axis-learning`, `/studynow`, `/estate`, `/stateblock`) are gone, so they answer 404.
The case pages, their live-run stage (`/api/harness/runs/*`, the Preact `kernel` components), the recorded run and the stage
captures are in git history, before the commit that removed them.

## How it maps to the design

- `src/pages/live-resume.astro` is the product's landing, from the "Live Résumé Landing" design (its "Landing · desktop,
  light" and "Landing · phone, dark" frames; the other twelve frames are the app's screens, not built here). The markup and
  copy are in `src/components/live-resume/Landing.astro`, the design's stylesheets in `src/styles/live-resume.css`, the
  claim's Show source toggle in `src/scripts/live-resume.ts`, and the three screenshots in `public/live-resume/`. It is the
  design's own system (Editorial Cobalt: cobalt, DM Serif Display, DM Sans, DM Mono), light or dark from the visitor's
  setting. Where the design pointed at its next frame or at nothing: "Build your site" opens an early-access email to Leo
  until the app is live (`START` in `Landing.astro`), and Contact emails him; Sign in, Privacy and Terms are still the
  design's placeholders.
- `src/pages/index.astro` is `Portfolio page-html/Main.dc.html`. `src/components/landing/` has one component per section,
  their markup, copy and inline styles copied from the design; `src/styles/landing.css` is the design's stylesheet and
  variables as it has them; `src/scripts/landing.ts` is its logic class as plain DOM (the "show only what you can check"
  toggle, the Ask my agent drawer, the cases figure's replay); `src/lib/landing.ts` holds the copy the markup and
  the script share. The page prerenders to static HTML. Like the design's, the drawer takes a question and shows it in
  the thread; it does not answer yet. Where the page differs from the design, it is on purpose:
  the email and the Axis Learning and Estate console links fill the design's placeholders with the previous version's routes
  (`axis-learning.app/demo/`, and `/console/` with `?demo=tour&from=resume`, the console's visitor view on this origin); the
  Field App is a private iOS build, so its cell reads "Private iOS app" until TestFlight access is on, then links to
  `/testflight`; and the tables stack into cards up to 879px, not the design's 719px, because between the two the text
  columns were squeezed to a sliver (`styles/landing.css` marks it). Link labels stay no wider than the widest the design had
  (`lcoleman.myliveresi.com`), since a wider one narrows the text column. The cases section's figure is not the design's local-to-cloud animation: it is "One harness, many departments"
  (`src/components/landing/OneHarness.astro`), the harness image deployed by CI/CD as a general harness and a harness per
  department (own agents, own data, the harness as one pinned submodule), one process or many services behind the same
  card, and a decision model that scales a harness between configurations already approved in Git. The other bracketed
  placeholders are still open.
- `src/pages/build.astro` is `specs/Harness Build.dc.html`, the previous landing, now only the animation. Its buttons
  open the live work (quantlay.world, `axis-learning.app/demo/`, the console's visitor view) or the landing (the harness's
  button reads "Read the notes" and opens `/#notes`); the "Case study" buttons and the map's links to them are removed.
  Its top bar is the landing's header, so the two don't read as separate sites: the same name, role, links, type and colours,
  at the same coordinates (`src/styles/build-topbar.css`, drawn by `SiteHeader` in `harness-build.jsx` and by
  `FirstFrame.astro`; the bar is 82px, `HDR_H`). Below 860px the landing wraps its links onto more rows, which a fixed-height
  bar can't, so this one drops Experience, Résumé and LinkedIn, then Ask my agent, then the city. The name leads to the
  landing, and Ask my agent opens the Ask palette here.
- The animation is in the site's design system, not the old résumé's: the ledger palette, Archivo for headlines, labels and
  controls, Source Serif 4 for running text, the landing's 6px controls and green focus ring (`EC`, `ECF`, `EC_CAP`,
  `EYEBROW` and `BP` in `harness-build.jsx`, mirrored in `FirstFrame.astro`; the Ask palette's constants in `AskChat.jsx`).
  It was Editorial Cobalt (DM Serif Display, DM Sans, DM Mono, cobalt on warm paper). The products keep their own worlds:
  Quantlay's, Axis Learning's and the Estate console's palettes and type (`QL`, `AX`/`AXT`, `ES`) are what those products
  look like. Its eyebrow reads "Watch the build", the name of the link that opens it. The MyLiveResi act's design caption
  ("46 — Editorial Cobalt") stays as the design has it: it describes the product's own system, which is Editorial Cobalt
  (see the Live Résumé landing).
- `src/components/harness-build/animations-v3.jsx`, `tweaks-panel.jsx` and `harness-build.jsx` are the design's files,
  verbatim apart from their React imports and the links (this site in place of myliveresi.app; the case-study buttons
  are gone). They share names through `window`, as they did in the design's runtime.
  `scenes.js` holds the design's 48 scenes; `src/pages/build.astro` sets `OM_SCENES`, `OM_PLAYBACK` and
  `TWEAK_DEFAULTS` before the engine starts, as the design's helmet did.
- Ask (`src/components/harness-build/AskPalette.jsx`, `AskChat.jsx`, `AskAgent.jsx`) is `specs/Ask Palette.dc.html` on
  [assistant-ui](https://www.assistant-ui.com): a floating composer in the landing's ink ("Ask my agent") that morphs open into the
  chat, whose composer is assistant-ui's mobile composer. It runs on the agent server with assistant-ui's LangGraph
  runtime (`AskAgent.jsx`, loaded only when `/api/agent` says the server is connected), otherwise on its local runtime
  against `/api/ask`. `ask-bridge.js` stands in for the design's `window.claude.complete` in the animation's own code.
## Ask's documents

`corpus/` is what Ask may quote: one folder per subject, one markdown file per document, written from this site's own text
(the landing's cover, experience, case studies and the seven notes on the harness; the product landing; `ask-notes.ts`)
and the harness as built. **Change a document and its corpus file in the same pull request**, or Ask answers from the old
text. `corpus/manifest.yaml` holds exceptions only (`summary`, `public: false`); a file's project, title and date are
found. Only the current text is kept: when a document changes, its corpus file changes with it, and git keeps the history.

`.github/workflows/ingest.yml` checks the corpus on every pull request. On a push to main that changes it, CI builds it into
an image (`ci/corpus.Dockerfile`) and promotes the digest into quantlay-infra, where Flux reruns the Job `resume-library`
(`platform/agent-harness/17-resume-library.yaml`): the agent server's own loader puts it in the library Ask searches before
it answers. CI never writes the cluster. `evals/ask-p1/` holds the question set and the runner that measures Ask with and
without it (`plans/023-ask-retrieval-system-spec.md`).

### The repositories' docs

Beside the notes, Ask can search the documentation of the repositories this site mentions (`README*.md` and `docs/**/*.md`
of agent-harness, agent-protocol, quantlay, quantlay-infra, live-resume, estate-dashboard and axis-study), in the library
`resume-docs`. The notes in `corpus/` stay first: they are searched for every question, and the docs only when Ask asks
for them (`search_knowledge`, base `library-resume-docs`).

- `corpus-sources.yaml` lists the repositories, each with a `project` folder and its include/exclude globs; every exclude
  names why. Vendored skills and third-party content, generated files, changelogs, incident and postmortem write-ups,
  campaign drafts, licence notices and memory or notes folders are excluded everywhere.
- `ci/sync_docs.py` reads each repository's default branch (a token per repository from `ci/app_token.py`, or `gh`'s with
  `--token-from-gh` on a laptop), selects the files, and writes them to `docs-corpus/<project>/<path>` (git-ignored; the
  workflow syncs into the image's build context), each file dated from its own last commit. `docs-corpus/SOURCES.json` has
  each project's commit and date.
- **The site is public, so a safety pass runs before anything is written.** Private IPv4 addresses (10/8, 172.16/12,
  192.168/16, 100.64/10), cluster hostnames (`*.svc`, `*.svc.cluster.local`, `*.internal`, `*.local`, `*.lan`), e-mail
  addresses, OpenBao paths (`kv/...`, `secret/...`) and home directories (`/home/<user>`) become `[internal]`; a file
  holding anything credential-like (API keys and tokens, JWTs, private key blocks, `password=`/`secret=` with a value) is
  left out whole. Every count and every exclusion is in `docs-corpus/SYNC_REPORT.json` and in the job summary, never the
  value matched. Ask is told that `[internal]` means withheld, and not to guess it.
- The docs go the way the notes go, in the same image: the `image` job syncs them into `/docs-corpus` beside `/corpus`, and
  the Job loads each directory into its own library, pruned to that directory (`resume`, `resume-docs`). No runner touches
  the database. The ingest workflow's `check` job tests the sync and runs the loader's `--check` on both directories, on
  every pull request and before every build. A build starts on a push to main that changes the notes, `corpus-sources.yaml`,
  the sync, or this repository's own README or docs, on `repository_dispatch` of type `docs-changed`, and by hand (Actions →
  Run workflow, on main). A source repository sends the dispatch from its own workflow on a push to main that changes its
  docs (the lines are in `corpus-sources.yaml`); there is no cron.
- Try it: `python3 ci/sync_docs.py --out /tmp/docs-corpus --token-from-gh`, then, with agent-harness installed,
  `python -m agent_harness.backend.library resume-visitors resume-docs /tmp/docs-corpus --check`.
- Tests: `python3 -m unittest discover -s ci -p "test_*.py"` (PyYAML needed; no network).

## Before this goes live

- The landing's bracketed placeholders are still open: the Field App's cell (it reads "Private iOS app" until TestFlight
  access is on), and the references. Note 5 links a shared LangSmith trace (a real `quantlay-report-writer`
  run, tagged with its commit) in place of CI runs, since the harness repo is private. Note 1 links the harness repository
  (`github.com/LSAL-Solutions/agent-harness`), which is private: visitors without access get GitHub's 404.

## Development

```bash
npm install
npm run dev        # http://localhost:4321 (Ask and TestFlight access need .env; see .env.example)
npm run check      # type-check
npm run build      # dist/: static pages + the Node server for Ask, TestFlight access and the console
node dist/server/entry.mjs
```
