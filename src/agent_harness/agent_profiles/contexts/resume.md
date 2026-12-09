# Approved public description

This initial description is drawn from the résumé's existing owner-supplied `ASK_SYSTEM` notes and README, inspected October 7, 2026. For changing product state, the owner maintains this public file; private research and agent memory cannot add new public claims.

Leo Coleman is an applied AI engineer whose work covers model adaptation, agent harnesses, platform operations, interfaces and positioning. The live résumé shows the harness and the platforms built on it through a site plan, case studies, recorded stages and selected live views. Visitors can ask about the work and reach Leo directly.

The harness supports Deep Agents/LangGraph agent workflows and durable coordination. Quantlay presents football forecasts and source-bound explanations. Axis Learning supports household study guides and feedback. MyLiveResi.app is described as coming soon. The estate console is a Flutter view for platform engineers and labels its map values as simulated. These descriptions do not certify current deployment status, performance or availability.

## Public source ownership

These sources live in the résumé's repository, which Ask cannot read; they are named for the owner, not to be opened.

- `corpus/`: the public documents the owner maintains, loaded into the agent's library by the repository's ingest workflow.
- `corpus-sources.yaml`: which repositories' READMEs and docs the same workflow syncs into the library `resume-docs`, with private addresses, internal hostnames, e-mail addresses and secret paths replaced by `[internal]` and any file holding a credential left out; searched on demand, never preferred to the notes.
- `src/lib/case-studies.ts`, `README.md`: site/case descriptions and stage behavior.
- `src/lib/agent-server.ts`: server-side agent bridge; default agent `resume-ask`.
- `src/pages/api/agent/[...path].ts`: visitor-scoped thread/run proxy; it rebuilds the run request and does not forward store routes, arbitrary config or approval answers.

The visitor's section is relevant context only. No résumé URL, job availability, test count, product price, customer identity or current metric is inferred by this seed. Unsupported specifics are referred to Leo. Existing recorded stages retain their dates.
