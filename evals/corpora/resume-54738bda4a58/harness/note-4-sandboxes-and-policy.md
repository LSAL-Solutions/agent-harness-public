# Note 4. Sandboxes and policy

Agents run code and call tools on a real cluster. These are the guarantees that make that safe, and how each one is
enforced.

- Nothing leaves without permission: default-deny egress, a scoped Role and a quota. Only the harness's own servers reach
  a sandbox.
- Runaway work stops: CPU, memory and disk caps in the template, and 32 KiB of output per command. A sandbox over a cap is
  stopped, never grown.
- A retry never runs twice: each command is recorded against its tool call. A command cut off mid-run is reported on the
  retry, never repeated.
- Policy decides every run and tool call: the Agent Protocol server evaluates a Cedar policy, kept in the infra repo, on
  every run and tool call; a tool call is judged by tool, arguments, effect and egress. It allows by default: a forbid
  rule denies (the model is told which rule), and a rule tagged ask pauses. Anonymous callers can't run an agent.
- A person decides where policy says so: an ask pauses the run once per turn. A person approves, edits, rejects or answers
  it, and the policy also decides who may answer.
- Changes are approved once: a mutating tool runs only inside a change a person approved, for up to eight hours.
- Failures retry, skip or go back to the model: read-only tools retry twice and mutating ones never. A model endpoint
  that fails three times is skipped for five minutes, and a tool's error goes back to the model.
