"""HarnessContext and the fleet's model cards: cards as deployed, windows read from the server, ChatNVIDIA requests
against a stand-in vLLM, context sized to each model, and the run's context reaching a tool."""

import asyncio
import json
import socket
import threading
import time
from dataclasses import replace

import pytest

pytest.importorskip("deepagents")
pytest.importorskip("langchain_nvidia_ai_endpoints")
httpx = pytest.importorskip("httpx")
uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("starlette")

from deepagents.backends import StoreBackend
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.store.memory import InMemoryStore
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from agent_harness.backend import namespace
from agent_harness.context import FLEET, HarnessContext, ModelCard, RunContext, chat_model, fleet, register_fleet
from agent_harness.context.fleet import served
from agent_harness.context.nvidia import StalledStream, with_tool_calls
from agent_harness.middleware.recovery import model_retryable, model_timeout, transient

# The deployed HARNESS_MODEL_FLEET's arms (quantlay-infra platform/agent-harness/10-platform.yaml).
DEPLOYED = {"arms": [
    {"arm": "omni", "model": "nemotron-3-nano-omni", "url": "http://vllm-omni.llm.svc.cluster.local:8600/v1"},
    {"arm": "lightning", "model": "nemotron-3.5-lightning", "url": "http://vllm-lightning.llm.svc.cluster.local:8601/v1",
     "request": {"temperature": 1.0, "top_p": 0.95,
                 "chat_template_kwargs": {"enable_thinking": True, "force_nonempty_content": True,
                                          "truncate_history_thinking": False}}},
    {"arm": "super", "model": "nemotron-3-super", "url": "http://vllm-super.llm.svc.cluster.local:8602/v1"}]}


def test_the_built_in_cards_are_the_deployed_fleet():
    deployed = fleet({"HARNESS_MODEL_FLEET": json.dumps(DEPLOYED)})
    assert deployed == FLEET
    assert fleet({}) == FLEET


def test_a_deployed_arm_is_laid_over_its_card():
    arms = {"arms": [{"model": "nemotron-3.5-lightning", "url": "http://lightning.test/v1", "max_tokens": 4096,
                      "request": {"temperature": 0.6, "top_k": 40, "chat_template_kwargs": {"enable_thinking": False}}},
                     {"model": "nemotron-3-super", "timeout_seconds": 2400,
                      "efforts": {"low": {"request": {"chat_template_kwargs": {"low_effort": True}}}}},
                     {"model": "a-model-with-no-card", "url": "http://x/v1"}]}
    cards = fleet({"HARNESS_MODEL_FLEET": json.dumps(arms)})
    lightning = cards["nemotron-3.5-lightning"]
    assert lightning.url == "http://lightning.test/v1" and lightning.output == 4096
    assert lightning.first_byte_timeout_seconds == 60.0
    assert lightning.sampling == {"temperature": 0.6, "top_p": 0.95, "top_k": 40}
    assert lightning.request()["chat_template_kwargs"]["enable_thinking"] is False
    assert "thinking_token_budget" not in lightning.request()  # its card sets no budget
    super_ = cards["nemotron-3-super"]
    assert super_.timeout_seconds == 2400 and super_.output == 32000
    assert "chat_template_kwargs" not in super_.request()       # efforts are gone: a stale one is logged, not used
    assert "a-model-with-no-card" not in cards
    for bad in ('[]', '{"arms": {}}', '{"arms": ["omni"]}'):
        with pytest.raises(ValueError):
            fleet({"HARNESS_MODEL_FLEET": bad})


def test_a_deployed_arm_can_set_its_first_byte_timeout():
    cards = fleet({"HARNESS_MODEL_FLEET": json.dumps({"arms": [{"model": "nemotron-3-super",
                                                                  "first_byte_timeout_seconds": 12}]})})
    assert cards["nemotron-3-super"].first_byte_timeout_seconds == 12


def test_cards_are_checked():
    base = {"name": "m", "url": "http://m/v1", "window": 4096, "output": 1024}
    for bad in ({"name": "two words"}, {"url": "m/v1"}, {"window": 0}, {"output": 4096},
                {"sampling": {"temperature": 0}}, {"sampling": {"beam": 4}}, {"output": 5000}):
        with pytest.raises(ValueError):
            ModelCard(**{**base, **bad})
    with pytest.raises(TypeError):   # a card has no effort levels
        ModelCard(**base, efforts={"low": {}})
    with pytest.raises(ValueError, match="first_byte_timeout_seconds"):
        ModelCard(**base, first_byte_timeout_seconds=0)


def test_super_runs_its_cards_default_mode_and_qwen_is_gone():
    """Super runs full thinking, its card's normal mode, with 30 minutes a call: room for full reasoning and a reply
    at the deployed length. Qwen was dropped (owner 2026-10-12)."""
    super_ = FLEET["nemotron-3-super"]
    assert super_.output == 32000 and super_.timeout_seconds == 1800
    assert super_.sampling == {"temperature": 1.0, "top_p": 0.95, "repetition_penalty": 1.05}
    assert super_.request() == {"repetition_penalty": 1.05}
    assert super_.fits(490_000) and not super_.fits(495_000)
    assert FLEET["nemotron-3.5-lightning"].fits(1_000_000) and not FLEET["nemotron-3.5-lightning"].fits(1_040_000)
    assert "qwen3.8-27b" not in FLEET and set(FLEET) == {"nemotron-3-nano-omni", "nemotron-3.5-lightning",
                                                         "nemotron-3-super"}


def test_reasoning_is_each_model_cards_and_a_request_asks_for_the_deployed_length():
    """Thinking as each card sets it (Omni's reasoning_budget 16384 + 1024 grace; no budget for Lightning, Super or
    Super), and no request caps its reply below the deployed length: it asks for no max_tokens, so vLLM gives the
    window less the prompt. Omni, whose generation_config would cap an unasked reply at 16384, asks for its card's
    20480. `output` is the room a prompt leaves (the card's max_tokens)."""
    omni, lightning = FLEET["nemotron-3-nano-omni"], FLEET["nemotron-3.5-lightning"]
    assert omni.request()["thinking_token_budget"] == 17408
    assert omni.request()["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_budget": 16384}
    assert omni.output == 20480 and lightning.output == 16000
    for card in FLEET.values():
        assert "thinking_token_budget" not in card.request() or card is omni
        assert chat_model(card).max_tokens == (20480 if card is omni else None)


# What vLLM 0.31 reports of a reply's tokens: its prefix-cache hits (--enable-prompt-tokens-details) and, with a
# reasoning parser, its reasoning.
USAGE = {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13,
         "prompt_tokens_details": {"cached_tokens": 8}, "completion_tokens_details": {"reasoning_tokens": 2}}


def vllm(models, seen):
    async def listing(request: Request):
        return JSONResponse({"object": "list", "data": [{"id": name, "object": "model", "max_model_len": window}
                                                        for name, window in models.items()]})

    async def chat(request: Request):
        body = await request.json()
        seen.append(body)
        if body.get("stream"):  # as vLLM streams with include_usage: the deltas, then the usage on its own
            chunk = {"id": "c1", "object": "chat.completion.chunk", "model": body["model"]}
            deltas = [{"role": "assistant", "reasoning": "Count the sacks."}, {"content": "Four sacks."}]
            lines = [{**chunk, "choices": [{"index": 0, "delta": d, "finish_reason": None}], "usage": None}
                     for d in deltas]
            lines += [{**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": None},
                      {**chunk, "choices": [], "usage": USAGE}]
            if body.get("test_tool_call_after_silence"):  # a call's name, then its arguments whole, after the model wrote them
                call = {"index": 0, "id": "call-1", "type": "function",
                        "function": {"name": "publish_report", "arguments": ""}}

                async def calling():
                    named = {**chunk, "choices": [{"index": 0, "finish_reason": None, "usage": None, "delta": {
                        "role": "assistant", "content": "", "tool_calls": [call]}}]}
                    yield f"data: {json.dumps(named)}\n\n"
                    await asyncio.sleep(body["test_tool_call_after_silence"])
                    argued = {**chunk, "choices": [{"index": 0, "finish_reason": None, "delta": {"tool_calls": [
                        {"index": 0, "function": {"arguments": json.dumps({"report": {"headline": "H"}})}}]}}]}
                    yield f"data: {json.dumps(argued)}\n\n"
                    done = {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}
                    yield f"data: {json.dumps(done)}\n\n"
                    yield f"data: {json.dumps({**chunk, 'choices': [], 'usage': USAGE})}\n\n"
                    yield "data: [DONE]\n\n"
                return StreamingResponse(calling(), media_type="text/event-stream")

            async def stream():
                if body.get("test_delay_first_chunk"):
                    await asyncio.sleep(body["test_delay_first_chunk"])
                for number, line in enumerate(lines):
                    yield f"data: {json.dumps(line)}\n\n"
                    if body.get("test_chunk_delay"):
                        await asyncio.sleep(body["test_chunk_delay"])
                    if number == 0 and body.get("test_stall_after_first_chunk"):  # a dead stream: open, and silent
                        await asyncio.sleep(body["test_stall_after_first_chunk"])
                yield "data: [DONE]\n\n"
            return StreamingResponse(stream(), media_type="text/event-stream")
        return JSONResponse({"id": "c1", "object": "chat.completion", "model": body["model"], "choices": [
            {"index": 0, "finish_reason": "stop",
             "message": {"role": "assistant", "content": "Four sacks.", "reasoning": "Count the sacks."}}],
            "usage": USAGE})

    return Starlette(routes=[Route("/v1/models", listing), Route("/v1/chat/completions", chat, methods=["POST"])])


@pytest.fixture(scope="module")
def server():
    seen = []
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = vllm({"nemotron-3.5-lightning": 65536, "nemotron-3-super": 524_288, "tiny": 2048}, seen)
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not running.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the stand-in vLLM didn't start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/v1", seen
    running.should_exit = True
    thread.join(timeout=5)


def test_windows_are_read_from_the_servers(server):
    url, _ = server
    cards = {"nemotron-3.5-lightning": replace(FLEET["nemotron-3.5-lightning"], url=url, window=32768),
             "nemotron-3-super": replace(FLEET["nemotron-3-super"], url=url, window=131072),
             "tiny": ModelCard(name="tiny", url=url, window=65536, output=4096),
             "gone": ModelCard(name="gone", url="http://127.0.0.1:9/v1", window=32768, output=8192),
             "unlisted": ModelCard(name="unlisted", url=url, window=32768, output=8192)}
    found = asyncio.run(served(cards, timeout=2))
    assert found.cards["nemotron-3.5-lightning"].window == 65536
    assert found.cards["nemotron-3-super"].window == 524_288
    assert found.cards["tiny"].window == 65536 and "reply's reserve" in found.errors["tiny"]  # served too small: kept
    assert found.cards["gone"].window == 32768 and "gone" in found.errors
    assert "doesn't list unlisted" in found.errors["unlisted"]
    assert set(found.errors) == {"tiny", "gone", "unlisted"}


def test_chat_nvidia_sends_the_card_and_keeps_reasoning(server):
    url, seen = server
    card = replace(FLEET["nemotron-3.5-lightning"], url=url)
    model = chat_model(card)
    assert model.profile["max_input_tokens"] == 1_048_576 - 16000 and model.profile["video_inputs"] is False
    seen.clear()
    reply = model.invoke([HumanMessage("How was the pass rush?")])
    assert reply.text == "Four sacks." and reply.additional_kwargs["reasoning"] == "Count the sacks."
    body = seen[-1]
    assert body["model"] == "nemotron-3.5-lightning" and "max_tokens" not in body   # vLLM: the window less the prompt
    assert body["stream"] is True
    assert body["temperature"] == 1.0 and body["top_p"] == 0.95 and "top_k" not in body
    assert body["chat_template_kwargs"] == {"enable_thinking": True, "force_nonempty_content": True,
                                            "truncate_history_thinking": False}   # its card: thinking, kept
    model.invoke([HumanMessage("How was the pass rush?"), reply, HumanMessage("And the run defence?")])
    assert seen[-1]["messages"][1] == {"role": "assistant", "content": "Four sacks.", "reasoning": "Count the sacks."}


def test_a_bound_grader_budget_overrides_the_fleet_reply_limit(server):
    url, seen = server
    model = chat_model(replace(FLEET["nemotron-3-super"], url=url)).bind(max_tokens=512)

    model.invoke([HumanMessage("Grade this answer.")])

    assert seen[-1]["max_tokens"] == 512


def test_first_byte_timeout_and_total_generation_timeout(server):
    url, _ = server
    card = replace(FLEET["nemotron-3.5-lightning"], url=url, timeout_seconds=2, first_byte_timeout_seconds=0.05,
                   extra={"test_delay_first_chunk": 0.2})
    with pytest.raises(Exception) as timeout:
        chat_model(card).invoke([HumanMessage("Wait for the first byte.")])
    assert model_timeout(timeout.value)

    async def wait_for_first_byte():
        with pytest.raises(Exception) as timeout:
            await chat_model(card).ainvoke([HumanMessage("Wait for the first byte.")])
        assert model_timeout(timeout.value)

    asyncio.run(wait_for_first_byte())

    card = replace(card, extra={"test_chunk_delay": 0.08})
    reply = chat_model(card).invoke([HumanMessage("Keep generating.")])
    assert reply.text == "Four sacks."

    async def long_stream():
        return await chat_model(card).ainvoke([HumanMessage("Keep generating.")])

    assert asyncio.run(long_stream()).text == "Four sacks."

    card = replace(card, timeout_seconds=0.15)
    with pytest.raises(Exception):
        chat_model(card).invoke([HumanMessage("Keep generating.")])

    async def exceed_total_timeout():
        with pytest.raises(Exception):
            await chat_model(card).ainvoke([HumanMessage("Keep generating.")])

    asyncio.run(exceed_total_timeout())


def test_a_stream_that_goes_silent_is_not_waited_out_and_is_tried_again(server):
    """The 2026-10-16 stuck lead: Super's request was gone at 14:33 but the stream never ended, and the call (a card's
    1800 s) was waited out while the lead's thread, and every wake behind it, stood still."""
    url, _ = server
    card = replace(FLEET["nemotron-3.5-lightning"], url=url, timeout_seconds=5, idle_timeout_seconds=0.2,
                   extra={"test_stall_after_first_chunk": 1.5})
    started = time.monotonic()
    with pytest.raises(StalledStream) as stalled:
        chat_model(card).invoke([HumanMessage("Go quiet after the first chunk.")])
    assert time.monotonic() - started < 1.2 and not model_timeout(stalled.value) and transient(stalled.value)

    async def go_quiet():
        started = time.monotonic()
        with pytest.raises(StalledStream) as stalled:
            await chat_model(card).ainvoke([HumanMessage("Go quiet after the first chunk.")])
        assert time.monotonic() - started < 1.2 and model_retryable(stalled.value)

    asyncio.run(go_quiet())

    slow_but_alive = replace(card, extra={"test_chunk_delay": 0.1})   # a gap shorter than the idle timeout is fine
    assert chat_model(slow_but_alive).invoke([HumanMessage("Keep generating.")]).text == "Four sacks."

    async def keep_generating():
        return await chat_model(slow_but_alive).ainvoke([HumanMessage("Keep generating.")])

    assert asyncio.run(keep_generating()).text == "Four sacks."


def test_a_tool_calls_arguments_are_not_a_silence(server):
    """A report passed to a tool is thousands of tokens, and vLLM's streaming parser sends an object argument only when
    it is complete: after the call's name the stream is silent for as long as the model takes to write it (the lab
    writer's BUF_LV run, 2026-10-16: three minutes against an idle timeout of two). Only the whole call's timeout
    applies from there; before a call, silence still ends the stream."""
    url, _ = server
    card = replace(FLEET["nemotron-3.5-lightning"], url=url, timeout_seconds=5, idle_timeout_seconds=0.2,
                   extra={"test_tool_call_after_silence": 1.0})
    model = chat_model(card).bind_tools([{"type": "function", "function": {
        "name": "publish_report", "description": "Publish.", "parameters": {"type": "object", "properties": {
            "report": {"type": "object"}}}}}])
    reply = model.invoke([HumanMessage("Publish it.")])
    assert [c["name"] for c in reply.tool_calls] == ["publish_report"] and reply.tool_calls[0]["args"] == {
        "report": {"headline": "H"}}

    async def asynchronously():
        return await model.ainvoke([HumanMessage("Publish it.")])

    assert asyncio.run(asynchronously()).tool_calls[0]["name"] == "publish_report"
    # the whole call's timeout still ends one that never finishes
    slow = chat_model(replace(card, timeout_seconds=0.6))
    with pytest.raises(Exception):
        slow.bind_tools([]).invoke([HumanMessage("Publish it.")])


def test_the_idle_timeout_is_a_card_setting_an_arm_can_set():
    assert FLEET["nemotron-3-super"].idle_timeout_seconds == 120.0
    cards = fleet({"HARNESS_MODEL_FLEET": json.dumps({"arms": [{"arm": "super", "model": "nemotron-3-super",
                                                                  "url": "http://super:8602/v1",
                                                                  "idle_timeout_seconds": 45}]})})
    assert cards["nemotron-3-super"].idle_timeout_seconds == 45
    with pytest.raises(ValueError, match="idle_timeout_seconds"):
        ModelCard(name="m", url="http://m/v1", window=4096, output=512, idle_timeout_seconds=0)


def test_an_assistants_tool_calls_go_back_to_the_server_with_its_turn(server):
    """Every call is streamed, and a streamed reply's calls are in `AIMessage.tool_calls` alone: ChatNVIDIA sent only
    `additional_kwargs["tool_calls"]` back, so each earlier turn reached the model as text with no call and the tool's
    result after it answered nothing. The model learned to announce a step and stop (lab report writer, 2026-10-16)."""
    url, seen = server
    model = chat_model(replace(FLEET["nemotron-3-super"], url=url))
    asked = AIMessage(content="", tool_calls=[{"id": "call-1", "name": "read_documents",
                                               "args": {"links": ["http://data/x"], "first_page": 7}}])
    history = [HumanMessage("Read it."), asked, ToolMessage("page 7", tool_call_id="call-1", name="read_documents"),
               HumanMessage("And the rest?")]
    seen.clear()
    model.invoke(history)
    sent = seen[-1]["messages"]
    assert sent[1]["role"] == "assistant" and sent[1]["content"] is None
    assert sent[1]["tool_calls"] == [{"id": "call-1", "type": "function", "function": {
        "name": "read_documents", "arguments": json.dumps({"links": ["http://data/x"], "first_page": 7})}}]
    assert sent[2] == {"role": "tool", "content": "page 7", "tool_call_id": "call-1"}
    seen.clear()
    asyncio.run(model.ainvoke(history))
    assert seen[-1]["messages"][1]["tool_calls"][0]["function"]["name"] == "read_documents"
    # a reply that carries them already (not streamed) is sent as it is; a turn with no call gets none
    already = AIMessage(content="", tool_calls=asked.tool_calls,
                        additional_kwargs={"tool_calls": [{"id": "call-1", "type": "function",
                                                           "function": {"name": "kept", "arguments": "{}"}}]})
    plain = AIMessage(content="Four sacks.")
    sent = with_tool_calls([already, plain])
    assert sent[0].additional_kwargs["tool_calls"][0]["function"]["name"] == "kept" and sent[1] is plain
    assert asked.additional_kwargs == {}                          # the message in the run's state isn't changed


def test_omni_thinking_budget_is_sent_after_the_deployed_fleet_overlay(server):
    url, seen = server
    omni = fleet({"HARNESS_MODEL_FLEET": json.dumps(DEPLOYED)})["nemotron-3-nano-omni"]
    chat_model(replace(omni, url=url)).invoke([HumanMessage("Summarize this image.")])
    assert seen[-1]["thinking_token_budget"] == 17408


def test_token_usage_keeps_what_vllm_reports_and_adds_up_by_model(server):
    url, seen = server
    model = chat_model(replace(FLEET["nemotron-3-super"], url=url))
    usage = {"input_tokens": 10, "output_tokens": 3, "total_tokens": 13,
             "input_token_details": {"cache_read": 8}, "output_token_details": {"reasoning": 2}}
    assert model.invoke([HumanMessage("How was the pass rush?")]).usage_metadata == usage
    streamed = None
    for chunk in model.stream([HumanMessage("How was the pass rush?")]):
        streamed = chunk if streamed is None else streamed + chunk
    assert streamed.text == "Four sacks." and streamed.usage_metadata == usage
    assert seen[-1]["stream"] is True and seen[-1]["stream_options"] == {"include_usage": True}

    async def both():
        await model.ainvoke([HumanMessage("And the run defence?")])
        async for _ in model.astream([HumanMessage("And the run defence?")]):
            pass

    with get_usage_metadata_callback() as counted:
        asyncio.run(both())
    assert counted.usage_metadata == {"nemotron-3-super": {
        "input_tokens": 20, "output_tokens": 6, "total_tokens": 26,
        "input_token_details": {"cache_read": 16}, "output_token_details": {"reasoning": 4}}}


def test_register_fleet_makes_provider_strings_and_is_safe_twice(server, recwarn):
    from deepagents._models import resolve_model
    url, _ = server
    card = replace(FLEET["nemotron-3-super"], url=url, prompt_suffix="Plan before you delegate.")
    register_fleet([card])
    register_fleet([card])
    assert not [w for w in recwarn if "already" in str(w.message).lower()]
    model = resolve_model("nvidia:nemotron-3-super")
    assert model.base_url.rstrip("/") == url and model.max_tokens is None   # none is sent, not ChatNVIDIA's 1024
    assert model.profile["max_input_tokens"] == 524_288 - 32000


def store_backend():
    return StoreBackend(store=InMemoryStore(), namespace=namespace("t", "a"))


def test_each_model_gets_its_own_budget():
    omni = HarnessContext(FLEET["nemotron-3-nano-omni"], backend=store_backend())
    assert (omni.budget, omni.offload_tokens, omni.human_tokens, omni.trigger_tokens, omni.keep_tokens) == (
        262_144 - 20480, 20_000, 50_000, 205414, 24166)  # its 256K window: offloading at Deep Agents' own caps
    lightning = omni.sized(FLEET["nemotron-3.5-lightning"])
    assert (lightning.budget, lightning.offload_tokens, lightning.human_tokens, lightning.trigger_tokens,
            lightning.keep_tokens) == (1_048_576 - 16000, 20_000, 50_000, 877689, 103257)  # its native 1M
    super_ = HarnessContext(FLEET["nemotron-3-super"], backend=store_backend())
    assert super_.budget == 524_288 - 32000 and super_.trigger_tokens == int(492288 * 0.85)
    assert super_.offload_tokens == 20_000 and super_.human_tokens == 50_000  # capped at Deep Agents' own


class Scripted(GenericFakeChatModel):
    calls: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.calls.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def test_the_context_middleware_replaces_the_stock_ones_and_summarizes_on_time():
    from deepagents import create_deep_agent
    card = ModelCard(name="small", url="http://small/v1", window=3000, output=500)
    context = HarnessContext(card, backend=store_backend())
    model = Scripted(messages=iter([AIMessage(content="Summary: the rush got home."), AIMessage(content="done")]),
                     calls=[])
    agent = create_deep_agent(model=model, middleware=context.middleware(model), backend=context.backend)
    # the stock summarization, without a model profile, would wait for 170,000 tokens: these are ~3,000
    turns = [HumanMessage(f"Drive {n}: " + "the edge rusher beat the tackle again. " * 70) for n in range(4)]
    result = agent.invoke({"messages": turns})
    assert result["messages"][-1].text == "done"
    assert len(model.calls) == 2  # one summary, then the agent's turn on the summarized context
    assert "Context Extraction" in model.calls[0][0].text
    summarized = [m for m in model.calls[1] if isinstance(m, HumanMessage)]
    assert summarized[0].text.startswith("You are in the middle of") and len(summarized) < len(turns)
    assert context.trigger_tokens == 2125


def test_long_single_brief_is_preserved_and_summarized_for_lightning(caplog):
    from deepagents import create_deep_agent
    from langchain_core.messages.utils import count_tokens_approximately

    context = HarnessContext(replace(FLEET["nemotron-3.5-lightning"], window=65536), backend=store_backend())  # 64K
    model = Scripted(messages=iter([AIMessage(content="Summary: recent research findings."), AIMessage(content="done")]),
                     calls=[])
    middleware = context.summarization(model)
    assert middleware._lc_helper.trim_tokens_to_summarize == context.budget - context.keep_tokens - 4096
    assignment = HumanMessage("Assignment: evaluate six hypotheses only.")
    messages = [assignment]
    for index in range(10):
        call_id = f"research-{index}"
        notes = "Research notes from the assigned investigation. " * 210
        messages.extend([
            AIMessage(content=notes, tool_calls=[{"id": call_id, "name": "record_finding", "args": {}}]),
            ToolMessage(content=("Latest researcher finding: " if index == 9 else "Recorded researcher finding: ") + notes,
                        tool_call_id=call_id, name="record_finding"),
        ])
    assert count_tokens_approximately(messages) >= context.trigger_tokens
    agent = create_deep_agent(model=model, middleware=context.middleware(model), backend=context.backend)

    result = agent.invoke({"messages": messages})

    assert result["messages"][-1].text == "done"
    assert len(model.calls) == 2
    post_summary = model.calls[1]
    assert any(isinstance(message, HumanMessage) and message.text == assignment.text for message in post_summary)
    assert any("Latest researcher finding" in message.text for message in post_summary)
    assert any(isinstance(message, HumanMessage) and "Summary: recent research findings." in message.text
               for message in post_summary)
    assert not any("Previous conversation was too long to summarize." in message.text
                   for message in post_summary if isinstance(message, HumanMessage))
    assert "retrying recent history without start_on" in caplog.text


def test_async_summary_recovers_when_trim_has_no_human_start(caplog):
    context = HarnessContext(FLEET["nemotron-3.5-lightning"], backend=store_backend())
    model = Scripted(messages=iter([AIMessage(content="Summary: useful recent work.")]), calls=[])
    middleware = context.summarization(model)

    summary = asyncio.run(middleware._acreate_summary([
        AIMessage(content="Earlier analysis."),
        ToolMessage(content="Useful recent tool result.", tool_call_id="recent", name="lookup"),
    ]))

    assert summary == "Summary: useful recent work."
    assert "Useful recent tool result." in model.calls[0][0].text
    assert "retrying recent history without start_on" in caplog.text


def test_compaction_adds_the_tool_and_subagents_get_their_own_sizing():
    small = replace(FLEET["nemotron-3.5-lightning"], window=65536)   # a 64K card, smaller than the subagent's
    context = HarnessContext(small, backend=store_backend(), compaction=True)
    pieces = context.middleware(GenericFakeChatModel(messages=iter([])))
    assert [p.name for p in pieces] == ["FilesystemMiddleware", "SummarizationMiddleware",
                                        "SummarizationToolMiddleware"]
    spec = {"name": "chunk-analyst", "description": "reads", "system_prompt": "read", "middleware": ["own"]}
    on_omni = context.subagent(spec, GenericFakeChatModel(messages=iter([])), FLEET["nemotron-3-nano-omni"])
    assert on_omni["middleware"][-1] == "own" and len(on_omni["middleware"]) == 4
    assert on_omni["middleware"][0]._tool_token_limit_before_evict == 20_000  # Omni's, not the 64K card's 7,430
    assert context.sized(FLEET["nemotron-3-nano-omni"]).trigger_tokens == 205414


def test_the_run_context_reaches_a_tool():
    from deepagents import create_deep_agent
    from langchain.tools import ToolRuntime, tool

    @tool
    def who(runtime: ToolRuntime[RunContext]) -> str:
        """Who the run is for."""
        return f"{runtime.context.team_id} for {runtime.context.acting_for}"

    context = HarnessContext(FLEET["nemotron-3.5-lightning"], backend=store_backend())
    model = Scripted(messages=iter([AIMessage(content="", tool_calls=[{"id": "w", "name": "who", "args": {}}]),
                                    AIMessage(content="done")]), calls=[])
    agent = create_deep_agent(model=model, tools=[who], middleware=context.middleware(model),
                              backend=context.backend, context_schema=RunContext)
    run = RunContext(tenant_id="t", team_id="research", acting_for="coach@example.com")
    messages = agent.invoke({"messages": [{"role": "user", "content": "who?"}]}, context=run)["messages"]
    assert next(m for m in messages if isinstance(m, ToolMessage)).text == "research for coach@example.com"


def test_a_request_always_fits_beside_its_prompt_and_leaves_deep_agents_an_input_budget(server):
    """2026-10-11: asking vLLM for max_tokens = the window is a 400 ("you requested 262144 output tokens and your
    prompt contains ..."), and Deep Agents' summarization takes max_tokens off the input budget, so with the window
    asked for, every run ended ContextOverflowError. A request asks for nothing, or for what its prompt leaves."""
    from deepagents.middleware.summarization import SummarizationMiddleware
    from types import SimpleNamespace
    url, seen = server
    for card in FLEET.values():
        model = chat_model(card)
        assert model.max_tokens is None or model.max_tokens <= card.window - card.max_input_tokens()
        request = SimpleNamespace(model=model, model_settings={})
        budget = SummarizationMiddleware._input_budget(SimpleNamespace(), request)
        assert budget > HarnessContext(card, backend=store_backend()).trigger_tokens   # summarized before refused
    chat_model(replace(FLEET["nemotron-3-nano-omni"], url=url)).invoke([HumanMessage("Summarize this image.")])
    assert seen[-1]["max_tokens"] == 20480
    chat_model(replace(FLEET["nemotron-3-super"], url=url)).invoke([HumanMessage("Plan the week.")])
    assert "max_tokens" not in seen[-1] and "max_completion_tokens" not in seen[-1]


def test_a_fallback_takes_what_the_model_takes_and_replies_as_long():
    """Lightning's native 1M is a window no other model holds: it falls back to the rest, smallest first, for the
    calls that fit them. A model with a shorter reply never stands in for one with a longer: Lightning (16,000)
    is never Super's (32,000) fallback, although its window holds Super's."""
    from agent_harness.middleware.recovery import fallbacks
    found = {name: [c.name for c in fallbacks(card, FLEET)] for name, card in FLEET.items()}
    assert found["nemotron-3.5-lightning"] == ["nemotron-3-nano-omni", "nemotron-3-super"]
    assert found["nemotron-3-super"] == [] and found["nemotron-3-nano-omni"] == []
    small = replace(FLEET["nemotron-3.5-lightning"], name="small", window=65536)   # held by every model: those first
    assert [c.name for c in fallbacks(small, {**FLEET, "small": small})] == [
        "nemotron-3-nano-omni", "nemotron-3-super", "nemotron-3.5-lightning"]
