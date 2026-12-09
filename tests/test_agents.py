"""Agents, teams and their leaders: versioned records, capabilities, and the one builder."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StoreBackend
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore

from agent_harness.agents import (
    AgentBuilder, AgentRegistry, AgentVersion, Approvals, Build, Contribution, Context, Mcp, RegistrySource,
    assemble, parse, standard,
)
from agent_harness.backend import namespace
from agent_harness.context import FLEET
from agent_harness.tools import McpTools

OMNI, SUPER = "nemotron-3-nano-omni", "nemotron-3-super"


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def scripted(*turns):
    return Scripted(messages=iter([AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": n, "args": a}])
                                   for i, (n, a) in enumerate(turns)] + [AIMessage(content="done")]))


def researcher(**changes):
    return AgentVersion(**{"agent_id": "researcher", "kind": "deep-agent", "description": "Reads and reports.",
                           "instructions": "Research the question.", "model": OMNI, **changes})


def mcp_tool(server, name, effect="read"):
    def run(query: str = "") -> str:
        """A tool."""
        return f"{server}:{name}"
    tool = StructuredTool.from_function(run, name=f"{server.replace('-', '_')}_{name}", description="A tool.")
    tool.metadata = {"harness": {"server": server, "effect": effect, "egress": ["*"], "annotations_by": "server"}}
    return tool


def found():
    return McpTools(tools=[mcp_tool("searxng", "searxng_web_search"), mcp_tool("github", "get_file"),
                           mcp_tool("github", "create_issue", "outward")],
                    errors={"cloudflare": "MCP server cloudflare needs CLOUDFLARE_API_TOKEN, which is not set"})


@pytest.fixture
def registry():
    return AgentRegistry(InMemoryStore())


def backend():
    return StoreBackend(store=InMemoryStore(), namespace=namespace("t", "a"))


def test_saving_makes_a_new_version_and_moves_latest(registry):
    first = registry.save(researcher())
    second = registry.save(researcher(instructions="Research it carefully."), by="ops@example.com")
    assert (first.ref, second.ref, second.created_by) == ("researcher@1", "researcher@2", "ops@example.com")
    assert registry.resolve("researcher").version == 2 == registry.resolve("researcher@latest").version
    assert registry.resolve("researcher@1").instructions == "Research the question."
    registry.rollback("researcher", 1)
    assert registry.resolve("researcher").version == 1 and registry.versions("researcher") == [1, 2]
    assert [a.ref for a in registry.agents()] == ["researcher@1"]
    with pytest.raises(LookupError):
        registry.resolve("researcher@3")
    with pytest.raises(LookupError):
        registry.save(AgentVersion(agent_id="team", kind="team", description="d", model=SUPER, members=("ghost",)))


def test_records_are_checked():
    for bad in ({"agent_id": "Researcher"}, {"kind": "crew"}, {"route": "plan"}, {"model": None, "route": "Plan"},
                {"members": ("x",)}, {"kind": "graph", "graph": "no-colon"}, {"kind": "graph", "graph": "m:f"},
                {"skills": ({"id": "s"},)}):
        with pytest.raises(ValueError):
            researcher(**bad)
    with pytest.raises(ValueError):
        AgentVersion(agent_id="team", kind="team", description="d", model=SUPER)
    with pytest.raises(ValueError):
        AgentVersion(agent_id="team", kind="team", description="d", model=SUPER, members=("team",))
    assert parse("researcher@3") == ("researcher", 3) and parse("researcher@latest") == ("researcher", None)
    with pytest.raises(ValueError):
        parse("researcher@v3")


def test_mcp_refs_choose_tools_and_unknown_refs_are_refused(registry):
    capability = Mcp(found())
    agent = researcher(tools=("mcp.searxng.*", "mcp.github.get_file", "mcp.cloudflare.*"))
    part = capability.contribute(Build(agent, FLEET[OMNI], None))
    assert [t.name for t in part.tools] == ["searxng_searxng_web_search", "github_get_file"]
    assert part.claims == {"mcp.searxng.*", "mcp.github.get_file", "mcp.cloudflare.*"}  # cloudflare is down: no tools
    registry.save(researcher(tools=("mcp.searxng.*", "harness.board", "mcp.nowhere.*")))
    builder = AgentBuilder(registry, FLEET, [Mcp(found())], model_for=lambda card: scripted())
    with pytest.raises(ValueError, match="nothing provides harness.board, mcp.nowhere"):
        builder.build("researcher")


def test_capabilities_fold_in_order_and_approvals_see_every_tool(registry):
    registry.save(researcher(tools=("mcp.github.*",)))
    seen = []

    class Recording:
        def contribute(self, build):
            seen.append([t.name for t in build.tools])
            return Contribution()

    approvals = Approvals()
    captured = {}

    class Capture:
        def contribute(self, build):
            captured["approvals"] = approvals.contribute(build).middleware[0]
            return Contribution()

    class Sandboxed:
        def contribute(self, build):
            return Contribution(tools=(mcp_tool("sandbox", "execute", "edit"),))

    builder = AgentBuilder(registry, FLEET, [Sandboxed(), Recording(), Mcp(found()), Recording(), Capture()],
                           model_for=lambda card: scripted())
    builder.build("researcher")
    assert seen == [["sandbox_execute"], ["sandbox_execute", "github_get_file", "github_create_issue"]]
    assert captured["approvals"].attrs["github_create_issue"] == {"effect": "outward", "egress": ["*"]}


def test_a_deep_agent_runs_with_its_tools_and_context(registry):
    registry.save(researcher(tools=("mcp.searxng.*",)))
    model = scripted(("searxng_searxng_web_search", {"query": "sacks"}))
    builder = AgentBuilder(registry, FLEET, standard(found()), model_for=lambda card: model, backend=backend())
    agent = builder.build("researcher@1")
    messages = agent.invoke({"messages": [{"role": "user", "content": "Who leads in sacks?"}]})["messages"]
    assert next(m for m in messages if isinstance(m, ToolMessage)).text == "searxng:searxng_web_search"
    assert messages[-1].text == "done"
    small = replace(FLEET["nemotron-3.5-lightning"], window=65536)  # a 64K window, smaller than Deep Agents' caps
    part = Context().contribute(Build(registry.resolve("researcher"), small, model, backend=backend()))
    assert [m.name for m in part.middleware] == ["FilesystemMiddleware", "SummarizationMiddleware"]
    assert part.middleware[0]._tool_token_limit_before_evict == 7430  # the card's window, not Deep Agents' 20,000


def test_a_team_leader_runs_its_members_as_async_subagents(registry):
    registry.save(researcher())
    registry.save(AgentVersion(agent_id="reviewer", kind="deep-agent", description="Checks claims.", model=OMNI))
    team = registry.save(AgentVersion(agent_id="football", kind="team", description="Football research.",
                                      instructions="Plan, delegate, and check the answer.", model=SUPER,
                                      members=("researcher@latest", "reviewer@1")))
    builder = AgentBuilder(registry, FLEET, standard(), server_url="http://agent-server:2026",
                           member_headers={"X-Team": "football"}, model_for=lambda card: scripted(),
                           backend=backend())
    assert builder.member("researcher@latest") == {
        "name": "researcher", "description": "Reads and reports.", "graph_id": "researcher@1",
        "url": "http://agent-server:2026", "headers": {"X-Team": "football"}}
    registry.save(researcher(description="Reads more."))
    assert builder.member("researcher@latest")["graph_id"] == "researcher@2"  # resolved when the team is built
    assert builder.member("reviewer@1")["graph_id"] == "reviewer@1"
    leader = AgentBuilder(registry, FLEET, standard(), server_url="http://agent-server:2026", backend=backend(),
                          model_for=lambda card: scripted(("list_async_tasks", {}))).build(team.ref)
    messages = leader.invoke({"messages": [{"role": "user", "content": "Who leads in sacks?"}]})["messages"]
    listed = next(m for m in messages if isinstance(m, ToolMessage))
    assert listed.name == "list_async_tasks" and listed.status != "error"  # Deep Agents' async task tools
    with pytest.raises(ValueError, match="server_url"):
        AgentBuilder(registry, FLEET, standard(), model_for=lambda c: scripted(), backend=backend()).build(team.ref)


def echo_graph(agent):
    return f"graph for {agent.ref}"


def test_a_graph_kind_is_its_factory(registry):
    registry.save(AgentVersion(agent_id="echo", kind="graph", description="d", graph="test_agents:echo_graph"))
    assert AgentBuilder(registry, FLEET).build("echo") == "graph for echo@1"


def test_assemble_gives_local_subagents_the_subagent_middleware(monkeypatch):
    import deepagents
    made = {}
    monkeypatch.setattr(deepagents, "create_deep_agent", lambda **kwargs: made.update(kwargs) or "agent")
    marker = object()
    parts = [Contribution(tools=("t1",), middleware=("m1",), subagent_middleware=lambda: [marker]),
             Contribution(subagents=({"name": "analyst", "description": "d", "system_prompt": "p"},),
                          middleware=("m2",))]
    remote = {"name": "researcher", "description": "d", "graph_id": "researcher@1", "url": "http://x"}
    own = {"name": "coder", "description": "d", "system_prompt": "p", "model": "openai:gpt"}
    assert assemble("model", parts, subagents=[remote, own]) == "agent"
    assert made["tools"] == ["t1"] and made["middleware"] == ["m1", "m2"]
    analyst, sent_remote, sent_own = made["subagents"]
    assert analyst["middleware"] == [marker] and sent_remote == remote and sent_own == own
    assert made["context_schema"].__name__ == "RunContext"


def test_the_registry_source_lists_latest_and_builds_pinned_versions(registry):
    registry.save(researcher(skills=({"id": "research", "name": "Research", "description": "Finds things."},)))
    registry.save(researcher(description="Reads more."))
    builds = []
    builder = AgentBuilder(registry, FLEET, standard(), model_for=lambda card: builds.append(card) or scripted(),
                           backend=backend())
    source = RegistrySource(builder)
    assert source.listed() == [{"agent_id": "researcher", "name": "researcher", "description": "Reads more.",
                                "metadata": {"kind": "deep-agent", "version": 2, "model": OMNI, "arm": OMNI},
                                "skills": []}]
    assert (source.pin("researcher"), source.pin("researcher@latest"), source.pin("researcher@1")) == (
        "researcher@2", "researcher@2", "researcher@1")
    assert source.pin("ghost") is None and source.pin("researcher@9") is None and source.pin("Bad Ref") is None
    spec = source.spec("researcher@1")
    assert spec["agent_id"] == "researcher@1" and spec["description"] == "Reads and reports."
    assert spec["skills"] == [{"id": "research", "name": "Research", "description": "Finds things."}]
    assert hasattr(spec["graph"], "astream") and builds == [FLEET[OMNI]]


def test_the_source_names_each_agents_model_for_the_run_queue(registry):
    registry.save(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code"))
    registry.save(AgentVersion(agent_id="lead", kind="team", description="Leads.", members=("coder",)))
    source = RegistrySource(AgentBuilder(registry, FLEET, standard(), model_for=lambda card: scripted(),
                                         backend=backend()))
    arms = {entry["agent_id"]: source.arm(entry["metadata"]) for entry in source.listed()}
    assert arms == {"coder": "nemotron-3-super", "lead": "nemotron-3-super"}   # a route's home: its largest window
    assert source.arm({"model": OMNI}) == OMNI and source.arm({}) is None    # a graph picks its own: none
    assert asyncio.run(source.rooms(OMNI)) > 1000                            # no reading: every waiting run


def test_the_source_names_no_fleet_model_for_an_agent_on_the_frontier_alone(registry):
    """The run queue counts a fleet server's rooms by an agent's `arm`: an agent that runs on the provider's model has
    none, as a graph has none, and its route stays in its listing."""
    pytest.importorskip("langchain_nvidia_ai_endpoints")   # the builder makes the fleet's cards known to it
    from agent_harness.agents import ROUTES, Frontier, Route, Routes
    routes = Routes({**ROUTES, "haiku": Route("haiku", {"main": ("frontier",)})},
                    frontier=Frontier(model="anthropic:claude-haiku-5-5"))
    registry.save(AgentVersion(agent_id="ask", kind="deep-agent", description="Answers.", route="haiku"))
    registry.save(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code"))
    source = RegistrySource(AgentBuilder(registry, FLEET, standard(), model_for=lambda card: scripted(),
                                         backend=backend(), routes=routes))
    listed = {entry["agent_id"]: entry["metadata"] for entry in source.listed()}
    assert listed["ask"]["route"] == "haiku" and "arm" not in listed["ask"] and source.arm(listed["ask"]) is None
    assert source.arm(listed["coder"]) == SUPER                       # a mixed route's home is still its fleet model


def test_the_source_reads_windows_and_mcp_tools_at_startup(monkeypatch):
    import asyncio
    import importlib
    from dataclasses import replace

    from agent_harness.agents import serving
    fleet_module = importlib.import_module("agent_harness.context.fleet")  # the package's `fleet` is the function

    async def served(cards, **kwargs):
        return fleet_module.Served({n: replace(c, window=c.window // 2) for n, c in cards.items()}, {})

    async def load(servers, env=None):
        return found()

    monkeypatch.setattr(fleet_module, "served", served)
    monkeypatch.setattr("agent_harness.tools.load_mcp_tools", load)
    source = asyncio.run(serving.source(InMemoryStore(), env={"HARNESS_AGENT_SERVER": "http://agent-server:2026"}))
    assert source.builder.server_url == "http://agent-server:2026"
    assert source.builder.cards[OMNI].window == FLEET[OMNI].window // 2
    assert any(isinstance(c, Mcp) for c in source.builder.capabilities) and source.listed() == []


def test_a_record_this_release_cant_read_is_left_out_of_the_listing_not_the_others(caplog):
    """A newer release's profiles job can write a record (a new memory scope) before the server runs that release:
    the listing, and the server's health that reads it, keep every other agent."""
    from langgraph.store.memory import InMemoryStore

    from agent_harness.agents import AgentRegistry, AgentVersion
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="plain", kind="deep-agent", description="d", model="nemotron-3-nano-omni"))
    record = AgentVersion(agent_id="newer", kind="deep-agent", description="d", model="nemotron-3-nano-omni").as_record()
    record["memory"] = ["from-the-future"]
    registry.store.put(("agents", "newer"), "v1", record)
    registry.store.put(("agents", "newer"), "latest", {"version": 1})
    assert [a.agent_id for a in registry.agents()] == ["plain"]
    assert "newer is left out" in caplog.text
    import pytest
    with pytest.raises(ValueError, match="from-the-future"):
        registry.get("newer")
