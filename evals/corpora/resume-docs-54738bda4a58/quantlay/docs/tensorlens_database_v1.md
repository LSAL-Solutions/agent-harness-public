# TensorLens forecasts in the Quantlay datastore

Contract agreed for implementation, 2026-10-11. This document describes the new
numeric delivery path; it does not claim that the database migration or site
cutover has already run. The inspected site base is
`4bed22563d9d827f02a786175f94ba5edba8bc9e`.

The existing reports Postgres, PostgREST, Realtime and `supabase_flutter` client
serve both forecasts and reviewed articles. A completed TensorLens prediction
artifact is published directly, without another forward pass or an Engine/NATS
resubmission. Publication is driven by completion, with durable retry; there is
no replacement two-minute sealer cron.

## Existing contracts that remain intact

`ResearchReportRepository` continues to read `api.report_editions` and
`api.report_articles`, and listen on `reports:<gameId>` / `edition`. The report
writer remains `writer.publish_game_report`; numeric output is not an article
and does not bypass the research review process.

Move the single client initializer from
`lib/features/reading/research_report.dart` to
`lib/platform/quantlay_datastore.dart`. Keep the same-origin URL, public reader
key, `api` schema, and disabled datastore auth/session persistence. Both
repositories obtain that client. There must be only one `Supabase.initialize`.

The deployed PostgREST row limit is **100**. A completed native game output has
8,478 rows in the inspected artifact. Every numeric query must be filtered and
paged; one response is not the whole game.

## Publication RPC and identity

The producer calls the private database function:

```text
writer.publish_tensorlens_forecast(
  native_document text,
  publication_context jsonb
) -> jsonb
```

`native_document` is one completed native game forecast, extracted from the
pinned workflow artifact without changing its values. Store the exact submitted
UTF-8 text and SHA-256, and the original artifact's hash separately. When an
artifact contains a batch, extracting an individual JSON object is an explicit
serialization step; its digest is not the original batch artifact digest.

Required context:

| Field | Meaning |
| --- | --- |
| `environment` | Must match the database's environment. |
| `bundle_id` | Verified lifecycle package ID, distinct from native `release_id`. |
| `artifact_sha256` | Hash of the durable, completed prediction artifact. |
| `completion_receipt_sha256` | Hash of the verified workflow completion receipt. |
| `forecast_time` | Offset-aware query time from the prepared game request, or null when the provider does not record it. |
| `checkpoint` | `pregame` for the current trained adapter. |
| `source_availability_status` | Explicit known/unknown/retrospective status and supporting meaning; never inferred from compute time. |

Optional provenance uses explicit names: `model_fit_cutoff` and
`source_availability_evidence`. A preprocessing
fit cutoff is **not** a source publication/availability cutoff. Unknown original
publication timing remains unknown. The current sealed game-only provider may
lack a recorded query cutoff: retain null with explicit retrospective/unknown
status, never copy `computed_at_ns` into that field. Private artifact paths, credentials and
internal network addresses are excluded from public views.

Return:

```json
{
  "status": "published",
  "publication_id": "<database UUID>",
  "publication_sha256": "<sha256 of native_document UTF-8 bytes>",
  "edition_revision": 1,
  "promoted": true
}
```

Use immutable publications, unique on `(bundle_id, prediction_id)` within an
environment. Retrying the same bytes returns `duplicate` and the same ID.
Conflicting bytes or identity for that key fail explicitly; existing data is
never overwritten. Native `prediction_id` already binds model, runtime release,
features, state/context/quote revisions, history, distribution and markets. It
does not bind computation timing. Read the completed artifact/ledger record;
do not reconstruct it from a later call to the Engine's current view.

One transaction validates and stores the publication, its entities, its rows,
the eligible edition pointer, and the research-outbox entry. A reader cannot
observe a pointer before all its rows exist. Only the release selected by the
publication workflow is eligible for the site pointer; a retrospective replay,
test run or older query cannot become the current site merely by finishing
later. Compare actual query/state/context revisions within that policy, not
wall-clock compute time alone. The database assigns a monotonic edition revision.

A dedicated TensorLens writer role executes this RPC. It has no unrestricted
table writes and no report-writer identity. Browsers retain SELECT-only access
to explicit `api` views. Add a narrow ML-to-reports database network path.

## Native payload and reader views

Preserve these envelope fields from the artifact:

```text
game_id, prediction_id, model_revision, feature_revision, release_id,
engine_revision, state_seq, state_revision, context_revision, quote_revision,
history_digest, computed_at_ns, event_observed_at_ns, terminal, execution_mode,
capabilities, distribution, markets
```

Keep nanosecond timestamps as exact integers in private storage and decimal
**strings** in public JSON fields; JavaScript/Dart web numbers cannot represent
current nanosecond timestamps exactly. Do not replace `computed_at_ns` with
database insertion time. `published_at` is a separate timestamp.

The current distribution is exactly:

```text
representation = marginal_quantiles_and_probabilities
joint_distribution = false
market_pricing_available = false
rows = the native target rows
provenance = the native source/recipe/model evidence
```

`markets` is empty for the trained marginal adapter. Its capability record says
pregame is supported, observed updates and context refresh are unsupported.
Keep those facts visible to the consuming view.

### `api.forecast_editions`

One selected publication per game/checkpoint. Required fields:

```text
publication_id, publication_sha256, edition_revision, game_id, checkpoint,
bundle_id, prediction_id, release_id, model_revision, feature_revision,
engine_revision, artifact_sha256, completion_receipt_sha256,
forecast_time, source_availability_status,
computed_at_ns, event_observed_at_ns, published_at,
state_seq, state_revision, context_revision, quote_revision, history_digest,
terminal, execution_mode, representation, capabilities,
joint_distribution, market_pricing_available,
row_count, available_row_count, entity_count
```

Expose optional `model_fit_cutoff`, source-availability evidence, and
target-registry version/hash when present. Target meanings come from the saved
target registry/recipe; their names alone do not define market settlement rules.
Current checkpoint `pregame` is an observation boundary, not a prediction horizon.

### `api.forecast_entities`

Unique key `(publication_id, node_id)`:

```text
publication_id, game_id, node_id, ordinal,
name, person, team, opponent, node_type, family, role, forecast_time,
team_assignment_known, max_source_completed_before
```

These fields are copied from `distribution.provenance.original_node_metadata`.
Optional source fields remain null when absent. Preserve actual node IDs and
one physical player identity across their roles. Entity metadata must cover
every row's node ID; no roster/position guessing from display names.

### `api.forecast_rows`

Unique key `(publication_id, id)`; stable `ordinal` is the native row order:

```text
publication_id, game_id, ordinal,
id, node_id, target, horizon, task, units,
available, status, training_support, target_recipe_status,
probability, quantiles
```

Native `task` is `regression` or `classification`. For an available regression,
`probability` is null and `quantiles` is the ordered list of `{level, value}` at
0.05, 0.10, 0.25, 0.50, 0.75, 0.90 and 0.95. Available classification has a finite
probability in [0, 1] and null quantiles. Unavailable rows have **both null**, an
explicit status, and their original training support/recipe status. Preserve
finite native values, including diagnostic negative count predictions; do not
silently clip or claim that they are a legal pricing distribution.

Horizons are `fullGame`, `firstHalf`, `secondHalf`, `q1`, `q2`, `q3`, `q4`.
Do not rename `firstHalf` to research checkpoint `half`. A quarter prediction
does not certify that an observed quarter has finished.

The client first pins an edition, then queries entities/rows by that exact
`publication_id` and `game_id`. Page in ascending `ordinal`, using
`ordinal > last_seen` and `limit <= 100`, with optional node/target/horizon
filters. Never splice pages from two editions. Reject duplicate keys, identity
mismatches, non-finite values, incomplete quantiles and invalid null semantics.
Keep the previous fully admitted selection on a refresh failure, with its own
as-of label. An unavailable target is not a zero prediction.

Announce committed edition changes on Realtime topic `forecasts:<gameId>`, event
`edition`, with only `game_id`, `publication_id`, `edition_revision` and
`publication_sha256`. The client refreshes on announcements and on every
subscription/rejoin. A reconnect must not depend on having received every event.

## What the existing game pages can show

Use the native game/team/player rows in a separate forecast view within the
existing game page: entity, target, horizon, units, median and interval for a
regression; named-event probability for classification; explicit reason for
unavailable rows. Show query time and the actual representation/capabilities.
Keep Reports on its existing repository and reviewed-article renderer.

These marginals do not satisfy `ExplorerBundle`, `ForecastPopulation`,
`ForecastColumns`, or `QuantlayExplorerPathsV1`. The site must not synthesize
population rows by pairing quantiles or drawing independent samples. Simulated
paths, combined/ticket probabilities, live conditional forecasts, and arbitrary
book-line settlement probabilities remain unavailable until an appropriate
model output exists. Even a marginal over a count is not a priced market unless
the line, comparator, settlement, participation and rule semantics agree.

## Schedule, roster, references and books

These are independent inputs, not values inferable from model quantiles. Use
content-addressed exact JSON documents with explicit source/as-of evidence in
private `site.reference_documents`, and a small revisioned pointer exposed as
`api.site_editions`. `api.site_documents` exposes only admitted public documents
by digest. Document kinds are `schedule`, `roster`, `book_catalog`, and approved
editorial/static references. Separate writers own these kinds; a numeric
publication does not mark an older reference fresh. Publish on each input
producer's completed update, with durable retry, not a sealer polling cron.

The concrete reader fields are:

```text
api.site_editions:
  kind, key, revision, sha256, as_of, source_status, published_at,
  season, week, game_id, is_current_week
api.site_documents:
  sha256, document
```

`document` is exact JSON text, checked against its UTF-8 hash. `as_of` may be
null with explicit `source_status`; it is never replaced by `published_at`.
Revision is a nonnegative integer, monotonic per `(kind,key)`. Schedule keys
are `YYYY_WW`; roster/book keys are the game ID. Static keys are original
flat `assets/{teams,briefing,homepage,analysis,model,matchup_shapes}/[A-Za-z0-9_-]+.json` paths;
they need an explicit admitted DB document and never fall back to a bundled
old numeric output. `assets/explorer`, `assets/reading`, and `assets/markets`
population files cannot enter through this static route.

The separately imported historical archive uses:

```
api.published_asset_refs: key, path, sha256, migration_id
api.published_paths: path, sha256, size_bytes, content_type, source_storage,
  source_modified_at, migration_id
```

Paths have no leading slash. The asset adapter admits only flat existing public
asset keys and their exact `current_week/data/<sha256>.<json|bin>` references.
It cross-checks both database rows, the migration identity, declared size and
the downloaded bytes' SHA256. Existing same-origin `/<path>` routes serve the
database bytes. There is no bundled numeric-data fallback. Typed reference
editions take precedence over imported history. JSON remains bounded to 8 MiB
desktop / 512 KiB compact; binary assets are bounded to 128 MiB and their exact
declared size. Oversized files are explicitly unavailable, never truncated.

The **Saved historical reading** panel is opened explicitly. It shows the
original forecast digest, population digest, reading digest, saved generation
time and import provenance, with saved game/player outputs and player
measurements. It can select other games in the verified imported reading index.
Storage modification time is not historical feature availability. Imported
records are neither fallback TensorLens forecasts nor inputs to its model.
The native week page never preloads old readings or ranks games by their old
model predictions; the selected schedule supplies its featured navigation game.

Only the publisher's explicitly selected schedule has `is_current_week=true`.
The browser queries that flag, not the highest scheduled week: upstream data
already contains future fixtures. No current pointer means unavailable. Exact
week selection reads its `YYYY_WW` key and remains pinned during refreshes;
it does not move with the current-week pointer. Kicked-off games stay listed.

Catalogs use keyset pagination (`key > previous`, ascending, at most 100 rows).
Watch `site:<kind>:<key>` / `edition`; current-week selection additionally
announces on `site:schedule:current`. A rejoin refetches the pointer. Documents
are bounded at 256 KiB for a schedule, 512 KiB for a roster, and the existing
main-thread decode budget for books/static references (8 MiB desktop, 512 KiB
compact devices). An oversized document is unavailable, never truncated;
books may use the existing compact catalog representation.

The schedule document can retain `QuantlayPublishedWeekV2`'s useful identity:
`season`, `week`, `issueAt`, `featured`, and `games`. Each game supplies `gameId`,
`season`, `week`, offset-aware `kickoff`, `home:{name,code}`, `away:{name,code}`,
and optional `stadium`. No fabricated old ranking, population or delivery path
catalog is required. Preserve games already underway and explicit week selection.

Roster identity requires the source player ID, name, team and observed role/
position where available, as-of/provenance, and an explicit join to model
`person`/`node_id`. Unknown mappings stay unknown. A WR returning a punt is one
person, not a second invented player.

The roster document is `QuantlayRosterV1` with `gameId`, nullable `asOf`, and
`players: [{id,name,team,position,modelPerson}]`. IDs are unique source IDs;
position and explicit model-person mapping may be null. A non-null mapping is
unique and matches the native model's `person`, never inferred from a name.
Source roster membership is not a prediction of active game participation.

Preserve the existing `MarketCatalog` document's contract:

| Component | Required fields |
| --- | --- |
| Catalog | `gameId`, `revision`, `asOf`, `offers`, `quotes`, `playerIdentities` |
| Offer | `id`, `source`, `definition`, `mainLine` |
| Definition | `gameId`, `family`, `period`, `entity`, `subject`, `species`, `comparator`, `line`, `settlement`, `participation`, `rules` |
| Quote | `id`, `offerId`, `source`, `american`, `quotedAt`, `status` |

The old sealer independently reads current odds from bronze data on every run.
Retiring it therefore requires a replacement completion-driven book publisher;
numeric forecast delivery alone does not preserve quote updates. Existing
reference assets may be retained with their original hashes and dates, clearly
separate from the new forecasts. Do not retain old model populations as if they
were TensorLens outputs.

## DB-backed research input compatibility

Keep `QuantlayResearchReadyV1` and its stable event identity. Store an immutable
public `QuantlayTensorLensResearchInputV1` JSON document in Postgres, with its
exact UTF-8 SHA-256, after the numeric publication is complete. Its fields are:

```text
object, version, environment, gameId, checkpoint, cutoff,
publicationId, publicationSha256, predictionId, bundleId, releaseId,
forecastTime, capabilities, representation, limitations,
game, entities, rows, referenceDocuments, sourceAvailabilityStatus
```

`entities` and `rows` are the admitted public projections, preserving native
values; `referenceDocuments` is a list of kind/digest/source-as-of references,
not private artifact paths. Keep this as one immutable research snapshot even
though the interactive site reads paged rows. Distinguish the research evidence
cutoff (when this exact publication and its references were available) from
`forecastTime` (the model's query cutoff, possibly null). A report can discuss a
retrospective forecast using an explicitly recorded present research cutoff;
it must not claim the model forecast or original measurements existed at an
unverified historical time. Compute/publication time does not make older
features newer. All cited research evidence still has to satisfy the existing
report writer's source-availability checks.

The ready request's input path remains
`current_week/research-inputs/<sha256>.json`, satisfying the existing report
writer's path/identity checks. A narrow same-origin route resolves only this
64-hex path to a read-only PostgREST RPC:

```text
api.tensorlens_research_input(digest text)
```

The RPC serves the exact stored bytes through a custom media-type domain such
as `api."application/vnd.quantlay.research+json" AS bytea`; the web route sets
that Accept type. Unknown digests return 404. PostgREST 14 supports raw function
responses through such domains; verify byte-for-byte digest parity through the
actual proxy in the integration test. See the official
[media type handler documentation](https://docs.postgrest.org/en/v14/references/api/media_type_handlers.html).

The research event keeps `object`, `environment`, `trigger`, `gameId`,
`checkpoint`, `input:{path,sha256}`, `sourceRevision`, `cutoff`, `requestedAt`,
and the existing SHA-256 event ID. `dataUrl` must point to a service serving
this DB-backed route, and `dataPublicUrl` to its public counterpart; neither may
continue to depend on the retired object-store data service. The agent's input
adapter must recognize the new research document and its unavailable
capabilities. Keep `reportsUrl` and the existing review/publish workflow.

Commit a DB outbox entry atomically with the input. Dispatch only after a
readability check succeeds; mark delivered only after the agent server's 202.
Use a completion-triggered worker with startup drain and durable retry/backoff.
Retrying does not duplicate the research request and does not recompute model
output. An agent outage must not block the site's numeric publication.

Only publish `pregame` readiness for the current adapter. Later checkpoint
events require real observed boundary data and a supported model: naming a
prediction horizon `q1` does not create an end-of-Q1 research event.

## Implementation and acceptance checks

Site scope: shared client, a typed `ForecastRepository`, a forecast readout in
existing game pages, DB schedule/reference repository, and capability-aware
unavailable states. Keep numeric display independent of old joint-population
decoders. Database scope: a **new numbered migration**, dedicated writer,
reader views, edition announcement, immutable research RPC and outbox. Never
modify the already applied `0001_game_reports.sql`.

Required checks cover:

- Shared client identity and unchanged report auth/REST/Realtime behavior.
- More than 100 forecast rows; exact page ordering and edition pinning during
  concurrent publication; preserved selected game and previous valid result.
- Zero versus null, unavailable reasons, all seven horizons, units, quantile
  order, classification probability, and exact nanosecond strings.
- Native artifact/hash/bundle identity, duplicate publication and conflicting
  retry, atomic rows-before-pointer visibility, older output not replacing a
  newer eligible edition, and read-only anonymous access.
- Honest capability rendering: no pricing/path/live action enabled by marginals.
- Research route's exact bytes/hash/404, committed-input readability, durable
  retry across restart, stable event ID, and unchanged reviewed report publish.
- Independent schedule/roster/book publication and explicit unknown joins.

Existing checks to retain include the reports repository/delivery/article
Flutter tests, `deploy/data/test/research.test.mjs`, the market catalog tests,
and quantlay-infra's reports database/REST/Realtime integration suite. Preserve
both reports databases, PVCs and backups, as well as saved TensorLens graph
archives. The old producer claims have a Delete reclaim policy: retiring their
workloads is not permission to delete their persistent data.
