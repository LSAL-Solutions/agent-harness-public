## Docs synced for Ask (`resume-docs`)

150 documents from 7 repositories; 129 left out by corpus-sources.yaml, 0 left out by the safety pass, 277 redactions to `[internal]`.

| Project | Repository | Commit | Kept (of those matched) | Excluded (rule) | Excluded (safety) | Redactions |
|---|---|---|---|---|---|---|
| agent-protocol | LSAL-Solutions/agent-protocol | `fe1b997` | 6 of 6 | 0 | 0 | 4 email, 4 internal-host |
| axis | LSAL-Solutions/axis-study | `02cfe5e` | 12 of 13 | 1 | 0 | 4 email, 5 internal-host, 3 openbao-path, 2 private-ip |
| estate | LSAL-Solutions/estate-dashboard | `ce0dbed` | 4 of 5 | 1 | 0 | 16 private-ip |
| harness | LSAL-Solutions/agent-harness | `4d57c91` | 25 of 133 | 108 | 0 | 3 email, 13 home-dir, 9 internal-host, 1 openbao-path |
| live-resume | LSAL-Solutions/live-resume | `e20d561` | 5 of 5 | 0 | 0 | 3 internal-host, 7 openbao-path |
| quantlay | LSAL-Solutions/quantlay | `e36c885` | 76 of 90 | 14 | 0 | 47 home-dir, 22 internal-host, 23 private-ip |
| quantlay-infra | LSAL-Solutions/quantlay-infra | `1483410` | 22 of 27 | 5 | 0 | 1 home-dir, 44 internal-host, 40 openbao-path, 26 private-ip |

### Left out by the safety pass (something credential-like; the value is never printed)

- none

### Left out by corpus-sources.yaml

- `axis/ios/Runner/Assets.xcassets/LaunchImage.imageset/README.md`: Xcode/Flutter project boilerplate
- `estate/web/fonts/fallback/README.md`: vendored font files' notes
- `harness/docs/Quantlay GTM Agent Team.md`: Quantlay's go-to-market and campaign plan for a marketing agent team: campaign material, not harness documentation
- `harness/docs/SPARK2_INCIDENT_20261003.md`: incident write-up
- `harness/docs/THIRD_PARTY_NOTICES.md`: third-party licence notices
- `harness/docs/campaigns/quantlay-first-awareness/README.md`: campaign drafts
- `harness/docs/campaigns/quantlay-first-awareness/campaign-pack.md`: campaign drafts
- `harness/docs/campaigns/quantlay-first-awareness/draft-assets.md`: campaign drafts
- `harness/docs/campaigns/quantlay-first-awareness/evaluation-guide.md`: campaign drafts
- `harness/docs/campaigns/quantlay-first-awareness/skill-use-notes.md`: campaign drafts
- `harness/docs/plans/0000-job-requirements.md`: private planning (owner 2026-12-08): the job-requirements plan names target roles, salary bands and gaps; the tuning, model-eval and Axis plans are work plans, not documentation
- `harness/docs/plans/0001-harness-tuning-evidence.md`: private planning (owner 2026-12-08): the job-requirements plan names target roles, salary bands and gaps; the tuning, model-eval and Axis plans are work plans, not documentation
- `harness/docs/plans/0002-model-evals.md`: private planning (owner 2026-12-08): the job-requirements plan names target roles, salary bands and gaps; the tuning, model-eval and Axis plans are work plans, not documentation
- `harness/docs/plans/0003-axis-fine-tune-evidence.md`: private planning (owner 2026-12-08): the job-requirements plan names target roles, salary bands and gaps; the tuning, model-eval and Axis plans are work plans, not documentation
- `harness/docs/plans/README.md`: private planning (owner 2026-12-08): the job-requirements plan names target roles, salary bands and gaps; the tuning, model-eval and Axis plans are work plans, not documentation
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/client-python/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/server/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/streaming/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/streaming/js/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/agent-protocol/streaming/py/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/axis/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/axis/backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/axis/site/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/estate/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/deploy/platform/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/docs/plans/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/evals/datasets/gtm-tasks/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/evals/skill-corpus/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/harness/src/agent_harness/workflows/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/live-resume/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/live-resume/evals/ask-p1/results/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/apps/nflverse-inputs/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/apps/quantlay-backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/apps/quantlay-pipeline/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/apps/tensorlens/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/apps/tensorlens/components/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/k3s-ha/firewall/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/k3s-ha/wifi-watchdog/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/agent-sandbox/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/axis-learning/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/datalake/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/estate-visitor/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/gateway/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/langfuse/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/linkerd/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/llm/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/longhorn/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/ml/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/nats/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/nemo-gym/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/nmstate/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay-infra/platform/shared-services/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/assets/brand/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/docs/demo/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/docs/report_templates_v1/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/renderer/conversation-ui/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-2026-12-08/quantlay/renderer/tool-ui/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/client-python/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/server/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/streaming/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/streaming/js/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/agent-protocol/streaming/py/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/axis/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/axis/backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/axis/site/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/estate/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/harness/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/harness/deploy/platform/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/harness/evals/datasets/gtm-tasks/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/harness/evals/skill-corpus/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/harness/src/agent_harness/workflows/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/live-resume/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/live-resume/evals/ask-p1/results/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/apps/nflverse-inputs/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/apps/quantlay-backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/apps/quantlay-pipeline/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/apps/tensorlens/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/apps/tensorlens/components/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/k3s-ha/firewall/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/k3s-ha/wifi-watchdog/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/agent-sandbox/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/axis-learning/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/datalake/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/estate-visitor/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/gateway/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/langfuse/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/linkerd/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/llm/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/longhorn/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/ml/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/nats/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/nemo-gym/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/nmstate/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay-infra/platform/shared-services/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/assets/brand/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/backend/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/docs/demo/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/docs/report_templates_v1/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/renderer/conversation-ui/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/evals/corpora/resume-docs-64d1fed3bfc8/quantlay/renderer/tool-ui/README.md`: eval corpus snapshots: frozen copies of this corpus (duplicates, and files the live sources exclude)
- `harness/src/agent_harness/skills/marketing/prompt-engineer-toolkit/README.md`: vendored skills (imported content, not this project's documentation)
- `harness/src/agent_harness/skills/pytorch/triaging-issues/README.md`: vendored skills (imported content, not this project's documentation)
- `quantlay/archive/2026-09-29-translation-port/README.md`: archived app code that the design superseded (its README is the move manifest)
- `quantlay/docs/evidence/adaptation/observed-log.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/adaptation/performance-budget.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/adaptation/performance-findings.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/chat-restoration.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/featured-header-fit.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/game-fan-2026-09-21/README.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/site-mechanics-coverage.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/team-identity-coverage.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/typography-coverage.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/evidence/week-results-2026-09-21/README.md`: verification receipts: screenshot lists, hashes and audit logs from test runs, not product documentation
- `quantlay/docs/treatments/Home — mobile 390-html/README.md`: exported design-mockup boilerplate
- `quantlay/ios/Runner/Assets.xcassets/LaunchImage.imageset/README.md`: Xcode/Flutter project boilerplate
- `quantlay/quarantine/README.md`: stale code held for deletion (its README is the audit manifest)
- `quantlay-infra/ci/fixtures/lsal-transfer/README.md`: test fixtures
- `quantlay-infra/k3s-ha/netplan/README.md`: superseded by platform/nmstate (it says so itself)
- `quantlay-infra/k3s-ha/spark2-no-workloads/README.md`: superseded the day it was last edited and written around a node reset
- `quantlay-infra/reference/nemoclaw-workflows/README.md`: reference copies of another repository's workflows, marked not active

### Most redacted documents

- `quantlay/docs/handoffs/production-publishing.md`: 50
- `quantlay-infra/platform/llm/README.md`: 22
- `quantlay/docs/backend/session-service.md`: 18
- `quantlay-infra/platform/axis-learning/README.md`: 15
- `estate/docs/KUBERNETES_MAPPING.md`: 15
- `quantlay-infra/platform/datalake/README.md`: 12
- `quantlay-infra/platform/langfuse/README.md`: 11
- `harness/docs/AGENT_MEMORY_AND_SKILLS.md`: 11
