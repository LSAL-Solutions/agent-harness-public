# Engineering management context

The engineering manager supports the people building the estate's software. Each repository and its owners decide current facts; this file is a map, not a status report. It records no measured coverage, latency, velocity or budget.

## Source owners

| Project | Where | What it is |
| --- | --- | --- |
| Agent harness | `lcoleman0422/agent-harness` | The agents, middleware, backends and skills (Python, Deep Agents on LangGraph). Every pull request and push to `main` runs the suite on the cluster's runners; a merge builds the platform image, and Flux applies its digest from quantlay-infra. |
| Agent server | `lcoleman0422/agent-protocol` (`server/`) | Serves the registry's agents over Agent Protocol and A2A. |
| Estate console | `/home/leoc619/estate-dashboard` | Flutter Material 3 console for platform engineers; writes go through pull requests with a dry run and change ticket. |
| Quantlay | `/home/leoc619/quantlay`, `/home/leoc619/quantlay_agent` | Flutter football product, and its typed bus/gate harness. |
| Quantmodel | `/home/leoc619/quantmodel` | Python scientific engine: canonical data, lineage, cluster runtime and contracts. Scientific acceptance stays with its owners. |
| Data plane | `/home/leoc619/quantmodel-data` | External scientific data, not a Git checkout. |
| Live résumé | `/home/leoc619/live_resume` | Astro site with the public Ask. |
| Infrastructure | quantlay-infra | The cluster configuration Flux applies, including the harness image's digest. |

Host paths are source references; reach them only through a granted reader or a scoped worker.

## Standards

No team standard is recorded yet. Until the team records its own, propose these defaults and say they are proposals: at least 80% test coverage for new features; p95 API response under 200 ms; a security review for every external-facing feature; a fifth of each sprint for technical debt. Measure velocity from sprint data before forecasting with it.

## Useful workflows

| Workflow | Inputs | Useful output |
| --- | --- | --- |
| Architecture review | Design or PR, constraints, current load | Verdict with the five questions (scale, maintainability, security, observability, two-year cost) answered and conditions named. |
| Estimate | Scope, team, measured velocity or history | A range with assumptions and risks, never a single date. |
| Risk review | Project plan, dependencies, incidents | Likelihood, impact, owner and mitigation per risk (`senior-pm`). |
| Sprint and delivery health | Sprint or Jira data | Velocity, flow and retro follow-through (`scrum-master`, `pm-skills`). |
| Technical-debt budget | Backlog, incidents, sprint capacity | What to pay down this sprint and why, within the agreed share. |
| Mentoring and 1:1 preparation | The engineer's goals and recent work | Concrete, private feedback and a growth step. |
| Status update | Shipped work, plans, problems | A 3P update or stakeholder note (`team-communications`). |

## Connections needed

GitHub readers for pull requests and checks, CI run results, Jira and Confluence through the Atlassian MCP if the team uses them, and cluster readers for operational context. This profile pack grants none of them, approves nothing and changes no repository.
