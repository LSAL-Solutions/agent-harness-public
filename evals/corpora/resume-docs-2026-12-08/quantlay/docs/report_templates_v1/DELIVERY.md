# From a published week to the Report tab

Owner, 2026-10-10: there is no research worker. The ML pipeline lands a week's data and messages the agent server; the
research team writes the reports into a Quantlay datastore that the Flutter UI reads directly, a low-latency web
database rather than files or JSON in object storage. The datastore is Postgres, with Supabase's PostgREST for reads
and Supabase Realtime for push, read through the official `supabase_flutter` package.

```
Dagster -> sealer: seal and publish the week (deploy/data/publisher.mjs, pointers last)
  -> one ready event per game not yet kicked off: POST /events on the agent server, with the env's research key
     (live-sync: one at each game checkpoint, from the exact boundary summary)
  -> the agent server's declared subscription (quantlay-infra platform/agent-harness/12-agent-server.yaml)
  -> quantlay-research-team on the quantlay-game-report workflow (agent-harness), one game at a time per env
  -> rubric satisfied: writer.publish_game_report (quantlay-infra apps/quantlay-reports), as report_writer
  -> the game's Realtime topic announces the edition -> the open Report tab refreshes
  -> the Report tab reads /rest/v1/report_editions and /rest/v1/report_articles (PostgREST, as anon)
```

## Ready events (`deploy/data/research-ready.mjs`, `research-store.mjs`)

The ready boundary is unchanged: Dagster publishes `gold-<env>/site/MANIFEST.json`, the sealer checks every product
against it and publishes the week to the environment's object store, content first and binding pointers last. Model
computation finishing alone does not mean the frontend's data is readable.

After each publication round the publisher reconciles the bound week (`reconcileWeek`): it verifies every sealed asset
once per snapshot, then sends a `QuantlayResearchReadyV1` request for each game whose kickoff hasn't passed. The
request's id is the sha256 of `[1, environment, gameId, checkpoint, input.sha256]`, so the same week and game is the
same event. Live-sync does the same at each exact game checkpoint (`checkpointOf`: end of Q1, halftime, end of Q3, a
tied end of regulation, final), after copying the boundary summary into immutable research storage
(`current_week/research-inputs/<sha>.json`); a later in-quarter state never substitutes for a missed break.

The event goes to the agent server as `POST /events`, `{"kind": "game.ready", "id": <request id>, "data": <request>}`,
with the environment's research key (`AGENT_SERVER_KEY`): it is `quantlay-research.game.ready` in the
`quantlay-research-<env>` tenant. Beside the request the event carries where the team reads the sealed data
(`dataUrl`, the environment's data service in the cluster), what its sources cite (`dataPublicUrl`, the public site),
and the game's published editions (`reportsUrl`, the datastore's PostgREST in the cluster); a pregame request also
carries the game's schedule row, its own sealed assets and its forecast's identity.

The KV `ql-<env>-research` keeps the outbox, under `ready.<event id>`: an event is saved before it is sent and marked
sent only once the agent server accepted it (202). An event the agent server can't take (it is restarting, or the key
isn't there yet) waits in the outbox and goes out on the next round; the week's publication never waits on it. A
repeat after a crash is the same event, and the agent server starts one run per event and subscription. The retired
research worker's `outbox.<event id>` entries, under the same ids, are left alone: an event it took never reached the
agent server, so it goes there once under its own key.

## The research run (agent-harness, agent-protocol)

A declared subscription in each research tenant starts `quantlay-research-team` with
`{"workflow": "quantlay-game-report"}` for each ready event, at most one at a time per environment (the rest wait,
pending, in the order they came, across restarts). The run's config carries the event (`aps_event`). The workflow
names `publish: {target: quantlay-reports, function: writer.publish_game_report}`: once the rubric grades the team's
final answer `satisfied`, the harness calls the function with the answer, the request and the run's provenance, in
the database of the run's tenant. A refusal names every problem and goes back to the team to fix (twice at most);
nothing the rubric didn't pass is published.

## The datastore (quantlay-infra `apps/quantlay-reports`)

One per environment, beside the app (`quantlay-lab`, `quantlay`). `writer.publish_game_report` is the contract's
gate (the checks this repository's validators held, ported to SQL): the request must be one this environment serves,
the report a `QuantlayResearchReportV2` whose identity matches it, with all ten coverage areas, sources before the
cutoff on public HTTPS, claims and paragraphs bound to sources, a valid presentation (PRESENTATION.md) and two
distinct review tasks. A request has one report. The edition a checkpoint shows is the newest by source: the highest
source revision, then the latest request, so a late answer to an older request never replaces a newer one. Each
insert is announced on the game's public Realtime topic, `reports:<gameId>`, event `edition`.

## The Report tab (`lib/features/reading/research_report*.dart`)

The app reads the datastore on its own origin: the web cells serve PostgREST at `/rest/v1/` and Realtime at
`/realtime/v1/`, where Supabase's gateway would. Its key is the public anon key (`QuantlayConfig.reportsKey`), the same
in lab and production. It reads the game's current editions (`report_editions`), then only the chosen article
(`report_articles`, by its sha256), checks the article's digest and identity against its edition, and renders it with
`ResearchArticle`. While a game's report is open it listens on the game's topic: an announced edition, and every
(re)join of the topic, refreshes it; a five-minute safety refresh covers a socket the network won't carry. Until a
game has its first edition, the existing reading shows, labelled as such.

## Checks

- `node --test deploy/data/test/*.test.mjs`: the ready event's contract, the request the agent server receives, the
  outbox's recovery, week and checkpoint events, and a round that goes on while the agent server is down.
- `flutter test test/research_report_*_test.dart test/research_article_test.dart`: reading editions and articles,
  digest and identity refusal, an outage, and an announced edition shown at once (`test/support/reports_datastore.dart`
  stands in for the datastore).
- quantlay-infra `apps/quantlay-reports/test/check.py`: the datastore in Docker, end to end; agent-harness
  `tests/test_workflow_publish.py`: publishing after the rubric; agent-protocol `tests/test_events.py`: platform events
  and declared subscriptions.
