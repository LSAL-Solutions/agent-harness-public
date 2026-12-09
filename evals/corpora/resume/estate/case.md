# Estate console: operations case study

The estate, drawn as motion. The estate console is the platform engineer's view of the estate: services, fleets, SLOs,
deploys, agents and policies on one map. It reads from your tools (Flux, k3s and GitHub) and writes only through pull
requests. It is a Flutter web app on Material 3, and the values on its maps are simulated. Scope: Flutter web, Material
3, k3s, Flux and pull requests only.

## The product experience

- Find: the map, with layers, a lens and filters; search by name, ID or IP; and the service with its sheet.
- Change: deploy a service by choosing where, what, reach, isolation and why. See a dry run in words, or every file of the
  pull request. Then the pull request goes through Open pull request, Awaiting merge, Reconciling, Rolling out and Ready.
- Since you left: what changed, in order; what needs you; and the permalink that carries it all.

## How writes are made safe

Every write path creates a change and opens the tray with "PR #N opened". Every change shows a dry run and needs a change
ticket. Stops and alert handling are immediate and audited. Leo's changes are pull requests that Flux applies.

## The live visitor view

A visitor sees the real console on the real cluster, three DGX Sparks read every ten seconds. It shows states and counts
in the namespaces Leo allows, and never logs, secrets or this site's own namespace. Nothing in the visitor view can
change anything.

- Readers: Kubernetes, Prometheus, Flux and the tunnels, read every ten seconds.
- Visitor: get and list in allowed namespaces only, on a ten-minute token the site signs.
- Writes: none in the visitor view.

The capture is from 6 October 2026.

## The case

User need: one place to see the whole estate and change it safely.

Engineering scope: the console shell (state, header, rails, maps drawn as painters, panels, overlays and footer), the
estate fixtures, the Kubernetes mapping and the live-reader seam; Deploy a service, with its dry run and the pull
request followed to Ready; Delivery; the Work destination; and the DevOps engineer on the harness.

Proof to attach: the live visitor view, the Kubernetes mapping document and the harness port map.

Built on the harness: the AI DevOps engineer runs on the harness with StateBlock's mechanisms ported light. They are who
may do what, a person's approval before a change, a write settled by a later observation, recovery after a crash, and a
typed catalog of runbooks.
