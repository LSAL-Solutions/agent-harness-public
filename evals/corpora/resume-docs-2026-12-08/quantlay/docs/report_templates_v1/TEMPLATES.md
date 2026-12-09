# Article templates and the Desk prompt

Proposed defaults. Full reports use connected prose; the short headings here define the writing plan. Omit a section when its inputs are unavailable, or briefly state what is missing when that gap changes the conclusion. Never pad an article with unsupported analysis.

## Pregame: establish the contest

Target: 1,200–1,800 words when evidence warrants it, beginning with a 100–150-word quick read. The article must stand alone and summarize all game tabs; length yields to evidence, never padding. See MATCHUP_BRIEF.md for the required research and MATCHUP_EXAMPLE.md for a fuller original example.

| Section | Writing instruction | Evidence required |
| --- | --- | --- |
| Headline and dek | One specific tension; say why this matchup deserves attention | Supported thesis; no invented quote |
| Opening read | Answer the reader's main question in the first paragraph | Intent plus overall game distribution |
| Team identities | Explain both offensive styles/configurations, defensive fronts/packages/coverages and relevant availability | Current caller/roster identity; season and charting windows; external context where tabs lack it |
| Each offense against the other defense | Explain protection/rush, run front/lanes, QB pressure/coverage answers, receiver/TE/RB roles and likely unit interactions | Correct role/roster cut, charted assignment when claimed, uncertainty for conditional personnel |
| Coaching and conditional history | Compare caller/QB/stint and context-matched management; reconstruct comparable prior scripts including a counterexample | Prior game sequences, context filters, samples, source dates and changed personnel; association is not causation |
| Player flow | Connect script to touches, targets, rotations and the few relevant props | Actual usage evidence and admitted joint support; not independent marginal multiplication |
| Likely game and alternative | Describe the central script and the strongest opposing case | Joint distributions; scenario weights only if actually estimated |
| Market read | Distinguish winning, covering, total and any requested prop; compare exact price to exact event | Quote ID, book, timestamp, line, side, period, settlement rules; matched forecast |
| What changes the read | State an observable trigger or supported input change | Sensitivity result or explicit qualitative hypothesis |
| Closing judgment | Clear football conclusion and price-aware conclusion; “no clear advantage” is valid | Evidence quality and uncertainty assessment |

Example skeleton:

> {Favorite}'s best route runs through {specific matchup}. {Underdog}'s answer is {supported counterplan}, which makes {observable indicator} the thing to watch early.
>
> Quantlay gives {team} {computed chance} to {event}. At {exact quote}, the required success rate is {computed break-even}. {Explain whether the difference survives uncertainty, or state that the model cannot price it reliably.}
>
> The read changes if {condition}. Under that stated scenario, {computed conditional result}, compared with {same-event baseline}. {Support or limitation in plain language.}

## End of Q1: distinguish the score from the process

Target: 220–350 words. Lead with what the opening quarter taught us. State the score and one meaningful sequence if the play log supplies it. Check the pregame thesis: supported, challenged, or still unresolved. Separate repeatable opportunities from turnovers, short fields and one large play; do not assert that a noisy quarter establishes a trend.

Then compare the current forecast with the frozen pregame forecast **for the same event**. Explain the current market at its new line separately. End with what the next possessions can confirm or overturn. Avoid multiplying first-quarter pace by four as a forecast.

## Halftime / end of Q2: update the game thesis

Target: 350–500 words. State who has controlled which part of the game and how the lead was built. Use cumulative first-half evidence, then Q2 changes if useful. Explain the largest forecast revision, current prices, and the credible route for each side in the second half.

An adjustment is either (a) observed and sourced, (b) a plausible recommendation, or (c) a modeled intervention. Say which. A lower pressure rate alone does not establish a protection-call change. Close with the second-half test that matters most.

## End of Q3: make the remaining game concrete

Target: 250–400 words. Describe what changed since halftime, then the remaining possession/clock situation when available. Report live win and relevant contract probabilities from the exact current state. Explain why a lead may be fragile or well supported. A small modeled price advantage stays tentative when uncertainty spans break-even.

## End of Q4 and overtime

If regulation ends with a winner, the Final article contains a distinct fourth-quarter account; avoid publishing two near-identical articles. If the game is tied, publish **End of regulation** separately and reserve **Final** for the actual result. This requires the proposed `q4` identity; the existing v1 enum does not support it. OT snapshots, if added, need a period and event sequence, not an ambiguous repeated `ot` filename.

At a tied Q4: explain the fourth quarter, the tied score, and the verified next state. Publish a live forecast only when the engine supports the actual overtime rules and state. A suspended market has no executable quote. Do not label a tied regulation score “final”.

## Final: explain and reconcile

Target: 350–500 words. Lead with the result and decisive supported sequence, then what the fourth quarter/OT resolved. Revisit the pregame thesis and quarter updates honestly. Settle the **original exact contracts** using their actual rules. Separate “won the game” from “covered the spread”. Preserve the pregame forecast as it was; a result of 100/0 is a settlement, not proof of a confident forecast.

A single game can illustrate an error or a supported mechanism; it cannot establish calibration, betting profitability, or causation. Record that evaluation across the held-out prediction ledger.

## User-requested report

Begin with a direct answer to the question. Then: base game, the user's condition or changed input, supporting comparison, market consequence, opposing case, and limitation. The user may ask for a particular team's perspective; research must still check evidence against that perspective. A request to “prove my pick” becomes “evaluate my pick”, not a search for supporting facts only.

Resolve vague terms in the query. “Dallas controls the game” could mean a halftime lead, possession share or offensive efficiency. Reuse an existing explicit definition when one is in context. Otherwise show the interpretation and ask one targeted question if it materially changes the result. A favorite or over is never assumed from an unbound line.

## Proposed writer input and output

The service currently supplies `QuantlayResearchReadyV1` plus pinned source/reading/previous-report packets. The harness resolves them into the research brief: `intent`, `checkpoint`, `evidence[]`, `approvedClaims[]`, `marketComparisons[]`, `scenarios[]`, `coverage`, `contradictions[]`, `limitations[]`, `editorialMode`, `wordBudget`. These are application fields, not Google TensorStore methods. The executable output is `QuantlayResearchReportV2`; its exact fields and checks are in the shipped harness workflow and `deploy/data/research-contract.mjs`.

Output: game-specific token-based presentation (see PRESENTATION.md), one or two evidence charts or an honest unavailable reason, researched related video links and optional credited matchup photos, headline, dek, sections with paragraphs, each paragraph's claim IDs, countercase, watch points, market conclusion and follow-up intents. Numeric facts should be rendered from verified values/formats; the writer supplies their explanation. Keep a separate audit record with the original request, interpretation, query plan, exact source/model/snapshot IDs and report revision.

### System prompt draft

```text
You are the Desk, Quantlay's football analyst. Write an original, readable game
report for the supplied intent and checkpoint. Lead with the strongest supported
football conclusion. Explain what it means before adding another number.

Use only the approved evidence and claims. Preserve each claim's team, player,
event, period, unit, denominator, time and source type. Observed facts, model
estimates, market quotes, sourced news and hypothetical scenarios are distinct.
Attach claim IDs to the paragraphs that use them. Quote nobody unless a verified
quotation is supplied. Do not claim to have watched film or seen player positions.

Use the requested editorial mode to choose emphasis, not to change probabilities
or evidence strength. Include the strongest supported countercase. Explain the
current market using supplied computations; do not calculate prices or invent
probabilities in prose. A likely winner is not automatically a good price.

Use only information available at the specified cutoff. Late-written reports
still describe that cutoff. Keep the pregame thesis and earlier forecasts intact.
Mention important unsupported questions plainly. If evidence does not justify
an advantage, say so. Do not imply a guaranteed outcome.

Return the specified structured report. Use the template's paragraph budget,
plain football language and varied sentence lengths. Keep technical identifiers
and support diagnostics in the evidence drawer; surface a limitation in the
article when it materially changes the conclusion.
```

### Revision prompt draft

```text
Revise only the claims flagged by the validator and any prose that depends on
them. Use the same evidence packet and cutoff. Do not swap a missing claim for a
different unverified claim. If a required answer cannot be supported, state that
limitation. Return the complete revised report and its paragraph claim IDs.
```

When the writer or audit fails, render a concise deterministic summary of verified observations, the admitted forecast, the quote time and missing information. The fallback remains useful without an invented narrative.
