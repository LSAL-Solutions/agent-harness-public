# Note 7. Decisions and trade-offs

Five choices shape the harness. Each costs something, and each has a way Leo pays for it.

## One Agent Protocol server for every platform

Why: threads, runs and streams work the same everywhere, and a new platform starts with all of it. What it costs: every
run passes through it, so it has to keep up with the busiest platform. How it is handled: it runs as a microservice that
scales out and in with demand. Rollouts replace one replica at a time, each with 35 seconds to finish, and a command cut
off mid-run is reported, never repeated.

## Extend Deep Agents, don't wrap it

Why: each rule lives in a subclass of the SDK's own class, so it plugs in where the SDK expects it and infra can own it.
What it costs: the harness follows Deep Agents' and LangChain's contracts as they change. How it is handled: the SDK
versions are pinned, every custom backend keeps the same contract, and unit tests prove every mount's policy through
the composite.

## Policy on every tool call

Why: agents take actions, and written rules decide which ones they may take. What it costs: a check on every call, and
pauses when a person must answer. How it is handled: tools carry their effect, so read-only calls pass and retry freely;
interrupt_on asks only where the rules say.

## Stop sandboxes, never grow them

Why: one runaway attempt can't take the cluster. What it costs: some attempts fail at the cap. How it is handled:
sandboxes come from a warm pool, and the error goes back to the model to try differently.

## Read decisions from log probabilities

Why: a decision is a pick from known options, so there is no text to generate. One token's log probabilities give the
answer and how sure the model is, with nothing to parse. What it costs: it needs a server that returns log
probabilities, as vLLM does, and its confidence floors are calibrated for each question. How it is handled: below the
floors nothing is committed: a platform call returns empty with its reading attached. A tool chosen this way still
passes the policy.