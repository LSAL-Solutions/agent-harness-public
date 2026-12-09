# Material guidance follow-up — 19 September 2026

This follows the requested tooltip, writing and motion references and the MacBook layout report. The walkthrough is now a persistent explanation beside its real target. Its background dims because that was explicitly requested; the spotlight is a walkthrough treatment added around the rich tooltip, not a claim that ordinary Material tooltips require a scrim.

## Walkthrough

- The bottom dock is removed on desktop, tablet and phone. The page retains its full viewport while the guide is open.
- A 320 dp rich tooltip prefers the lower edge of its target, then a side or the space above. Position resolves on an 8 dp grid and stays inside the safe area. Resizing, scrolling, text size and keyboard insets update placement. Explanations can scroll in a constrained window.
- Short headings, a concise explanation, Back/Next and a close icon replace the previous pile of actions. The guide does not execute the product's actions on Next. Controls in the highlighted section remain real and usable.
- Dimming no longer switches off when Flutter web enables its semantics tree. The active section is kept clear. Outside clicks dismiss without activating the covered control; outside scrolling pauses the tour.
- Opening an analysis sheet temporarily hides the tooltip. The sheet owns its backdrop and focus. Closing it returns to the same tour step. A focused mobile filter editor handles Escape before the tour does.
- The attack step points to the study's action, so a long section never becomes an oversized tooltip target. Chat remains an explicit action; no message is written or sent by guidance.

## Layout and carousel integration

When there are no reports, the saved forecast and source status share a compact strip. An empty follow-up card and empty team tabs are not shown. When reports exist, the existing top-aligned small/context → medium/follow-ups → large/report layout remains.

The existing X/O carousel implementation was integrated with the mobile Saved games presentation. Browsing and selection now have separate state. Its captions are measured for the narrower readable slot; team imagery loads from the same sourced manifest and paired pigments as the other team cards. The material field is fixed under the changing mask. The switcher grows for enlarged text; its glyph and label share the available height.

## Timing and writing

The published motion overview describes the spring system, with Flutter support currently listed as unavailable. This implementation uses the documented easing/duration fallback: emphasized 500 ms for large page travel, 300 ms for smaller lateral changes, and emphasized decelerate 400 ms / accelerate 200 ms for sheets. Modal and in-page sheets each use one animation clock. Short opacity effects do not overshoot. Reduced motion removes spatial travel and keeps brief fades.

Tour copy names the action and its result, uses sentence case, and distinguishes filtering saved games from running a new forecast. Quiet source states say whether no source is connected, updates are stale, or no recent reports match the teams.

## References

- [Rich tooltip usage, placement and behavior](https://m3.material.io/components/tooltips/guidelines)
- [UX writing best practices](https://m3.material.io/foundations/content-design/style-guide/ux-writing-best-practices)
- [Motion physics overview and Flutter availability](https://m3.material.io/styles/motion/overview/how-it-works)
- [Applying easing and duration](https://m3.material.io/styles/motion/easing-and-duration/applying-easing-and-duration)
- [Easing and duration tokens](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs)
- [Transition patterns](https://m3.material.io/styles/motion/transitions/transition-patterns)

Verification receipts and screenshots are recorded in `docs/evidence/material-guidance/`. Browser checks emulate viewport sizes and reduced motion in Chromium; they do not establish physical-device Safari performance.
