"""What an agent writes back to JetStream once it has handled an event: a report shaped by the kind of event.

| Report | For events | Published as |
|---|---|---|
| `PullRequestReport` | `github.pull_request.*`, `github.pull_request_review.*`, `github.issue_comment.*` | `agent.<agent>.pull_request_report` |
| `ChecksReport` | `github.check_suite.*`, `github.check_run.*`, `github.workflow_run.*` | `agent.<agent>.checks_report` |
| `RunReport` | `runs.*`: a run that ended, such as work an agent handed off | `agent.<agent>.run_report` |
| `EventReport` | anything else: another webhook, another agent's report | `agent.<agent>.event_report` |

Each is a tool's arguments (`report_pull_request`, ...), so the model fills a schema and LangChain checks it before
anything is published; a report that doesn't fit comes back to the model as the tool's error. Every report names the
event it answers (`in_reply_to`), so whoever subscribes to reports (another agent, a platform) can follow the chain.
"""

from typing import Literal

from pydantic import BaseModel, Field


class Report(BaseModel):
    in_reply_to: str = Field(description="the id of the event this reports on")
    summary: str = Field(description="what happened and what you did about it, in one or two sentences")
    needs_person: bool = Field(False, description="whether a person must act on it now")
    follow_ups: list[str] = Field(default_factory=list, description="what should happen next, one item each")


class PullRequestReport(Report):
    """On a pull request: opened, updated, reviewed, commented on, merged or closed."""

    repo: str = Field(description="owner/name")
    number: int
    state: Literal["opened", "updated", "reviewed", "commented", "merged", "closed", "reopened"]
    actions: list[str] = Field(default_factory=list, description="what you did about it, one item each")


class ChecksReport(Report):
    """On CI checks that ran on a commit."""

    repo: str = Field(description="owner/name")
    head_sha: str
    conclusion: Literal["success", "failure", "neutral", "cancelled", "timed_out", "action_required", "skipped",
                        "stale"]
    failing: list[str] = Field(default_factory=list, description="the checks that failed")
    cause: str | None = Field(None, description="why they failed, when you found out")


class RunReport(Report):
    """On a run that ended: work this agent handed off, or one it watches."""

    run_id: str
    agent_id: str
    status: Literal["success", "error", "interrupted"]
    result: str | None = Field(None, description="what the run produced that matters here")


class EventReport(Report):
    """On any other event."""

    source: str = Field(description="the event's source, such as a webhook's name")
    kind: str = Field(description="the event's kind")


REPORTS = {
    "pull_request": (PullRequestReport, "github.pull_request.*, github.pull_request_review.*, github.issue_comment.*"),
    "checks": (ChecksReport, "github.check_suite.*, github.check_run.*, github.workflow_run.*"),
    "run": (RunReport, "runs.*"),
    "event": (EventReport, "any other event"),
}
