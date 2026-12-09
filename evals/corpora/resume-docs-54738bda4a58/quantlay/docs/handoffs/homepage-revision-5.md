# Homepage revision 5

Implemented from the 18 September 2026 revised first-use/returning-homepage brief.

## Experience

First use keeps the admitted retained trajectories visible, with one explanatory sentence and an independent, steady odds comparison. A single 400 ms clock drives the selected-path emphasis, rounded/lobed companion frame, sentence reveal and probability marks. New questions cancel the previous transition; reduced motion settles immediately. Guide steps advance through interaction, not elapsed time. Completing the inspected example or explicitly dismissing the guide switches to the returning presentation; dismissal during an open path preserves that inspection until it closes. “How to read this” replays the guide.

The returning homepage reuses the same controller/forecast: saved-game hero, update panel, market panel, then the existing geometric games carousel and three analysis positions. The carousel now opens all 16 admitted retained game worlds, with exact counts rather than the old 100-outcome design fixtures. Team media retains the existing licensed-asset seam/monogram fallback and geometric navigation is preserved.

The lower row has its own `quantlay.analysis-row.v1` preference. Only actual visibility of a preview records it; seeing it does not replace the current session's examples. “Show latest” switches deliberately; “Explore the basics” replays only this row. Current content is titled “Explore Quantlay” because the available contextual records are historical, not a live reporting feed.

“Try this question” opens **Ask Quantlay** with the exact matchup/question. Supported questions return full-population counts and open the same saved world. Unrecognized free text cannot generate a model answer. The other cards open their own bound chart, source, scope and forecast before opening the explorer. Local activation counters require a deliberate question choice followed by opening a matching retained path; tutorial/default choices do not count.

## What is genuinely available

- 16 native Week 1 2026 worlds, 8,192 retained games apiece; all admission checks and SHA-256 identities remain in `assets/explorer/`.
- Exact complete discrete final-margin and total-score mass, plus 512 stable displayed paths. KC by 7+: 2,500/8,192 (30.517578125%); 143/512 is only the display sample.
- 2025 full-season historical rush-gap counts and recorded receiver targets from `state-trace-sports/public/runtime/conditioned/{gameId}.json`. `scripts/export_homepage.mjs` exports only these observations and their source hashes, law, roster-bridge date and native forecast binding. The source's `window` explicitly says **2025 FULL SEASON · CARRIED (BRIDGE)**. Missing listed run gaps remain in the full denominator as an explicitly unlisted remainder.
- The saved roster bridge is dated 1 September 2026. Its timestamp is not the publication time of a new football report, and an `ACTIVE_TENSOR_BODY` is not an injury/availability designation.

First-use previews are actual retained distributions: a margin question, a scoring question, and p10–p90/p25–p75 scoring intervals. No controlled lineup comparison or chronologically verified pregame/result pair is admitted, so these valid analyses replace the unsupported scenario/result examples. Interval endpoints are discrete inverse-CDF quantiles; ties may include more than the nominal central percentage. There is no invented final-result marker or Gaussian curve.

Returning matchup/role panels show historical observations, with source/season and their measured cohorts. They do not claim that those observations are proven forecast inputs or future workload estimates. Kickoff conditions and availability have honest unavailable states.

## Game of the Week: admission is pending, not invented

The repository audit did **not** find an admitted weekly deformation ranking bound to comparable reference/current forecast pairs:

- `state-trace-sports/src/render/deformationRuler.js` maps effective/league drive-outcome composition through a frozen visual ruler. It is not a weekly scalar ranking.
- `scripts/census_deformation.mjs` is a ruler audit, not a selected weekly winner.
- `src/scene/gameUniverseScene.js` explicitly lacks a served prior-vs-conditioned team comparison.
- The archived Week projections inspected report `acceptedSourceBindingAuthority: ABSENT`.
- Quantmodel's `scripts/matchup_g22_deformation_v1.py` analyzes discovery-stage 22-player metric deformation across median-split cells. The modal census and defensive atlas are also research products, not interchangeable weekly score-forecast rankings. No model was recomputed or modified.

`assets/homepage/context.json` therefore has `ranking: null`. The UI labels the fallback **Saved game**, explains the missing weekly comparison, and never asserts a Game of the Week winner. The user has been asked for the exact saved ranking/metric artifact.

`loadFeaturedGame` is the explicit adapter for a future admitted `QuantlayWeeklyDeformationRankingV1`. It requires the full eligible slate, source authority, one metric/version/scale/reference convention/output scope, per-game scalar/noise floor, and reference/current identities. Mixed or incomplete slates are refused. Current forecasts must be admitted catalog members; the winning reference must pass the same bundle hash/schema/measurement-scope checks. A selection is loaded once per homepage visit. The badge follows that exact forecast only; opening another game removes it. Shared discrete reference/current plots and a directly computed scoring-range sentence are implemented. The internal metric is never relabeled as probability. This adapter does not choose the scientific metric or compute a new one.

## Market contract

Quotes must match game, event, exact threshold and line, full-game period, overtime, settlement and unconditional fixed-personnel scope. They bind to the displayed forecast digest while retaining their own source/time. KC by 7+ maps to home −6.5, not the pushing −7. Away-win binary frequency treats a tied finish as a non-win; a tie-void moneyline is not silently equated with it. Conditional/scenario quotes cannot inherit the base market comparison.

There is no live sportsbook integration. The default is **No matching sportsbook price**. An explicitly entered price is labeled **Hypothetical sportsbook price**, carries no invented source/time, and stays with its exact question and forecast. Full-precision 2,500/8,192 translates to +227.68, displayed as **+228 equivalent odds**, never an offered wager. Both rows have a common 0–100% scale; the quote uses a neutral mark. Opening an individual game leaves the aggregate estimate unchanged.

## Files and extension points

- `lib/features/homepage/`: bound analyses, source admission, ranking adapter, returning layout and independent row preference.
- `lib/features/highlights/`: retained-data charts and the preserved Arch/Slanted/Clamshell decorative frames. Plots use a stable safe rectangle and complete support.
- `lib/features/explorer/explorer_motion.dart`: one finite timing authority and compatible cubic silhouette pair.
- `lib/features/explorer/odds.dart`: exact market settlement identity.
- `lib/theme/`: centralized aqua/moss/coral/ivory roles; market quote and context-mark roles are separate from text and scenario colors.
- `assets/briefing/index.json`: existing attributed-report contract, with fact-level inclusion receipts and development deduplication. Empty production feed remains honest. A date alone never proves input inclusion.

The read-only source repositories were not edited. News, weather/roof, controlled roster/weather scenarios, verified completed-game pairs and the actual weekly ranking still require their corresponding upstream artifacts or integrations. The UI does not manufacture those capabilities.

## Verification

122 Flutter tests passed, including 36 deterministic visual goldens, source/digest and ranking admission, exact market settlement, activation, independent preferences, coordinated motion and responsive layouts. All 14 Chromium browser checks and both retained-geometry tests passed. Static analysis is clean and `npm run build` produced the release web bundle. Desktop/mobile browser checks include real WebGL rendering; they do not substitute for a physical-device GPU benchmark.
