"""Routes by task type: the route table, agents on routes and kinds, and the routing middleware's picks (content,
context, failover, a judge per user turn)."""

import asyncio
import json
from dataclasses import replace

import pytest

pytest.importorskip("switchyard.libsy")
pytest.importorskip("deepagents")

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from langgraph.store.memory import InMemoryStore
from pydantic import Field

from agent_harness.agents import (
    ROUTES,
    AgentBuilder,
    AgentRegistry,
    AgentVersion,
    Build,
    Context,
    Contribution,
    Frontier,
    Options,
    Route,
    Routes,
    Routing,
    Typed,
)
from agent_harness.agents.capabilities import Platforms
from agent_harness.agents.routing import LIGHTNING, OMNI, SUPER
from agent_harness.context import FLEET, ModelCard
from agent_harness.middleware import SwitchyardRoutingMiddleware


class Model(BaseChatModel):
    """Answers with its name (or a scripted reply), records each call's messages and settings, and can fail."""

    model_name: str
    replies: list = Field(default_factory=list)
    verdicts: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)
    settings: list = Field(default_factory=list)
    fail: bool = False

    @property
    def _llm_type(self):
        return "test"

    def bind_tools(self, tools, **kwargs):
        kwargs.pop("tool_choice", None)
        return self.bind(**kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        self.settings.append(kwargs)
        if self.fail:
            raise ConnectionError(f"{self.model_name} is down")
        reply = self.replies.pop(0) if self.replies else AIMessage(content=f"from {self.model_name}")
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def with_structured_output(self, schema, **kwargs):
        def answer(messages):
            self.calls.append(messages)
            return self.verdicts.pop(0)
        return RunnableLambda(answer)


@tool
def lookup(query: str) -> str:
    """Look it up."""
    return f"found {query}"


def call(name, args):
    return AIMessage(content="", tool_calls=[{"id": f"c-{name}", "name": name, "args": args}])


class Skills(AgentMiddleware):
    """Stands in for Deep Agents' inner middleware (skills, memory), which add to the system prompt after routing."""

    def wrap_model_call(self, request, handler):
        return handler(self._add(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._add(request))

    @staticmethod
    def _add(request):
        text = (request.system_message.text if request.system_message else "") + "\nSKILLS: weekly-brief"
        return request.override(system_message=SystemMessage(content=text))


# A model for Switchyard's mechanics alone: it takes text and video, not images, and holds less than Omni.
CLIP = "clip-model"
TEST_CARDS = {**FLEET, CLIP: ModelCard(name=CLIP, url="http://clip.test/v1", window=262_144, output=32_768,
                                       modalities=("text", "video"))}


def cards(*names):
    return {name: TEST_CARDS[name] for name in names}


def run(routing, messages, *, tools=(), thread="t1", system_prompt="You are an agent."):
    agent = create_agent(Model(model_name="home"), tools=list(tools), middleware=[routing, Skills()],
                         system_prompt=system_prompt)

    async def go():
        out = await agent.ainvoke({"messages": messages}, {"configurable": {"thread_id": thread}})
        return out["messages"]
    return asyncio.run(go())


# The route table.

def test_the_routes_follow_the_task_types():
    assert ROUTES["plan"].models == (SUPER,) and ROUTES["research"].models == (LIGHTNING,)
    assert ROUTES["vision"].groups == {"vision": (OMNI,)}
    code = ROUTES["code"]
    assert code.algorithm == "stage" and code.groups == {"efficient": (OMNI,), "capable": (SUPER, "frontier")}
    assert code.judge == LIGHTNING
    task = ROUTES["task"]
    assert set(task.groups) == {"plan", "research", "vision", "code-easy", "code-hard"} and task.default == "plan"
    for bad in ({"groups": {"a": ("x",), "b": ("y",)}}, {"groups": {"a": ()}}, {"groups": {"judge": ("x",)}},
                {"groups": {"a": ("x",)}, "algorithm": "stage"}, {"groups": {"a": ("x",)}, "algorithm": "task"},
                {"groups": {"a": ("x",)}, "colour": "red"}, {"groups": {"a": ("x",)}, "algorithm": "vibes"}):
        with pytest.raises(ValueError):
            Route.from_dict("bad", bad)


def test_routes_are_deployed_and_the_frontier_model_joins_its_groups():
    env = {"HARNESS_ROUTES": json.dumps({"routes": {"marketing": {"groups": {"plan": [SUPER]}}},
                                         "kinds": {"deep-agent": "research"}}),
           "HARNESS_FRONTIER": json.dumps({"model": "anthropic:frontier-model", "window": 200000})}
    routes = Routes.from_env(env)
    assert routes.routes["marketing"].models == (SUPER,) and routes.kinds == {"team": "plan", "deep-agent": "research"}
    served = routes.served(routes.routes["code"], FLEET)
    assert [m.name for m in served["capable"]] == [SUPER, "frontier"] and isinstance(served["capable"][1], Frontier)
    assert routes.home(routes.routes["code"], FLEET).name == SUPER          # the largest fleet window
    assert routes.home(routes.routes["vision"], FLEET).name == OMNI
    wide = Routes(frontier=Frontier(model="anthropic:frontier-model", window=2_000_000))
    assert wide.home(ROUTES["code"], FLEET).name == SUPER                   # a mixed route's home stays on the fleet
    plain = Routes()
    assert [m.name for m in plain.served(ROUTES["code"], FLEET)["capable"]] == [SUPER]  # no frontier deployed
    with pytest.raises(LookupError):
        plain.served(ROUTES["vision"], cards(SUPER))
    with pytest.raises(ValueError):
        Routes(kinds={"team": "nowhere"})
    with pytest.raises(ValueError):
        Frontier(model="no-provider")


def test_an_agent_runs_on_its_route_or_its_kinds():
    routes = Routes()
    coder = AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code")
    lead = AgentVersion(agent_id="lead", kind="team", description="Leads.", members=("coder",))
    pinned = AgentVersion(agent_id="pinned", kind="deep-agent", description="d", model=OMNI)
    assert routes.route_for(coder).name == "code" and routes.route_for(lead).name == "plan"
    assert routes.route_for(pinned) is None
    with pytest.raises(LookupError):
        routes.route_for(AgentVersion(agent_id="x", kind="deep-agent", description="d", route="nowhere"))
    with pytest.raises(ValueError):
        Routes(kinds={}).route_for(AgentVersion(agent_id="x", kind="deep-agent", description="d"))


def test_the_builder_runs_a_routed_agent_on_its_home_model_with_the_route():
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code"))
    registry.save(AgentVersion(agent_id="lead", kind="team", description="Leads.", members=("coder",)))
    built = []

    def model_for(card):
        built.append(card.name)
        return Model(model_name=card.name)
    builder = AgentBuilder(registry, FLEET, [Routing()], model_for=model_for, server_url="http://aps:2026")
    builder.build("coder")
    assert built == [SUPER, OMNI, LIGHTNING]   # home (the largest window), the efficient model, the judge
    built.clear()
    builder.build("lead")
    assert built == [SUPER]                    # the plan route is one model: no routing


def test_the_routing_capability_wires_the_route():
    routes = Routes(frontier=Frontier(model="anthropic:frontier-model"))
    home = Model(model_name=SUPER)
    agent = AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code")
    frontier = Model(model_name="frontier")
    build = Build(agent, FLEET[SUPER], home, route=routes.routes["code"], routes=routes, cards=FLEET,
                  model_for=lambda card: Model(model_name=card.name))
    original = Frontier.chat_model
    Frontier.chat_model = lambda self: frontier
    try:
        routing = Routing().contribute(build).middleware[1]
    finally:
        Frontier.chat_model = original
    assert routing.categories["efficient"] == [OMNI] and routing.categories["capable"] == [SUPER, "frontier"]
    assert routing.categories["judge"] == [f"judge:{LIGHTNING}"] and routing.models[SUPER] is home
    assert set(routing.cards) == {OMNI, SUPER, "frontier"}
    one = Build(agent, FLEET[SUPER], home, route=ROUTES["plan"], routes=routes, cards=FLEET)
    empty, retries, breaker, images = Routing().contribute(one).middleware
    assert type(empty).__name__ == "ReplyText" and type(retries).__name__ == "ModelRetryMiddleware"
    assert type(breaker).__name__ == "EndpointCircuitBreaker" and type(images).__name__ == "ChatImages"


# Picking a model within a group.

def vision(**models):
    clip, omni = models.get("clip") or Model(model_name=CLIP), models.get("omni") or Model(model_name=OMNI)
    return SwitchyardRoutingMiddleware(None, {"vision": [(CLIP, clip), (OMNI, omni)]}, cards=cards(CLIP, OMNI)), clip, omni


def test_a_call_goes_to_the_first_model_that_takes_its_content():
    routing, _clip, omni = vision()
    reply = run(routing, [HumanMessage(content="Describe the clip.")])[-1]
    assert reply.text == f"from {CLIP}" and not omni.calls
    image = HumanMessage(content=[{"type": "text", "text": "What is this?"},
                                  {"type": "image", "url": "https://example.com/a.png"}])
    reply = run(routing, [image])[-1]
    assert reply.text == f"from {OMNI}"        # the clip model takes video, not images
    decision = reply.response_metadata["switchyard"]
    assert decision["group"] == "vision" and decision["algorithm"] == "fixed"
    assert decision["passed"] == [{"model": CLIP, "reason": "content"}]
    assert "SKILLS" in omni.calls[0][0].text   # the inner middleware still add to the model's prompt


def test_a_call_goes_to_a_model_whose_window_holds_it_and_on_when_one_fails():
    routing, _clip, _omni = vision()
    long = HumanMessage(content="x " * 480_000)  # ~240k tokens: past the clip model's 229,376, inside Omni's 241,664
    reply = run(routing, [long])[-1]
    assert reply.text == f"from {OMNI}"
    assert reply.response_metadata["switchyard"]["passed"] == [{"model": CLIP, "reason": "context"}]
    routing, _clip, _omni = vision(clip=Model(model_name=CLIP, fail=True))
    reply = run(routing, [HumanMessage(content="Describe the clip.")])[-1]
    assert reply.text == f"from {OMNI}"
    passed = reply.response_metadata["switchyard"]["passed"]
    assert passed[0]["model"] == CLIP and passed[0]["reason"].startswith("failed: ConnectionError")


# A judge per user turn.

def task_routing(verdicts):
    route = ROUTES["task"]
    models = {name: Model(model_name=name) for name in route.models if name != "frontier"}
    judge = Model(model_name="judge", verdicts=[{"task_type": v} for v in verdicts])
    categories = {g: [(m, models[m]) for m in ms if m in models] for g, ms in route.groups.items()}
    routing = SwitchyardRoutingMiddleware(route.switchyard(), {**categories, "judge": [("judge", judge)]},
                                          cards=cards(*models))
    return routing, models, judge


def test_the_judge_labels_each_user_turn_once_and_its_tool_calls_stay_put():
    routing, models, judge = task_routing(["research", "code-hard"])
    models[LIGHTNING].replies = [call("lookup", {"query": "sack leaders"}), AIMessage(content="Myles Garrett.")]
    messages = run(routing, [HumanMessage(content="Who leads the league in sacks?")], tools=[lookup], thread="a")
    assert messages[-1].text == "Myles Garrett." and len(judge.calls) == 1   # two calls, one verdict
    assert [m.response_metadata["switchyard"]["group"] for m in messages if isinstance(m, AIMessage)] == \
        ["research", "research"]
    assert not models[SUPER].calls
    follow = [*messages, HumanMessage(content="Now refactor the stats parser for speed.")]
    reply = run(routing, follow, tools=[lookup], thread="a")[-1]
    assert len(judge.calls) == 2 and reply.text == f"from {SUPER}"
    assert reply.response_metadata["switchyard"]["group"] == "code-hard"


def test_a_deep_agent_on_the_code_route_answers_on_omni():
    from agent_harness.agents import Context
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code",
                               instructions="You write code."))
    models = {}

    def model_for(card):
        models.setdefault(card.name, []).append(Model(model_name=card.name))
        if card.name == LIGHTNING:  # the judge
            models[card.name][-1].verdicts = [{"crux": "a rename", "primary_rule": "none",
                                               "capability_boundary": "supported", "p_solve": 0.9}] * 4
        return models[card.name][-1]
    graph = AgentBuilder(registry, FLEET, [Context(), Routing()], model_for=model_for).build("coder")

    async def go():
        out = await graph.ainvoke({"messages": [{"role": "user", "content": "Rename the helper."}]},
                                  {"configurable": {"thread_id": "coder-1"}})
        return out["messages"]
    reply = asyncio.run(go())[-1]
    assert reply.text == f"from {OMNI}" and reply.response_metadata["switchyard"]["group"] == "efficient"
    assert "You write code." in models[OMNI][0].calls[0][0].text
    assert not models[SUPER][0].calls          # Super is the home model (context and summaries); Omni answered


# A route whose only model is the frontier: the agent runs on the provider's model and nothing on the fleet.

HAIKU_ENV = {
    "HARNESS_FRONTIER": json.dumps({"model": "anthropic:claude-haiku-5-5", "window": 200000, "output": 16384,
                                    "modalities": ["text", "image"], "settings": {"output_config": {"effort": "low"}}}),
    "HARNESS_ROUTES": json.dumps({"routes": {"haiku": {"groups": {"main": ["frontier"]}}}}),
}


def ask_agent(**changes):
    return AgentVersion(**{"agent_id": "ask", "kind": "deep-agent", "description": "Answers.", "route": "haiku",
                           "instructions": "You answer.", **changes})


class FleetSpy:
    """`model_for` for a build that must not make a fleet model: it keeps the cards asked for, and answers them."""

    def __init__(self):
        self.asked = []

    def __call__(self, card):
        self.asked.append(card.name)
        return Model(model_name=card.name)


def test_a_route_on_the_frontier_alone_is_valid_and_the_frontier_is_its_home():
    routes = Routes.from_env(HAIKU_ENV)
    haiku = routes.routes["haiku"]
    assert haiku.algorithm == "fixed" and haiku.models == ("frontier",) and haiku.judge is None and haiku.frontier_only
    assert not ROUTES["code"].frontier_only and not ROUTES["plan"].frontier_only
    home = routes.home(haiku, FLEET)
    assert home is routes.frontier and isinstance(home, Frontier) and home.name == "frontier"
    assert (home.window, home.output, home.modalities, home.max_input_tokens()) == (
        200_000, 16_384, ("text", "image"), 183_616)
    assert dict(home.settings) == {"output_config": {"effort": "low"}}      # Anthropic's own, as the deployment wrote it
    assert not {"prompt_suffix", "tool_descriptions", "sampling", "excluded_tools"} & set(vars(home))
    assert routes.home(haiku, {}) is home                                    # no fleet card is needed for it
    assert routes.judge(haiku, FLEET) is None
    assert [m.name for m in routes.served(haiku, {})["main"]] == ["frontier"]
    with pytest.raises(LookupError, match="no served model"):                # no frontier deployed: no home
        Routes(routes=routes.routes).home(haiku, FLEET)
    for judged in ({"groups": {"a": ["frontier"]}, "judge": LIGHTNING},
                   {"groups": {"a": ["frontier"]}, "algorithm": "task", "judge": LIGHTNING, "default": "a"},
                   {"groups": {"efficient": ["frontier"], "capable": ["frontier"]}, "algorithm": "stage"}):
        with pytest.raises(ValueError, match="frontier model alone"):
            Route.from_dict("bad", judged)
    assert Route.from_dict("mixed", {"groups": {"a": ["frontier", SUPER]}, "judge": LIGHTNING}).judge == LIGHTNING


def test_an_agent_on_the_frontier_alone_is_built_on_it_and_nothing_is_made_on_the_fleet(monkeypatch):
    frontier = Model(model_name="frontier")
    monkeypatch.setattr(Frontier, "chat_model", lambda self: frontier)
    routes = Routes.from_env(HAIKU_ENV)
    registry = AgentRegistry(InMemoryStore())
    registry.save(ask_agent())
    spy, seen = FleetSpy(), []

    class Capture:
        def contribute(self, build):
            seen.append(build)
            return Contribution()
    builder = AgentBuilder(registry, FLEET, [Capture(), Context(), Typed(), Platforms(), Routing()], model_for=spy,
                           routes=routes, grader=SUPER)   # the deployment's grader is a fleet card
    graph = builder.build("ask")
    reply = graph.invoke({"messages": [{"role": "user", "content": "Who built this?"}]},
                         {"configurable": {"thread_id": "t"}})["messages"][-1]
    assert reply.text == "from frontier" and len(frontier.calls) == 1 and "You answer." in frontier.calls[0][0].text
    assert spy.asked == []                                                   # no judge, grader, fallback or fleet home

    # What every capability saw: the frontier as the card and the model, and no way to a fleet model.
    (build,) = seen
    assert build.frontier_only and build.card is routes.frontier and build.model is frontier
    assert build.model_for(routes.frontier) is frontier
    with pytest.raises(ValueError, match="frontier model alone"):
        build.model_for(FLEET[OMNI])
    sizing = Context().contribute(build).middleware
    summarizer = next(m for m in sizing if m.name == "SummarizationMiddleware")
    summarizing = summarizer._lc_helper._summary_model
    while hasattr(summarizing, "bound"):
        summarizing = summarizing.bound
    assert summarizing is frontier                                           # the summaries are the frontier's
    assert summarizer._lc_helper.trigger == ("tokens", int(0.85 * 183_616))  # its window, less the reply's reserve
    assert summarizer._lc_helper.keep == ("tokens", int(0.10 * 183_616))
    names = [type(m).__name__ for m in Routing().contribute(build).middleware]
    assert names == ["ReplyText", "ModelRetryMiddleware", "EndpointCircuitBreaker", "ChatImages"]   # no fallback
    (grader,) = [m for m in Platforms().contribute(build).middleware if type(m).__name__ == "TeamGrader"]
    assert grader._model is frontier                                         # not HARNESS_GRADER's fleet card
    assert Typed().contribute(build).middleware == ()                        # no head: a provider's model has no logprobs
    contract = {"contract_id": "ask.next", "replies": {"a": {"text": "A"}, "b": {"text": "B"}},
                "slots": [{"name": "response", "cue": "\nNext:", "choices": [["a", " a"], ["b", " b"]]}]}
    with pytest.raises(ValueError, match="frontier model alone"):
        Typed().contribute(replace(build, agent=ask_agent(typed=contract)))
    tuned = replace(build, agent=ask_agent(middleware={"tool_selector": {"max_tools": 3}, "rubric": {"rubric": "Ok."}}))
    assert {m.name for m in Options().contribute(tuned).middleware} >= {"LLMToolSelectorMiddleware", "RecordRubric"}
    named = replace(build, agent=ask_agent(middleware={"rubric": {"rubric": "Ok.", "model": OMNI}}))
    with pytest.raises(ValueError, match="frontier model alone"):           # a fleet model the record names is refused
        Options().contribute(named)
    assert spy.asked == []


def test_a_route_that_mixes_the_fleet_and_the_frontier_is_as_it_was(monkeypatch):
    """The frontier joining a group changes nothing for an agent that has a fleet model: its home, its judge, its
    routing and its fleet-made models are what they were."""
    frontier = Model(model_name="frontier")
    monkeypatch.setattr(Frontier, "chat_model", lambda self: frontier)
    routes = Routes(frontier=Frontier(model="anthropic:claude-haiku-5-5", window=2_000_000))
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code"))
    spy = FleetSpy()
    graph = AgentBuilder(registry, FLEET, [Routing()], model_for=spy, routes=routes).build("coder")
    assert spy.asked == [SUPER, OMNI, LIGHTNING] and graph is not None       # home, efficient, judge: the frontier is Super's spare
    home = routes.home(ROUTES["code"], FLEET)
    build = Build(AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code"), home,
                  Model(model_name=SUPER), route=ROUTES["code"], routes=routes, cards=FLEET, model_for=spy)
    assert not build.frontier_only
    routing = Routing().contribute(build).middleware[1]
    assert routing.categories["capable"] == [SUPER, "frontier"] and routing.models["frontier"] is frontier
