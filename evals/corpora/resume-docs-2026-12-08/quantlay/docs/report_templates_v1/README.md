# Quantlay game reports — template proposal v1

Status: 10 October 2026. When the pipeline publishes a week, the sealer sends the agent server a ready event per game (and live-sync one at each game checkpoint); a subscription runs the research team on the shipped `quantlay-game-report` workflow, the harness publishes its report to the environment's report datastore (Postgres, PostgREST, Supabase Realtime) once the rubric passes, and the Report tab reads it through `supabase_flutter` and hears of new editions at once ([DELIVERY.md](DELIVERY.md)). Every game example in this directory is synthetic.

## The product

The Report tab should answer: **What is happening, why does it matter, what does the price require, and what would change the read?** A pregame report must stand alone: summarize Overview, Teams, Players, Flow and Props, explain both offenses against the opposing defense, unit/player/coaching matchups and historical conditions, and add researched context that the other tabs may not contain. Readers should understand the game without opening those tabs or knowing what a tensor is.

The default voice is **the Desk**: clear, opinionated when the evidence supports it, and willing to say that a likely winner is an unattractive bet. A reader can change emphasis or ask a scenario question. Changing voice never changes the underlying evidence or computed probabilities.

Read the pack in this order:

1. [EXAMPLES.md](EXAMPLES.md): a complete fictional game told before kickoff, after every quarter, and at the final; four alternative editorial openings.
2. [TEMPLATES.md](TEMPLATES.md): reusable article structures and the writer prompt.
3. [RESEARCH.md](RESEARCH.md): intent resolution, TensorStore research, conditional scenarios, market calculations, and claim validation.
4. [fixtures.json](fixtures.json): the synthetic evidence behind the articles, intents, and scenario calculation.
5. [MATCHUP_BRIEF.md](MATCHUP_BRIEF.md): the concrete evidence inventory, source limitations and full research loop.
6. [MATCHUP_EXAMPLE.md](MATCHUP_EXAMPLE.md): an expanded standalone pregame article and its explicitly fictional matchup assumptions.
7. [DELIVERY.md](DELIVERY.md): from a published week to the Report tab: ready events, the agent server's subscription, the datastore and its contract, push.
8. [PRESENTATION.md](PRESENTATION.md): game-specific layouts, site tokens, charts, videos/photos and clickable attribution, with a V2 JSON fixture.

Run `python3 docs/report_templates_v1/validate_fixtures.py` from the repository root to check fixture identity, time boundaries, score reconciliation, claim references, market arithmetic, scenario denominators, and settlement. This is a fixture check, not an integration or model-quality test.

## What the repository already has

Inspected `lcoleman0422/quantlay` main at `02e424d658940c2a8a9ff4d0ac2521933f40f88a` and `lcoleman0422/quantlay-agent` main at `c02aec948e87dab32ea7ecd9cf88a8e164bef2c7`. Development has additional UI work; this proposal is additive documentation based on main.

| Existing seam | Current behavior | Proposed extension |
| --- | --- | --- |
| [`GameReadTab` / `GameReadView`](../../lib/features/reading/game_read_view.dart) | Pregame story is a game section from the latest `QuantlayWeekAnalysisV1`; headline, paragraphs, typed facts and detail links | Freeze an identifiable pregame article; add section-level evidence, market read, countercase and follow-up questions |
| [`ReportVersion` / `LiveQuarterReport`](../../lib/features/live/live_game.dart) | `pregame`, `q1`, `half`, `q3`, `final`; live payload includes `headline`, `dek`, `body`, `facts`, `moved`, `stateRevision` | Keep existing identities; add end-of-regulation `q4` and OT only in a coordinated contract update |
| [`LiveReportVersions`](../../lib/features/reading/live_report_view.dart) | Version chips; body text says every number comes from live reruns and is not a price | Attribute observations, projections and quotes separately; final is a result, not a prediction |
| [`LiveSummaryRepository`](../../lib/features/live/live_summary_repository.dart) | Reads `reports/<asOf>.json`; caches by game and version | Versioned manifest with correction/revision IDs and evidence digest; invalidate corrected reports explicitly |
| [`quantlay_agent/live_report.py`](https://github.com/lcoleman0422/quantlay-agent/blob/c02aec948e87dab32ea7ecd9cf88a8e164bef2c7/quantlay_agent/live_report.py) | Short report from approved summary lines; number audit; fallback to lines; prompt excludes prices | Research plan → evidence packet → article → entity/meaning/time/number audit; preserve deterministic fallback |
| [`quantlay_agent/week_analysis.py`](https://github.com/lcoleman0422/quantlay-agent/blob/c02aec948e87dab32ea7ecd9cf88a8e164bef2c7/quantlay_agent/week_analysis.py) | Pregame and retrospective writing, fact ownership checks, market lines but no odds/edge | Separate immutable pregame from retrospective; admit price comparisons with explicit quote and event identity |
| [`intent_flow.py`](https://github.com/lcoleman0422/quantlay-agent/blob/c02aec948e87dab32ea7ecd9cf88a8e164bef2c7/quantlay_agent/graphs/intent_flow.py) | Registered-knob proposal, existing approval flow, engine run, paired comparison | Reuse for input interventions; do not route ordinary reading or conditional research through an input-change flow |

Further inspection located the actual implementation in `agent-harness/src/agent_harness/backend/tensors.py` and `tools/tensors.py`: a read-only tensor mount plus catalog, metadata, keyed slices, summaries, thresholds and conditional/joint queries. The new research team uses those tools and the existing Workflows middleware/native async member mechanism. The logical views and additional learned conditional/intervention adapters in RESEARCH.md remain proposed where the actual catalog does not supply them. Never substitute a current mutable population for a requested frozen checkpoint.

The coordinated update adds `tensor_view`: real lazy TensorStore permutations/overlays from discovered dimensions, preserving source bytes and allocating no new tensor payload. The report's guarded-buffers policy permits numeric calculations through tensor_calculate's typed plan/run check: actual host/container headroom, a configurable reserve/cap, conservative peak estimate, and fresh enforced admission. Super reviews complex plans; models cannot override a blocked resource decision. A view does not fabricate missing football coordinates or calculate a new conditional result. See RESEARCH.md for the reproducible view plan and limitations.

## Report surface

Use the current reading column and site tokens in every layout. The implemented reader now supports matchup, game-flow and turning-point structures, one or two evidence charts, related video links, optional credited photos and paragraph-level sources; see PRESENTATION.md. The remaining follow-up flow below is a product proposal. Preserve Material controls and Quantlay typography. At the top: checkpoint, source cutoff, headline, short dek and author `the Desk`. Below: a compact game/market strip, the article, **What changes the read**, then **Ask about this game**. Evidence opens on demand from the sentence or number it supports. Technical diagnostics belong in source details.

Suggested follow-ups: “Explain the favorite”, “Make the other team's case”, “What changed this quarter?”, “If Dallas leads at halftime?”, and “Evaluate my ticket”. The game and checkpoint carry into the question. A scenario gets its own labeled report beside the base report; it never replaces the observed game.

## Reference desk

These are real reference links. The patterns are editorial interpretations of the indexed descriptions/article excerpts, not a transcript analysis or a claim that we watched the clips. Sample prose is original and is not attributed to these analysts.

| Reference | Useful pattern |
| --- | --- |
| [Stephen A. Smith — ESPN](https://www.youtube.com/watch?v=UjPsmGQjoCw), 15 September 2026 | Accountability and a strong opening thesis. |
| [Skip Bayless — FOX archive](https://www.foxsports.com/watch/fmc-jafbs1subsnz9hxt), 15 January 2024 | Emotional reaction to a failed expectation. |
| [Greg Olsen — FOX](https://www.foxsports.com/stories/nfl/greg-olsen-chiefs-must-dare-jalen-hurts-to-beat-them-in-super-bowl), 11 February 2023 | A tactical question the opponent must answer. |
| [Mina Kimes with Ben Solak — ESPN](https://www.espn.com/espnradio/podcast/archive?id=2544457), 6 February 2025 episode | Matchup-by-matchup preview before the conclusion. |

Quantlay's reusable modes: **Editorial**, **Countercase**, **Matchup**, **Market**. They describe the job of the writing. The default blends a strong opening with matchup evidence and a price-aware conclusion. Do not manufacture an analyst quote or endorsement, or claim film was reviewed when only statistical data is available.

## Implementation order and acceptance

The implemented delivery contract is separate from the legacy week/live writer: `QuantlayResearchReadyV1` → `QuantlayResearchReportV2` → `QuantlayReportCatalogV1`. It supports pregame/q1/half/q3/q4/final without relabeling legacy `QuantlayLiveReportV1`. The new reader uses it when a game has a published research edition; existing reports remain a migration fallback. See DELIVERY.md for tests and the remaining deployment/qualification gates. The extension column above records the original discovery/design, not a claim that legacy reader-facing Desk permissions changed.

1. Review the article examples and agree on length, emphasis and checkpoint behavior.
2. Add typed research/evidence packets to the Desk; retain present fallback behavior. Sources need event time and knowledge time.
3. Coordinate a new report contract with `quantlay-agent/docs/LIVE_CONTRACT.md`; extend decoders, UI attribution, Q4/OT, and correction handling together. Its current price exclusion cannot be removed merely by changing the writer prompt.
4. Add registered TensorStore/engine adapters and source-bound scenario execution. Qualify forecasts and market comparisons before enabling them.
5. Evaluate against held-out games and checkpoints, with human review of football coherence and automated identity, arithmetic and time checks.

Acceptance: each quantitative claim resolves to an exact evidence record; quarter reports use the historical checkpoint even when written late; no cross-game or cross-contract joins; predictions and results remain distinct; unsupported scenarios are explicit; a strong opinion cannot override an unavailable or uncertain model result. Overall calibration is evaluated across many predictions, never inferred from one winning pick.
