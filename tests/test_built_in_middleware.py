"""LangChain's and Deep Agents' built-in middleware where the harness puts them: recovery on every agent, the to-do
list where planning happens, no general-purpose subagent on the fleet, the record's opt-in middleware, leaders that
follow members waiting for a person, and NVIDIA's parallel compiler for code-defined graphs."""

import asyncio
import json
import sys
import time
from types import ModuleType, SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from langchain.agents.middleware.types import ModelRequest
from langchain_anthropic import ChatAnthropic
from langchain_core.exceptions import ModelInvalidRequestError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from pydantic import Field
from test_agents import echo_graph, researcher, scripted  # noqa: F401  (echo_graph: the graph kind's factory)
from test_policy_approvals import read_page, send_email

from agent_harness.agents import (
    ROUTES,
    AgentBuilder,
    AgentRegistry,
    AgentVersion,
    Approvals,
    Build,
    Context,
    Emulated,
    Mcp,
    Options,
    Planning,
    Routes,
    Routing,
    ToolErrors,
    ToolRetries,
    standard,
)
from agent_harness.context import FLEET, chat_model
from agent_harness.middleware import recovery
from agent_harness.middleware.options import FrontierToolSearch, RecordRubric
from agent_harness.middleware.recovery import transient
from agent_harness.tools import McpTools

OMNI, LIGHTNING, SUPER = "nemotron-3-nano-omni", "nemotron-3.5-lightning", "nemotron-3-super"


@pytest.fixture
def registry():
    return AgentRegistry(InMemoryStore())


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda seconds: None)  # the retries' backoff
    with recovery._ENDPOINT_CIRCUITS_LOCK:
        recovery._ENDPOINT_CIRCUITS.clear()


class Recording(BaseChatModel):
    """Answers from its script, keeps what it was sent, and fails while `down` says so."""

    script: list = Field(default_factory=list)
    seen: list = Field(default_factory=list)
    down: int = 0
    failures: list = Field(default_factory=list)
    choices: list = Field(default_factory=list)   # each binding's tool_choice

    @property
    def _llm_type(self):
        return "recording"

    def bind_tools(self, tools, **kwargs):
        self.choices.append(kwargs.get("tool_choice"))
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        if self.failures:
            raise self.failures.pop(0)
        if self.down:
            self.down -= 1
            raise Exception("[503] Service Unavailable\nthe server is restarting")  # ChatNVIDIA's form
        message = self.script.pop(0) if self.script else AIMessage(content=f"done by {self.name}")
        return ChatResult(generations=[ChatGeneration(message=message)])


def calls(*specs):
    return AIMessage(content="", tool_calls=[{"id": i, "name": n, "args": a} for i, n, a in specs])


def flaky(name, effect, failures, tries):
    """An MCP-shaped tool that raises a connection error `failures` times, counting its tries."""
    def run(path: str = "") -> str:
        """A tool."""
        tries.append(name)
        if tries.count(name) <= failures:
            raise ConnectionError("upstream reset; token=sk-secret")
        return f"{name} worked"
    tool = StructuredTool.from_function(run, name=f"github_{name}", description="A tool.")
    tool.metadata = {"harness": {"server": "github", "effect": effect, "egress": ["*"], "annotations_by": "server"}}
    return tool


def tool_messages(result):
    return {m.tool_call_id: m for m in result["messages"] if isinstance(m, ToolMessage)}


# Recovery, on every agent.

def test_only_a_failure_that_may_pass_is_retried():
    class ConnectError(Exception):  # httpx's, the MCP client's
        pass

    class Status(Exception):
        status_code = 502

    assert transient(TimeoutError()) and transient(ConnectionError()) and transient(ConnectError())
    for name in ("ClientConnectionError", "ClientConnectorError", "ClientOSError", "ServerDisconnectedError",
                 "ServerTimeoutError"):
        assert transient(type(name, (Exception,), {})())
    assert transient(Exception("[429] Too Many Requests")) and transient(Exception("[503] Service Unavailable"))
    assert transient(Status()) and transient(ModelRateLimitError("slow down"))
    caused = Exception()
    caused.__cause__ = ConnectionError()
    os_error = Exception()
    os_error.os_error = ConnectionError()
    assert transient(caused) and transient(os_error)
    assert not transient(Exception("[400] Bad Request")) and not transient(ValueError("bad arguments"))
    assert not transient(OSError("permission denied"))
    assert not transient(ModelInvalidRequestError("too long"))
    assert not recovery.model_retryable(TimeoutError())
    assert not recovery.model_retryable(type("SocketTimeoutError", (Exception,), {})())
    assert not recovery.model_retryable(Exception("[408] Request Timeout"))
    assert recovery.model_retryable(ModelRateLimitError("slow down"))
    assert recovery.model_retryable(Status())
    assert recovery.model_retryable(Exception("[429] Too Many Requests"))
    assert recovery.model_retryable(Exception("[503] Service Unavailable"))


def test_a_failing_tool_tells_the_model_and_only_read_tools_retry(registry):
    tries = []
    found = McpTools(tools=[flaky("get_file", "read", 1, tries), flaky("create_issue", "outward", 9, tries)])
    registry.save(researcher(tools=("mcp.github.*",)))
    model = Recording(script=[calls(("r", "github_get_file", {"path": "a"}),
                                    ("w", "github_create_issue", {"path": "b"}))])
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Mcp(found), ToolRetries(), Approvals(), Routing()],
                           model_for=lambda card: model)
    result = builder.build("researcher").invoke({"messages": [{"role": "user", "content": "go"}]})
    answers = tool_messages(result)
    assert answers["r"].content == "get_file worked" and tries.count("get_file") == 2    # read: retried once
    assert tries.count("create_issue") == 1                                               # outward: never retried
    assert answers["w"].status == "error" and "github_create_issue failed with ConnectionError" in answers["w"].text
    assert "sk-secret" not in answers["w"].text                                           # the message stays out
    assert result["messages"][-1].content == "done by None"                               # and the run goes on


def test_a_pinned_agent_retries_its_model_then_falls_back(registry):
    lightning, omni, super_ = Recording(down=9, name=LIGHTNING), Recording(name=OMNI), Recording(name=SUPER)
    models = {LIGHTNING: lightning, OMNI: omni, SUPER: super_}
    registry.save(researcher(model=LIGHTNING))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Approvals(), Routing()],
                           model_for=lambda card: models[card.name])
    result = builder.build("researcher").invoke({"messages": [{"role": "user", "content": "go"}]})
    assert result["messages"][-1].content == f"done by {OMNI}"        # Omni holds Lightning's window and content
    assert len(lightning.seen) == 3 and len(omni.seen) == 1 and not super_.seen  # then Omni, the smallest that does


def test_a_pinned_model_falls_back_after_one_timeout(registry):
    lightning, omni = (Recording(name=LIGHTNING, failures=[TimeoutError("read timed out")]), Recording(name=OMNI))
    models = {name: Recording(name=name) for name in FLEET}
    models.update({LIGHTNING: lightning, OMNI: omni})
    registry.save(researcher(model=LIGHTNING))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Approvals(), Routing()],
                           model_for=lambda card: models[card.name])
    result = builder.build("researcher").invoke({"messages": [{"role": "user", "content": "go"}]})
    assert result["messages"][-1].content == f"done by {OMNI}"
    assert len(lightning.seen) == 1 and len(omni.seen) == 1


def test_a_pinned_model_breaker_skips_it_on_later_calls(registry):
    lightning, omni = (Recording(name=LIGHTNING, failures=[TimeoutError()] * recovery.BREAKER_FAILURES),
                       Recording(name=OMNI))
    models = {name: Recording(name=name) for name in FLEET}
    models.update({LIGHTNING: lightning, OMNI: omni})
    registry.save(researcher(model=LIGHTNING))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Approvals(), Routing()],
                           model_for=lambda card: models[card.name]).build("researcher")
    for _ in range(recovery.BREAKER_FAILURES + 1):
        result = builder.invoke({"messages": [{"role": "user", "content": "go"}]})
        assert result["messages"][-1].content == f"done by {OMNI}"
    assert len(lightning.seen) == recovery.BREAKER_FAILURES and len(omni.seen) == recovery.BREAKER_FAILURES + 1


def test_a_routed_model_breaker_fails_over_on_later_calls(registry):
    from agent_harness.agents.routing import ROUTES, Route, Routes
    omni, super_ = (Recording(name=OMNI, failures=[TimeoutError()] * recovery.BREAKER_FAILURES), Recording(name=SUPER))
    models = {OMNI: omni, SUPER: super_}
    routes = Routes({**ROUTES, "pair": Route("pair", {"pair": (OMNI, SUPER)})})   # a group of two, Omni first
    registry.save(researcher(model=None, route="pair"))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Approvals(), Routing()], routes=routes,
                           model_for=lambda card: models[card.name]).build("researcher")
    for _ in range(recovery.BREAKER_FAILURES + 1):
        result = builder.invoke({"messages": [{"role": "user", "content": "go"}]})
        assert result["messages"][-1].content == f"done by {SUPER}"
    assert len(omni.seen) == recovery.BREAKER_FAILURES and len(super_.seen) == recovery.BREAKER_FAILURES + 1


def test_omni_has_no_fallback_since_none_takes_its_images_and_video():
    build = Build(researcher(), FLEET[OMNI], object(), cards=FLEET, model_for=lambda card: object())
    assert [type(m).__name__ for m in Routing().contribute(build).middleware] == [
        "ReplyText", "ModelRetryMiddleware", "EndpointCircuitBreaker", "ChatImages"]


# Claude Haiku 5.5 on the frontier alone: an agent whose route is `{"main": ["frontier"]}` calls Anthropic's API through
# `init_chat_model`, and nothing on the fleet.

HAIKU_ENV = {
    "HARNESS_FRONTIER": json.dumps({"model": "anthropic:claude-haiku-5-5", "window": 200000, "output": 16384,
                                    "modalities": ["text", "image"], "settings": {"output_config": {"effort": "low"}}}),
    "HARNESS_ROUTES": json.dumps({"routes": {"haiku": {"groups": {"main": ["frontier"]}}}}),
}
THINKING = {"type": "thinking", "thinking": "The visitor asks who built it; the notes say Leo.", "signature": "ErUBCkYI"}


def on_haiku(registry, *capabilities):
    """The `researcher` on the frontier alone, and the fleet models it was ever asked for."""
    registry.save(researcher(model=None, route="haiku"))
    asked = []
    graph = AgentBuilder(registry, FLEET, [ToolErrors(), Context(), Approvals(), *capabilities, Routing()],
                         model_for=lambda card: asked.append(card.name), routes=Routes.from_env(HAIKU_ENV),
                         grader=SUPER).build("researcher")
    return graph, asked


def test_haiku_runs_an_agent_on_the_frontier_alone_without_sampling_and_keeps_its_thinking(registry, anthropic_wire):
    pytest.importorskip("langchain_nvidia_ai_endpoints")   # the builder makes the fleet's cards known to it
    graph, asked = on_haiku(registry)
    again = {**THINKING, "thinking": "The listing is empty; the notes already answer.", "signature": "EpQBCkYI"}
    anthropic_wire.reply(THINKING, {"type": "tool_use", "id": "toolu_01", "name": "ls", "input": {"path": "/"}},
                         stop_reason="tool_use")
    anthropic_wire.reply(again, {"type": "text", "text": "Leo built it."})
    result = graph.invoke({"messages": [{"role": "user", "content": "Who built this?"}]})
    first, second = anthropic_wire.requests
    for request in (first, second):
        assert request["model"] == "claude-haiku-5-5" and request["max_tokens"] == 16_384
        assert request["output_config"] == {"effort": "low"}                       # the deployment's `settings`
        assert not {"temperature", "top_p", "top_k"} & set(request)                # Haiku 5.5 takes only the defaults
        assert request["messages"][-1]["role"] == "user"                           # and no prefill
    assert "task" not in {tool["name"] for tool in first["tools"]}                 # no general-purpose subagent
    assistant = next(m for m in second["messages"] if m["role"] == "assistant")
    assert assistant["content"][0] == THINKING                                     # the signed block goes back as it came
    assert result["messages"][-1].content[0] == again and result["messages"][-1].text == "Leo built it."
    assert asked == []


def test_a_failed_call_to_the_frontier_alone_retries_there_and_never_reaches_the_fleet(registry, anthropic_wire):
    pytest.importorskip("langchain_nvidia_ai_endpoints")   # the builder makes the fleet's cards known to it
    import anthropic
    import httpx
    graph, asked = on_haiku(registry)
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")

    def limited():
        return anthropic.RateLimitError("slow down", response=httpx.Response(429, request=request), body=None)
    anthropic_wire.fail(limited())
    anthropic_wire.reply({"type": "text", "text": "Leo built it."})
    assert graph.invoke({"messages": [{"role": "user", "content": "Who?"}]})["messages"][-1].text == "Leo built it."
    assert len(anthropic_wire.requests) == 2                                       # one retry, on the same model

    anthropic_wire.requests.clear()
    for _ in range(3):                                                             # the retries run out: the call fails
        anthropic_wire.fail(limited())
    with pytest.raises(anthropic.RateLimitError):
        graph.invoke({"messages": [{"role": "user", "content": "Who?"}]})
    assert len(anthropic_wire.requests) == 3 and asked == []                       # and no fleet model was ever asked


def test_a_reply_with_thinking_blocks_goes_through_reply_text_as_it_came():
    reply = AIMessage(content=[THINKING, {"type": "text", "text": "Leo built it."}])
    middleware = recovery.ReplyText()
    assert middleware.wrap_model_call(_recovery_request(), lambda request: reply) is reply
    assert asyncio.run(middleware.awrap_model_call(_recovery_request(), _ahandler(lambda request: reply))) is reply


PLACEHOLDER = "\n[{'type': 'text', 'text': ''}]"  # what Nemotron 3 Nano Omni writes for an empty reply


def _recovery_request(messages=(), state=None, tools=None, tool_choice=None):
    request = SimpleNamespace(messages=list(messages), state=state or {}, tools=tools, tool_choice=tool_choice)
    request.override = lambda **kwargs: _recovery_request(kwargs.get("messages", request.messages),
                                                          kwargs.get("state", request.state), request.tools,
                                                          kwargs.get("tool_choice", request.tool_choice))
    return request


# Lightning stops with no text, the call decided in its reasoning (LangSmith traces 79988129, 898f1581, 621fda75,
# issue fb668c6d): the retry makes it call.
LIGHTNING_REASONING = ("The error says it cannot open the file; maybe the working directory is different. The script "
                       "path is /skills/project-management/pm-skills/scripts/pm_goal_router.py. Let's execute.")


@pytest.mark.parametrize("reply", [AIMessage(content=""), AIMessage(content=PLACEHOLDER),
                                   AIMessage(content="I have the first six parts. Let me read the rest.",
                                             response_metadata={"finish_reason": "stop"})])
def test_a_blank_or_announce_only_reply_is_not_asked_for_again_but_is_logged(reply, caplog):
    """Owner, 2026-10-16: remove the guards. The reply comes back as it is (the model is called once, nothing is added
    to the conversation, no tool is forced) and the log says it was blank or announce-only, so how often can be seen."""
    middleware = recovery.ReplyText()
    seen = []

    def handler(request):
        seen.append(request)
        return reply

    with caplog.at_level("WARNING", logger=recovery.logger.name):
        result = middleware.wrap_model_call(_recovery_request([HumanMessage("go")]), handler)
        asynchronous = asyncio.run(middleware.awrap_model_call(_recovery_request([HumanMessage("go")]), _ahandler(handler)))
    assert len(seen) == 2 and [len(r.messages) for r in seen] == [1, 1] and all(r.tool_choice is None for r in seen)
    assert result.content == asynchronous.content == (
        "" if reply.content in ("", PLACEHOLDER) else reply.content)          # a placeholder is only ever cleared
    assert caplog.text.count("blank or announce-only reply") == 2


def _ahandler(handler):
    async def call(request):
        return handler(request)
    return call


def test_a_reply_with_a_tool_call_or_an_answer_is_not_logged(caplog):
    middleware = recovery.ReplyText()
    with caplog.at_level("WARNING", logger=recovery.logger.name):
        for reply in (AIMessage(content="", tool_calls=[{"id": "1", "name": "ls", "args": {}}]),
                      AIMessage(content="Four sacks and a safety.", response_metadata={"finish_reason": "stop"})):
            assert middleware.wrap_model_call(_recovery_request(), lambda request, reply=reply: reply).tool_calls == reply.tool_calls
    assert "blank or announce-only" not in caplog.text


def test_a_written_out_text_block_answer_is_normalized_without_retry():
    middleware = recovery.ReplyText()
    answer = "The notes are missing."
    written_out = AIMessage(content=f"[{{'type': 'text', 'text': '{answer}'}}]")
    seen = []

    result = middleware.wrap_model_call(_recovery_request(), lambda request: seen.append(request) or written_out)

    assert result.content == answer
    assert len(seen) == 1


@pytest.mark.parametrize("text", [
    "\n\nLet me continue reading the remaining skills and the truncated portions.",              # trace 01a12694
    "\n\nI've confirmed the initial batch of verifications. Now I'll check the hook scripts, examine conf.py, and "
    "investigate the code-search details for CUDACachingAllocator, FSDP2's sync pattern, and InputBuffer.",  # 3eff7cd8
    "\n\nThe skills directory is read-only for execution. Let me copy the script to a writable location and run it "
    "there to verify behavior.",                                                                    # 551b869f
])
def test_announced_steps_are_intent_only_wherever_the_reply_starts(text):
    assert recovery.intent_only(AIMessage(content=text, response_metadata={"finish_reason": "stop"}))


@pytest.mark.parametrize("text,metadata", [
    ("Wrote the notes. Let me know if you want more.", {"finish_reason": "stop"}),
    ("Let me summarize what I found. The skill works, and its scripts ran with exit code 0.", {"finish_reason": "stop"}),
    ("Read more in the attached report.", {"finish_reason": "stop"}),
    ("Let me read the rest", {"finish_reason": "length"}),                      # cut off: not an announcement
])
def test_an_answer_or_a_cut_off_reply_is_not_intent_only(text, metadata):
    assert not recovery.intent_only(AIMessage(content=text, response_metadata=metadata))


ANNOUNCED = "\n\nLet me continue reading the remaining skills and the truncated portions."


# Planning and subagents.

def test_team_leaders_and_the_plan_route_keep_a_to_do_list():
    lead = AgentVersion(agent_id="lead", kind="team", description="d", members=("researcher@1",))
    on_plan = Build(lead, FLEET[SUPER], object(), route=ROUTES["plan"])
    research = Build(researcher(model=None, route="research"), FLEET[LIGHTNING], object(), route=ROUTES["research"])
    assert [type(m).__name__ for m in Planning().contribute(on_plan).middleware] == ["TodoListMiddleware"]
    assert Planning().contribute(research).middleware == ()
    assert Planning().contribute(Build(researcher(), FLEET[OMNI], object())).middleware == ()


def test_agents_on_the_fleet_have_no_general_purpose_subagent(registry):
    registry.save(researcher())
    agent = AgentBuilder(registry, FLEET, [Approvals()]).build("researcher")   # the fleet's ChatNVIDIA model
    tools = agent.nodes["tools"].bound.tools_by_name
    assert "read_file" in tools and "task" not in tools


def test_standard_puts_each_where_it_belongs():
    assert [type(c).__name__ for c in standard()] == [
        "ToolErrors", "Sandbox", "Memory", "LangSmith", "ResearcherStatus", "Context", "Knowledge", "Retrieves", "Tensors", "Tuning", "Events",
        "Agents", "Changes", "Documents", "SkillTools", "Platforms", "Workflows", "Publishing", "Typed", "ToolRetries", "Planning", "Members", "Approvals", "ReaderSafety",
        "Options", "Routing"]


# What a record turns on.

def test_the_grader_replies_as_long_as_its_card_and_the_deployment_allow():
    """A grader capped below its reasoning ended every grade mid-thought (finish_reason=length, no verdict), so every
    rubric ended grader_error and no Quantlay report was published (2026-10-11): the grader is the chat model as it
    is, asking for no max_tokens like any call, so vLLM gives it the window less the prompt."""
    from agent_harness.context import FLEET, chat_model
    grader = chat_model(FLEET[SUPER])
    assert grader.max_tokens is None


def test_a_record_turns_on_each_optional_middleware():
    own, grader = Recording(name="own"), Recording(name="grader")
    agent = researcher(middleware={
        "model_call_limit": {"run_limit": 5},
        "tool_call_limit": [{"tool_name": "read_page", "run_limit": 2}, {"thread_limit": 20}],
        "pii": [{"pii_type": "email", "strategy": "redact"}],
        "context_editing": {"trigger": 50_000, "keep": 2, "exclude_tools": ["read_page"]},
        "tool_selector": {"max_tools": 3, "always_include": ["read_page"]},
        "rubric": {"rubric": "Cites a source.", "model": LIGHTNING, "max_iterations": 2},
    })
    build = Build(agent, FLEET[OMNI], own, tools=(read_page, send_email), cards=FLEET,
                  model_for=lambda card: grader)
    found = Options().contribute(build).middleware
    assert [m.name for m in found] == [
        "ModelCallLimitMiddleware", "ToolCallLimitMiddleware[read_page]", "ToolCallLimitMiddleware",
        "PIIMiddleware[email]", "ContextEditingMiddleware", "LLMToolSelectorMiddleware", "RecordRubric",
        "TeamGrader"]
    assert found[5].model is own and found[5].max_tools == 3       # no route: the agent's own model selects
    assert found[0].run_limit == 5 and found[4].edits[0].keep == 2
    assert found[-1]._model is grader     # a chat model still (no cap field here, so left as it is)
    from agent_harness.middleware.grader_view import WholeFinalAnswer
    assert isinstance(found[-1]._prepare_messages_for_grader, WholeFinalAnswer)   # the grader reads the answer whole
    for bad in ({"tool_call_limit": [{"tool_name": "ghost", "run_limit": 1}]},
                {"rubric": {"rubric": "r", "model": "ghost-model"}}):
        with pytest.raises(ValueError, match="ghost"):
            Options().contribute(Build(researcher(middleware=bad), FLEET[OMNI], own, tools=(read_page,),
                                       cards=FLEET, model_for=lambda card: grader))
    assert Options().contribute(Build(researcher(), FLEET[OMNI], own)).middleware == ()


def test_records_check_their_middleware():
    for bad, words in [({"nope": {}}, "isn't one of"), ({"model_call_limit": {}}, "thread_limit, run_limit"),
                       ({"pii": [{"pii_type": "email"}, {"pii_type": "email"}]}, "each pii_type once"),
                       ({"pii": {"pii_type": "x", "detector": "("}}, "regular expression"),
                       ({"rubric": {"model": SUPER}}, "rubric.rubric is text"),
                       ({"tool_search": {"tools": []}}, "tool_search names"),
                       ({"parallel": True}, "isn't one of")]:
        with pytest.raises(ValueError, match=words):
            researcher(middleware=bad)
    with pytest.raises(ValueError, match="parallel"):
        AgentVersion(agent_id="g", kind="graph", description="d", graph="m:f", middleware={"pii": {"pii_type": "x"}})
    assert researcher(middleware={"pii": {"pii_type": "email"}}).middleware == {"pii": [{"pii_type": "email"}]}


def test_limits_and_redaction_run_in_the_agent(registry):
    registry.save(researcher(middleware={"pii": {"pii_type": "email", "strategy": "redact"},
                                         "model_call_limit": {"run_limit": 1}}))
    model = Recording(script=[calls(("r", "read_page", {"url": "u"}))])
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Approvals(), Options(), Routing()],
                           model_for=lambda card: model)
    builder.build("researcher").invoke({"messages": [{"role": "user", "content": "mail bob@example.com"}]})
    [sent] = model.seen                                                   # one call, then the limit ends the run
    assert "bob@example.com" not in str(sent) and "[REDACTED_EMAIL]" in str(sent)


def test_tool_search_defers_tools_only_on_calls_that_can_search():
    search = FrontierToolSearch(searchable_tools=["read_page"])

    def request(model):
        return ModelRequest(model=model, messages=[], system_message=None, tool_choice=None,
                            tools=[read_page, send_email], response_format=None, state={"messages": []},
                            runtime=SimpleNamespace(config=None))

    fleet = request(chat_model(FLEET[SUPER]))
    assert search._prepare_request(fleet) is fleet                       # vLLM: every tool as it is
    narrowed = request(ChatAnthropic(model="claude-frontier", api_key="unused")).override(tools=[send_email])
    assert search._prepare_request(narrowed).tools == [send_email]       # a selector left read_page out
    frontier = search._prepare_request(request(ChatAnthropic(model="claude-frontier", api_key="unused")))
    *tools, server_search = frontier.tools
    assert server_search["name"] == "tool_search_tool_bm25"
    assert [t.extras.get("defer_loading") if t.extras else None for t in tools] == [True, None]


def test_a_records_rubric_is_the_runs_unless_it_brings_one():
    rubric = RecordRubric("Cites a source.")
    assert rubric.before_agent({"messages": []}, None) == {"rubric": "Cites a source."}
    assert rubric.before_agent({"messages": [], "rubric": "The run's own."}, None) is None


def test_a_bench_emulates_the_tools_it_names():
    own = Recording(name="own")
    build = Build(researcher(), FLEET[OMNI], own, cards=FLEET, model_for=lambda card: own)
    [emulator] = Emulated(["read_page"]).contribute(build).middleware
    assert type(emulator).__name__ == "LLMToolEmulator"


# A code-defined graph, compiled to run its independent steps at once.

def test_a_graph_kind_can_run_its_independent_steps_at_once(registry, monkeypatch):
    compiled = []
    package, compile_, graph = (ModuleType(n) for n in ("langchain_nvidia_langgraph",
                                                         "langchain_nvidia_langgraph.compile",
                                                         "langchain_nvidia_langgraph.graph"))
    compile_.compile_langgraph = lambda source, **kwargs: compiled.append((source, kwargs)) or "parallel graph"
    graph.OptimizationConfig = lambda **kwargs: kwargs
    for module in (package, compile_, graph):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    registry.save(AgentVersion(agent_id="pipeline", kind="graph", description="d", graph="test_agents:echo_graph",
                               middleware={"parallel": True}))
    assert AgentBuilder(registry, FLEET).build("pipeline") == "parallel graph"
    [(source, kwargs)] = compiled
    assert source == "graph for pipeline@1" and kwargs["optimization"] == {"enable_parallel": True}
    registry.save(AgentVersion(agent_id="pipeline", kind="graph", description="d", graph="test_agents:echo_graph"))
    assert AgentBuilder(registry, FLEET).build("pipeline") == "graph for pipeline@2"


# A team's leader, and members that stop for a person.

ASK = {"action_requests": [{"name": "send_email", "args": {"to": "ops@example.com"}, "description": "Email ops"}],
       "review_configs": [{"action_name": "send_email", "allowed_decisions": ["approve", "reject"]}]}


class Member:
    """A member's thread on the agent server, as the LangGraph SDK reads it (sync or async)."""

    def __init__(self, runs, thread, asynchronous=False):
        def listed(**kw):
            return runs[:kw.get("limit", 10)]

        def got(**kw):
            return thread

        async def alisted(**kw):
            return listed(**kw)

        async def agot(**kw):
            return got(**kw)
        def get_run(**kw):
            return next((run for run in runs if run.get("run_id") == kw.get("run_id")), runs[0])

        self.runs = SimpleNamespace(list=alisted if asynchronous else listed,
                                    get=get_run)
        self.threads = SimpleNamespace(get=agot if asynchronous else got)


def tracked(status="interrupted", run_id="r1"):
    return {"task_id": "t1", "agent_name": "researcher", "thread_id": "t1", "run_id": run_id, "status": status,
            "created_at": "", "last_checked_at": "", "last_updated_at": ""}


def checked(task, name="check_async_task"):
    """What Deep Agents' tool answers: its message and the task as it stored it."""
    from langgraph.types import Command
    return Command(update={"messages": [ToolMessage("{}", tool_call_id="k")], "async_tasks": {"t1": task}})


def member_waits(monkeypatch, client):
    import langgraph_sdk

    from agent_harness.middleware.members import MemberWaits
    made = []
    monkeypatch.setattr(langgraph_sdk, "get_sync_client", lambda **kw: made.append(kw) or client)
    monkeypatch.setattr(langgraph_sdk, "get_client", lambda **kw: made.append(kw) or client)
    spec = {"name": "researcher", "description": "Researcher", "graph_id": "researcher@1",
            "url": "http://agent-server:2026", "headers": {"Authorization": "Bearer run"}}
    return MemberWaits([spec]), made


def task_runtime(task=None):
    return SimpleNamespace(state={"async_tasks": {"t1": task or tracked("running")}}, tool_call_id="k")


def async_task_tool(waits, name):
    return next(tool for tool in waits.tools if tool.name == name)


class MemberServer:
    """The agent server as a member client sees it (sync or async): threads by metadata, and their runs."""

    def __init__(self, asynchronous=False):
        self.threads_made, self.runs_made = [], {}

        def search(metadata=None, limit=10, **kw):
            return [t for t in self.threads_made
                    if all(t["metadata"].get(k) == v for k, v in (metadata or {}).items())][:limit]

        def create_thread(metadata=None, **kw):
            thread = {"thread_id": f"m{len(self.threads_made) + 1}", "metadata": dict(metadata or {})}
            self.threads_made.append(thread)
            return thread

        def listed(thread_id, limit=10, **kw):
            return self.runs_made.get(thread_id, [])[:limit]

        def create_run(thread_id, assistant_id, input, **kw):
            run = {"run_id": f"{thread_id}-r{len(self.runs_made.get(thread_id, [])) + 1}", "assistant_id": assistant_id,
                   "input": input, "status": "running"}
            self.runs_made.setdefault(thread_id, []).insert(0, run)
            return run

        def of(f):
            async def call(*a, **kw):
                return f(*a, **kw)
            return call if asynchronous else f

        self.threads = SimpleNamespace(search=of(search), create=of(create_thread))
        self.runs = SimpleNamespace(list=of(listed), create=of(create_run))


def leader_call(call_id="call-1", thread="leader-thread"):
    return SimpleNamespace(state={"async_tasks": {}}, tool_call_id=call_id,
                           config={"configurable": {"thread_id": thread}})


@pytest.mark.parametrize("asynchronous", [False, True])
def test_a_member_starts_once_per_call_though_a_restart_runs_the_call_again(monkeypatch, asynchronous):
    import asyncio

    server = MemberServer(asynchronous)
    waits, _ = member_waits(monkeypatch, server)
    tool = async_task_tool(waits, "start_async_task")

    def start(runtime, description="Research skills/brainstorming"):
        args = {"description": description, "subagent_type": "researcher", "runtime": runtime}
        return asyncio.run(tool.coroutine(**args)) if asynchronous else tool.func(**args)

    first = start(leader_call())
    [task] = first.update["async_tasks"].values()
    assert (task["thread_id"], task["run_id"], task["agent_name"]) == ("m1", "m1-r1", "researcher")
    assert first.update["messages"][0].text == "Launched async subagent. task_id: m1"
    assert server.threads_made[0]["metadata"] == {"launched_by": "leader-thread:call-1"}
    assert server.runs_made["m1"][0]["input"] == {"messages": [{"role": "user",
                                                               "content": "Research skills/brainstorming"}]}
    # The leader goes on after a restart, and its step runs the same call again: the same member, no second one.
    again = start(leader_call())
    assert again.update["async_tasks"]["m1"]["run_id"] == "m1-r1"
    assert again.update["messages"][0].text == first.update["messages"][0].text
    assert (len(server.threads_made), len(server.runs_made["m1"])) == (1, 1)
    # A restart between the thread and its run: the call run again starts the run there.
    server.threads_made.append({"thread_id": "m2", "metadata": {"launched_by": "leader-thread:call-2"}})
    between = start(leader_call("call-2"))
    assert between.update["async_tasks"]["m2"]["run_id"] == "m2-r1"
    assert len(server.threads_made) == 2
    # Another call is another member.
    assert "m3" in start(leader_call("call-3")).update["async_tasks"]


def test_a_member_start_without_a_call_to_name_or_of_another_type_is_deep_agents_own(monkeypatch):
    server = MemberServer()
    waits, _ = member_waits(monkeypatch, server)
    tool = async_task_tool(waits, "start_async_task")
    unknown = tool.func(description="x", subagent_type="nobody", runtime=leader_call())
    assert unknown.startswith("Unknown async subagent type `nobody`")
    assert server.threads_made == []


@pytest.mark.parametrize("name,args", [("update_async_task", {"message": "More context"}),
                                        ("cancel_async_task", {})])
@pytest.mark.parametrize("status", ["running", "pending"])
def test_a_leader_cannot_interrupt_active_research_without_opt_in(monkeypatch, name, args, status):
    member = Member([{"run_id": "r1", "status": status}], {})
    waits, _ = member_waits(monkeypatch, member)
    member.runs.create = lambda **kw: pytest.fail("update interrupted the active researcher")
    member.runs.cancel = lambda **kw: pytest.fail("cancel interrupted the active researcher")
    result = async_task_tool(waits, name).func(task_id="t1", runtime=task_runtime(tracked(status)), **args)
    assert isinstance(result, ToolMessage)
    assert "researcher is still working" in result.text
    assert "interrupt=true" in result.text


@pytest.mark.parametrize("name,args", [("update_async_task", {"message": "New evidence", "interrupt": True}),
                                        ("cancel_async_task", {"interrupt": True})])
def test_a_leader_can_explicitly_interrupt_an_active_researcher(monkeypatch, name, args):
    from deepagents.middleware import async_subagents

    member = Member([{"run_id": "r1", "status": "running"}], {})
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    member.runs.create = lambda **kw: {"run_id": "r2"}
    member.runs.cancel = lambda **kw: None
    result = async_task_tool(waits, name).func(task_id="t1", runtime=task_runtime(), **args)
    assert isinstance(result, Command)
    assert ("Updated async subagent" if name == "update_async_task" else "Cancelled async subagent") in result.update[
        "messages"][0].text


def _started(minutes_ago):
    from datetime import UTC, datetime, timedelta
    task = tracked("running")
    task["created_at"] = (datetime.now(UTC) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return task


def test_a_running_researcher_is_not_cancelled_in_its_first_minutes_even_on_interrupt(monkeypatch):
    """The quantlay research team's leader polled for nine minutes, then cancelled every researcher with
    interrupt=true (2026-10-11): its report had no research left to stand on."""
    from deepagents.middleware import async_subagents

    member = Member([{"run_id": "r1", "status": "running"}], {})
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    cancelled = []
    member.runs.cancel = lambda **kw: cancelled.append(kw)
    member.runs.create = lambda **kw: {"run_id": "r2"}
    cancel = async_task_tool(waits, "cancel_async_task")
    young = cancel.func(task_id="t1", interrupt=True, runtime=task_runtime(_started(9)))
    assert isinstance(young, ToolMessage) and cancelled == []
    assert "started 9 minute(s) ago" in young.text and "Its answer wakes you when it comes" in young.text
    old = cancel.func(task_id="t1", interrupt=True, runtime=task_runtime(_started(25)))
    assert isinstance(old, Command) and len(cancelled) == 1                       # past PATIENCE: it may cancel
    update = async_task_tool(waits, "update_async_task").func(task_id="t1", message="New evidence", interrupt=True,
                                                             runtime=task_runtime(_started(2)))
    assert isinstance(update, Command)                                            # new brief content still may


QUEUED = {"lane": "live", "model": "nemotron-3.5-lightning", "position": 2, "since": "2026-10-11T10:30:00Z"}


def test_a_queued_member_is_reported_queued_with_its_place_and_isnt_cancelled_by_mistake(monkeypatch):
    """agent-protocol's run queue holds a member's run until its model has a free room: the leader reads that it is
    queued, where, and that it isn't stuck, so it waits instead of sending the brief again or cancelling it."""
    from deepagents.middleware import async_subagents

    member = Member([{"run_id": "r1", "status": "pending", "queue": QUEUED}], {})
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    cancelled = []
    member.runs.cancel = lambda **kw: cancelled.append(kw)
    checked_now = async_task_tool(waits, "check_async_task").func(task_id="t1", runtime=task_runtime(tracked("pending")))
    told = json.loads(checked_now.update["messages"][0].content)
    assert told["status"] == "queued" and told["queue"]["position"] == 2 and told["thread_id"] == "t1"
    assert "queued for nemotron-3.5-lightning, number 2 in line" in told["note"] and "not stuck" in told["note"]
    assert checked_now.update["async_tasks"]["t1"]["status"] == "pending"     # still active, for the guards
    cancel = async_task_tool(waits, "cancel_async_task")
    kept = cancel.func(task_id="t1", runtime=task_runtime(tracked("pending")))
    assert isinstance(kept, ToolMessage) and "hasn't started yet" in kept.text and cancelled == []
    dropped = cancel.func(task_id="t1", interrupt=True, runtime=task_runtime(tracked("pending")))
    assert isinstance(dropped, Command) and len(cancelled) == 1               # deliberately: out of the line


def test_patience_counts_from_when_the_member_left_the_queue(monkeypatch):
    from datetime import UTC, datetime, timedelta

    from deepagents.middleware import async_subagents

    started = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()   # queued 25 minutes, working 5
    member = Member([{"run_id": "r1", "status": "running", "started_at": started}], {})
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    cancelled = []
    member.runs.cancel = lambda **kw: cancelled.append(kw)
    young = async_task_tool(waits, "cancel_async_task").func(task_id="t1", interrupt=True,
                                                            runtime=task_runtime(_started(30)))
    assert isinstance(young, ToolMessage) and "started 5 minute(s) ago" in young.text and cancelled == []


@pytest.mark.parametrize("name,args,status", [("update_async_task", {"message": "New brief"}, "success"),
                                                ("cancel_async_task", {}, "error")])
def test_terminal_task_updates_and_cancellations_keep_existing_behavior(monkeypatch, name, args, status):
    from deepagents.middleware import async_subagents

    member = Member([{"run_id": "r1", "status": status}], {})
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    member.runs.create = lambda **kw: {"run_id": "r2"}
    member.runs.cancel = lambda **kw: None
    result = async_task_tool(waits, name).func(task_id="t1", runtime=task_runtime(tracked(status)), **args)
    assert isinstance(result, Command)
    assert "Failed" not in result.update["messages"][0].text


def test_check_async_task_waits_until_status_changes(monkeypatch):
    from deepagents.middleware import async_subagents

    statuses = iter(["running", "success", "success"])
    member = Member([], {"values": {"messages": [{"content": "research done"}]}})
    member.runs.get = lambda **kw: {"status": next(statuses)}
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    now = [0.0]
    monkeypatch.setattr("agent_harness.middleware.members.time.monotonic", lambda: now[0])
    monkeypatch.setattr("agent_harness.middleware.members.time.sleep",
                        lambda seconds: now.__setitem__(0, now[0] + seconds))
    result = async_task_tool(waits, "check_async_task").func(task_id="t1", wait_seconds=30,
                                                               runtime=task_runtime())
    assert result.update["async_tasks"]["t1"]["status"] == "success"
    assert result.update["messages"][0].content.find("research done") >= 0
    assert now[0] == 1


def test_async_check_async_task_waits_for_a_status_change(monkeypatch):
    import asyncio

    from deepagents.middleware import async_subagents

    statuses = iter(["running", "success", "success"])
    member = Member([], {"values": {"messages": [{"content": "async research done"}]}}, asynchronous=True)

    async def get_run(**kw):
        return {"status": next(statuses)}

    member.runs.get = get_run
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_client", lambda **kw: member)
    now = [0.0]

    async def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr("agent_harness.middleware.members.asyncio.sleep", sleep)
    result = asyncio.run(async_task_tool(waits, "check_async_task").coroutine(
        task_id="t1", wait_seconds=30, runtime=task_runtime()))
    assert result.update["async_tasks"]["t1"]["status"] == "success"
    assert "async research done" in result.update["messages"][0].content
    assert now[0] == 1


def test_async_cancel_requires_opt_in_for_a_running_researcher(monkeypatch):
    import asyncio

    from deepagents.middleware import async_subagents

    member = Member([], {}, asynchronous=True)

    async def get_run(**kw):
        return {"status": "running"}

    async def cancel(**kw):
        return None

    member.runs.get = get_run
    member.runs.cancel = cancel
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_client", lambda **kw: member)
    tool = async_task_tool(waits, "cancel_async_task")

    async def exercise():
        refused = await tool.coroutine(task_id="t1", runtime=task_runtime())
        assert isinstance(refused, ToolMessage) and "still working" in refused.text
        forwarded = await tool.coroutine(task_id="t1", interrupt=True, runtime=task_runtime())
        assert isinstance(forwarded, Command) and "Cancelled async subagent" in forwarded.update["messages"][0].text

    asyncio.run(exercise())


def test_check_async_task_immediate_timeout_and_cap(monkeypatch):
    from deepagents.middleware import async_subagents

    statuses = []
    member = Member([], {})
    member.runs.get = lambda **kw: statuses.append("running") or {"status": "running"}
    waits, _ = member_waits(monkeypatch, member)
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    now = [0.0]
    sleeps = []
    monkeypatch.setattr("agent_harness.middleware.members.time.monotonic", lambda: now[0])
    monkeypatch.setattr("agent_harness.middleware.members.time.sleep",
                        lambda seconds: (sleeps.append(seconds), now.__setitem__(0, now[0] + seconds)))
    check = async_task_tool(waits, "check_async_task")
    immediate = check.func(task_id="t1", runtime=task_runtime())
    zero = check.func(task_id="t1", wait_seconds=0, runtime=task_runtime())
    assert immediate.update["async_tasks"]["t1"]["status"] == "running"
    assert zero.update["async_tasks"]["t1"]["status"] == "running"
    assert sleeps == []
    timed_out = check.func(task_id="t1", wait_seconds=600, runtime=task_runtime())
    assert timed_out.update["async_tasks"]["t1"]["status"] == "running"
    assert sum(sleeps) == 300
    assert max(sleeps) <= 10


def test_a_leader_learns_what_a_waiting_member_asks(monkeypatch):
    import json

    waits, made = member_waits(monkeypatch, Member([{"run_id": "r1", "status": "interrupted"}],
                                                   {"status": "interrupted", "interrupts": {"task": [{"value": ASK}]}}))
    request = SimpleNamespace(tool_call={"name": "check_async_task", "id": "k", "args": {"task_id": "t1"}})
    result = waits.wrap_tool_call(request, lambda r: checked(tracked()))
    view = json.loads(result.update["messages"][0].content)
    assert view["status"] == "waiting_for_person" and "answers on the member's thread" in view["note"]
    assert view["asks"] == [{"tool": "send_email", "args": {"to": "ops@example.com"}, "description": "Email ops"}]
    assert made[0]["headers"]["Authorization"] == "Bearer run"                    # as the leader's person
    listed = SimpleNamespace(tool_call={"name": "list_async_tasks", "id": "l", "args": {}})
    text = waits.wrap_tool_call(listed, lambda r: checked(tracked())).update["messages"][0].content
    assert "status: waiting_for_person: send_email" in text


def test_once_the_person_answers_the_leader_follows_the_members_next_run(monkeypatch):
    import asyncio
    import json

    thread = {"status": "idle", "values": {"messages": [{"content": "Sacks: 4"}]}}
    waits, _ = member_waits(monkeypatch, Member([{"run_id": "r2", "status": "success"}], thread, asynchronous=True))
    request = SimpleNamespace(tool_call={"name": "check_async_task", "id": "k", "args": {"task_id": "t1"}})

    async def handler(r):
        return checked(tracked())
    result = asyncio.run(waits.awrap_tool_call(request, handler))
    assert json.loads(result.update["messages"][0].content) == {"status": "success", "thread_id": "t1",
                                                                "result": "Sacks: 4"}
    assert result.update["async_tasks"]["t1"]["run_id"] == "r2"                   # later checks read that run


def test_a_running_member_and_an_unreadable_thread_leave_the_tools_answer(monkeypatch):
    def broken(**kw):
        raise ConnectionError("agent server down")
    waits, _ = member_waits(monkeypatch, SimpleNamespace(runs=SimpleNamespace(list=broken), threads=None))
    request = SimpleNamespace(tool_call={"name": "check_async_task", "id": "k", "args": {}})
    running, stopped = checked(tracked("running")), checked(tracked())
    assert waits.wrap_tool_call(request, lambda r: running) is running
    assert waits.wrap_tool_call(request, lambda r: stopped) is stopped


def test_a_leader_sees_a_waiting_member_through_its_own_check(registry, monkeypatch):
    import json

    import langgraph_sdk
    from deepagents.middleware import async_subagents

    from agent_harness.agents import Members
    member = Member([{"run_id": "r1", "status": "interrupted"}],
                    {"status": "interrupted", "interrupts": {"task": [{"value": ASK}]}})
    member.runs.get = lambda **kw: {"run_id": "r1", "status": "interrupted"}
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)    # Deep Agents' own check
    monkeypatch.setattr(langgraph_sdk, "get_sync_client", lambda **kw: member)      # and the leader's follow-up
    registry.save(researcher())
    registry.save(AgentVersion(agent_id="lead", kind="team", description="Leads.", model=SUPER,
                               members=("researcher@1",)))
    model = Recording(script=[calls(("k", "check_async_task", {"task_id": "t1"}))])
    leader = AgentBuilder(registry, FLEET, [Members(), Approvals()], server_url="http://agent-server:2026",
                          model_for=lambda card: model).build("lead")
    result = leader.invoke({"messages": [{"role": "user", "content": "How is it going?"}],
                            "async_tasks": {"t1": tracked("running")}})
    view = json.loads(tool_messages(result)["k"].content)
    assert view["status"] == "waiting_for_person" and view["asks"][0]["tool"] == "send_email"
    assert result["async_tasks"]["t1"]["status"] == "interrupted"


class NotesTaskClient:
    def __init__(self, messages, asynchronous=False):
        self.thread = {"values": {"messages": messages}}
        self.runs_by_id = {"r1": {"run_id": "r1", "status": "success"}}
        self.created = []
        async def get_run(**kwargs):
            return self.get_run(**kwargs)

        async def create_run(**kwargs):
            return self.create_run(**kwargs)

        async def get_thread(**kwargs):
            return self.thread

        self.runs = SimpleNamespace(get=get_run if asynchronous else self.get_run,
                                    create=create_run if asynchronous else self.create_run)
        self.threads = SimpleNamespace(get=get_thread if asynchronous else lambda **kwargs: self.thread)

    def get_run(self, *, run_id, **kwargs):
        return self.runs_by_id[run_id]

    def create_run(self, *, input, **kwargs):
        run = {"run_id": f"r{len(self.created) + 2}", "status": "running"}
        self.created.append(input["messages"][0]["content"])
        self.thread["values"]["messages"].extend(input["messages"])
        self.runs_by_id[run["run_id"]] = run
        return run


def _check_notes_task(monkeypatch, client, asynchronous=False):
    import langgraph_sdk
    from deepagents.middleware import async_subagents

    from agent_harness.middleware.members import MemberWaits

    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kwargs: client)
    monkeypatch.setattr(langgraph_sdk, "get_sync_client", lambda **kwargs: client)
    monkeypatch.setattr(async_subagents, "get_client", lambda **kwargs: client)
    monkeypatch.setattr(langgraph_sdk, "get_client", lambda **kwargs: client)
    spec = {"name": "researcher", "description": "Researcher", "graph_id": "researcher@1",
            "url": "http://agent-server:2026", "headers": {"Authorization": "Bearer run"}}
    waits = MemberWaits([spec])
    checker = next(tool for tool in waits.tools if tool.name == "check_async_task")
    return checker.coroutine if asynchronous else checker.func, waits


# The planner's brief as it writes them (LangSmith trace 01a123df): a note path by template, and a SKILL.md to read.
PLANNER_BRIEF = ("Research the following skills: shared/context-packet, shared/memory-curation. For each skill, produce "
                 "a note at /knowledge/skill-evals/shared/<skill>.md with sections Expectation, Outcome quality, "
                 "Errors, Tool calls, Harness gaps, Verdict, Evidence. First look at the skill's SKILL.md under "
                 "/skills/shared/<skill>/ and any referenced files.")


@pytest.mark.parametrize("asynchronous", [False, True])
def test_a_researcher_that_ended_on_an_announcement_is_incomplete_and_nothing_is_started(monkeypatch, asynchronous):
    import asyncio
    import json

    client = NotesTaskClient([{"type": "human", "content": PLANNER_BRIEF},
                              {"type": "ai", "content": "\n\nLet me continue reading the remaining skills.",
                               "response_metadata": {"finish_reason": "stop"}}], asynchronous=asynchronous)
    check, _ = _check_notes_task(monkeypatch, client, asynchronous=asynchronous)
    runtime = task_runtime(tracked("running"))
    result = asyncio.run(check(task_id="t1", runtime=runtime)) if asynchronous else check(task_id="t1", runtime=runtime)

    view = json.loads(result.update["messages"][0].content)
    assert view["status"] == "incomplete" and "update_async_task" in view["result"]
    assert result.update["async_tasks"]["t1"]["status"] == "incomplete"
    assert client.created == []                                                   # the leader decides; no run starts


def test_a_researcher_that_answered_the_planners_brief_succeeds_as_it_did(monkeypatch):
    """The planner's brief names a SKILL.md to read and its notes by template; no file in it is a note it must write."""
    import json

    client = NotesTaskClient([{"type": "human", "content": PLANNER_BRIEF},
                              {"type": "ai", "content": "shared/context-packet: works; none\n"
                                                        "shared/memory-curation: works with changes; no index",
                               "response_metadata": {"finish_reason": "stop"}}])
    check, _ = _check_notes_task(monkeypatch, client)
    result = check(task_id="t1", runtime=task_runtime(tracked("running")))

    assert json.loads(result.update["messages"][0].content)["status"] == "success"
    assert client.created == []


def test_a_planner_waits_for_running_research_instead_of_nudging_or_cancelling(registry, monkeypatch):
    import langgraph_sdk
    from deepagents.middleware import async_subagents

    from agent_harness.agents import Members

    statuses = iter(["running", "success", "success"])
    member = Member([], {"values": {"messages": [{"content": "research done"}]}})
    member.runs.get = lambda **kw: {"run_id": "r1", "status": next(statuses)}
    member.runs.create = lambda **kw: pytest.fail("planner nudged a running researcher")
    member.runs.cancel = lambda **kw: pytest.fail("planner cancelled a running researcher")
    monkeypatch.setattr(async_subagents, "get_sync_client", lambda **kw: member)
    monkeypatch.setattr(langgraph_sdk, "get_sync_client", lambda **kw: member)
    registry.save(researcher())
    registry.save(AgentVersion(agent_id="lead", kind="team", description="Leads.", model=SUPER,
                               members=("researcher@1",)))
    model = Recording(script=[calls(("k", "check_async_task", {"task_id": "t1", "wait_seconds": 300}))])
    leader = AgentBuilder(registry, FLEET, [Members()], server_url="http://agent-server:2026",
                          model_for=lambda card: model).build("lead")
    result = leader.invoke({"messages": [{"role": "user", "content": "Wait for the research."}],
                            "async_tasks": {"t1": tracked("running")}})
    assert result["async_tasks"]["t1"]["status"] == "success"
    assert "research done" in tool_messages(result)["k"].content
    tool_names = [call["name"] for message in result["messages"] if isinstance(message, AIMessage)
                  for call in message.tool_calls]
    assert tool_names == ["check_async_task"]
