"""A team lead's turn that ends while its members still work is not its answer.

A lead starts its members over A2A (`members.MemberWaits`) and ends its turn; each member's answer wakes it again
(agent-protocol's A2A push, `wakes.py`): a run on its thread whose message is the answer. So a turn the lead ends
with members out is a pause, not a reply. Deep Agents grades every turn that ends (`RubricMiddleware.after_agent`),
and would grade such a turn on an empty answer each time (LAC_KC, lab, 2026-10-15: two of its three iterations, then
`max_iterations_reached`): the grader leaves it alone. The lead's last turn, the one that ends with every member
back, is graded as before.

Owner, 2026-10-16: the lead "wake[s] up on the completions … then do[es] whatever coalescing needed then wait[s] for
the others", over A2A.
"""

from deepagents import RubricMiddleware
from deepagents.middleware.async_subagents import _TERMINAL_STATUSES as TERMINAL
from langchain.agents.middleware import hook_config


def working(state):
    """The lead's tasks still out: those whose last known status isn't an end (`TERMINAL`). `MemberWaits` refreshes
    the statuses as each turn starts, so a member that ended since shows as ended."""
    return [t for t in (state.get("async_tasks") or {}).values() if t.get("status") not in TERMINAL]


class TeamGrader(RubricMiddleware):
    """Deep Agents' grader, which reads only an answer: it leaves a lead's turn alone while its members still work
    (module docstring)."""

    @hook_config(can_jump_to=["model"])
    def after_agent(self, state, runtime):
        return None if working(state) else super().after_agent(state, runtime)

    @hook_config(can_jump_to=["model"])
    async def aafter_agent(self, state, runtime):
        return None if working(state) else await super().aafter_agent(state, runtime)
