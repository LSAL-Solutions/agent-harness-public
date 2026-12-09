# Manual evaluation guide

No analytics, publishing integration or recruitment budget is required. This guide defines proposed observations; the tracker is blank and contains no measured outcomes.

## Offline pilot

Recruit 12 consenting football readers through the owner's existing access, if available. Eligibility: they read or discuss football at least weekly during the season and are not part of the Quantlay product/marketing team. This is a convenience sample; do not call it representative. If access to 12 readers is unavailable, keep the observations as exploratory notes and mark the sample floor unmet.

Use anonymous IDs `P01`–`P12`. Do not record names, contact details, betting history or unrelated household information in this pack. The tracker records counts and short paraphrases only. Store any independently authorized contact records elsewhere with appropriate permission.

Use `yes`, `no`, or `unavailable` for observation fields; retain blank cells for sessions not yet run. Use `concept` or `concept_and_saved_view` for `mode`, and `A`, `B`, or `tie` for preference. Keep raw headline A and B expectations in their named columns regardless of display order. Mark `success_event=yes` only when game open, condition inspection, source date identification and uncertainty/scope identification are all observed, with no answer coaching. An unavailable product view has `success_event=unavailable`, not `no`.

For each reader:

1. Explain that they are reviewing an unpublished concept and that answers are not an assessment of their football knowledge. Ask consent to take anonymous notes.
2. Show `awareness-card.svg` (headline A) for five seconds. Hide it and ask: **“What would you expect to do after opening this?”** Record the paraphrase before correcting anything.
3. Show `awareness-card-B.svg` (headline B) with identical body and creative. Ask the same question. Counterbalance order: odd-numbered participants see A then B; even-numbered see B then A. Follow that assigned order for steps 2–3. Do not label one as the default or tell them the intended answer.
4. Ask: **“Which version makes the action easier to understand, or are they equally clear? What made the difference?”** A preference is useful feedback, not proof of effectiveness.
5. Show the common body/storyboard and ask: **“Is this describing a saved view or a live update? What would you check before trusting the read?”** Record the first response.
6. If the proof record is complete and the view works, give the exact CTA and link. Ask the reader to act without coaching. Observe whether they open the shown view and inspect its condition; then ask them to identify the source date and one displayed uncertainty/scope limit. If proof is absent, stop at the concept stage. Do not mark a product interaction as failed or successful when it was unavailable.

Allow roughly 8–10 minutes per reader. Pause or stop at their request. Do not supply answers before recording the unaided result. Assistance given later is a separate note.

## Scoring and the bounded comparison

The headline comparison is the only varied element. Code each unaided expectation:

- `clear`: describes inspecting a condition and the supporting game/view or source scope.
- `partial`: expects football analysis but cannot say what they would inspect.
- `misread`: expects a pick, guaranteed result, a live update, or another unsupported offer.

Keep both raw short paraphrases and the code. Minimum comparison floor: 12 eligible, consented readers completing both headlines. Report A/B clarity counts, preferences, ties and concrete language confusion. A paired order effect or missing response is visible in the tracker. Do not declare a statistically reliable winning headline from this small pilot.

Proposed decision rules, set before observing results:

- Keep the message for the next pilot if at least 9/12 correctly expect inspection after the final shared body, and at least 9/12 identify the example as saved.
- Rework wording or evidence if any participant's unsupported live/picks claim can be traced to the asset, or if more than 3/12 cannot describe the intended inspection. Report the confusion even if the count threshold passes.
- Favor a headline only as a provisional copy decision when its correct-expectation count is higher and readers' reasons support the difference; if tied or order-sensitive, retain A and retest rather than claim a win.
- If all 12 receive a verified working product view, aim for at least 8/12 completing the success event unaided. This is an internal iteration target, not a known baseline, industry benchmark, power calculation or forecast. Use the actual eligible denominator if fewer receive the view and label the product sample incomplete.

Concept comprehension and real product inspection must be reported separately. All thresholds above are proposed decision rules; no results exist yet.

## Observation after a possible manual release

Observation window: the first seven consecutive days after the first authorized publication. Relative timing is a plan, not a scheduled publication. Use one exact-view destination per asset and keep an owner-maintained log of channel, asset/revision, actual publication time and link. Do not invent impressions or click counts if the channel does not provide them.

Optional source tags such as `utm_campaign=quantlay_one_question_01` and `utm_content=A01_r01` may be added only after the product owner confirms that they preserve the destination. A tagged URL alone does not measure visits. No analytics implementation is assumed.

Use these event definitions if they become observable:

| Observation | Definition | Offline/manual evidence |
| --- | --- | --- |
| Campaign visit | Reader reaches the campaign's exact-view destination from a known asset. | Consented screen observation or installed event receipt; do not infer it from a post view. |
| Game open | The intended identified game/view loads for that reader. | Visible matching identity, or actual instrumented event if later implemented. |
| Condition inspection | The reader exposes or selects the supported condition. | Observed action associated with its condition id. |
| Success event | Condition inspected, source date identified, one uncertainty/scope limit identified, without answer coaching. | Anonymous session note with exact observed fields. |

Without observable visits, report success as `k of n observed reader sessions`, not an online conversion rate. Without any observed readers, the correct result is **“no behavioral outcome observed.”** Likes, views and link tags cannot substitute for condition inspection. Do not estimate missing funnel stages or attribute uplift without a baseline and suitable design.

## Report template

```text
Campaign / asset revision / observation mode:
Window and actual exposure dates:
Eligible invitations (if known) / consented sessions / completed sessions:
Headline A clear / partial / misread:
Headline B clear / partial / misread:
Preference A / B / tie and order concerns:
Shared-body inspection comprehension: k/n
Correct saved-view understanding: k/n
Working product view offered: n, or unavailable with reason
Observed success events: k/n, or not observed
Most important confusion, with anonymous paraphrase:
Missing evidence or unavailable actions:
Decision: retain, revise, or pause for product proof
Limitation: convenience sample, small paired comparison, no measured uplift
Next asset revision and concrete change:
```

No observations have been entered. Do not prefill passing scores or treat proposed targets as campaign results.
