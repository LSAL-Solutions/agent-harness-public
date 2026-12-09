# What happened

Implemented 18 September 2026 from the completed-game review handoff, version 2.

`ReviewPage` is the normal **What happened** destination. It uses the shared compact navigation and game schedule, a 4/3 settlement layout with matched outer panel heights, and a single-column narrow layout. Its selection and scroll are separate from the explorer. The original explorer remains mounted when a visitor returns.

## Evidence boundary

Production has sourced score records but no verified pregame publication catalog. `assets/briefing/review_receipts.json` intentionally ships with an empty `receipts` list. Consequently a sourced final can appear immediately, but the page will not attach an old saved simulation just because the teams match. A range and pregame event chances appear only after a receipt passes the matching rules. All fully matched browser examples are explicitly injected test fixtures, never production data.

A `QuantlayReviewReceiptsV1` record contains `id`, immutable `digest`, saved `gameId`, `event`, `publishedAt`, `informationCutoff`, `publicationEvidence`, `official`, `retrospective`, and optional frozen `events`. The event identity includes provider/event ID, NFL, season, season type, week, home/away codes, and kickoff. Publication evidence must be supplied by the trusted catalog producer; an issue timestamp alone is not evidence of publication. The application validates the supplied contract, not the independent authenticity of an external publication.

An existing official designation takes precedence. Otherwise the latest eligible publication strictly before kickoff wins, with a deterministic ID tie-break. Conflicting official designations require reconciliation. Retrospective reconstructions are ineligible. The chosen forecast ID and digest are pinned per game on this device and in the live repository; later imports or actual-result corrections cannot substitute another forecast. Missing pinned artifacts produce an honest unavailable state.

## Measures and resolution

- Total is home plus away. Signed margin is home minus away. A comparison requires compatible full-game, overtime-inclusive observations.
- Quantiles use the existing discrete inverse-CDF convention: first cumulative count at least `ceil(p * N)`. Counts are nonnegative, support is ordered and unique, and total mass must equal the bundle's full eligible population.
- Rank is `F_le(actual)`, including tied outcomes. The disclosure also gives strictly below and tied counts. This is retained-distribution rank, not a calibrated event probability.
- P10–P90 is a nominal central predictive interval. Discrete ties can change enclosed mass. P50 is the median. The actual is a single vertical marker over the unchanged saved histogram. Contiguous integer outcomes are grouped into at most 48 display bins, while quantiles and tail counts use the exact full mass. The linear domain extends to show results outside either tail.
- Frozen event rows retain their original chance and authority label. Event occurrence is separate from wager settlement. Full-game totals, signed margins, and win predicates are supported. Integer equality, moneyline ties, and unspecified rules remain explicit; unsupported props/periods are unresolved. No generic void is inferred from a score.

## Sourced quarter detail

The existing ESPN normalization now carries stable event metadata, kickoff separately from observation time, a score/period revision, explicit period numbers, and nullable period scores. Zero is preserved as zero; missing stays missing. A final progression is drawn only after all completed periods reconcile to the sourced final. Overtime is retained. Per-period and cumulative source bases are handled distinctly.

No authoritative checkpoint forecast distribution is present in the current bundle. The quarter view therefore shows actual cumulative scores only. It does not calculate authoritative bands from the 512 displayed paths. Realized run/pass comparisons remain collapsed until compatible actual charting is available; historical game exploration remains accessible.

## Verification

`test/review_test.dart` covers receipt selection and freezing, publication cutoff, identity mismatch, full-population reconciliation, rank ties, both tails, signed margins, pushes/ties, unsupported events, overtime and missing periods, and narrow layouts including 200% text scaling. `tests/feed_server.test.mjs` checks source identity/clocks and nullable overtime periods. `tests/walkthrough-review.spec.mjs` exercises a receipt-bound review through the actual web shell, measure switching and quarter disclosure.

Reference: [Material editorial treatments](https://m3.material.io/styles/typography/editorial-treatments). The result remains the strongest typographic mark; surrounding shape does not change the quantitative scale.


## Settlement treatment — 20 September 2026

The header follows **version A** of the title treatment: week/season/state above **What happened**, with a compact crested matchup selector and score/status alongside it. `QPageMasthead` supplies the shared responsive composition; the section remains the title at every game state. The reference supplies the layout, not a separate palette: `QInsetPanel` inherits the site’s panel/well surfaces, shared padding and shape scale. All text uses `QuantlayTypeTokens` and both appearances remain supported.

The opening row pairs the result histogram with a compact Question / Pregame / Result table. Player settlements sit below on the left; independent scope/team filters and ranked surprises sit on the right. Desktop surfaces match the tallest real content without fixed-height clipping; narrow windows stack. Source details and measure controls stay below the primary panels. The player table has five aligned columns: player and frozen line, P10–P90 range with saved-line dash and actual dot, actual, pregame count, percentile. A filled dot clears the strict saved line; a hollow dot does not. This does not infer a wager push/void.

The optional receipt `players` array supplies `playerId`, `name`, `team`, `metric`, `unit`, `line`, `chance`, `direction` (`over`/`under`), `includesOvertime`, integer `mass` pairs and `population`. Final `resultDetails.players` observations supply matching `playerId` / `team` / `metric`, integer `value`, full-game OT scope, `source` and HTTPS `url`. Unsupported or ambiguous links stay unresolved. Game and player observations remain behind the same exact event/publication check. These are optional producer contracts; no player outcomes or publication receipts have been fabricated in production.

`QuantlayTypeTokens.settlement` is the reusable, symmetric percentile emphasis rule. It interpolates weight/width through the reference’s anchors and applies to result names and actuals only. Unresolved names use the base axes. Counts, saved lines and captions keep their normal roles.

Everything / Following / Saved by me / Surprises intersect the union of selected teams. Following and saves are explicit device preferences (`quantlay.review.preferences.v1`), not the catalog of published forecasts. Surprises require a verified inclusive tail of at most 10%; the ranked list states the actual-or-farther direction and full count, never calls a tail an exact-result probability.

The game page, What if, What happened and Guild readers use `InnerGamesBar`, which renders the existing `GamesBand` / `SlateRail` beneath navigation. Review selection stays within review; the other readers open the shared explorer without discarding their state. Standalone readers have the same band and a normal game-route fallback.

## Shared register shading

The page now shares the Guild's `QuantlayRegisterTheme` and opts into `QInsetTreatment.register`: warm outer frames, lighter inner paper, clay section labels and actual-result markers, soft rules, and green verified-state fills. Hollow player markers use the same inner paper as their row. Color roles adapt to both site appearances; chart domains, saved distributions and settlement calculations are unchanged. The version A masthead and existing 4:3 panel layout are retained.

The focused Guild/type/review suite passed 32 tests after this change, including enlarged text and contrast checks. Browser settlement checks use explicitly labelled test-only receipts and observed players; production has no fabricated receipt, percentage or observed player result added by this treatment.

Final browser verification passed for light and dark at 1440px and 390px, with no Flutter layout or page errors. Each journey checked populated game and player settlements, then the shared team bar on What if and the Guild. Desktop and phone renders were visually reviewed.
