# The harness case study, earlier wording (workers and attempts)

This is what the harness case study and Ask's notes said until 26 October 2026, kept so that a question about what
changed can still be answered. It is superseded: the current text is in the harness case study and its architecture
page. Where the two differ, the current text is right.

The earlier wording described the harness as it was built for workers: each piece of work was an attempt, with an
attempt fence and a sandbox claimed for it.

## The checks and the fence

The composite backend checked every file operation once: fence, path, mount and size. Engineering scope was listed as the composite backend and its
mounts, the attempt fence, sandboxes claimed from a warm pool, Cedar approvals with one pause per turn, recovery
middleware, per-call model routing on NeMo Switchyard, memory by scope, skills and knowledge, typed replies read from
logprobs, the Work board as files, the tuning loop, the agent registry and its builder, and serving through
agent-protocol.

## Sandboxes: one per attempt

- Egress: default deny, with ingress only from the harness's own servers.
- Quota: 8 pods; CPU 2 requested and 4 limit; memory 1 GiB requested and 4 GiB limit.
- One sandbox: 500m CPU, 512 MiB memory and 1 GiB disk, with a read-only root, no capabilities and no service-account
  token.
- Claims: one per attempt, from a warm pool of two, released after 3,600 seconds or swept.
- Commands: 120 seconds each, 32 KiB of output, 128 KiB per file.
- Lost replies: a command cut off mid-run was reported as unknown and never run twice.

## The mounts of a worker attempt

- `/` (the default): AgentSandbox, or StateBackend without one.
- `/inputs/`: StoreBackend, read-only.
- `/artifacts/`: StoreBackend.
- `/knowledge/`: VectorBackend.
- `/library/`: VectorBackend, read-only.
- `/memories/`: VectorBackend, or the plain store.
- `/board/`: BoardBackend, the work schema.
- `/skills/`: FilesystemBackend, read-only.

## The capability list

The builder's capabilities were ToolErrors, Memory, Context, Attempt, Mcp, Knowledge, Tuning, Typed, ToolRetries,
Planning, Members, Approvals, Options and Routing. Attempt was "the fence and the sandbox claim, for workers".

## The fleet as listed

- Nemotron 3 Nano Omni: 32,768 tokens of context; text, image and video; the default.
- Nemotron 3.5 Lightning: 65,536 tokens; fast turns.
- Nemotron 3 Super: 524,288 tokens; the plan route, with efforts low, medium and high.
- Qwen 3.8 27B: 131,072 tokens; text and video.

Ask's notes also said "Sandboxes come from a warm pool, one per attempt, fenced by default-deny egress" and listed
Qwen 3.8 27B among the four models.
