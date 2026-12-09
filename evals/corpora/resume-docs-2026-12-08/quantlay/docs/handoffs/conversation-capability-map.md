# Conversation controls · capability map · Version 1

Audit of the conversation surfaces as found on 19 September 2026, before and
after the "familiar conversation controls" work. Paths are real; statuses are
**working** / **partial** / **missing** as established from code and the test
renders under `docs/evidence/conversation/`.

There is no React conversation surface in this application. assistant-ui's
patterns are implemented through the existing Flutter widgets, state and
services. The only React in the tree is the copied Tool UI OptionList /
DataTable / ApprovalCard bridge used by What-if data proposals.

> The shared dock treatment now supersedes the entry and sheet layout descriptions below. See [chat-dock.md](chat-dock.md) for the current presentation and controller ownership. Result admission and storage boundaries below are unchanged.

## Entry points

| Entry | Where | Status |
| --- | --- | --- |
| What-if page | `lib/page.dart:372` (destination 2) → `WhatIfPage(controller: whatIf)`; also opened from the game page (`explorer_page.dart:913`, `:1228`) | working |
| Chat (game page) | `GameToolsBar` Chat tool → `_ExplorerPageState.showAnalyst()` (`explorer_page.dart:697`) → `GameChatSheet` + `AnalystPanel`; compact widths use `CompactGameActions` Chat | working |
| Ask about a player | `analyst.selectPlayerEvidence(...)` then `showAnalyst()` (`explorer_page.dart:1067`) | working |
| Ask about a matchup / attack | `analyst.selectMatchup` (`:1115`), `analyst.selectAttack` (`:1128`) | working |
| Ask about a Build | `analyst.selectBuild(b)` then `showAnalyst()` (`:287`); the Build sheet is its own surface (`lib/features/builds/build_sheet.dart`) | working (landing concurrently by another session) |
| Ask about a result | Game page: `OutcomeDistribution(onAsk:)` → `_ExplorerPageState.askAboutResult()` puts the question the guide understands for the result in view into the draft and opens the chat; What-if: `ResultResponse` "Ask about this result" → `WhatIfController.askAboutResult(id)` puts a reference to the result into the composer and brings it forward. Nothing runs until sent | working (added) |

One conversation state per game page: `WorkspaceAnalyst` (`lib/features/workspace/analyst_controller.dart`), created by the explorer page and shared by the sheet and every "Ask about" entry. What-if has its own `WhatIfController`; the two are different conversations by design (game analysis vs. conditioned views), not a duplicated store.

## Conversation state

| Capability | Where | Status |
| --- | --- | --- |
| Thread / message identity | Game chat: `WorkspaceAnswer.id` (int) per turn, request + answer in one record; `resultId` per result. What-if: `ViewTurn.id`, `ViewResultRef.id` | working |
| Streaming transport | none — answers are resolved locally and arrive whole (`resolveSavedQuestion` → `materialize`) | missing (no backend); the UI shows a live-region status while resolving |
| Stop response | `WorkspaceAnalyst.stop()` (ticket invalidation, "Stopped. Your last result is still available."); `WhatIfController.stop()` ("Stopped opening the saved result…") | working, honest to what runs |
| Editing a question | `WorkspaceAnalyst.edit / cancelEdit`; a submission creates a new turn with `revisionOf`; the original keeps its result | working (added) |
| Alternatives / branches | `regenerate(a)` narrates the pinned scope again as a new turn with `regeneratedFrom`; no branch picker because the guide is deterministic and there is only ever one live alternative | partial (no picker by design) |
| History | `thread` = current conversation for the current game; `newConversation()` starts a fresh scope keeping the draft; `showWorkspaceHistory` lists this visit's turns and pins, and states retention (`retention-status`). Display history stays in the UI store, which is what the adapter requires; durable records belong to the native owner and are reached by reference through the StateBlock virtual backend | partial: display-only until a transport is accepted |
| Drafts | `analyst.draft` survives sheet close/reopen and the edit state; What-if `composer` survives navigation; a reply never overwrites a newer draft (test) | working |
| Persistence | What-if named views: `LocalConditionedViewStore` (`quantlay.conditionedViews.v2`); Builds: `quantlay.research-builds.v1.<owner>`; conversation turns: none written by this application — see the virtual backend below | partial |
| Error handling | scoped strings with recovery: `analyst.error` + Retry; What-if `error` / `notice` / `storageError` / per-result `resultErrors` + "Retry saved result" | working |

## Tool execution

| Capability | Where | Status |
| --- | --- | --- |
| Where calls execute | Locally, against the saved population and recorded facts: `WorkspaceAnalyst.materialize`, `WhatIfController.openSaved/_resolve` (one `ExplorerController` per result), `ResearchBuildController.mutate/evaluate/compare` | working |
| Typed schemas | `AnswerSelection(kind, resultRef)` with a closed vocabulary; `ViewCondition`/`MarketDefinition` (threshold, side, comparator, period, settlement); `BuildMutation` (operation, expectedRevision, idempotencyKey) | working |
| Result references | `WorkspaceAnswer.resultId`, `ViewResultRef` with publication identity (digest / world / population / generation), `BuildEvaluation(buildId, revision)` | working |
| Progress events | booleans (`loading`, `pendingResults`, `evaluating`); no staged events | partial |
| Cancellation | ticket invalidation for answers and result opening; Build evaluation has no cancel | partial |
| Retry / idempotency | `retry()` re-submits the last request; Build mutations keyed by `idempotencyKey` with `expectedRevision` conflicts (`BuildConflict`); `undo(receipt)` | working |

## Data authority

`ExplorerBundle.snapshotKey` (game + forecast digest), `member` (world / population refs, generation, source SHA-256), `MarketPopulation` (N, `probabilityLaw` exact uniform over retained paths, references with their own availability), `WorkspaceFacts` (source digest, roster as-of, observation window), `BuildSnapshot.key` and Build revision. Every turn pins these at answer time (`WorkspaceAnswer.scopeLabel`); a later page change never rewrites them (`canApply` marks a turn as a saved answer of another context).

## Account behaviour

| Capability | Where | Status |
| --- | --- | --- |
| Guest capabilities | Everything above works signed out; Builds are keyed to `owner = 'guest'` until sign-in (`bindOwner`) | working |
| Sign-in return | `AccountIntent` with `holdsDraft` and `onReturn`; the flow says the draft stays on the device | working |
| Ownership checks | `ResearchBuildTools.validate()` (owner and revision) before any Build operation | working |
| Account-synced history | none; local drafts and history are never presented as synced | working as stated |

## Input capabilities

| Capability | Where | Status |
| --- | --- | --- |
| Files | What-if "Bring your own data": CSV / flat JSON parsed locally (512 KB, 2,000 rows, 40 columns), previewed, mapped as a proposal; never uploaded | partial (no upload, no retention) |
| Media, voice | none | missing — no decorative controls are shown |
| Feedback storage | none | missing — no rating controls are shown |
| Export | What-if "Prepare run request" copies a `QuantlayConditionedRunProposalV1`; answers, What-if turns and result summaries copy as plain text (added) | partial |

## Layout and performance

| Capability | Where | Status |
| --- | --- | --- |
| Sheet width / height | `GameChatSheet`: 720 max, half or full height, keyboard → full, minimum reading room at large text, compact → focused full screen | working |
| Dock / composer collisions | the sheet replaces the floating toolbar (bar leaves by the foot); What-if composer sits in the page scroller and is revealed on keyboard metrics | working |
| Reading column | What-if 740; chat sheet 720 | working |
| Stable scrolling | follow when near the end, `Latest` button when not, reveal only on explicit recall (`AnalystPanelState`) | working |
| Stream rebuilds | whole transcript is one `Column` in a `SingleChildScrollView`; acceptable at current thread lengths, no per-token work exists | partial |
| Chart paint | `HighlightChart` per answer, `TrajectoryView` per What-if result (own controller); results mount after the saved publication resolves | working |

## The StateBlock virtual backend

Conversation records are not this application's to store. The boundary for them is `stateblock.virtual-backend.v1` from the StateBlock Deep Agents adapter (`[internal]/stateblock_deepagents`), ported to Dart in `lib/platform/stateblock_view.dart` with the adapter's own field names, limits and refusal codes so a transport written against the owner envelopes needs no translation here.

What that boundary is, exactly:

- **Read-only and metadata-first.** Two operations: `describe_manifest` returns one explicit `.refs.json` reference manifest; `list_metadata` returns one bounded, cursor-paged directory listing. `write`, `edit`, `delete`, `upload`, `download`, body search and every async form refuse with `VIEW_OPERATION_NOT_ADMITTED`. A manifest carries references, never the underlying body or a credential.
- **Routed and disjoint.** A config maps path prefixes to registered views (1–16 disjoint routes, page limit ≤ 128, metadata ≤ 64 KiB). Routing strips the prefix, so the owner receives a backend-relative path with its exact view. An unknown route resolves to a deny-all default.
- **Authorized per call.** Every lookup carries a `ViewRequestScope` (tenant, principal, workspace, authentication, optional delegation) that the authenticated transport verifies outside the JSON; the owner reauthorizes before the lookup, and the returned scope, view, path, pattern and cursor are checked on the way back (`VIEW_OWNER_BINDING_MISMATCH`). Shape validation grants no authority.

**No transport is accepted in this build.** The adapter is explicit that native integration is not accepted, that these envelopes are proposed rather than installed RPCs, and that no URL or credential may be guessed. So `WorkspaceAnalyst.views` is null, `viewsAdmitted` is false, every route is deny-all, and the history surface says plainly that the conversation is held for this visit only and that nothing is written or read back. An application that has an accepted transport passes a `StateBlockViewRouter`; a turn the owner has registered then carries a `viewPath`, and `manifestFor` reads its manifest by reference.

An earlier pass in this session wrote conversation turns — bodies and all — to a `quantlay.chat.v1` browser key. That was a second transcript store, which the brief prohibits, and it kept answer bodies outside the owner boundary. It has been removed.

## Tool-result registry (as found, mapped to the brief)

Every result already carries a stable identity, a status, its scope, an authoritative payload reference, a source line and only the actions its state supports. The presentation follows title → status or primary answer → useful action → details.

| Brief entry | Existing result | Identity | Presentation | Actions |
| --- | --- | --- | --- | --- |
| Conditions / selected context | `AnalystContext`, What-if `ViewMatchup` + `ViewCondition` | snapshotKey + question / `ViewMatchup.id` | scope line on every turn; `DraftCard` for What-if | change condition, continue |
| Retained-path query | `WorkspaceAnswer(kind: outcome)`; What-if `ViewResultRef` | `outcome:<snapshot>:<question>`; result id + publication identity | count, denominator, percentage, existing paths renderer | Show on main chart; open matching paths; pin |
| Player market / offered line | `WorkspaceAnswer(kind: market)` with `ExplorerPrice`; `WorkspaceMarket` | `market:<snapshot>:<question>` | exact market label, model reading, line | View matching market |
| Simulation job | none today (`requiresRun` → "Prepare run request", `status: draft_not_submitted`) | — | honest unavailability; no invented progress | copy the run proposal |
| Completed What-if run | `ViewResultRef` + `ExplorerController` | result id + digest / world / population / generation | `ResultResponse`: name, conditions, count, paths, distribution | present as paths / distribution / profiles / table; pin; compare |
| Baseline comparison | `ViewComparison` | two result ids | shared domain, identical bins, separate populations | change measure; open either |
| Build edit | `BuildReceipt` (`BuildMutation` with idempotency key and expected revision) | build id + revision | snackbar receipt with Undo (`build_sheet.dart`) | Undo |
| Build evaluation | `BuildEvaluation` | build id + revision + evaluatedAt | joint / conditional result with limitations (`build_readout.dart`) | inspect worlds; compare |
| Sources / updates | `WorkspaceAnswer.source`, "Sources & calculations" disclosure | digests in the disclosure | collapsed until asked | open player analysis |
| Saved result | pins (`analyst.pin`), What-if saved views | answer id / view id | pin state on the turn; saved-views list | unpin / reopen |

States: running = live-region status while resolving; complete = the turn; failed = scoped error with Retry; stopped = "Stopped. Your last result is still available."; stale = "Saved answer from another context" with "Open this saved context". Zero matches render as zero, never as missing.

## Changed in this pass

- `lib/features/workspace/analyst_controller.dart` — `WorkspaceAnswer.conversation / revisionOf / regeneratedFrom / scopeLabel / plainText`; `WorkspaceAnalyst.thread / newConversation / edit / cancelEdit / insertSuggestion / regenerate`; `submit` delegates to `_ask`, which carries lineage.
- `lib/features/workspace/analyst_panel.dart` — per-turn pinned scope, lineage notes, message actions (Copy answer, Edit question, Regenerate answer, Pin), three contextual starters that never overwrite a draft, edit state above the composer, composer context line, New conversation control.
- `lib/features/what_if/what_if_page.dart` — no send during IME composition; Copy on assistant turns; the composer comes forward when a result asks about itself.
- `lib/features/what_if/what_if_controller.dart` — `askAboutResult(id)` (reference into the draft, never a run); `lib/features/what_if/result_response.dart` — Copy result summary, Ask about this result.
- `lib/platform/stateblock_view.dart` (new) — the virtual backend port; `WorkspaceAnalyst.views/viewsAdmitted/retentionStatus/manifestFor` and `WorkspaceAnswer.viewPath` — the conversation's reference seam.
- `lib/features/explorer/outcome_distribution.dart` (`onAsk`) and `explorer_page.dart` (`askAboutResult`) — result-level ask on the game page.
- Tests: `test/conversation_controls_test.dart` (scope pinning and plain-text copy, edit revision keeps the original, regenerate leaves the page alone, suggestions never overwrite a draft, new conversation keeps draft and history, actions are visible controls, result-level ask is a draft not a run, What-if turn and result copy), `test/stateblock_view_test.dart` (manifest is a declared document that never carries its scope, deny-all without a port, mutations and body search refuse, listings stay in one directory without repeats, cursors must advance, owner binding checked on return, byte budget, canonical paths/patterns/refs, versioned disjoint route config, router prefix stripping and unknown-route denial, and the conversation stating its retention without inventing a record).
- Evidence: `docs/evidence/conversation/before-*` and `after-*` — What-if start and result at 1440 and 390, game chat empty and answered at 1280 (both themes) and 390.

## Remaining backend dependencies

- A streaming assistant and typed tool calls: the composer, turn identities and result registry are ready for them; today's guide is a fixed phrase set and says so in the transcript.
- An accepted authenticated transport for the virtual backend, without which conversation records cannot be retained or read back at all.
- Attachment upload, retention and ownership; feedback storage; voice; export beyond plain text and the run proposal.
- Staged progress and cancellation for long jobs (Build evaluation, future simulation runs).
