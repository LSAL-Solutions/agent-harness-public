# Case studies: each platform prototypes an enterprise pattern

Enterprise AI tends to stall between the demo and production, on the same questions: which tools and data an agent may
touch, how each customer's data stays apart, how a change is reviewed and shipped, and how anyone checks the output. Each
platform answers one of those questions in running code, deployed through GitOps on Leo's own cluster and built to move to
the cloud, so a reader can open it and check the answer instead of taking it on trust. The Field App runs in production on
That1painter's own infrastructure; Leo's cluster hosts it only during development.

## Governed agent platform: the harness

Policy checks every tool call and asks a person where the rules say so. Commands run in sandboxes with default-deny
egress and quotas. One protocol server serves every consumer, and traces feed a tuning loop.

## Simulation and forecasting platform: Quantlay

Data is canonical, with its lineage pinned by digest. Each game runs 8,192 simulated paths, calibrated once at the end.
Queries go through a read-only layer, and the agent can only turn registered knobs. Each weekly publish is digest-pinned
and attested. On the web and in an iOS app.

## Multi-tenant SaaS: Axis Learning

Postgres row-level security keeps each household's data apart. Sign-in is Auth0, with device pairing. Documents come
in as photos, a person reviews the generated content, and live events run over NATS JetStream. On the web and in an iOS
app.

## Evidence-gated generative content: MyLiveResi

Every claim is tied to evidence: a crawled page, a commit, an uploaded file, a timestamp. Nothing goes public until the
owner approves it. The agent answers only from approved claims, and no visitor data is stored.

## GitOps control plane: the Estate console

It compares the desired state in Git with what is actually running, and records who changed what. Every action shows
its effect in a dry run first, and every write path opens a pull request.

## Field-service operations platform: the Field App, for That1Painter, on client-owned infrastructure

A phone-first app for crews across five franchise locations: onboarding with tax forms, schedules, locations and
materials, and an AI-checked QA photo that logs time when it arrives. Its multi-agent workflows run on the same harness,
with inference on Lambda GPUs that cuts 25–35K tokens of context per call. Built with Claude Code.
