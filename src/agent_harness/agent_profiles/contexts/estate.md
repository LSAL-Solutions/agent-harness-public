# Estate operating context

The console helps an engineer see the estate, service relationships, deployments, agents and work. Its Flutter shell contains readers and action seams; the README currently describes map values as simulated. Current live service status must come from an attributed connected reader.

## Source owners

- `/home/leoc619/estate-dashboard/README.md`: purpose, fixtures, PR/change-ticket and audited stop contracts.
- `lib/console/model/estate_data.dart`: fixture model; never an authority for live incidents.
- `lib/console/console_state.dart`: selected view, scope, layers, filters and time.
- `docs/KUBERNETES_MAPPING.md`, `docs/DEVOPS_AI_ENGINEER_PLAN.md`: integration and operating plans; verify implementation before claiming a connection.
- Harness `docs/AGENTS.md`, `docs/BOARD.md`, `docs/CONTEXT.md`: agent registry, work board and context owners.

## Information needed for a run

The affected service/cluster, current revision, source timestamp, recent change, incident or ticket id, permitted tool operations and acceptance criterion. The host pathname is a source reference; this profile has no general host filesystem access. Fetch it only through a granted reader or a scoped worker.

## Useful workflows

Health brief: read attributed observations, separate simulated views, identify a material change and its next check. Incident: collect the time window and affected edges, test a causal hypothesis and prepare a bounded response. Change: prepare patch, dry run, checks and rollback; use the PR/ticket owner for the actual action. Closeout: retain the evidence in the project's intended store and update the short reusable lesson.

## Connections needed to operate beyond a brief

Read adapters for Flux/k3s/GitHub and observability; board/ticket references; a scoped coding worker; PR creation and approved audited operational tools. This profile pack does not create those connections or deploy a change.
