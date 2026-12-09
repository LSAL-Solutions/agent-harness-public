# MyLiveResi.app: product case study

A résumé you can ask. MyLiveResi.app is coming soon; it is in build. It makes live résumés built from a person's real
work, such as live sites, repos, uploads and recordings. Every claim carries its evidence, and the agent answers
recruiters only from claims the owner approved. Scope: evidence IDs, approvals, Ask and a depth gate.

This site is the first one: the landing is the first MyLiveResi.app résumé, with five builds that each open onto a live
product and a case study, and an agent that answers from the write-ups. The harness and the products on it are its first
résumé.

## How a résumé goes live

- Collect: live sites, repos, uploads and recordings, each claim tied to an evidence ID.
- Approve: the owner approves every claim, and nothing is public until it is approved.
- Ask: recruiters ask in plain language and get answers only from approved claims. When the claims do not cover it, the
  answer is "I don't know, ask Leo."

## The planned mechanics

- Evidence: every claim carries an evidence ID, which can be a crawled page, a commit, an uploaded file or a timestamp.
- Approval: nothing is public until the owner approves it.
- Depth gate: four facets and no score. They are Runs, Endures, Reasoned and Confirmed.
- Passes: 30, 90 and 180 days, at $29, $69 and $119. They do not renew.

## The case

User need: recruiters cannot tell what on a résumé is real. They want to see the work run and hear how it was built.

Engineering scope: evidence collection, the claim ledger, the owner's approval flow, the depth gate and Ask, all on the
harness.

Product experience: open a project, try it live, ask how it was built, and get an answer with its sources.

Design decision: four facets and no score, with passes of 30, 90 or 180 days that do not renew.

Proof to attach: this page, where every build links to its live product and its case study.

Built on the harness: Ask goes through the harness, answers only from approved claims, and says when it does not know.
