# Why this game — state-conditioned market gap

The calibration concept for this feature is **where the market lands historically in the conditioned state**. It is not a global forecast-reliability score. The earlier requirement for held-out accuracy receipts and a maximum global error was removed following the user's clarification.

## Local mock

`ExplorerLeadCard` explicitly requests `loadCalibratedGapSlate(..., mockIfMissing: true)`. When no upstream `calibratedGap` report exists, `mockStateGapSlate` provides a deterministic sample slate for the saved week: total and home-spread markets for each game. Every sample history is bound to that exact saved state and measurement. Cohorts and quotes are illustrative; forecast counts are recomputed from the actual complete saved marginal distribution. No model output or production data asset is rewritten.

The hero chip says **Sample**, and the explanation sheet labels the histories and quotes **SAMPLE DATA**. Sources disclose the sample origin. Sample comparisons are not dated as live quotes and do not expire as if they were live feeds. The shortlist can select the initial game, subject to the existing protection against overriding a reader's chosen game, question or route. A compact reason is used at laptop heights.

## State contract

`GapCalibration` contains `stateKey`, `marketKey`, `values`, `source`, optional `sha256`, `lowerPercentile`, `upperPercentile`, and `sampleData`.

- `stateKey` equals the saved bundle's `snapshotKey` (world, population and forecast digest).
- `marketKey` equals `MarketDefinition.ladderIdentity`: game, market family, period, entity, species, comparator, settlement, participation and rules. Only the threshold varies within that ladder.
- `values` are the historical settled outcomes for that conditioned state and market. Global/state wildcard references are not accepted as a substitute.
- The middle range defaults to P10–P90 within that state's historical values. Rank uses `F≤(line)`, including ties, in this historical reference. Neither rank nor the plotted history is derived from the forecast population.
- Saved forecast frequency is separately computed from the entire retained forecast. The percentage-point gap is that frequency minus the exact-outcome quote's implied chance.

Each game contributes its largest absolute gap whose line falls inside its own historical range. Tail exclusions happen before per-game selection. Quote freshness/status, exact outcome identity, complete weekly slate and missing-measurement checks still apply to actual imports. Actual pushes are not treated as losses. There is no global calibration-accuracy gate.

## Optional real import

`calibratedGap` in the existing digest-checked homepage context now uses `QuantlayWeeklyStateGapV1`. The report supplies `source`, `sha256`, `season`, `week`, `asOf`, `validUntil`, and the complete weekly `games` list. Each row supplies `gameId`, `forecastDigest`, `quoteFreshForSeconds`, the existing `MarketCatalog` schema, and `calibration` entries using the state contract above. The former `QuantlayWeeklyCalibratedGapV1` validation-receipt format is superseded.

Without a report, a caller that does not explicitly request the mock still receives null. A malformed actual report is not silently replaced with a sample report.

## UI and checks

The shared explanation sheet places the selected state’s histogram directly under its introductory heading, above the team shortlist. The chart, P10/P50 (median)/P90 values, and line percentile update together when a team row is selected. Percentiles display to one decimal when needed, with the exact settlement numerator and denominator alongside. The gap explanation, forecast frequency, quote arithmetic and expandable state/source identities stay with that chart, before the team shortlist. The matchup heading appears once for the selected market. Shortlist exclusions and slate totals follow the team rows. Body copy no longer calls the historical band a globally verified accuracy band. The separate forecast track-record feature remains a distinct feature and is not used as a gate here.

`test/calibrated_gap_test.dart` covers explicit sample admission, deterministic mock values, state and market isolation, historical ranks independent of forecast ranks, full forecast denominators, quote history and expiry, shortlist/tail rules, state-source UI and visible sample labels. Targeted calibrated-gap, featured-game and question tests pass (27 tests). No browser visual checks were run for this change.
