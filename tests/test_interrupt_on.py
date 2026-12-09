"""An agent's own approval rules (`interrupt_on`): the tool calls a person approves first, with or without a policy,
in the same single interrupt per turn as the policy's asks."""

import pytest

pytest.importorskip("deepagents")

from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from test_policy_approvals import Policy, Scripted, calls, config, ran, read_page, scale, send_email, tool_messages

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, Approvals, Build
from agent_harness.context import FLEET
from agent_harness.middleware import PolicyApprovalMiddleware

OMNI = "nemotron-3-nano-omni"


@pytest.fixture(autouse=True)
def clear():
    ran.clear()


def agent(script, interrupt_on):
    tools = [read_page, send_email, scale]
    return create_agent(Scripted(script=script), tools=tools, checkpointer=InMemorySaver(),
                        middleware=[PolicyApprovalMiddleware(tools, interrupt_on=interrupt_on)])


def plain(thread="t1"):
    return {"configurable": {"thread_id": thread}}


def test_a_named_tool_waits_for_a_person_without_a_policy():
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}), ("read_page", {"url": "u"}))],
                  {"send_email": {"allowed_decisions": ["approve", "reject"]}, "read_page": False})
    paused = graph.invoke({"messages": [("user", "go")]}, plain())
    request = paused["__interrupt__"][0].value
    assert [a["name"] for a in request["action_requests"]] == ["send_email"]
    assert request["review_configs"] == [{"action_name": "send_email", "allowed_decisions": ["approve", "reject"]}]
    assert "the agent asks before this tool" in request["action_requests"][0]["description"]
    assert ran == []
    done = graph.invoke(Command(resume={"decisions": [{"type": "reject"}]}), plain())
    assert ran == [("read_page", "u")]
    rejected = tool_messages(done)["c0"]
    assert rejected.status == "error" and "was not executed" in rejected.text


def test_true_offers_every_decision_and_a_rule_may_describe_itself():
    graph = agent([calls(("scale", {"replicas": 9}))], {"scale": {"allowed_decisions": ["approve", "edit"],
                                                                  "description": "Scaling costs money."}})
    request = graph.invoke({"messages": [("user", "go")]}, plain())["__interrupt__"][0].value
    assert request["action_requests"][0]["description"] == "Scaling costs money."
    graph = agent([calls(("scale", {"replicas": 9}))], {"scale": True})
    request = graph.invoke({"messages": [("user", "go")]}, plain("t2"))["__interrupt__"][0].value
    assert request["review_configs"][0]["allowed_decisions"] == ["approve", "edit", "reject", "respond"]


def test_when_pauses_only_the_calls_its_globs_name():
    rules = {"send_email": {"allowed_decisions": ["approve", "reject"],
                            "when": [{"arg": "to", "not_matches": "*@acme.test"}]},
             "read_page": {"allowed_decisions": ["approve"], "when": [{"arg": "url", "matches": "*://internal.*"}]}}
    graph = agent([calls(("send_email", {"to": "ann@acme.test", "body": "hi"}),
                         ("read_page", {"url": "https://example.com"}))], rules)
    result = graph.invoke({"messages": [("user", "go")]}, plain())
    assert "__interrupt__" not in result and len(ran) == 2       # inside the company, a public page: no pause
    ran.clear()
    graph = agent([calls(("send_email", {"to": "x@other.test", "body": "hi"}),
                         ("read_page", {"url": "https://internal.acme.test/wiki"}))], rules)
    request = graph.invoke({"messages": [("user", "go")]}, plain("t2"))["__interrupt__"][0].value
    assert [a["name"] for a in request["action_requests"]] == ["send_email", "read_page"] and ran == []
    graph = agent([calls(("send_email", {"body": "no recipient"}))], rules)
    assert graph.invoke({"messages": [("user", "go")]}, plain("t3")).get("__interrupt__")  # missing arg: pause


def test_the_policy_and_the_rules_share_one_interrupt():
    policy = Policy(send_email=("ask", ("approve", "edit", "reject")), scale=("deny",))
    rules = {"send_email": {"allowed_decisions": ["approve", "reject", "respond"]}, "scale": True,
             "read_page": {"allowed_decisions": ["approve"]}}
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}), ("scale", {"replicas": 9}),
                         ("read_page", {"url": "u"}))], rules)
    paused = graph.invoke({"messages": [("user", "go")]}, config(policy))
    assert len(paused["__interrupt__"]) == 1
    request = paused["__interrupt__"][0].value
    assert [a["name"] for a in request["action_requests"]] == ["send_email", "read_page"]   # scale is denied
    email, page = request["review_configs"]
    assert email["allowed_decisions"] == ["approve", "reject"]          # what both allow
    assert page["allowed_decisions"] == ["approve"]                     # the rule alone asks
    description = request["action_requests"][0]["description"]
    assert "rule-send_email" in description and "the agent asks before this tool" in description
    done = graph.invoke(Command(resume={"decisions": [{"type": "approve"}, {"type": "approve"}]}), config(policy))
    assert sorted(ran) == [("read_page", "u"), ("send_email", "a@b.c", "hi")]
    assert tool_messages(done)["c1"].status == "error"                  # the denied call never ran
    described = {"send_email": {"allowed_decisions": ["approve"], "description": "Email leaves the company."}}
    graph = agent([calls(("send_email", {"to": "a@b.c", "body": "hi"}))], described)
    request = graph.invoke({"messages": [("user", "go")]}, config(policy, "t2"))["__interrupt__"][0].value
    assert request["action_requests"][0]["description"] == "Email leaves the company. (asked by rule-send_email)"


def test_records_check_their_rules():
    agent = AgentVersion(agent_id="mailer", kind="deep-agent", description="d", model=OMNI,
                         interrupt_on={"send_email": {"allowed_decisions": ["approve", "reject"],
                                                      "when": [{"arg": "to", "not_matches": "*@acme.test"}]},
                                       "read_page": False, "write_file": True})
    assert AgentVersion.from_record(agent.as_record()).interrupt_on == agent.interrupt_on
    for bad in ({"send_email": {"allowed_decisions": []}}, {"send_email": {"allowed_decisions": ["maybe"]}},
                {"send_email": {"allowed_decisions": ["approve"], "when": []}},
                {"send_email": {"allowed_decisions": ["approve"], "when": [{"arg": "to"}]}},
                {"send_email": {"allowed_decisions": ["approve"], "colour": "red"}}, {"send_email": "yes"}):
        with pytest.raises(ValueError, match="interrupt_on"):
            AgentVersion(agent_id="mailer", kind="deep-agent", description="d", model=OMNI, interrupt_on=bad)
    with pytest.raises(ValueError, match="approvals itself"):
        AgentVersion(agent_id="g", kind="graph", description="d", graph="m:f", interrupt_on={"x": True})


def test_the_capability_refuses_a_rule_for_a_tool_the_agent_lacks():
    agent = AgentVersion(agent_id="mailer", kind="deep-agent", description="d", model=OMNI,
                         interrupt_on={"send_email": True, "write_file": True})
    middleware = Approvals().contribute(Build(agent, FLEET[OMNI], None, tools=(send_email,))).middleware[0]
    assert set(middleware.interrupt_on) == {"send_email", "write_file"}   # Deep Agents' file tools count
    typo = AgentVersion(agent_id="mailer", kind="deep-agent", description="d", model=OMNI,
                        interrupt_on={"send_emial": True})
    with pytest.raises(ValueError, match="send_emial"):
        Approvals().contribute(Build(typo, FLEET[OMNI], None, tools=(send_email,)))


def test_a_deep_agent_from_its_record_pauses_a_write_outside_its_workspace():
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="writer", kind="deep-agent", description="Writes.", model=OMNI,
                               interrupt_on={"write_file": {"allowed_decisions": ["approve", "reject"],
                                                            "when": [{"arg": "file_path",
                                                                      "not_matches": "/workspace/*"}]}}))
    script = [AIMessage(content="", tool_calls=[{"id": "w1", "name": "write_file",
                                                 "args": {"file_path": "/etc/motd", "content": "hi"}}]),
              AIMessage(content="", tool_calls=[{"id": "w2", "name": "write_file",
                                                 "args": {"file_path": "/workspace/notes.md", "content": "ok"}}]),
              AIMessage(content="done")]
    graph = AgentBuilder(registry, FLEET, [Approvals()], model_for=lambda card: Scripted(script=script),
                         checkpointer=InMemorySaver()).build("writer")
    # Each step persisted before the next: LangGraph 1.2.14 can deadlock a synchronous checkpointed run of a deep
    # agent otherwise (tests/profiles/test_skill_authoring.py's invoke says how).
    paused = graph.invoke({"messages": [("user", "write")]}, plain("w"), durability="sync")
    request = paused["__interrupt__"][0].value
    assert request["action_requests"][0]["args"]["file_path"] == "/etc/motd"
    done = graph.invoke(Command(resume={"decisions": [{"type": "reject", "message": "Not /etc."}]}), plain("w"),
                        durability="sync")
    assert "__interrupt__" not in done                                  # the workspace write needed no one
    assert set(done["files"]) == {"/workspace/notes.md"}
    assert "Not /etc." in tool_messages(done)["w1"].text
