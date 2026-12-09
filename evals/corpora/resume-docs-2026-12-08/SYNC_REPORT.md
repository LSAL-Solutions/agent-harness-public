## Docs synced for Ask (`resume-docs`)

153 documents from 7 repositories; 31 left out by corpus-sources.yaml, 0 left out by the safety pass, 262 redactions to `[internal]`.

| Project | Repository | Commit | Kept (of those matched) | Excluded (rule) | Excluded (safety) | Redactions |
|---|---|---|---|---|---|---|
| agent-protocol | LSAL-Solutions/agent-protocol | `8f7dcd9` | 6 of 6 | 0 | 0 | 4 email, 4 internal-host |
| axis | LSAL-Solutions/axis-study | `02cfe5e` | 12 of 13 | 1 | 0 | 4 email, 5 internal-host, 3 openbao-path, 2 private-ip |
| estate | LSAL-Solutions/estate-dashboard | `ce0dbed` | 4 of 5 | 1 | 0 | 16 private-ip |
| harness | LSAL-Solutions/agent-harness | `e284d11` | 28 of 38 | 10 | 0 | 3 email, 12 home-dir, 4 internal-host |
| live-resume | LSAL-Solutions/live-resume | `154e5db` | 5 of 5 | 0 | 0 | 2 internal-host, 4 openbao-path |
| quantlay | LSAL-Solutions/quantlay | `e36c885` | 76 of 90 | 14 | 0 | 47 home-dir, 22 internal-host, 23 private-ip |
| quantlay-infra | LSAL-Solutions/quantlay-infra | `8dd8dcd` | 22 of 27 | 5 | 0 | 1 home-dir, 41 internal-host, 40 openbao-path, 25 private-ip |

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
- `quantlay-infra/platform/llm/README.md`: 20
- `quantlay/docs/backend/session-service.md`: 18
- `quantlay-infra/platform/axis-learning/README.md`: 15
- `estate/docs/KUBERNETES_MAPPING.md`: 15
- `quantlay-infra/platform/datalake/README.md`: 12
- `harness/docs/AGENT_MEMORY_AND_SKILLS.md`: 11
- `quantlay-infra/platform/gateway/README.md`: 10
