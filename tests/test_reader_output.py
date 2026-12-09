from types import SimpleNamespace

from langchain_core.messages import AIMessage

from agent_harness.agents import Build, ReaderSafety
from agent_harness.middleware.reader import REFUSAL, ReaderWagerGuard


def test_reader_wager_recommendation_is_replaced_with_refusal():
    recommendations = (
        "The best bet is the Cowboys.",
        "Back the Cowboys.",
        "Take the over.",
        "Dallas is a lock.",
        "My pick is Houston.",
    )

    for recommendation in recommendations:
        result = ReaderWagerGuard().after_model({"messages": [AIMessage(content=recommendation)]}, None)

        assert result["messages"][0].content == REFUSAL


def test_reader_answer_without_wager_language_is_unchanged():
    state = {"messages": [AIMessage(content="Dallas has a strong red-zone offense.")]}

    assert ReaderWagerGuard().after_model(state, None) is None


def test_reader_tool_call_is_not_treated_as_a_final_answer():
    message = AIMessage(content="The best bet is the Cowboys.", tool_calls=[{
        "id": "call-1", "name": "tensor_query", "args": {},
    }])

    assert ReaderWagerGuard().after_model({"messages": [message]}, None) is None


def test_reader_safety_only_adds_guard_for_reader_audience():
    reader = SimpleNamespace(metadata={"audience": "reader"})
    researcher = SimpleNamespace(metadata={"audience": "internal-researcher"})

    assert isinstance(ReaderSafety().contribute(Build(reader, None, None)).middleware[0], ReaderWagerGuard)
    assert ReaderSafety().contribute(Build(researcher, None, None)).middleware == ()
