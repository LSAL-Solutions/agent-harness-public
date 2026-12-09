# backend: Axis Learning's backend in Python

Axis Learning's server, in Python. It replaced the Dart server; the app (`lib/`) is the contract it is built to. It
started on an empty database of its own: nothing was carried over. **MODEL.md** is the domain model: its aggregates,
entities, states and invariants.

How the parts connect: a **household** has members; a grown-up adds **guides** to it, for every child or for one; each
child's **work** on a guide is her answer sheet, the rounds she turned in, a grown-up's review (and each round's as it
was sent), the answer checker's ratings and her chats with the study helper. Every action takes the member asking, and
the household checks that member's rights (`Household.authorize`) against one role table. Around them: **sign-in** says
who a request comes from, **data** keeps it all in Postgres (where row-level security enforces the same rights again),
**events** tell every device what changed through Supabase Realtime on that same Postgres, **pictures** live in object
storage, **crypto** seals what's personal in both, the **models** write guides from photos, rate her answers and help
her think, and **stats** tell grown-ups how her learning is going.

| Package | What it holds |
|---|---|
| `axis.users`, `axis.guides`, `axis.work` | the domain: entities, values, their rules, and the JSON the app reads |
| `axis.signin` | grown-ups' OpenID Connect tokens, devices' tokens, pairing codes and invites, live tokens |
| `axis.data` | Postgres (schema, migrations, row-level security, repositories, live events) and an in-memory store |
| `axis.events` | what changed, who hears it, and on which live channel |
| `axis.pictures` | guides' pictures in S3-compatible object storage, read and written through the guide's rules |
| `axis.crypto` | encryption at rest: keys, and sealing a value against where it lives |
| `axis.models` | the model server: the guide writer, the answer checker, the study helper (and its answer guard), the guide checks |
| `axis.stats` | learning stats for grown-ups: a read model of a child's work, never stored |
| `axis.api`, `axis.server` | the routes the app calls and the site (the web app, the public demo); `python -m axis.server` |

Services depend on interfaces (`HouseholdRepository`, `DataStore`, `SignInRecords`, `EventPublisher`, `PictureStore`),
each with an implementation for production and one in memory for tests; the domain classes don't know about either.

To run the tests: `pip install -e ".[dev]" && pytest` (Python 3.12+). The Postgres tests run when
`AXIS_TEST_DATABASE_URL` points at a server they may make databases on; `ci/test-services.sh` starts one (CI runs it,
and requires them). The S3 tests run moto's S3 server in-process.

## Users (`src/axis/users`)

A household has grown-ups (the **owner** who started it, and **parents or guardians** who joined with an invite) and
**children**. The JSON shapes are the app's (`lib/data/session.dart`). The rights are the role table in
`docs/ACCOUNTS.md`.

| Class | What it is | Why this shape |
|---|---|---|
| `Role`, `Permission` | enums: `owner`/`grownup`/`child`; each right in the docs' table | closed sets the docs name |
| `RoleTable` | which role has which rights (`DOCUMENTED_RIGHTS` is the docs' table) | the part most likely to change, kept as data in one place: a new rule is a new table |
| `Member` | one person: id, household, name, a `Role` and a profile | **composition, not subclasses**: role and profile vary independently, so a member holds each part; `owner` is a role, not a class. How a member proves who they are is sign-in's business, so a member never carries a credential |
| `GuardianProfile` / `ChildProfile` | what the app shows: what the children call a grown-up ("Mom"); a child's grade | the data that differs between grown-ups and children |
| `PairedDevice` | a child's device (its token hash stays in storage) | a value object; unpairing makes a revoked copy |
| `Household` | the entity: its members and devices, its rules (one owner; devices only for its children), its actions (`add_child`, `update_member`, `change_settings`, `unpair`) and `authorize`, which every other package asks | behaviour lives with the data it guards; its lists are private, read through tuples |
| `HouseholdContractV1` | the JSON the app reads: `{household, me, members, devices}`, and the settings | the wire format is one serializer named for its version, not a `to_json` per class |
| `HouseholdRepository` / `InMemoryHouseholds` | where households are kept: an interface, with memory behind it in tests | services depend on the interface; Postgres is `axis.data` |

## Guides (`src/axis/guides`)

A guide is what a child studies: sections of questions, each with parts she answers. The document format is
`docs/guide.schema.json`. The app draws every part type, so the backend keeps the document whole and reads from it
only what it acts on.

| Class | What it is | Why this shape |
|---|---|---|
| `GuideContent` | the document without its lifecycle: `Section`s → `Question`s → `Part`s, ids unique within the guide | answers are keyed by part id and review notes by question id, so ids are checked once, here |
| `SectionKind` | what a section is for: `learn`, `practice`, `show`; said by the section's `kind`, or read from the layout (id, title, kicker) | learning stats count practice and show parts apart; older guides don't say |
| `Part.answerable` | whether she answers a part (not a note, not a map/chart/graph/number line that is only there to read) | the app's `Part.showOnly`; it decides the part count and what progress means |
| `Guide` | the entity: a household's guide, for every child or for one, and where it stands: a `Draft` (written from photos), approved, archived | actions (`add`, `revise`, `approve`, `archive`, `restore`) each name their right; `visible_to` is the one rule for what she sees |
| `GuideDocument` | a whole guide as the app sends it; `Guide.update` turns it into the actions it amounts to | the app saves whole guides; the entity still decides what that means |
| `GuideContractV1` | the guide document and the `GuideSummary` the app's lists read | one serializer, as for users |
| `GuideRepository` / `InMemoryGuides` | where guides are kept | as for users |

A child sees a guide when it is finished (no draft), it is hers or every child's, and it is approved if the household
approves guides first. Grown-ups see every guide of their household.

## Work (`src/axis/work`)

A child's work on a guide is two documents with two writers, kept separate so neither overwrites the other: **her
answer sheet** (only her device writes it) and **a grown-up's review** (only grown-ups write it).

| Class | What it is | Why this shape |
|---|---|---|
| `AnswerSheet` | her answers keyed by part id, draft or turned in, and the round (how many times she turned it in) | a value: a save replaces it whole |
| `Review`, `Mark`, `Verdict` | a mark (good / try again) on each part, a note on each question, questions to start over, an overall word, a sticker; sent when `reviewed_at` is set, by `reviewed_by` | a value; who sent it is recorded by the work, never read from the wire |
| `Work` | the entity for one child and one guide: the sheet, every turned-in round, the review and each round's as sent, the checker's ratings, her helper chats | the rules between the two writers (and the helper) live here, with the documents |
| `HelperChat`, `HelperTurn`, `HelperAsk`, `Guidance`, `AskKind`, `HelperStep` | her chat with the study helper about one question in one round; what she asks; what reply it calls for | values: the hint cap, the fixed replies and the hand-off are rules of the chat, not of the model |
| `AnswerCheck`, `Rating` | what the answer checker made of a turned-in round, for grown-ups only | a value; only the server records it (`record_check`) |
| `Saved`, `Change` | what a save left stored, and what it means (`turned_in`, `reopened`, `sent`, `flagged`, plus questions started over) | what the API answers and the events it publishes |
| `WorkContractV1` | the sheet, review, check and helper chat JSON, what the app asks the helper, and the state a device syncs (`GET /api/state`: guides, answers, reviews, helper chats, checks for grown-ups, settings) | one serializer, as for users |
| `WorkRepository` / `InMemoryWork` | where work is kept, one per child and guide | as for users |

The rules:

- **The newer save wins.** A stale save gets the stored document back, and the device adopts it.
- **She writes only her own sheet**, and only for a guide she can see. Turning it in starts a round, and a copy of it is
  kept.
- **Grown-ups review.** Sending a review needs a round she turned in. Sending one that asks for fixes also needs the
  send-back right.
- **Starting over clears answers.** A sent review that starts questions over clears her answers to them, if her sheet
  is still on that round.
- **She reads a review only once it is sent.** Each round's review is kept as it was sent, for learning stats.
- **The helper guides, never answers.** Only she asks it, about a question of a guide she can see, while the round
  she works on is open (the round her next turn-in will be). Hints per question per round follow her guidance (3, 2,
  or 1 after she says what she tried); "Just tell me" gets a smaller step; something worrying is handed to her
  grown-ups (`helper.flagged`). She reads the chats of her current round; grown-ups read every round's.

## Stats (`src/axis/stats`)

| Class | What it is | Why this shape |
|---|---|---|
| `LearningStats` | for one child: a point per sent review (the share of parts that came back Try again the first time they were marked: all, practice, show), and how often she asked the helper (this ISO week in UTC, and in the window) | a read model, built from her `Work`s and the `Guide`s on demand, for grown-ups only; nothing to keep in step |
| `StatsContractV1` | its JSON (`GET /api/stats`) | one serializer, as elsewhere |

## Sign-in (`src/axis/signin`)

| Class | What it is | Why this shape |
|---|---|---|
| `OidcVerifier` | checks a grown-up's access token: RS256 against the provider's keys, issuer, audience, expiry (60 s leeway) | any OpenID Connect provider; `OidcVerifier.auth0(domain, audience)` for today's |
| `OneTimeCode`, `DeviceToken` | a code read aloud ("K7QP-M3XD": no 0/O, 1/I/L) and a device's token (`axd_…`) | value objects: only their SHA-256 hashes are stored, and they never print |
| `PairingCode`, `Invite` | a code that pairs one child's device (15 minutes), and one that lets a grown-up join (2 days) | issued through the household's rights, redeemed once, in time |
| `Accounts` | who a request comes from (`caller`), and the three ways in: `start_household` (only the first, unless sign-up is open), `join` with an invite, `pair` a device | the use cases in one place; the rules stay in the entities |
| `Caller` | a signed-in member: household, member, role, and the device a child is using | what every request and the database's row-level security act on |
| `SignInRecords` / `InMemorySignIns` | what sign-in reads and writes outside any household's view, in a transaction that locks the codes it reads | Postgres is `axis.data.PostgresSignIns` |
| `LiveTokens` | a signed-in member's short-lived (15 minutes) ES256 token for Supabase Realtime, carrying household, member, role and device | the Realtime tenant holds only the public key set (`jwks()`); an app asks for a fresh one before it ends |

`SignInRefused` carries the code the app acts on (`signin_required`, `bad_token`, `device_revoked`, `no_household`).

## Data (`src/axis/data`)

`Database` opens Postgres: it makes the database if it's missing, applies the migrations under an advisory lock, and
gives each caller a `session`. A session is one transaction that switches to the `axis_app` role and names the caller's
household, member, role and device, so Postgres's own policies decide what it sees: a household only its own rows; a
child only her own work, finished guides meant for her (approved first when the household asks), and reviews once
they're sent. Column grants keep token and code hashes away from requests, and grown-ups' sign-in subjects sit in a
table requests can't read at all. The repositories remember what they loaded and write only what an entity changed,
so a request writes only what its caller may. `server_session` is the server acting for itself (the checker's
ratings). `InMemoryData` is the same `DataStore` in memory. What's personal (names, guides, answers, reviews,
ratings) is sealed before it reaches Postgres; what row-level security reads (ids, roles, times) stays plain.

## Live events (`src/axis/events`, on Supabase Realtime)

`AppEvent` says what changed (`sheet.turned_in`, `review.sent`, `check.updated`, `guide.updated`, …), never the
documents: apps fetch what they need, and fetch again when a channel rejoins. There is no socket of our own and no
message broker: a session publishes an event with `axis.publish`, which sends it with Supabase's `realtime.send` in the
same transaction as the change, so it goes out only if the change commits, and the Realtime server on that database
delivers it. Each event goes on private channels:

| Channel | Who may join (`axis.may_hear`, a policy on `realtime.messages`) | What it carries |
|---|---|---|
| `grownups:<household>` | the household's grown-ups | every event in the household |
| `everyone:<household>` | every member | events about the whole household |
| `child:<member>` | that child, on a device still paired | events about her |

Joining is checked against the live token's claims and the database at once (a member who left or a device that was
unpaired is refused the next join, and dropped when its token ends). `axis.publish` only publishes in the caller's own
household, and a child only about herself. Without Realtime on the database, events don't go out and nothing fails.
`LocalBus` is the in-memory publisher for tests.

An event can be for grown-ups only (`EventType.for_grown_ups`: `helper.flagged`): it goes on `grownups:<household>`
alone, and a child's `visible_to` is false.

## Pictures (`src/axis/pictures`)

A picture fills one of a guide's image slots (`Guide.place_picture`, a grown-up's right to add guides and pictures)
and is named the way the app reads it (`images/<slot>-<time>.<ext>`). `Pictures` stores the bytes first and lets the
guide name them when it saves; a picture nothing names any more is removed. A picture is visible when its guide is.
`S3Pictures` speaks plain S3 (path-style, region configurable), so the store is Garage in the cluster, or MinIO, R2 or
AWS by configuration alone (`AXIS_S3_*`). `SealedPictures` seals every picture before it reaches the store.

## Encryption at rest (`src/axis/crypto`)

`Sealer` seals a value with AES-256-GCM, with where it lives (`member:<id>:name`, `answers:<child>:<guide>`,
`picture:<object key>`) as its associated data, so a value copied elsewhere or changed by one bit doesn't open.
`Keyring` holds the keys (one setting, `AXIS_DATA_KEYS`, from OpenBao): the first seals everything new, the others
still open what they sealed, so a key rotates by putting a new one first. The same sealer serves Postgres (in the
repositories) and object storage (`SealedPictures`).

## Models (`src/axis/models`)

`ModelClient` talks to an OpenAI-compatible server (Nemotron 3 Nano Omni on vLLM): chat, and typed slots read from the
logprobs with the agent harness's margin and mass gates. `AnswerChecker` rates her written answers when she turns a
guide in (complete? understood? her own words?, plus the pasted-in and reading-level signals), and previews them
before she does; without logprobs it asks in chat. `GuideWriter` writes a draft guide from its photos (copy each page
out, research what they are, write, check with `guide_check`, send back to fix) and reads the photos from the picture
store. `StudyHelper` answers her asks about a question in chat (low temperature, thinking off, as long as the explaining needs): the domain
decides when no model is needed (the hint cap, "What have you tried so far?", a hand-off), and every model reply is
vetted by `AnswerGuard` (never the answer key, in its words or its picture) and for readability (plain words, 200 at
most), else the generic step goes; a picture (`models/visual.py`) is a guide part in `show` mode, whitelisted and bounded. The writer's and checker's prompts are word for word what the Dart server sent.

## The API and the server (`src/axis/api`, `src/axis/server.py`)

The routes are the app's (`lib/data/api.dart`). Each signs its caller in, opens one session (one transaction, as the
caller), lets the domain decide, saves, and publishes what changed in that same transaction; routes hold no rules of
their own. Domain errors become statuses in one place (`api/http.py`). `POST /api/live` hands out live tokens. The
same server serves guide pictures (`/content/…`, signed in), the web app (`/`, its pages falling back to the app) and
the public demo (`/demo/`, the only thing that may be framed). `python -m axis.server` reads its settings from the
environment (the module's docstring, and docs/ACCOUNTS.md); `--print-schema`, `--migrate` and `--jwks` help an
operator. The image is `deploy/Dockerfile`, its dependencies locked with hashes in `requirements.txt`.

| Route | Who | What |
|---|---|---|
| `GET /api/health`, `GET /api/config` | anyone | up; sign-in, live and which model services are on (`writer`, `checker`, `helper`) |
| `POST /api/pair`, `POST /api/households`, `POST /api/household/join` | a device with a code; a grown-up signing in | the ways in (10 tries a minute) |
| `POST /api/live` | signed in | a live token for Supabase Realtime |
| `GET /api/me`, `GET /api/household` | signed in | the household as the caller sees it |
| `POST /api/household/children`, `PATCH /api/household/members/{id}` | grown-ups | add a child, rename, a grade, "called" |
| `POST /api/household/children/{id}/pairing`, `POST /api/household/invites` | grown-ups | a pairing code, an invite |
| `DELETE /api/household/devices/{id}`, `DELETE /api/device` | grown-ups; her own device | unpair |
| `DELETE /api/account` | a grown-up | delete their account: they leave the household, and the last grown-up takes it with them (everything in it, pictures too); their sign-in at Auth0 too when the server may (`AXIS_AUTH0_MANAGEMENT_*`, Apple's token revoked with `AXIS_APPLE_*`) → `{deleted: member \| household \| sign-in, signIn: deleted \| kept}`; 503 `account_kept` (nothing deleted) or `signin_kept` (try again) |
| `GET /api/settings`, `PATCH /api/settings` | signed in; grown-ups | the household's settings |
| `GET /api/state` | signed in (`?child=` for grown-ups) | guides, answers, reviews, `helper` chats, checks (grown-ups), settings |
| `GET /api/guides`, `GET /api/guides/{id}` | signed in | what the caller may see |
| `PUT /api/guides/{id}`, `POST /api/guides/{id}/write`, `POST /api/guides/{id}/images/{image}` | grown-ups | save a guide, write it from photos (402 `pass_required`, with the offer, while a pass is on sale and the household has none), a picture |
| `PUT /api/answers/{id}` | her device | her sheet |
| `POST /api/answers/{id}/check` | her device | soft tips before turning in, not stored (6 a minute) |
| `POST /api/checks/{id}` | grown-ups (`?child=`) | check her turned-in answers again |
| `POST /api/helper/{id}` | her device | ask the study helper about a question: `{question, ask, text?, guidance}` → `{chat}` (12 a minute; 503 `helper_unreachable` when the model fails) |
| `POST /api/helper/{id}/report` | her device | report one of the helper's replies: `{question, turn}` → `{chat}`; the grown-ups hear `helper.flagged` (`reported`) the first time (30 a minute) |
| `PUT /api/reviews/{id}` | grown-ups (`?child=`) | mark, send |
| `GET /api/stats` | grown-ups (`?child=` with several children, `?weeks=` 1–26) | learning stats |
| `GET /api/pass` | grown-ups | the Axis Learning pass: `{offer: {onSale, until, unlocks, web?: {price, currency}, appStore?: {product}}, pass: {until, source, boughtAt} \| null}` |
| `POST /api/pass/checkout` | grown-ups (the web) | a Stripe Checkout page for the household's pass → `{url}` (10 a minute) |
| `POST /api/pass/app-store` | grown-ups (the apps) | an App Store purchase or restore, `{transaction}` (StoreKit 2's signed transaction; its appAccountToken is the household) → as `GET /api/pass` |
| `POST /api/billing/stripe` | Stripe (signed) | its webhook: a paid checkout keeps the pass, a full refund takes it back |
| `POST /api/billing/app-store` | the App Store (signed) | App Store Server Notifications v2: `ONE_TIME_CHARGE`, `REFUND`, `REFUND_REVERSED` |
| `GET /content/guides/{id}/images/{file}` | signed in | a guide's picture |

## Still to build

The cluster's side (quantlay-infra): Supabase Realtime on Axis's database (wal_level=logical, a tenant with the
live-token JWKS) reached at `/socket/` through the tunnel, a pictures bucket and key per environment in Garage, the
data keys and the live key in OpenBao, and the server's environment.
