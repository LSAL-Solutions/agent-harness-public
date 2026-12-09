# The harness tuning loop

The loop finds where the harness's agents fail in production runs, diagnoses each failure against the source, and
proposes the fix with a regression test as a draft PR that a person reviews. It is LangSmith Engine's issue
lifecycle on our own stack: no tracing service, no message bus. Every platform's runs already go through
agent-protocol's server, so the server keeps the traces and the loop runs on it.

```text
runs (every platform) ─▶ agent-protocol keeps a trace of each ─▶ scan_traces: failures become issues
        ▲                                                                   │
        │                                     harness-engineer: diagnose against the source
        │                                                                   │
  a regression reopens its issue ◀── a person merges ◀── draft PR: the fix and its regression test
```

Code: agent-protocol `server/ap_server/traces.py` and `schedules.py`; here `tuning/` (`signals.py`, `issues.py`,
`tools.py`, `github.py`), `agents.capabilities.Tuning`, and the `harness` profile (`agent_profiles/`).

## 1. Traces

When a run ends, agent-protocol writes its trace into its own store, under `("aps", "traces")`, as a file Deep
Agents reads: `/<YYYY-MM-DD>/<agent>/<run_id>.json`. A trace has the agent version, the tenant and the kind of
caller (never which person), how the run ended, its input, each human-in-the-loop answer paired with the tool call
it decided, the messages the run added (tool calls and results, reasoning, the answering model and its routing
decision, token usage), and what it stopped for. No client can read them: the store routes keep every namespace
under the caller's tenant, and `aps` is no tenant. `APS_TRACES=0` turns them off.

Traces are for tuning the harness only. They are not training data: the house rule (nemo-gym's README) keeps
users' data out of training.

## 2. Issues

`scan_traces` reads the traces kept since its last scan and groups the failures by agent, kind and detail
(`signals.py`):

| Kind | When | Grouped by |
|---|---|---|
| `run_error` | the run ended in an error | the error's type |
| `tool_error` | a tool raised, or answered with an error | the tool, and the exception's type |
| `invalid_tool_call` | the model's tool call couldn't be parsed | the tool |
| `rejected`, `edited` | a person rejected or edited a call the agent proposed | the tool |
| `call_limit` | a model or tool call limit ended the run or blocked a call | which limit |
| `empty_answer` | the run succeeded and its last message is empty | |

An issue is a file at `/issues/<id>.json` (`("aps", "tuning", "issues")`): its counts, its latest traces and
excerpts, its status, and its fix. Statuses are `open`, `proposed` (a draft PR waits for review), `closed` (the fix
merged) and `dismissed` (not a defect). **A closed issue that shows up again opens again**, with `reopened`
counted: its regression came back. A dismissed one stays dismissed. **A run of an eval dataset's held-out split** (its config
metadata says `eval_split: "heldout"`: [Evals](EVALS.md)) **is skipped**: it makes no issue, and the scan counts it in
`skipped_heldout`, so the loop never learns from the data that checks it. Traces older than `HARNESS_TRACE_DAYS` (30) are
dropped; the issues keep their counts and excerpts.

## 3. The engineer

`harness-engineer` is a registry agent (the `harness` profile). Each run:
1. `scan_traces`, then the open issues, most frequent first, three at most.
2. For each issue, it reads the issue's traces at `/traces/`. It finds the code path in `agent-harness` and
   `agent-protocol` through GitHub's read tools, on `development` (the branch its fix is made from), citing file
   and line.
3. Then it decides:
   - **Not a defect** (expected behaviour): `update_issue` to `dismissed`, with why.
   - **A defect:** the smallest change that removes the root cause, plus a regression test under `tests/` that
     fails without it. It sends both with `propose_fix`.
4. For issues already proposed, it reads the PR: merged into its base branch closes the issue (it doesn't wait
   for the release to `main`), closed unmerged reopens it or dismisses it. With `harness.events` it also
   subscribes to each PR it opens, so the merge or close wakes it at once rather than at the next scan
   ([events](EVENTS.md)).

It reads `/traces/` and `/issues/` and can't write them; issues change only through its tools.

## 4. Review

`propose_fix` is the loop's one write.
- **Credentials:** it mints a short-lived token from a GitHub App whose key stays in the server's environment, so
  the key never reaches the model. The in-cluster GitHub MCP server stays read-only.
- **The base:** a fix goes to `development`, not `main`, so merging it doesn't release it: `main` is what's released,
  and a pull request from `development` to `main` releases it (the README's Branches). `HARNESS_TUNING_BASE` names
  another base; `main` works too. A repository without that branch gets the PR on its default branch: the tool's
  answer and the PR body say so, and the proposal is never refused for it.
- **The PR:** it applies the edits to the base's head. Each edit's text must appear exactly once, or nothing is
  written. It commits once on a new `tuning/<issue>` branch cut from that head and opens a **draft** PR into the
  base, whose body carries the diagnosis, the issue and its traces, and names the base.
- **What it refuses:** a fix without a regression test, and a repository outside `HARNESS_TUNING_REPOS`.
- **Merging is yours:** it never merges. A person reviews each PR and merges it or not. A merge into the base counts
  as merged: the engineer closes the issue then. The fix runs in production only once `development` is merged to
  `main` and deployed, so a run that fails in between brings the issue back (it shows up after it closed).

Without an App the proposal stays in its issue (`fix`, with `url: null`) for a person to open.

## Deploying it

On the agent server (quantlay-infra `platform/agent-harness/12-agent-server.yaml`):

```yaml
HARNESS_AGENT_PROFILES: >-
  [..., {"tenant": "estate-internal", "profiles": ["estate", "harness", ...],
         "models": {"harness-engineer": "nemotron-3-super"},
         "tools": {"harness-engineer": ["harness.tuning", "harness.events", "mcp.github.*"]}}]
APS_SCHEDULES: >-
  [{"agent_id": "harness-engineer", "every_minutes": 360, "tenant_id": "estate-internal",
    "input": {"messages": [{"role": "user", "content": "Scan the traces and work the open issues."}]}}]
```

| Variable | Default | What |
|---|---|---|
| `APS_TRACES` | `1` | agent-protocol keeps each run's trace |
| `APS_SCHEDULES` | `[]` | runs the server starts on its own: the loop, every few hours |
| `HARNESS_GITHUB_APP_ID`, `HARNESS_GITHUB_APP_KEY` | unset | the App that opens draft PRs: contents and pull requests, read and write, on the repositories below |
| `HARNESS_GITHUB_APP_INSTALLATION_ID` | looked up | its installation |
| `HARNESS_TUNING_REPOS` | `LSAL-Solutions/agent-harness,LSAL-Solutions/agent-protocol` | where a fix may go |
| `HARNESS_TUNING_BASE` | `development` | the branch a fix is made from and its draft PR targets; a repository without it gets the PR on its default branch |
| `HARNESS_TRACE_DAYS` | `30` | how long traces are kept |
