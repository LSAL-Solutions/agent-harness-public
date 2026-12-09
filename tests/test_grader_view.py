"""The grader reads the agent's final answer whole: Deep Agents cuts each transcript message it shows its grader to
4,000 characters, and a Quantlay report runs 9,000-12,000, so every report ended max_iterations_reached, unpublished
(2026-10-15). `WholeFinalAnswer` hands the answer over in parts within the cut."""

import json

from deepagents.middleware.rubric import _MAX_TRANSCRIPT_CHARS_PER_MESSAGE as CUT
from deepagents.middleware.rubric import _build_grader_transcript
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent_harness.middleware.grader_view import WholeFinalAnswer

REPORT = json.dumps({"gameId": "2026_06_SEA_DEN", "checkpoint": "pregame",
                     "sections": [{"title": f"Section {i}", "body": "x" * 900} for i in range(11)]})


def run(answer):
    return [HumanMessage("Write the game's report."),
            AIMessage("", tool_calls=[{"name": "read_documents", "args": {"path": "games"}, "id": "c1"}]),
            ToolMessage("y" * 9_000, tool_call_id="c1"),
            AIMessage(answer, name="quantlay-research-team")]


def reassembled(messages):
    return "".join(m.content.split("\n", 1)[1] for m in messages if m.content.startswith("(final answer, part"))


def test_the_sdk_cuts_a_long_answer_and_the_grader_now_reads_it_whole():
    assert len(REPORT) > 2 * CUT
    assert REPORT not in _build_grader_transcript(run(REPORT))          # as it was: cut at 4,000
    shown = WholeFinalAnswer()(run(REPORT))
    assert reassembled(shown) == REPORT                                 # every character, in order
    parts = [m for m in shown if m.content.startswith("(final answer, part")]
    assert all(len(m.content) <= CUT for m in parts) and len(parts) >= 3
    assert all(m.name == "quantlay-research-team" for m in parts)
    transcript = _build_grader_transcript(shown)
    assert transcript.count("...(truncated)") == 1                      # only the tool's long output is still cut
    assert all(part.content in transcript for part in parts)


def test_a_short_answer_and_a_run_without_one_are_shown_as_they_are():
    short = run('{"gameId": "2026_06_SEA_DEN"}')
    assert WholeFinalAnswer()(short) == short
    working = run(REPORT)[:3]                                           # still calling tools: no final answer yet
    assert WholeFinalAnswer()(working) == working


def test_the_final_answer_is_the_last_reply_that_calls_no_tool():
    messages = [*run(REPORT), AIMessage("", tool_calls=[{"name": "ls", "args": {}, "id": "c2"}])]
    at, answer = WholeFinalAnswer.final(messages)
    assert at == 3 and answer.content == REPORT
