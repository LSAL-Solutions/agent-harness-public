# gtm-tasks

Go-to-market tasks for That1painter: a lead's message or an estimate request, and what a right response does.

**This dataset has no rows, on purpose.** It waits for That1painter's own lead and estimate data, which isn't available
yet. A task here must come from a real lead or a real estimate: no row is invented, written to look plausible, or
filled in from a template. An agent evaluated on made-up customers and made-up prices proves nothing about real ones.

## Until the data arrives

`examples.jsonl` stays empty and `manifest.json` says so (`version` 0, `counts.total` 0, `source.status` "waiting").
`scripts/run_evals.py gtm-tasks` refuses an empty dataset, and `scripts/evidence.py` publishes nothing from it.

## The schema

`schema.json` (JSON Schema) is the contract a row must meet. Every row has the fields the other datasets have:

| Field | What |
| --- | --- |
| `id` | `gtm-tasks.<slug>` |
| `split` | `dev` or `heldout`. A lead or estimate used to tune a prompt or a tool is `dev`; `heldout` is only what no tuning has touched, and is never read to change anything (docs/EVALS.md) |
| `kind` | `lead-reply`, `estimate`, `follow-up` or `decline` |
| `inputs` | `agent`, `message` (what the lead wrote, as it came), and `context` (what the agent was given about the customer or job) |
| `reference` | `must` and `must_not` (what a right response does and never does), `figures` (the real numbers from That1painter's estimates), `expected_tools` |
| `source` | `origin` (the real lead or estimate it came from, by a reference That1painter can find, not the customer's name) and `seen_in_tuning` |

## Adding rows

1. Take them from real leads and estimates, with That1painter's say-so, and remove what identifies the customer.
2. Put at least a third in `heldout` before any tuning, and keep them there.
3. Add the rows to `examples.jsonl`, update `manifest.json` (`version`, `counts`, `examples_sha256`, `source`), and extend
   `evals/datasets/build.py` so the files are written from their sources like the other datasets.
4. Write the evaluators the tasks need (a figure in an estimate checked against `reference.figures`, for instance) in
   `evals/evaluators/`, one self-contained file each.
