# Case studies: each platform prototypes an enterprise pattern

The platforms can earn revenue, but Leo built them to prove architecture. Each runs on his own cluster through GitOps
and is designed to extend into the cloud, so each is a working reference for an enterprise spec. The Field App is the
exception: his cluster hosts it only during development, and in production it runs on infrastructure the client owns.

## Governed agent platform: the harness

Policy on every tool call, with a person asked where the rules say so. Sandboxed execution with default-deny egress and
quotas. One protocol server for every consumer. Traces that feed a tuning loop.

## Simulation and forecasting platform: Quantlay

Canonical data with lineage pinned by digest. 8,192 simulated paths per game, calibrated once at the end. A read-only
query layer, and an agent that can only turn registered knobs. Weekly publishes that are digest-pinned and attested. On
the web and in an iOS app.

## Multi-tenant SaaS: Axis Learning

Row-level security per household in Postgres. Auth0 sign-in with device pairing. Documents ingested from photos,
generated content reviewed by a person, and live events over NATS JetStream. On the web and in an iOS app.

## Evidence-gated generative content: MyLiveResi

Every claim tied to evidence: a crawled page, a commit, an uploaded file, a timestamp. Nothing public until the owner
approves. An agent that answers only from approved claims, and no visitor data stored.

## GitOps control plane: the Estate console

Desired state from Git against what is actually running, with a record of who changed what. Every action shows its effect
in a dry run first, and every write path opens a pull request.

## Field-service operations platform: the Field App, for That1Painter, on client-owned infrastructure

A phone-first app for crews across five franchise locations: onboarding with tax forms, schedules, locations and
materials, and an AI-checked QA photo that logs time when it arrives. Multi-agent workflows on the same harness, with
inference on Lambda GPUs that cuts 25–35K tokens of context per call. Built with Claude Code.
