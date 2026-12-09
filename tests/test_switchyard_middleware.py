"""Switchyard routing middleware against the real nemo-switchyard 0.3.0 algorithms, with models that answer locally."""

import asyncio

import pytest

pytest.importorskip("switchyard.libsy")
pytest.importorskip("langchain.agents")

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import Field
from switchyard.libsy import EscalationClassifierConfig, LlmClassifierConfig, TaskClassifierConfig, algorithms

from agent_harness.middleware import SwitchyardRoutingMiddleware
from agent_harness.middleware.switchyard import for_model, switchyard_request


class Model(BaseChatModel):
    """Answers with its name, or with `verdict` when asked for structured output, and keeps what it was sent."""

    model_name: str
    verdict: dict | None = None
    calls: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "test"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"from {self.model_name}"))])

    def with_structured_output(self, schema, **kwargs):
        def answer(messages):
            self.calls.append(messages)
            return self.verdict
        return RunnableLambda(answer)


def stage_router(**options):
    return algorithms.stage_router(picker="efficient_first", confidence_threshold=0.5, recent_window=3, **options)


ASK = [HumanMessage(content="Summarize the project.")]
FAILED_TOOL = [
    HumanMessage(content="Fix the build."),
    AIMessage(content="", tool_calls=[{"id": "c1", "name": "read_file", "args": {"path": "build.log"}}]),
    ToolMessage(content="CRITICAL: out of memory, process killed", tool_call_id="c1", status="error"),
]


def answer(routing, messages, model, system_prompt=None):
    agent = create_agent(model, middleware=[routing], system_prompt=system_prompt)
    return asyncio.run(agent.ainvoke({"messages": messages}))["messages"][-1]


def pair():
    return Model(model_name="sonnet"), Model(model_name="nemotron")


def test_a_simple_turn_goes_to_the_efficient_model():
    capable, efficient = pair()
    routing = SwitchyardRoutingMiddleware(stage_router(), {"capable": [capable], "efficient": [efficient]})
    reply = answer(routing, ASK, efficient)
    assert reply.text == "from nemotron" and not capable.calls
    decision = reply.response_metadata["switchyard"]
    assert decision["model"] == "nemotron" and decision["category"] == "efficient"
    assert decision["models"] == ["nemotron", "sonnet"] and decision["algorithm"] == "stage_router"
    assert decision["outcome_id"]


def test_a_failed_tool_sends_the_turn_to_the_capable_model():
    capable, efficient = pair()
    routing = SwitchyardRoutingMiddleware(stage_router(), {"capable": [capable], "efficient": [efficient]})
    reply = answer(routing, FAILED_TOOL, efficient)
    assert reply.text == "from sonnet" and not efficient.calls
    assert reply.response_metadata["switchyard"]["category"] == "capable"


def test_what_routing_adds_reaches_the_model():
    capable, efficient = pair()
    router = stage_router(capable_system_prompt="CAPABLE TIER", escalation_note="Escalated: take care.")
    routing = SwitchyardRoutingMiddleware(router, {"capable": [capable], "efficient": [efficient]})
    answer(routing, FAILED_TOOL, efficient, system_prompt="You are an agent.")
    sent = capable.calls[0]
    assert isinstance(sent[0], SystemMessage)
    assert sent[0].text.startswith("CAPABLE TIER") and "You are an agent." in sent[0].text
    assert isinstance(sent[-1], HumanMessage) and sent[-1].text == "Escalated: take care."
    assert isinstance(sent[2], AIMessage) and sent[2].tool_calls  # the conversation itself is untouched


def test_a_classifier_asks_the_judge_and_follows_it():
    capable, efficient = pair()
    judge = Model(model_name="judge", verdict={"crux": "a proof nobody has", "primary_rule": "none",
                                               "capability_boundary": "unsupported", "p_solve": 0.05})
    router = algorithms.llm_task_classifier(config=TaskClassifierConfig(0.5))
    routing = SwitchyardRoutingMiddleware(router, {"capable": [capable], "efficient": [efficient], "judge": [judge]})
    reply = answer(routing, [HumanMessage(content="Prove the Riemann hypothesis.")], efficient)
    assert len(judge.calls) == 1 and "forecaster" in judge.calls[0][0].text
    assert reply.text == "from sonnet"
    assert "judge" not in routing.categories["any"]


def test_escalation_keeps_the_efficient_answer_the_judge_approves():
    capable, efficient = pair()
    judge = Model(model_name="judge", verdict={"escalate": False, "reason": "The run is progressing."})
    router = algorithms.llm_classifier(LlmClassifierConfig.escalation(config=EscalationClassifierConfig(confirmations=1)))
    routing = SwitchyardRoutingMiddleware(router, {"capable": [capable], "efficient": [efficient], "judge": [judge]})
    reply = answer(routing, ASK, efficient)
    assert reply.text == "from nemotron"
    assert len(efficient.calls) == 1 and not capable.calls  # the served answer is the answer, not called twice
    assert reply.response_metadata["switchyard"]["evidence"]["source"] == "escalation"


def test_models_can_be_named():
    routing = SwitchyardRoutingMiddleware(stage_router(), {"capable": [("anthropic:claude", Model(model_name="x"))],
                                                           "efficient": [("local:omni", Model(model_name="x"))]})
    assert routing.categories == {"capable": ["anthropic:claude"], "efficient": ["local:omni"],
                                  "any": ["anthropic:claude", "local:omni"]}


def test_the_request_switchyard_reads():
    request = type("Request", (), {})()
    request.system_message = SystemMessage(content="Be brief.")
    request.messages = [HumanMessage(content=[{"type": "text", "text": "What is this?"},
                                              {"type": "image", "url": "https://example.com/a.png"}]),
                        *FAILED_TOOL[1:]]
    request.tools = []
    sent = switchyard_request(request)
    assert sent["instructions"] == [{"role": "system", "content": [{"type": "text", "text": "Be brief."}]}]
    assert sent["messages"][0]["content"][1] == {"type": "text", "text": "[image]"}
    assert sent["messages"][1]["content"] == [{"type": "tool_call", "id": "c1", "name": "read_file",
                                               "arguments": {"path": "build.log"}}]
    assert sent["messages"][2]["content"][0]["is_error"] is True


def test_another_models_provider_blocks_and_reasoning_stay_with_it():
    signed = AIMessage(content=[{"type": "thinking", "thinking": "plan", "signature": "sig"},
                                {"type": "text", "text": "Done."}],
                       response_metadata={"switchyard": {"model": "sonnet"}})
    thought = AIMessage(content="Reading the WAL page.", additional_kwargs={"reasoning": "Need the flush rule."},
                        response_metadata={"switchyard": {"model": "omni"}})
    assert for_model([signed], "sonnet")[0] is signed and for_model([thought], "omni")[0] is thought
    assert for_model([signed], "omni")[0].content == "Done."
    other = for_model([thought], "sonnet")[0]
    assert "reasoning" not in other.additional_kwargs and other.content == thought.content
