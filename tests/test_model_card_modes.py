"""No effort levels: every model runs in the one mode its model card runs by default. A route builds each of its
models, its judge included, from the card alone; the frontier model takes the deployment's own provider settings;
and a leader's members get its token, never an effort."""

from typing import Any

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables.config import var_child_runnable_config

from agent_harness.agents import AgentVersion, Build, Routing, RunHeaders
from agent_harness.agents.routing import LIGHTNING, SUPER, Frontier, Routes
from agent_harness.context import FLEET


class Card(BaseChatModel):
    """A fleet model as its card makes it."""

    model: str
    calls: Any = None

    @property
    def _llm_type(self):
        return "card"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=AIMessage("done"))])


def test_a_route_builds_every_model_and_its_judge_from_the_card_alone():
    made = []

    def model_for(card):
        made.append(card.name)
        return Card(model=card.name)

    original = Frontier.chat_model
    Frontier.chat_model = lambda self: made.append("frontier") or Card(model="frontier-model")
    try:
        routes = Routes(frontier=Frontier(model="anthropic:frontier-model"))
        agent = AgentVersion(agent_id="coder", kind="deep-agent", description="Codes.", route="code")
        build = Build(agent, FLEET[SUPER], Card(model=SUPER), route=routes.routes["code"], routes=routes,
                      cards=FLEET, model_for=model_for)
        part = Routing().contribute(build)
    finally:
        Frontier.chat_model = original
    assert LIGHTNING in made and "frontier" in made
    assert [type(m).__name__ for m in part.middleware][:3] == ["ReplyText", "SwitchyardRoutingMiddleware",
                                                              "ModelRetryMiddleware"]
    assert part.subagent_middleware is None   # nothing to carry to a local subagent: it runs on its own card


def test_a_record_saved_with_an_effort_still_reads():
    from agent_harness.agents.records import AgentVersion as Record
    saved = Record(agent_id="planner", kind="deep-agent", description="Plans.", model=SUPER).as_record()
    assert "effort" not in saved
    assert Record.from_record({**saved, "effort": "high"}).model == SUPER


def test_lightning_thinks_as_its_card_says():
    lightning = FLEET[LIGHTNING]
    assert "thinking_token_budget" not in lightning.request()   # thinking on, no budget: the card's default
    assert lightning.request()["chat_template_kwargs"]["enable_thinking"] is True
    assert lightning.output == 16000


def test_omni_thinks_with_its_cards_reasoning_budget_and_grace():
    omni = FLEET["nemotron-3-nano-omni"]
    assert omni.request()["thinking_token_budget"] == 16384 + 1024
    assert omni.request()["thinking_token_budget"] < omni.output < omni.window


def test_super_runs_its_cards_default_mode_with_room_to_reason():
    super_ = FLEET[SUPER]
    assert "low_effort" not in super_.request().get("chat_template_kwargs", {})   # full thinking, its normal mode
    assert super_.timeout_seconds == 1800


def test_the_frontier_model_takes_the_deployments_provider_settings(monkeypatch):
    assert Frontier(model="anthropic:claude-model").settings == {}
    with pytest.raises(ValueError):
        Frontier(model="anthropic:claude-model", settings=["effort"])
    with pytest.raises(ValueError, match="settings"):   # an old deployment is told what to set instead
        Routes.from_env({"HARNESS_FRONTIER": '{"model": "openai:gpt-model", "efforts": {"low": {"x": 1}}}'})
    deployed = Routes.from_env({"HARNESS_FRONTIER": '{"model": "anthropic:claude-model", '
                                                    '"settings": {"effort": "high"}}'}).frontier
    assert deployed.settings == {"effort": "high"}

    pytest.importorskip("langchain_anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    # Through LangChain's init_chat_model to the request Anthropic gets: the provider's own effort, as deployed.
    model = deployed.chat_model()
    model = model.model_copy(update={"profile": {"reasoning_effort_levels": ["low", "medium", "high", "xhigh", "max"]}})
    payload = model._get_request_payload([HumanMessage("Fix the failing test.")])
    assert payload["output_config"]["effort"] == "high" and payload["thinking"]["type"] == "adaptive"
    assert payload["max_tokens"] == deployed.output
    plain = Frontier(model="anthropic:claude-model").chat_model()
    assert "output_config" not in plain._get_request_payload([HumanMessage("Hi.")])


def test_a_leaders_token_goes_to_its_members_runs_and_no_effort_does():
    headers = RunHeaders({"X-Fixed": "1"})
    assert dict(headers) == {"X-Fixed": "1"}
    reset = var_child_runnable_config.set({"configurable": {"aps_run_token": "tok", "effort": "high"}})
    try:
        assert dict(headers) == {"X-Fixed": "1", "Authorization": "Bearer tok"}
    finally:
        var_child_runnable_config.reset(reset)
