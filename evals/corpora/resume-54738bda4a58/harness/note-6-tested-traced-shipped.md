# Note 6. Tested, traced, shipped

Nothing reaches the cluster by hand. Tests gate the build, traces feed a tuning loop and fine-tuning, and Flux applies
what Git says.

- Unit tests: every mount's policy holds through the composite.
- Contract tests: every response validates against openapi.json.
- Traces: every run's are kept. A tuning loop turns failures into issues, and an agent drafts each fix as a pull request
  with a regression test. A person reviews it; the loop never merges.
- Fine-tuning: NeMo Gym runs LoRA fine-tuning in a night window on one of the DGX Sparks, from curated, versioned sets in
  the data lake, with held-out evals. Traces join the sets as they reach the lake; until then, public stand-ins. Adapters
  go back to the lake.
- Rollout: CI builds the image, promotion commits its digest, and Flux applies it. Replicas are replaced one at a time,
  each with 35 seconds to finish.
- End to end: an approval asked and answered through the SDK, on live traffic.
