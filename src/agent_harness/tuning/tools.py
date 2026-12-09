"""The harness engineer's tools (`harness.tuning`): fold the traces into issues, move an issue on, and propose a
fix as a draft PR.

| Variable | Default | What |
|---|---|---|
| `HARNESS_TUNING_REPOS` | `LSAL-Solutions/agent-harness,LSAL-Solutions/agent-protocol` | the repositories a fix may change |
| `HARNESS_TUNING_BASE` | `development` | the branch a fix is made from and its draft PR targets; a repository without it gets the PR on its default branch, and the result and the PR say so |
| `HARNESS_TRACE_DAYS` | `30` | how long traces are kept; issues keep their own counts and excerpts |
| `HARNESS_GITHUB_APP_*` | unset | the App that opens draft PRs (`github.py`); without it a proposal stays in its issue |
"""

import json
import os
from datetime import UTC, datetime

import httpx
from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field

from agent_harness.tuning import github, issues

REPOS_ENV, DAYS_ENV, BASE_ENV = "HARNESS_TUNING_REPOS", "HARNESS_TRACE_DAYS", "HARNESS_TUNING_BASE"
DEFAULT_REPOS = ("LSAL-Solutions/agent-harness", "LSAL-Solutions/agent-protocol")
DEFAULT_BASE = "development"


class Edit(BaseModel):
    path: str = Field(description="the file, from the repository's root")
    old: str = Field(description="the exact text to replace; it appears once in the file")
    new: str = Field(description="what replaces it")


class NewFile(BaseModel):
    path: str = Field(description="the new file, from the repository's root")
    content: str


def is_test(path):
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") or "/tests/" in path or name.startswith("test_")


def body_of(issue, diagnosis):
    traces = "\n".join(f"- `{t}`" for t in issue["traces"][-5:])
    evidence = "\n".join(f"> {e}" for e in issue["evidence"])
    return (f"{diagnosis}\n\n---\n\nIssue `{issue['id']}`: `{issue['kind']}` ({issue['detail']}) in `{issue['agent']}`, "
            f"{issue['count']} runs, last {issue['last_seen']}.\n\n{evidence}\n\nTraces (agent-protocol's store):\n"
            f"{traces}\n\nProposed by the harness tuning loop (`harness-engineer`). It never merges: review it, and "
            "merge it or not. Its regression test keeps this failure from coming back, and the loop reopens the issue "
            "if it does.")


def tuning_tools(env=None, *, transport=None):
    """The tools, configured from `env`. `transport` is httpx's, for tests."""
    env = os.environ if env is None else env
    repos = tuple(r.strip() for r in (env.get(REPOS_ENV) or ",".join(DEFAULT_REPOS)).split(",") if r.strip())
    keep_days = int(env.get(DAYS_ENV) or 30)
    base = (env.get(BASE_ENV) or "").strip() or DEFAULT_BASE

    @tool
    async def scan_traces(runtime: ToolRuntime) -> str:
        """Fold the runs' traces since the last scan into issues, and list the open issues, most frequent first.
        An issue is /issues/<id>.json; its traces are files under /traces/."""
        return json.dumps(await issues.scan(runtime.store, keep_days=keep_days), indent=1)

    @tool
    async def update_issue(issue_id: str, status: str, note: str, runtime: ToolRuntime) -> str:
        """Move an issue on: `closed` once its fix has merged, `dismissed` when it is not a defect (it won't
        reopen), or back to `open`; the note says why. propose_fix marks an issue `proposed` itself."""
        try:
            return json.dumps(await issues.update(runtime.store, issue_id, status, note))
        except (LookupError, ValueError) as exc:
            return f"Not updated: {exc}"

    @tool
    async def propose_fix(issue_id: str, repo: str, title: str, diagnosis: str, edits: list[Edit],
                          new_files: list[NewFile], runtime: ToolRuntime) -> str:
        """Open a draft PR with an issue's fix, for a person to review; it never merges. The fix is made from the
        tuning base branch (`development` unless the deployment sets another), and `old` must appear once in the
        file as that branch has it. `edits` change existing files; `new_files` add files. Include a regression test,
        under tests/, that fails without the fix and passes with it. `diagnosis`: the root cause with its file and
        line, what the fix changes and what the test checks."""
        store = runtime.store
        issue = await issues.read(store, f"/{issue_id}.json")
        if issue is None:
            return f"Not opened: no issue {issue_id}"
        if repo not in repos:
            return f"Not opened: a fix goes to one of {', '.join(repos)}"
        changes = [e.model_dump() for e in edits], [f.model_dump() for f in new_files]
        if not any(is_test(c["path"]) for c in [*changes[0], *changes[1]]):
            return "Not opened: add the regression test (under tests/) that fails without the fix"
        branch = f"tuning/{issue_id[:80]}-{datetime.now(UTC):%Y%m%d%H%M}"
        proposal = {"repo": repo, "base": base, "title": title, "diagnosis": diagnosis, "edits": changes[0],
                    "new_files": changes[1]}
        try:
            token = await github.app_token(env, repo, transport=transport)
        except LookupError as exc:
            await issues.update(store, issue_id, "proposed", f"PR not opened ({exc}): the proposal is in fix",
                                fix={**proposal, "url": None})
            return f"Kept in the issue, not opened ({exc}): a person opens it from /issues/{issue_id}.json"
        try:
            pr = await github.propose(token, repo, branch=branch, title=title, body=body_of(issue, diagnosis),
                                      base=base, edits=changes[0], files=changes[1], transport=transport)
        except github.ProposalError as exc:
            return f"Not opened: {exc}"
        except httpx.HTTPError as exc:
            return f"Not opened: {exc}"
        await issues.update(store, issue_id, "proposed", f"draft PR {pr['url']}", fix={**pr, "title": title})
        if pr["fallback"]:
            return (f"Opened draft PR {pr['url']} for review, against `{pr['base']}`, the default branch: `{base}` "
                    f"doesn't exist in {repo}, so merging it lands there directly.")
        return f"Opened draft PR {pr['url']} for review, against `{pr['base']}`."

    return scan_traces, update_issue, propose_fix
