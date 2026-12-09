# Platform image

This folder builds the harness platform image (`Dockerfile`): `agent_harness` and the libraries its agents run
on. It has no server of its own. agent-protocol's server image is built on it and serves the harness's agents
(`APS_AGENT_SOURCE=agent_harness.agents.serving:source`), and the work board's schema job runs
`python -m agent_harness.backend.board setup` in it.

The cluster manifests live in quantlay-infra `platform/agent-harness`. Flux applies them. On every merge to
`main`, `.github/workflows/platform.yml`:

1. runs the suite;
2. builds this image;
3. commits its digest there with `ci/promote.py`.

Nothing is built, pushed or applied by hand.
