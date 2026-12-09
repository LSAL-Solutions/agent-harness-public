"""Policy approvals: each tool call a model makes is checked against the run's policy before any tool runs.

The policy is Cedar (agent-protocol's `ap_server.policy`), and the server puts the run's view of it in the run's
config as `configurable["policy"]`: `RunPolicy.tool(name, args, effect=..., egress=...)` answers allow, ask or
deny. After each model turn, this middleware asks it about every tool call in the turn:

- **allow**: the call runs.
- **deny**: the call doesn't run. The model gets an error `ToolMessage` naming the rules that denied it.
- **ask**: the run pauses for a person, with LangChain's human-in-the-loop interrupt: `action_requests` (the
  tool, its arguments, which rules asked) and `review_configs` (`allowed_decisions`). Every UI built for
  LangChain's interrupts shows it as it is, and the run resumes with `Command(resume={"decisions": [...]})`,
  one decision per asked call: `approve`, `edit` (`edited_action`), `reject` (`message`) or `respond`
  (`message`, the person's answer in place of the tool's).

**The agent's own rules** (`interrupt_on`, Deep Agents' setting: `AgentVersion.interrupt_on` for registry agents)
ask too: a tool named there waits for a person whether or not a policy is set, with that rule's
`allowed_decisions` and `description`, and only when its `when` says so (a callable taking LangChain's
`ToolCallRequest`, or, from a record, a list of `{arg, matches}` / `{arg, not_matches}` globs, any of which pauses
the call). A call both ask about offers the decisions both allow; a call the policy denies never waits.

All asked calls of a turn are one interrupt, and nothing in the turn runs until the person answers, so a resumed
turn never runs a call twice. Deep Agents' own `interrupt_on` would add a second middleware and a second pause in
the turn, so the harness gives the rules to this one instead. A decision may name its own `decisions` (the
buttons a person gets); otherwise every decision is offered. A tool's effect and egress come from its record
(`tool.metadata["harness"]`, `tools/records.py`), so a rule can say "outward needs a person" without naming tools.
With no policy in the config and no rules, every call runs, as the policy itself allows by default.

    rules = {"send_email": {"allowed_decisions": ["approve", "reject"]}}
    approvals = PolicyApprovalMiddleware(tools, interrupt_on=rules)
    agent = create_deep_agent(model, tools=tools, middleware=[approvals], checkpointer=saver)
    agent.invoke(input, {"configurable": {"thread_id": thread, "policy": run_policy}})
"""

from collections.abc import Mapping
from fnmatch import fnmatchcase

from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.agents.middleware.human_in_the_loop import (
    _EDITED_TOOL_CALLS_KEY, HITLRequest, InterruptOnConfig,
)
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.config import get_config
from langgraph.types import interrupt

from agent_harness.tools.records import policy_attrs

DECISIONS = ("approve", "edit", "reject", "respond")
PREFIX = "A person approves this call first"


def run_policy():
    """The run's policy (`configurable["policy"]`), or None outside a run or without one."""
    try:
        config = get_config()
    except RuntimeError:
        return None
    return (config.get("configurable") or {}).get("policy")


def interrupt_config(rule):
    """An `interrupt_on` entry as LangChain takes it: `True`/`False` as they are, and a rule's `when` conditions
    (`{arg, matches}` / `{arg, not_matches}`) as the predicate on the call (`ToolCallRequest`)."""
    if isinstance(rule, bool) or not isinstance(rule.get("when"), (list, tuple)):
        return rule
    conditions = [dict(c) for c in rule["when"]]

    def when(request):
        args = request.tool_call.get("args") or {}
        for condition in conditions:
            present = condition["arg"] in args
            value = str(args.get(condition["arg"], ""))
            if "matches" in condition and present and fnmatchcase(value, condition["matches"]):
                return True
            if "not_matches" in condition and not (present and fnmatchcase(value, condition["not_matches"])):
                return True
        return False
    return {**rule, "when": when}


def _denied(call, decision):
    """What a denied call gets in place of running: an error naming the rules that denied it."""
    rules = ", ".join(decision.rules) or "the policy"
    return ToolMessage(content=f"Denied by {rules}: {call['name']} did not run. Don't retry it; find another way or "
                               "say what you need.", name=call["name"], tool_call_id=call["id"], status="error")


def _unchanged(state):
    """A turn with nothing to answer: it only clears the edits an earlier turn left, if any."""
    return {_EDITED_TOOL_CALLS_KEY: {}} if state.get(_EDITED_TOOL_CALLS_KEY) else None


class PolicyApprovalMiddleware(HumanInTheLoopMiddleware):
    """Allow, deny or ask a person about each tool call, as the run's policy and the agent's own rules say."""

    def __init__(self, tools=(), *, decisions=DECISIONS, interrupt_on=None):
        """`tools`: the agent's tools (their records' attributes go to the policy), or a mapping of tool name to
        attributes. `decisions`: what a person may answer when the policy doesn't say. `interrupt_on`: the agent's
        own rules, tool name to `True`, `False` or a rule (see the module's notes)."""
        rules = {name: interrupt_config(rule) for name, rule in dict(interrupt_on or {}).items()}
        super().__init__(rules, description_prefix=PREFIX)
        self.attrs = ({name: dict(attrs) for name, attrs in tools.items()} if isinstance(tools, Mapping)
                      else {tool.name: policy_attrs(tool) for tool in tools})
        unknown = set(decisions) - set(DECISIONS)
        if not decisions or unknown:
            raise ValueError(f"decisions are some of {', '.join(DECISIONS)}")
        self.decisions = list(decisions)

    def after_model(self, state, runtime):
        last = next((m for m in reversed(state["messages"]) if isinstance(m, AIMessage)), None)
        policy = run_policy()
        if last is None or not last.tool_calls or (policy is None and not self.interrupt_on):
            return _unchanged(state)
        answers, asked = [], []
        for call in last.tool_calls:
            decision = self._decision(policy, call)
            if decision is not None and decision.effect == "deny":
                answers.append(_denied(call, decision))
                continue
            config = self._asks(call, decision, state, runtime)
            if config is not None:
                asked.append((call, config, *self._create_action_and_config(call, config, state, runtime)))
        answered, edited = self._answer(asked)
        answers += answered
        if not answers and not edited:
            return _unchanged(state)
        # The calls stay on the model's message; the answered ones have their ToolMessage, so they don't run.
        return {"messages": [last, *answers], _EDITED_TOOL_CALLS_KEY: edited}

    def _decision(self, policy, call):
        """The policy's allow, ask or deny for a call (with its tool's record), or None without a policy."""
        if policy is None:
            return None
        return policy.tool(call["name"], call["args"], **self.attrs.get(call["name"], {}))

    def _asks(self, call, decision, state, runtime):
        """What a person is asked about a call the policy didn't deny, or None when neither the policy nor the
        agent's rule (when its `when` holds) asks."""
        rule = self.interrupt_on.get(call["name"])
        if rule is not None and not self._should_interrupt(call, rule, state, runtime):
            rule = None
        policy_asks = decision is not None and decision.effect == "ask"
        if not policy_asks and rule is None:
            return None
        return self._ask(call, decision if policy_asks else None, rule)

    def _answer(self, asked):
        """One pause for every asked call of the turn; then the person's answers that stand in for a call (as
        ToolMessages), and their edits by call id."""
        answers, edited = [], {}
        if not asked:
            return answers, edited
        request = HITLRequest(action_requests=[a[2] for a in asked], review_configs=[a[3] for a in asked])
        decisions = interrupt(request)["decisions"]
        if len(decisions) != len(asked):
            raise ValueError(f"{len(asked)} calls wait for a decision; {len(decisions)} came back")
        for (call, config, _, _), decision in zip(asked, decisions, strict=True):
            _, message = self._process_decision(decision, call, config)
            if message is not None:
                answers.append(message)
            if decision["type"] == "edit":
                edited[call["id"]] = decision["edited_action"]
        return answers, edited

    def _ask(self, call, decision, rule):
        """What a person is asked about a call: the decisions the policy and the agent's rule both allow (the
        policy's, if they share none), and the rule's description (with the policy's rules, when it asked too) or
        one naming who asked."""
        offered, asked_by = None, []
        if decision is not None:
            offered = list(getattr(decision, "decisions", None) or self.decisions)
            asked_by.append(f"asked by {', '.join(decision.rules) or 'the policy'}")
        if rule is not None:
            allowed = list(rule["allowed_decisions"])
            offered = allowed if offered is None else ([d for d in offered if d in allowed] or offered)
            asked_by.append("the agent asks before this tool")
        description = (rule or {}).get("description")
        if isinstance(description, str) and decision is not None:
            description = f"{description} ({asked_by[0]})"
        elif description is None:
            description = (f"{self.description_prefix} ({'; '.join(asked_by)})\n\nTool: {call['name']}\n"
                           f"Args: {call['args']}")
        return InterruptOnConfig(allowed_decisions=offered, description=description)
