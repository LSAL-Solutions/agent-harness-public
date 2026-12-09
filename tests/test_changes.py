"""Change management (harness.changes): a tool that changes the estate runs only inside a change a person approved
once; everything else runs as it always does."""

import pytest

pytest.importorskip("deepagents")

from langchain_core.messages import ToolMessage  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402
from test_agents import mcp_tool, registry, researcher, scripted  # noqa: E402, F401

from agent_harness.agents import AgentBuilder, Changes, Contribution, ToolErrors  # noqa: E402
from agent_harness.context import FLEET  # noqa: E402
from agent_harness.middleware.changes import current  # noqa: E402

CHANGE = {"title": "Restart the search MCP", "plan": "kubectl rollout restart deploy/searxng-mcp",
          "checked": "the deployment is crash-looping; a restart cleared it on Oct 3", "rollback": "none needed"}


class Tools:
    def contribute(self, build):
        return Contribution(tools=(mcp_tool("kubernetes", "restart", "mutate"), mcp_tool("kubernetes", "pods", "read")))


def agent(registry, *turns):
    registry.save(researcher(tools=("harness.changes",)))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Tools(), Changes()], model_for=lambda card: scripted(*turns),
                           checkpointer=InMemorySaver())
    return builder.build("researcher")


def answers(result):
    return {m.tool_call_id: m for m in result["messages"] if isinstance(m, ToolMessage)}


def test_a_change_runs_only_once_a_person_approves_it_and_until_it_is_closed(registry):
    graph = agent(registry, ("kubernetes_pods", {}), ("kubernetes_restart", {}), ("request_change", CHANGE),
                  ("kubernetes_restart", {}), ("close_change", {"outcome": "restarted; healthy"}),
                  ("kubernetes_restart", {}))
    config = {"configurable": {"thread_id": "t1"}}
    first = graph.invoke({"messages": [{"role": "user", "content": "The search tools are down."}]}, config)
    said = answers(first)
    assert said["c0"].content == "kubernetes:pods"                                   # reading is never gated
    assert said["c1"].status == "error" and "no approved change" in said["c1"].content
    (waiting,) = first["__interrupt__"]
    request = waiting.value
    assert request["action_requests"][0]["name"] == "request_change"
    assert request["action_requests"][0]["args"] == CHANGE
    assert request["review_configs"] == [{"action_name": "request_change", "allowed_decisions": ["approve", "reject"]}]
    done = graph.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config)
    said = answers(done)
    assert said["c2"].content.startswith("Approved: Restart the search MCP.")
    assert said["c3"].content == "kubernetes:restart"                                # inside the change
    assert said["c4"].content.startswith("Closed: Restart the search MCP. restarted; healthy")
    assert said["c5"].status == "error" and current(done) is None                    # closed: gated again


def test_a_rejected_change_changes_nothing(registry):
    graph = agent(registry, ("request_change", CHANGE), ("kubernetes_restart", {}))
    config = {"configurable": {"thread_id": "t2"}}
    graph.invoke({"messages": [{"role": "user", "content": "Restart it."}]}, config)
    done = graph.invoke(Command(resume={"decisions": [{"type": "reject", "message": "wait for the deploy"}]}), config)
    said = answers(done)
    assert said["c0"].content.startswith("The change was rejected: wait for the deploy.")
    assert said["c1"].status == "error" and current(done) is None


def test_an_approved_change_runs_out():
    assert current({"change": {"title": "t", "until": "2000-01-01T00:00:00+00:00"}}) is None
    assert current({"change": {"title": "t", "until": "2999-01-01T00:00:00+00:00"}})["title"] == "t"
    assert current({}) is None and current({"change": None}) is None
