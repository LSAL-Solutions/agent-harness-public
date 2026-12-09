# Results

Every stored answer, so a rubric change can be graded again without the model (`run.py --regrade FILE`).

- `first-corpus/`: P1's first measurement (2026-10-26/27), on the corpus written for the harness-build site on
  `development` (9 documents, 60 questions; that question set is in `development`'s history). Baseline, the library, the
  archive variants, the budget run and the notes-wording comparison (`notes-wording-ab.md`).
- `main/`: on the corpus written from the portfolio on `main` (20 documents, 77 questions, the set in `../questions.yaml`).
  `p1-wording-v1-run1` is the first run, before the profile documents were restructured; `p1-run1` and `p1-run2` are after;
  `baseline-run1` is the agent before P1 on the same questions. `p1-noarchive-*` are after the archive went (2026-10-29):
  19 documents, 68 questions, and the header that says the model may look further itself. A `.txt` is the run's own summary; where the rubric
  changed afterwards, the regraded summary follows it, and the `.json` is always the regraded one.
- `first-corpus/` keeps the verdicts it had when it was measured. Two things changed after: the history question
  `h-per-attempt` accepted the wrong answer "No" (see plans/023, "A grading error"), and several rubrics were widened.
  `first-corpus/notes-wording-ab.md` summarises the twenty runs in `first-corpus/notes-wording-ab/` (`ab-<variant>-<n>.json`,
  five of each variant, the 14 unanswerable questions only); `p1-notes-wording-b-run1/2` are separate full runs of
  variant B, which is why the table's B row is not their count.
