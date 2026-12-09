"""Events: agents subscribe to what happens around them, on NATS JetStream, and report on it in structured form.

agent-protocol owns the stream (its `events.py`, `webhooks.py`): signed webhooks (a pull request merged, checks that
finished) and every run's end become events, and a subscription wakes its agent with the event as its message.
Here are the agent's side of it: the tools (`tools.py`, the `harness.events` tool ref, `agents.capabilities.Events`)
and the reports an agent writes back, shaped by the kind of event (`reports.py`). See docs/EVENTS.md.
"""

from agent_harness.events.reports import (
    REPORTS,
    ChecksReport,
    EventReport,
    PullRequestReport,
    Report,
    RunReport,
)
from agent_harness.events.tools import event_tools

__all__ = ["REPORTS", "ChecksReport", "EventReport", "PullRequestReport", "Report", "RunReport", "event_tools"]
