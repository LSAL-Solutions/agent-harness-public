# Forecast updates and shared run cadence

The game page now reads news, model inclusion and follow-up questions in one
stream, **Since this forecast was saved**. This replaces the separate Around
this game, What could this change, and In this forecast panels. The stream
follows the existing analysis column; the market rail keeps its own width.

The saved timestamp stays in the heading. Rows sort newest first and show their
relationship to that exact forecast. Status filters retain counts. A row opens
its publisher, timestamp, queue position and report-specific follow-ups in place.
New report arrivals still wait behind the acknowledgement control. That reading
queue is separate from the scheduler's input queue.

- **In the forecast** requires the matching game, season, forecast digest and
  an input receipt. Publication before a save does not establish inclusion.
  See inputs opens the receipt and the existing saved-input inspector.
- **Not yet** means the report is not recorded as an input. Queue positions and
  estimates appear only when the provider supplies them for this digest.
- **Not modelled** requires an explicit capability reason from the provider.
  The report remains readable. Missing receipts alone do not imply this status.
- **Live** requires a current score observation and an explicit live report
  annotation. A stale live report drops back to the non-live status.

The shared run indicator has scheduled, close (under two minutes), running,
completed and live states. An expired clock says Awaiting run until a running
receipt arrives. Progress is a published completed/total count, never a client
simulation. Only Following continuously changes type weight; reduced motion
uses a static heavier weight. Other transitions settle. A completion change
is visible for one minute and remains in the immutable version history.

Notify me subscribes to an **in-page** completion notice for the current saved
forecast. It requires the page to remain open and sends no request for compute.
The UI does not claim browser push or email support. The subscription and
completion deduplication are held in the app-owned feed repository for this visit.

## Additive feed fields

Existing `QuantlayLiveFeedV1` envelopes remain valid. The optional `runs` array
contains at most one current state per game and base forecast digest:

```json
{
  "id": "scheduler-run-42",
  "gameId": "2026_01_DEN_KC",
  "season": 2026,
  "forecastDigest": "the exact saved forecast digest",
  "updatedAt": "2026-09-20T21:00:00Z",
  "phase": "scheduled",
  "nextAt": "2026-09-20T21:15:00Z",
  "intervalSeconds": 900,
  "cadence": "Hourly · every 15 minutes in the final two hours",
  "ticks": [
    {"at": "2026-09-20T20:00:00Z", "kind": "run"},
    {"at": "2026-09-20T20:15:00Z", "kind": "input"}
  ],
  "versions": []
}
```

Phase is `scheduled`, `running`, `completed` or `live`. Running requires
`completed` and `total`; completed requires `completedAt` and `total`. Optional
`change` states what moved; `cadence` is a source-published live caption. A
version contains `digest`, `savedAt`, `label`, `count`, and optional `summary`.
Versions have unique identities and cannot be dated after the feed observation.
The history is metadata; receiving it never overwrites the explorer's saved
population or silently substitutes a new dataset. Opening other version
populations needs those immutable bundles to be published by the repository.

A report may carry `model` with `forecastDigest`, `status` (`included`, `pending`,
`unmodelled`, `live`), and optional `reason`, `clock`, `queuePosition`, `effect`.
An unmodelled status requires a reason. A pending effect must be estimated.
An effect has `label`, `basisDigest`, `estimated`, and either numeric `delta` or
numeric `before` and `after`. A mismatched basis never produces a displayed
estimate. An included annotation without an actual input receipt cannot grant
real inclusion.

## Available data

No production scheduler, per-report effect estimates or additional forecast
version bundles are connected. Their absence is displayed explicitly. The
existing empty-feed layout preview now supplies all row statuses and a sample
countdown, marked **Sample updates · Preview**. These records are local to the
component and cannot enter the real feed, the model inputs or the market counts.
The debug Live feed preview has controls for all five run states and uses a
separate repository. The production feed server still does not run simulations.

The cadence strip uses published `ticks` (`run` or `input`) only, with tall
marks for full runs and short marks for input refreshes. The next scheduled
receipt gets the dot; live omits it. No run times are interpolated.

The shared theme and spacing tokens supply the surfaces, type and hairlines.
`QuantlayTypeTokens.metadata` supplies compact source, time and status labels;
section kickers keep their existing tracking. Counts use `dataMedium`, summaries
use `labelMultiline`, and `countdown` / `liveLabel` vary only weight on inherited
roles. Components do not set local font sizes, faces or tracking. Status filter
chips use `QuantlayComponentThemes.metadataFilters`, and padding and wrapping
use `QuantlaySpacing`, including shared `badgePadding`. Both appearances and
theme overrides reach the stream, cadence and player metadata.
On narrow screens, time/status and result/action wrap into their own lines; text
is not shrunk or hidden. Player cards retain a 152-pixel maximum width and 112-pixel portrait frames.
Their page and sheet layout now follows [game-page evidence](game-page-evidence.md).
