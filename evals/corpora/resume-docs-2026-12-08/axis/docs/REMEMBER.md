# The remember guide (design)

Owner, 2026-10-21: "auto remember guide should be created from the past guides in a training validation test phase,
idk if that would be test or validation, you make that call." This is the call, and the plan. It makes **Still remembers**
on Learning stats real. Nothing here is built yet (the stats card is a placeholder: "The app doesn't bring questions back
yet").

## Training, validation, test

The words are machine learning's, and each already has a place in a guide's life:

| Phase | What it is here | Already measured as |
|---|---|---|
| **Training** | The week's guide: Learn it and Practice. She works with the notes, retries after feedback and may ask the helper for hints. | Try-agains round by round |
| **Validation** | Show what you know, in the same guide: questions she hasn't seen, the same ideas. It tells understanding from memorising while she can still be helped. | Practice against new questions |
| **Test** | **The remember guide.** Held out: made later, from past guides, scored once, never practised, no hints, no fix-up round. | Still remembers (this design) |

So the remember guide is the **test** phase, not validation. Validation is a check made while the idea is still being
learned and its result is used to correct course (the next round's feedback). A test is held out until after, and
only reports. The remember guide never goes back to her as "try again".

## What is in one

- **Fresh questions on old ideas, not the old questions.** For each source question the writer makes one like it (other
  numbers, names or places), from the question and the pages of its guide (`Guide.pages`, kept since #74). Re-asking the
  same question measures that she remembers the answer; a new one measures the idea. A map or table question stays
  the same kind of part.
- **From what she once got right.** A question is eligible when it ended right, on its first try or after a fix-up. If
  she misses it later, that is forgetting, not never having known it. (Questions she never got right are practice, not
  a test.)
- **At three delays**: about a day, a week and two weeks after the review that sent the question back right was sent
  (+1, +7, +14 days; a question is picked within a day, three days and five days of that). The stats bars are these
  three.
- **Short**: at most 6 questions, mixed across guides and subjects, oldest due first, one remember guide a week at
  most. About ten minutes. A guide with nothing due makes none.

## How it is made and delivered

1. **When**: not a timer ("no timers, events"). A remember guide is built the first time something asks after
   questions have come due: her Week loading (`GET /api/state`) or a grown-up planning. The server checks what is due
   for her, and if there is something and no remember guide is open, it queues the build, the way a draft is written.
2. **Who writes it**: the guide writer (`GuideWriter`), the same prompt and checks as any guide, with a different user
   turn: the source questions with their pages, and the instruction to write a test (no notes, no hints, one new
   question each, keys). Claude in prod.
3. **What it is**: an ordinary guide (`subject` of its mix, `source`: "Remember: from Fractions, Rain words") with
   one new field, `remember`: `[{"from": <guide id>, "question": <question id>, "delay": "day" | "week" | "fortnight",
   "dueFor": <the day it was due>}]` keyed by its own question ids. The app reads it as a **Remember** guide: its start
   page says so, the helper is off (no hints, no "Ask for help"), there is no fix-up round, and the spelling check and
   everything else work as in any guide.
4. **Review**: grown-ups mark it like any guide (Got it / Try again). The marks are the result; nothing else grades it.
   With "Approve guides before she sees them" on, it waits for approval like any guide.

## Stats

**Still remembers** = the share of remember questions marked Got it (on the first and only try), by delay: Next day,
1 week, 2 weeks, in the stats window, with the count behind each bar (a bar with fewer than three questions says "not
enough yet"). It reads "Sam still remembers about 8 in 10 of it two weeks later". Not a grade, never compared with other
children, and some forgetting is normal.

## Build order

1. The model: `remember` on a guide (guide contract, schema, app model) and the eligibility and due rules (pure, tested).
2. The writer's remember prompt, the build on demand, and the checks (every source question has one new question; no
   answer visible).
3. The app: the Remember start page, helper off, the Week showing it.
4. The stats: Still remembers from the marks; the placeholder goes.

Open: whether a question a grown-up marked "Got it" by hand after a long gap should count (it does here: the mark is the
result).
