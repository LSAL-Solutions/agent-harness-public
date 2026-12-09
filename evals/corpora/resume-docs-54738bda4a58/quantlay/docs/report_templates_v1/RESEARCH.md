# Intent, TensorStore research and scenario execution

This separates the verified harness tools from proposed scientific extensions. The implemented workflow is `agent-harness/src/agent_harness/workflows/quantlay-game-report/WORKFLOW.md`, with the `quantlay-research-team` planner and four async members. It uses the existing harness fan-out, adversarial verification and iterative research patterns. Additional learned conditional models or interventions are available only when an actual registered contract admits them.

## 1. Interpret the user's job

| User request | Intent | Required research | Answer emphasis |
| --- | --- | --- | --- |
| “Give me the pregame report” | `game_preview` | Both teams, personnel, prior distributions, current market | Central contest, alternative, price |
| “Why are the Eagles favored?” | `explain_market` | Exact spread/price, matched model, matchup evidence, source times | What the quote implies; possible explanations labeled as such |
| “What changed this quarter?” | `checkpoint_update` | Frozen prior checkpoint and current observations/forecast | Largest changes and whether the original thesis holds |
| “If Dallas leads at halftime, can Philadelphia win?” | `conditional_scenario` | Joint law of the halftime condition and final outcome | Conditional probability versus the same base event |
| “What if the starting tackle is out?” | `input_intervention` | Roster identity, registered input change, paired engine comparison | Separate modeled world with the assumption visible |
| “Does my receiver over fit this script?” | `player_or_ticket` | Canonical prop(s), joint paths or admitted joint model, exact price | Dependence, usage, probability and price |
| “Make the strongest case against my pick” | `challenge_thesis` | Supporting and disconfirming mechanisms on equal scope | Countercase and the evidence that resolves it |

Record: original text; resolved game, teams/players and event; checkpoint; target horizon; known game state; user assumptions; immutable base forecast; exact contracts and quotes; editorial mode; depth; and a resource budget. Inherit the selected game's context and visible checkpoint. Retain ambiguous/unmapped clauses rather than silently dropping them.

Two different clocks matter: **event time** (when something happened) and **available-at time** (when Quantlay could know it). A Q1 report cannot use a halftime injury report even if it is generated after halftime. Replays require historical market quotes and data availability; a current quote cannot be backfilled into a historical article.

## 2. Research plan and authority

The flow is: resolve intent → freeze context → inventory all game tabs → form hypotheses and counterhypotheses → fan out football/public-context/tensor research → investigate disagreements and missing evidence in targeted waves → compute an admitted comparison → independently review → write and grade the article → validate and publish a versioned report. The team writes a candidate; the durable service publishes it after the harness rubric and structural gates pass.

Public research is part of the core investigation. Read official gamebooks, participation reports, actual coach/player remarks, credible beat reporting and analytical coverage beyond Quantlay. Reconstruct past opening drives, neutral situations, leading/trailing phases, turnovers/short fields, halftime responses, player usage and late-game management. Select comparable games before looking for a favorable outcome and include a counterexample. Track a contradiction ledger with supporting and conflicting source dates, definitions, sample windows, resolution and effect on the thesis. Search snippets are discovery, syndicated copies are one source, and unresolved contradictions reduce confidence. Stop when essential coverage is supported and another targeted pass adds no material evidence, or disclose the exhausted budget/access gap. See MATCHUP_BRIEF.md for the football inventory.

The planner requests approved operations. It does not directly alter tensor values, model weights, feature definitions or production state. The research service returns a typed result or an explicit unsupported result. Reading existing evidence needs no input-change approval. Input interventions follow the existing registered-knob/authorization mechanism, reusing any authorization already supplied for the exact action.

Candidate hypotheses should be limited and tied to the question: for example, pressure disrupting the favorite, insufficient possessions for an over, or a trailing script increasing a receiver's volume. Search for contradiction too. Do not run thousands of combinations and publish only the most flattering apparent edge. Keep the complete comparison set, baseline and uncertainty; exploratory discoveries need later held-out confirmation.

## 3. What TensorStore does here

[TensorStore's official tutorial](https://google.github.io/tensorstore/python/tutorial.html) documents virtual sliced views and asynchronous reads. The [read API](https://google.github.io/tensorstore/python/api/tensorstore.TensorStore.read.html) materializes the selected domain. The store supplies arrays; Quantlay must supply football semantics, event definitions, compute kernels, a model/engine and provenance.

Use the existing harness `TensorBackend` and tools as the integration boundary. Resolve actual catalog/run identities and dimension metadata, then examine question-driven views. The report workflow uses **guarded-buffers**: original bytes and attributes stay unchanged, lazy views are preferred, and bounded temporary calculation buffers require enforced resource admission. Small metadata/index descriptors still use memory. Reuse existing summaries when sufficient; calculate additional supported results when the guard admits them. Query execution belongs near the data, not in Flutter.

| Existing tool | Report use |
| --- | --- |
| `tensor_catalog`, `tensor_info`, `tensor_keys` | Discover games, immutable runs, dimensions, keys, units and metadata; verify environment/cutoff |
| `tensor_view` | Describe actual original/view domains and a lazy coordinate transform; no chunk reads, source writes or tensor payload allocation |
| `tensor_calculate` | Typed plan/run for read-only CPU operations; resource rubric, peak estimate, fresh admission and enforced reserve/cap |
| `tensor_read`, `tensor_stats`, `tensor_histogram` | Bounded numeric reads/reductions; automatically use the same allocation guard |
| `tensor_query(path, where, given)` | Put the requested condition in `given`; `given_count` is its denominator, `joint_count`/`count` the joint, `share_given` the conditional share |
| `tensor_thresholds` | Exact-line over/under/push counts, subject to forecast admission |
| `tensor_joint`, `tensor_compare` | Actual joint columns or aligned run comparisons; never invented dependence |

Numeric tools allocate buffers; they are permitted after a safe resource plan rather than categorically flagged unavailable. `tensor_check` inspects metadata only. Call `tensor_calculate(request, mode="plan")` before needed numeric work: known operation, discovered source/view domain and dtype, metadata fingerprint, ID/path alignment, physical chunk expansion, masks/copies/reductions/output, peak estimate, actual host/container headroom and reserve/cap. Unknown layout/codec/resource estimates fail closed. The typed request cannot change operator floors or request arbitrary code/GPU kernels.

Defaults reserve the larger of **512 MiB or 20% of effective memory capacity**, with **256 MiB maximum estimated peak per calculation** and a 2x estimate margin. `HARNESS_TENSOR_MEMORY_FLOOR_BYTES`, `HARNESS_TENSOR_MEMORY_FLOOR_FRACTION` and `HARNESS_TENSOR_MAX_ALLOCATION_BYTES` live in operator configuration. Availability is the minimum of host MemAvailable and visible cgroup ancestor headroom against max/high limits; swap and the remote model GPU are not spare CPU capacity. The harness container is currently 3 GiB, so its headroom matters even when the DGX host has much more RAM.

Use `mode="run"` for an admitted request. Execution recomputes the plan and live admission under a container-wide process/thread reservation, checks before payload reads and after completion, and returns the actual run decision. Legacy numeric tools cannot bypass this guard; slate summaries admit one game at a time. A saved safe receipt is advisory and can become unsafe before execution. Routine safe requests avoid an extra model call. Super and the independent reviewer use the allocation rubric for borderline/complex plans, recommend smaller equivalent operations or existing summaries, and record findings with plans/run receipts in private `tensor-allocations.json`; an LLM verdict cannot override an unsafe tool decision.

This guard performs conservative admission and live checks. It does not reserve all physical host RAM against unrelated processes or promise native codec allocations can be interrupted instantly. The container's kernel limit remains the final boundary. Future GPU/reducer executors need their own telemetry and validated allocation contract. If a safe supported calculation cannot run, disclose the unavailable result without changing its condition/denominator or silently materializing through another route.

Shape/rank/axis order are discovered, not frozen by the template. The analyst deliberately plans a small, meaningful set of permutations and overlays for both offense/defense directions, player-unit interactions, quarterbacks, coaching stints and historical script phases wherever actual coordinates exist. Supported transforms include transpose, slice, stride, diagonal, keyed selection and singleton axes. Arbitrary copying reshape, stack, tile, concatenate, casts, replacement arrays and NumPy materialization are not fallbacks. Missing axes cannot be invented. Align entity/path/run IDs before comparing two views. Save only provenance-bound descriptors and summary references in the private request's `tensor-views.json`; never overwrite the original or duplicate the payload.

The current deployment's harness mount is lab. The workflow must match source environment and immutable run to the supplied publication. If it cannot, it uses the pinned published evidence and discloses unavailable richer tensor research. Raw path shares are not automatically calibrated probabilities. For old checkpoints, do not use `/tensors/population/<gameId>` merely because it is convenient: it can be mutable/current.

Logical views to register, with availability explicit:

| View | Typical dimensions or keys | Purpose |
| --- | --- | --- |
| Observations | season, game, event, team-role, player, metric | What actually happened, with missingness masks |
| Configuration | snapshot, game, side, unit, player-role, feature | The personnel/configuration the model actually received |
| Historical matchups | source game, roster/time cut, offensive role, defensive role | Comparable observed context, not automatically a joint future forecast |
| Forecast outcomes | model version, snapshot, game, joint world/sample, checkpoint, entity, measure | Joint game/player distributions and conditional event queries |
| Learned conditional law | registered model ID, context/feature schema, state version | Direct conditional inference where a qualified model supports it |
| Market quotes | contract ID, provider, quote ID, available-at time | A separate catalog joined by exact game/event/period/rules |

These are logical contracts, not a requirement to allocate one dense tensor containing every dimension. Ragged plays, rosters and sparse observations need ID maps, offsets and masks. Store dimension labels, units, coordinate definitions, source windows, generation IDs and feature/model digests alongside the arrays. Do not combine two independent player aggregates and call them a joint distribution.

Actual TensorStore view, assuming a registered handle whose `event` axis has already been resolved:

```python
# Lazy view only; identity resolution is Quantlay's job.
view = store[ts.d["event"][start_event:stop_event]]
# Numeric reads allocate buffers: use the typed plan/run guard for execution.
```

The harness's `tensor_view` returns the resulting domain/transform as metadata. A transpose changes how dimensions are presented. It does not create a new football scenario, additional independent evidence or a new forecast. Any permitted future reducer/inference uses its own explicit execution contract.

No spatial tracking data is assumed. Claims about route separation, exact coverage, formations or alignment require actual charted/tracking evidence. Statistical outcomes can suggest a mechanism, but the article must label that as interpretation. A learned latent coordinate is not automatically a physical force, player speed or field position. Attention weights and correlations do not establish why a team won.

## 4. Four operations often called “permutations”

| Operation | Meaning | Reporting rule |
| --- | --- | --- |
| Axis permutation | Reorder or transpose dimensions | A view operation; forecasts stay unchanged |
| Conditional scenario | Evaluate outcomes given a defined event or set of conditions | Explain `P(outcome given condition)` and support |
| Input intervention | Change a registered input, then execute the model/engine | New world ID; compare with base; do not claim observational conditioning is the same thing |
| Statistical permutation | Shuffle a feature in a controlled evaluation to assess reliance | Offline model diagnostic; preserve appropriate game/time blocks and avoid causal claims |

For a scenario grid, use meaningful, jointly feasible settings drawn from registered coordinates. Check roster membership, workload conservation, clock/rule constraints and the model's training range. Do not enumerate an unrestricted Cartesian product of every axis. The user controls assumptions; the model determines the distribution under supported assumptions.

## 5. Avoid starving the scenario

For target A and condition C on a valid joint population:

`P(A | C) = sum(w_i * 1[A_i and C_i]) / sum(w_i * 1[C_i])`.

Eligibility and missingness are resolved before evaluating C. Use the same eligible world IDs across all requested measures. Report the eligibility fraction; complete-case results describe that eligible population and must not silently be generalized to all worlds. Uniform retained paths use equal weights. Weighted results require an adapter that actually admits weights and their provenance. Never invent weights to increase confidence.

1. Reuse exact stored joint summaries or valid joint paths when support is sufficient.
2. When many conditions leave thin support, request a **qualified learned conditional distribution** if one is available for that context and event. This addresses the user's preference for learned distributions instead of continually filtering historical donors. It still needs conditional calibration, support/OOD checks and uncertainty.
3. For live forecasts, assimilate the observed state into the existing model/engine and continue from that state. Historical path matching is an explicit fallback, with its approximation and support visible.
4. If neither route is qualified, return “not enough supported evidence for this scenario”. Suggest which condition could be relaxed; never remove it silently. Duplicating or resampling the same few paths does not add independent information.

Record eligible count/mass, condition count/mass, weighted ESS when applicable, unresolved mass, model version, domain/support status, uncertainty method and convergence status for **each requested event and subset**. ESS is a weight diagnostic, not a certificate of independence or accuracy. Account for clustered/correlated trajectories when estimating Monte Carlo uncertainty. Model error and calibration uncertainty are separate from Monte Carlo error.

There is no universal fixed path count target. Use declared precision/convergence criteria for each requested subset, with a resource limit. If the budget ends first, label the result incomplete. Repeated stopping checks need an appropriate sequential method or predeclared evaluation schedule. More runs do not fix model bias or out-of-domain inputs.

Unresolved outcomes preserve original mass. For example, if event-positive resolved mass is `a` out of original mass `1`, and unresolved mass is `u`, the unconstrained event probability lies in `[a, a + u]`; conditional unresolved support needs its own bounds. Do not renormalize only the successful trajectories and silently discard the rest.

## 6. Game versus market

Match exactly: game, player/team, statistic, side, threshold, period, overtime inclusion, participation/void rules, provider, quote and available-at time. Keep snapshots of kickoff and current quotes. Comparing probabilities for different lines is not a forecast-change measurement.

For American odds `o`: decimal odds are `1 + o/100` for positive `o`, and `1 + 100/abs(o)` for negative `o`. The break-even success rate among non-push settlements is `1 / decimal_odds`. For matched complementary two-way quotes, a declared proportional no-vig estimate is `q_i / sum(q)`; it is an approximation, not the true probability.

Given separate win/loss/push probabilities, expected net return per unit staked is `p_win * (decimal_odds - 1) - p_loss`. A push returns the stake. With pushes, compare `p_win / (p_win + p_loss)` to break-even. Missing counterpart odds prevents a defensible two-way no-vig estimate, but does not prevent computing the posted bet's break-even. Different books/times cannot be presented as one matched two-way quote without explicit methodology.

Distinguish **probability difference versus no-vig**, **profitability at the quoted payout**, and **uncertainty**. A model can slightly exceed the no-vig market estimate yet fail the actual break-even price. Joint ticket probabilities require a joint law, and ticket value requires its offered joint payout and settlement rules; never multiply marginal probabilities or invent an SGP price.

Report whether the forecast already uses market information. A market-coupled model's agreement or disagreement is not independent corroboration. Keep an uncoupled baseline where one is actually available, and validate any claimed edge out of sample. Market moves have multiple possible causes; a quote move alone does not identify injury news, sharp money or public action.

## 7. Evidence and report contracts

A minimum proposed evidence record:

```json
{
  "id": "claim-source-id",
  "kind": "observed | forecast | market | news | scenario",
  "gameId": "resolved-game-id",
  "eventDefinition": "canonical event or measurement",
  "entityIds": ["resolved-team-or-player"],
  "period": "full_game | quarter | remainder",
  "eventTime": "ISO-8601",
  "availableAt": "ISO-8601",
  "sourceRef": "stable source reference and content digest",
  "value": "typed scalar, structured result, or distribution reference",
  "unit": "registered unit",
  "denominator": "explicit eligible count/mass or null when inapplicable",
  "modelRef": "model, feature, calibration and snapshot IDs when applicable",
  "limitations": []
}
```

This is explanatory notation, not a JSON Schema. Production uses typed fields and enums. The sample fixture has concrete observations, forecasts, quotes, claims and IDs that demonstrate the intended joins.

A report envelope also needs `reportId`, `revision`, `schemaVersion`, `gameId`, `checkpoint`, `eventCutoff`, `knowledgeCutoff`, `stateRevision`, `generatedAt`, `baseReportId`, `previousReportId`, `intent`, `evidenceDigest`, `sections`, `claimIds`, `sources`, `sample`, and status. Use statuses such as `ready`, `limited`, `data_only`, `unsupported`, `corrected`. Proposed adapters may flatten sections into existing `body` for preview, but cannot safely publish mixed-source facts under the current “all reruns / no prices” UI wording.

Each claim needs a semantic binding, not just an allowed-number list. Validate identity, event, direction, units, denominator, arithmetic, temporal availability and source type. Check headline/dek/body consistency. For example, the current Q1 fixture says “a field goal each way” beside a 7–3 score: a numeric token audit alone does not catch that meaning error. Do not promote those existing fixture words as real reporting.

Immutable checkpoint evidence must remain available for late generation and review. If it is unavailable, mark that report unavailable; do not generate Q1 from the latest Q3 summary. Corrected data produces a new report revision with a correction note, and a manifest invalidates the old client cache. Reuse the original source cut for a new editorial rendering unless the user explicitly requests an updated report.

## 8. Review criteria

Review representative cases: no usable quotes; suspended quotes; pushes and voids; injuries known after the cutoff; quarter-only versus cumulative values; changed lines; a tied regulation score; unsupported overtime; thin conditional support; unresolved mass; missing player measurements; stale report revisions; and a market-coupled forecast. A good report remains readable in every case and never fills the gap with invented certainty.
