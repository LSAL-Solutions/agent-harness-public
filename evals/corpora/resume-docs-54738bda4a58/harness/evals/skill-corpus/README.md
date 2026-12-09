# The skill corpus's online evaluators

These evaluators score the skill-corpus loop itself: whether each general-planner run wrote and uploaded its corpus
the way the harness intends. They show whether a harness fix worked: evaluate, fix, evaluate again. They live in
LangSmith as online code evaluators on the `agent_harness` project. They score each general-planner root run when it
ends, reading its tool calls and what the harness's guards answered.

| Evaluator | Wrong | Right |
|---|---|---|
| `corpus_json` | a `dataset.json` under `/skill-evals/` written with `write_file`/`edit_file`; `skill_eval_examples` arguments that didn't fit; an upload refused as not JSON | a skill's examples written by `skill_eval_examples`; a dataset uploaded |
| `corpus_evaluators` | an evaluator file without a top-level `perform_eval(run, example)`; a code evaluator refused; an experiment with `evaluator_problems` | a file that keeps the contract; a code evaluator created or updated; an experiment scored cleanly |
| `corpus_agents` | `skill_eval_examples` or an upload refused for an agent that doesn't load its library | examples written, and datasets uploaded, past that check |

A run that did none of these gets no score. Each evaluator's comment lists what went wrong.

**Baseline.** These are the runs that wrote the first ten corpora, before agent-harness #94, scored by hand and posted
as feedback under the same keys:

| Run | `corpus_json` | `corpus_evaluators` |
|---|---|---|
| 2026-10-10 07:17 | 0.0 (1 hand-written dataset) | 0.0 (`skill_used` instead of `perform_eval`) |
| 2026-10-10 08:57 | 0.0 (9 hand-written datasets) | 0.0 (the same, 9 times) |

`corpus_agents` has no baseline: its signal is the guard #94 adds. An audit by hand found that 8 of the 10 libraries'
examples named an agent that doesn't load the library.

## Attach or update

```bash
for n in corpus_json corpus_evaluators corpus_agents; do
  langsmith evaluator upload evals/skill-corpus/$n.py --name $n --function perform_eval \
    --project agent_harness --trace-filter 'eq(name, "general-planner")' --replace --yes
done
```

The CLI sets only the rule's trace filter, so the rule could score every run inside a planner trace. Set its run
filter to `and(eq(is_root, true), eq(name, "general-planner"))` through `PATCH /api/v1/runs/rules/<rule id>`. Send
the rule's other fields back unchanged, without `code_evaluators`.

Each evaluator is one self-contained file using only the standard library, because LangSmith runs a single file. The
three share their parsing code by copy. `tests/test_skill_corpus_online_evals.py` checks them.
