"""The harness tuning loop: failures in production runs, diagnosed against the source, fixed in draft PRs that a
person reviews.

1. **Traces.** agent-protocol keeps a trace of every run in its store (its `traces.py`), under `("aps", "traces")`.
2. **Issues** (`issues.py`, `signals.py`). `scan` folds new traces into issues by agent, kind of failure and
   detail: run errors, tool errors, calls people rejected or edited, call limits, empty answers. A closed issue
   that comes back opens again.
3. **The engineer.** `harness-engineer` (a registry agent, run on a schedule by agent-protocol's `APS_SCHEDULES`)
   reads each open issue's traces at `/traces/`, finds the root cause in the source (GitHub's read tools), and
   proposes the fix with a regression test as a draft PR against `development` (`HARNESS_TUNING_BASE`; the default
   branch for a repository without it), so a merged fix doesn't release at once (`tools.propose_fix`, `github.py`).
4. **Review.** A person reviews each PR, and merges it or not; the loop never merges. Once it merges into its base,
   the engineer closes the issue, and the regression test and the scan keep the failure from coming back unseen.

The engineer gets the tools from its record's `harness.tuning` tool ref (`agents.capabilities.Tuning`), and the
traces and issues from its `traces` and `issues` memory scopes. See docs/TUNING.md.
"""

from agent_harness.tuning.signals import Signal, signals

__all__ = ["Signal", "signals"]
