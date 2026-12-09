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
| `/build` | Hidden (owner, 2026-12-08): it sends a visitor to the landing, and nothing links to it. The code stays: the animation, Harness Build (`specs/Harness Build.dc.html`), the five builds on one site plan, scrolled or played, with Ask. `SHOWN` in `src/pages/build.astro` brings it back. |
| `/testflight` | Ask for TestFlight access to the Field App, Axis Learning and Quantlay builds (`src/pages/testflight.astro`). Not in the design: added beside the landing, in its styles. Off until the App Store Connect key and groups are set (`docs/DEPLOY.md`). |
| `/evidence.json` | The numbers the landing's Evals section shows, as the agent harness's `scripts/evidence.py` wrote them (`src/data/evidence.json`): what may be shown, each with its n, dataset version, date and harness revision, and what it withheld, with the reason. Prerendered. |
| `/api/testflight` | `GET`: whether TestFlight access is on and for which apps. `POST`: add the visitor's email to the chosen apps' external TestFlight groups (`src/lib/app-store-connect.ts`, `src/lib/testflight.ts`). Nothing is stored. |
| `/api/ask` | Ask: the conversation and what the visitor is looking at; the notes stay on the server (`src/lib/ask-notes.ts`). |
| `/api/agent/*` | Ask on the estate's agent server (`src/lib/agent-server.ts`): the LangGraph SDK routes the chat uses, as the visitor, with the résumé's key added on the server, and `POST /api/agent/session` (a Turnstile token for a session cookie). Off until `AGENT_SERVER_URL`, `AGENT_SERVER_KEY` and the Turnstile pair are set; Ask then uses `/api/ask`. Public, with the guard below. |
| `/lab` | The Lab: one question, two models. Claude Haiku 5.5 and NVIDIA Nemotron 3 Super (on Leo's own DGX Spark) answer side by side through the same agent, with time to first token, total time, tokens and cost, and a "How it was answered" panel (the retrieved passages per library, the tool calls, the run and trace ids). Six recorded runs (`src/data/lab-recorded.json`) load at once; "Run it live" goes through `/api/lab`. Beneath them, "Sparks live" (Super's serving numbers from the cluster's Prometheus) and a placeholder for the retrieval lab. Prerendered. `src/pages/lab.astro`, `src/scripts/lab.ts`, `src/lib/lab/`. |
| `/lab/recorded.json` | The recorded runs, a static file in the image (so replay works when the agent server doesn't). Captured with `scripts/lab_capture.py`, built by `scripts/lab-record.mts`. |
| `/api/lab`, `/api/lab/session`, `/api/lab/run`, `/api/lab/sparks` | The Lab's server (`src/lib/lab/lab.ts`): `GET` status; `POST` a Cloudflare Turnstile token for a session cookie; `POST` a question for an event stream of the two runs; `GET` the serving numbers. Public, with the protections below. |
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
  the script share. The page prerenders to static HTML. The drawer answers: it asks the agent server the way /build's Ask
  does (`src/scripts/ask.ts`: a thread per visitor, a streamed run through `/api/agent`, plain `fetch`, no React), or
  `/api/ask` when the server isn't connected, and streams the answer into the thread as text. With `LANGFUSE_TRACES_URL` set,
  each answer links to its run's trace in Langfuse and the latest link is pinned under the header (`src/lib/ask-run.ts`).
  Where the page differs from the design, it is on purpose:
  the email and the Axis Learning and Estate console links fill the design's placeholders with the previous version's routes
  (`axis-learning.app/demo/`, and `/console/` with `?demo=tour&from=resume`, the console's visitor view on this origin); the
  Field App is a private iOS build, so its cell reads "Private iOS app" until TestFlight access is on, then links to
  `/testflight`; and the tables stack into cards up to 879px, not the design's 719px, because between the two the text
  columns were squeezed to a sliver (`styles/landing.css` marks it). Link labels stay no wider than the widest the design had
  (`lcoleman.myliveresi.com`), since a wider one narrows the text column. The cases section's figure is not the design's local-to-cloud animation: it is "One harness, many departments"
  (`src/components/landing/OneHarness.astro`), the harness image deployed by CI/CD as a general harness and a harness per
  department (own agents, own data, the harness as one pinned submodule), one process or many services behind the same
  card, and a decision model that scales a harness between configurations already approved in Git. The harness row's Check it cell also
  links to the Lab (`/lab`), which the design doesn't have. The other bracketed
  placeholders are still open.
- The Evals section (`src/components/landing/Evals.astro`, after the notes) and Note 6's evals rows are not in the design. They
  use its classes and add no CSS. Every number comes from `src/data/evidence.json`, which is written, not edited: in the
  agent-harness checkout, `python scripts/evidence.py --site <this checkout>/src/data/evidence.json` regenerates it from the
  eval results (`docs/EVALS.md`, section 8), and `src/lib/evidence.ts` says each number the way the page does. A number the file
  does not have reads "not run yet". A rate over fewer than 30 questions is a count, and a judge's score with no audit is not
  shown (the file lists it, withheld, with the reason). Note 6's stages that have no data yet say what they wait on.
- Progressive disclosure (owner, 2026-12-08: less to digest, no depth cut), none of it in the design. A section bar under the
  header (`src/components/landing/SectionBar.astro`) sticks once the header scrolls away, marks the section in view, and then
  shows the résumé menu and "Email Leo"; two chips under the cover send a recruiter to `#experience` and an engineer to
  `#cases`. The seven notes and the Evals parts are folds (`details.fold`): the title and a one-line gist show, the body opens
  on a click, and any link to a fold or into one opens it (`src/scripts/disclosure.ts`); "Open all" opens a group, printing
  opens everything, and find in page still finds closed text. Evals' "At a glance" tiles stay open. Notes 1, 2, 3 and 5
  describe the software stack, so each leads with a UML diagram (`src/components/landing/uml/`: component, class, sequence
  and component diagrams, static SVG styled by `src/styles/uml.css`), and keeps its own figure, table and panels, every
  row, in a "Table view".
- `src/components/landing/ModelChapter.astro` is the Quantlay model chapter, "From players to one game" (`/#model`, after the
  notes on the harness and the Evals; each view opens from its own hash: `#model-map`, `#unit-matchups`, `#live-loop`, `#outcomes`). It has no
  frame in `Main.dc.html`, so it is built from the landing's own parts and drawn in its tokens: the section head and "Ask about
  this" button of the other sections, Note 1's figure idiom (white boxes on the page ground, a chevron between layers), the
  sheet, the buttons, and the type and radius tokens in `styles/landing.css`; its own rules are in `styles/model-chapter.css`.
  It is plain Astro and a plain script (`scripts/model-chapter.ts`), like the rest of the landing. The words and numbers are in
  `src/data/quantlay-model/` (`views.json`, `results.json`, `proof.json`); one folder feeds the page, the chart and Ask's note.
  The spec it was built from asked for Editorial Cobalt and a Next.js hub; where that differs from this page, this page wins:
  the ledger green is the one accent (cobalt in the spec), Archivo and Source Serif 4 are the type (DM Serif Display and DM
  Sans), boxes are 6px controls on the page ground like Note 1's (8px, no fill), the views are laid out by a CSS grid that
  stacks on a phone (hand-set SVG coordinates), and the possession replay plays in the chapter (`public/model/`, from
  `notebooks/play_tensor_observatory.ipynb` section 12 in the quantmodel repository) because `/build` is only the animation. The
  diagram and its detail strip are at most 960px wide, so the floating "Ask my agent" button never covers them at 1280px or
  1440px. Without script every view and every detail shows, one under the other.
- `src/pages/build.astro` is `specs/Harness Build.dc.html`, the previous landing, now only the animation, and hidden: with
  `SHOWN` false it redirects to the landing. Its buttons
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

## The Lab

`/lab` runs one question on two arms of the same agent, `resume-ask-eval-haiku` (Claude Haiku 5.5, Anthropic's API) and
`resume-ask-eval-super` (Nemotron 3 Super, vLLM on spark3). The agent server serves them as siblings of `resume-ask`: the same
record, so the same prompt, notes, retrieval and tools, and only the model differs. The site asks for them through the résumé's
own platform key (the policy lets any named caller run any agent in its tenant), and **only** them: the visitor sends a question
and nothing else, and the server picks the agents.

- **Public, behind Turnstile.** A visitor passes Cloudflare Turnstile once; the server verifies it with Cloudflare (success,
  action `lab`, an allowed hostname) and sets a signed, HttpOnly, SameSite=Strict cookie that lasts 30 minutes, belongs to the
  address it was issued to and carries a budget of 5 pairs. Every run checks it. Without the Turnstile pair, live runs are off and
  the recorded runs still work.
- **Limits.** Per address: 3 pairs in 10 minutes, 10 in 24 hours, 6 session starts in 10 minutes. Everyone: 30 pairs in 10
  minutes, 300 a day (`LAB_PAIRS_PER_DAY`). A request body is at most 4 KB, a question at most 500 characters. A run stops at 8
  model calls, 12 tool calls, 6,000 output tokens, a model call whose prompt passes 100,000 tokens, or its wall-clock limit (Haiku
  60 s, Super 200 s); a run the agent server hasn't started within 20 s (Haiku) or 60 s (Super) is let go too, since the server
  queues a run until its model has room and the wait would hold a slot. A stopped run is cancelled on the agent server, and so is
  one whose browser leaves. No CORS: a request from another
  origin is refused and no reply carries an allow-origin header. Counters are in the process (one replica).
- **Slots and a queue.** The public gets 2 Super runs at once (`LAB_SUPER_SLOTS`; the server has 10 in all) and 6 Haiku runs. A
  pair that finds Super's slots full waits up to 25 seconds in a queue of 3, then Super shows a recorded run (the pair's Haiku
  answer still runs). The agent server queues a run further until Super has room; the page shows that wait on its own.
- **Haiku's budget: $20 a UTC day** (`LAB_HAIKU_DAILY_USD`), counted from each run's `usage_metadata` (input, output, cache reads
  and cache writes) at Haiku 5.5's prices (`src/lib/lab/pricing.ts`). A run reserves $0.02 first, so a burst can't pass the cap,
  and settles for what it cost (a run cut off before any usage arrives counts $0.002). At the cap, new pairs run on Super alone,
  with a note on its latency (median about 65 s through the full agent, against about 3 s for Haiku). The counter is kept in the
  agent server's key-value store, not on the site: the pod has no volume and every merge to main replaces it (`src/lib/lab/spend.ts`
  has the design). If the counter can't be read, Haiku stays off.
- **Logging.** Lab runs are traced to Langfuse like every agent-server run, tagged `lab` and `arm:<arm>`, under a hashed visitor
  id. The page says so in one line.
- **Sparks live.** `/api/lab/sparks` runs a fixed list of PromQL expressions (`src/lib/lab/sparks.ts`) against Prometheus and
  caches the result for 15 seconds; the browser never sends a query.
- **Tests.** `npm test` (Node's runner, no dependency): pricing, the stream reader against two real captured streams, the
  session, the counters, the spend ledger, and the whole Lab against a fake agent server. CI runs it before the build.

### Ask's chat guard

The proxy at `/api/agent/*` is public and spends model tokens, so `src/lib/ask-guard.ts` (settings in `src/lib/ask-config.ts`,
the `ASK_*` variables) stands in front of it, built from the Lab's guards (`src/lib/lab/guards.ts`) and the same Turnstile check
(`src/lib/turnstile.ts`).

- **A session, from one Turnstile pass.** When the chat opens, the page passes Cloudflare Turnstile (action `ask`, an allowed
  hostname) and posts the token to `POST /api/agent/session`, which sets a signed, HttpOnly, Secure, SameSite=Strict cookie scoped
  to `/api/agent`. It lasts 60 minutes, belongs to the address it was issued to, and is made with the agent server key under its own
  purpose (a Lab session is not an Ask session). Every run, new thread and cancel needs it (401 `session_required`; the page passes
  the check again once and retries). Without the Turnstile pair Ask stays off the agent server, as the Lab's live runs are off:
  `GET /api/agent` says `agent: false`, the other routes answer 503, and the chat answers through `/api/ask`.
- **Limits, all peeked before anything goes upstream and counted only when every one passes.** Per session 20 questions; per
  conversation 12; per address 10 questions in 10 minutes and 60 a UTC day, 10 new conversations an hour, 60 thread reads in 10
  minutes, 6 session starts in 10 minutes; everyone 1,500 questions a UTC day and an estimated US$5 a UTC day (each run counts
  `ASK_USD_PER_RUN`, US$0.004: the stream is passed through unread, and the Lab's Haiku ledger is the Lab's own budget), and 6 runs
  at once with 6 more waiting up to 20 seconds for a slot. A run holds its slot until its stream ends, however it ends, and for at
  most 5 minutes. A cancel needs the session and is never counted. A refusal is `{code, message, retry_after_s}`: 401 for no session,
  429 for a limit. The drawer shows its line, with an email link when the visit's, the address's or the whole site's allowance is
  used up, and a "Start a new conversation" button when a conversation is full.
- **In the process.** The counters are in memory, like the Lab's: one replica, and a restart starts them over. The day's spend
  cap and the Anthropic console's own limit are the backstops.
- **Tests.** `src/lib/ask-guard.test.ts`: each limit at its number, a refusal counting nothing, the session cookie, the UTC day.

### The recorded runs

`scripts/lab_capture.py` asks the live arms the six questions (through the eval runner's platform key; see its docstring), saving
every stream event with its arrival time; `node scripts/lab-record.mts <raw dir>` reads them with the site's own reader into
`src/data/lab-recorded.json`. Capture again when the agent, the notes or the models change enough to make the recorded answers
stale; the page shows each run's date.

## Ask's documents

`corpus/` is what Ask may quote: one folder per subject, one markdown file per document, written from this site's own text
(the landing's cover, experience, case studies and the seven notes on the harness; the product landing; `ask-notes.ts`)
and the harness as built. **Change a document and its corpus file in the same pull request**, or Ask answers from the old
text. One corpus file is written, not edited: `corpus/quantlay/model.md` comes from `src/data/quantlay-model/` by
`node scripts/quantlay-model-note.mjs` (`npm run note:model`), and `npm run check` fails when it is out of date.
`corpus/manifest.yaml` holds exceptions only (`summary`, `public: false`); a file's project, title and date are found. Only the current text is kept: when a document changes, its corpus file changes with it, and git keeps the history.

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
