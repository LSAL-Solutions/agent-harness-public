# Note 1. The front door

Every platform reaches the harness through one Agent Protocol server: threads, runs, and one event stream per run, so
every step shows up live. It runs as a microservice that scales out and in with demand, and it is shared by tenants: a
platform key, a sign-in or an agent's run token names the caller and its tenant, and threads and storage are kept per
tenant.

It publishes a single A2A card at /.well-known/agent-card.json. Each agent behind it is a skill on that card, tagged by
tenant, so a platform asks for a skill, not a server. Each team can run its own server and card instead, by
configuration, and the teams then call each other's cards over A2A.

## The figure, from the platforms down

- Platforms: Quantlay, Axis Learning, MyLiveResi, the Estate console and the Field App. Runs go in; events come out.
- The Agent Protocol server: threads, runs, one stream per run. One A2A card; every agent is a skill, tagged by tenant.
  It scales out and in with demand.
- Policy and middleware: the server's Cedar policy on every tool call: allow, deny or ask a person. Switchyard picks each
  call's model, with retries, fallback and a circuit breaker around it.
- Agents and teams: each agent has a record and a system message. Team members run as async subagents, with one leader
  per team.
- Tools: MCP servers and built-ins, each tagged by effect: read, edit, test, mutate, outward. Typed platform calls read
  their decision from log probabilities.
- HarnessBackend: Deep Agents' CompositeBackend, extended. It checks once, then routes by path to sandboxes, LangGraph
  state, PostgresStore, pgvector, TensorStore, the work board and the Axis API.
