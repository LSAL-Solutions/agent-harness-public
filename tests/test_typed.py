"""Typed responses in the new layers: the logprob head against a stand-in vLLM server, typed checks, a Deep Agent
that replies from its head (and decodes when the head isn't sure), typed records, the capability, and served
cards."""

import asyncio
import math
import socket
import threading
import time
from dataclasses import replace

import pytest

pytest.importorskip("deepagents")

import uvicorn
from deepagents.backends import StoreBackend
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from agent_harness.agents import (
    AgentBuilder, AgentRegistry, AgentVersion, Approvals, Build, Context, Contribution, Typed,
)
from agent_harness.backend import namespace
from agent_harness.context import FLEET, ModelCard, typed_head
from agent_harness.context.fleet import served
from agent_harness.errors import BackendError
from agent_harness.typed import TypedResponseContract, TypedSlot
from agent_harness.typed.checks import check
from agent_harness.typed.cells import read_cells
from agent_harness.typed.logprobs import LogprobHead, row

MODEL = "typed-model"
CONTRACT = {
    "contract_id": "researcher.next",
    "slots": [{"name": "response", "cue": "\nNext step:", "choices": [["search", " search"], ["done", " done"]]}],
    "replies": {"search": {"tool": {"name": "search", "arguments": {"query": {"$binding": "question"}}}},
                "done": {"text": "Done: $response"}},
}


class Server:
    """A vLLM server in miniature. `/v1/chat/completions` answers one token with its logprobs: for a "Next step:"
    cue, from `next_steps` (a token it is sure of, a list of (token, logprob), or "busy"), and for a check by the
    criterion's words ("wrong" fails it, "unsure" splits it)."""

    def __init__(self):
        self.next_steps, self.chats = [], []

    async def chat(self, request: Request):
        body = await request.json()
        self.chats.append(body)
        cue = body["messages"][-1]["content"]
        if cue.startswith("Next step"):
            first = self.next_steps.pop(0)
            if first == "busy":
                return JSONResponse({"error": {"message": "the engine is busy"}}, status_code=409)
            listed = first if isinstance(first, list) else [(first, -0.01), (" think", -6.0)]
        elif "wrong" in cue:
            listed = [(" No", -0.01), (" Yes", -6.0)]
        elif "unsure" in cue:
            listed = [(" Yes", -0.9), (" No", -1.1)]
        else:
            listed = [(" Yes", -0.02), ("yes", -5.0), (" Sure", -6.0)]
        top = [{"token": token, "logprob": logprob} for token, logprob in listed]
        return JSONResponse({"id": f"chatcmpl-{len(self.chats)}", "object": "chat.completion", "choices": [{
            "index": 0, "finish_reason": "length", "message": {"role": "assistant", "content": listed[0][0]},
            "logprobs": {"content": [{**top[0], "top_logprobs": top}]}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 1, "total_tokens": 21}})

    async def models(self, request):
        return JSONResponse({"data": [{"id": MODEL, "max_model_len": 32768},
                                      {"id": "plain-model", "max_model_len": 16384}]})


@pytest.fixture(scope="module")
def server():
    vllm = Server()
    app = Starlette(routes=[Route("/v1/chat/completions", vllm.chat, methods=["POST"]),
                            Route("/v1/models", vllm.models)])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not running.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the stand-in server didn't start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/v1", vllm
    running.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def vllm(server):
    _, vllm = server
    for kept in (vllm.next_steps, vllm.chats):
        kept.clear()
    return vllm


def card(url, **changes):
    return ModelCard(**{"name": MODEL, "url": url, "window": 32768, "output": 4096, **changes})


def test_the_head_reads_each_slot_from_one_token_of_logprobs(server, vllm):
    url, _ = server
    head = LogprobHead.of(card(url))
    slot = TypedSlot("response", "\nNext step:", (("search", " search"), ("done", " done")))
    vllm.next_steps[:] = [" done", " search", "busy"]
    readout = head.read_slots([{"role": "user", "content": "Who leads in sacks?"}], (slot,))
    assert readout.receipt_ref == "logprobs:chatcmpl-1+0" and head.last_usage["completion_tokens"] == 1
    assert readout.rows["response"].logits == {"search": -6.0, "done": -0.01}  # unlisted: the least listed
    sent = vllm.chats[0]
    assert sent["max_tokens"] == 1 and sent["messages"][-1] == {"role": "user", "content": "Next step:"}
    again = asyncio.run(head.aread_slots([{"role": "user", "content": "And now?"}], (slot,)))
    assert again.rows["response"].logits["search"] == -0.01
    with pytest.raises(BackendError, match="HTTP 409"):
        head.read_slots([], (slot,))


def test_checks_are_yes_or_no_per_criterion_sixteen_to_a_contract(server, vllm):
    url, _ = server
    head = typed_head(card(url))
    criteria = [f"Criterion text {n}" for n in range(1, 21)]
    found = check(head, [{"role": "user", "content": "The answer."}], criteria, question="Is it met?")
    assert found["verdict"] == "pass" and len(found["receipts"]) == 2 and len(vllm.chats) == 20
    assert "Criterion 1: Criterion text 1\nIs it met? Answer yes or no:" in {b["messages"][-1]["content"]
                                                                            for b in vllm.chats}
    failed = check(head, [], ["wrong: Names the leader", "wrong: Cites a source"], question="Does it meet it?")
    assert failed["verdict"] == "fail" and failed["failing"] == ["wrong: Names the leader", "wrong: Cites a source"]
    unsure = check(head, [], ["unsure: Names the leader"], question="Does the answer meet it?")
    assert unsure["verdict"] == "unsure" and unsure["criteria"][0]["state"] == "UNSTABLE"


class Never(GenericFakeChatModel):
    """A model that must not be called: the head answers."""

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, *args, **kwargs):
        raise AssertionError("the model decoded")


class Decodes(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def search(query: str) -> str:
    """Search for it."""
    return f"found: {query}"


class Search:
    def contribute(self, build):
        return Contribution(tools=(StructuredTool.from_function(search),))


def builder(url, model, store=None):
    registry = AgentRegistry(store or InMemoryStore())
    registry.save(AgentVersion(agent_id="researcher", kind="deep-agent", description="Reads and reports.",
                               instructions="Research the question.", model=MODEL, typed=CONTRACT))
    capabilities = [Context(), Search(), Typed(bindings=lambda request: {"question": request.messages[0].text}),
                    Approvals()]
    return AgentBuilder(registry, {MODEL: card(url)}, capabilities, model_for=lambda c: model,
                        backend=StoreBackend(store=InMemoryStore(), namespace=namespace("t", "a")))


def test_a_typed_agent_replies_from_its_head_and_never_decodes(server, vllm):
    url, _ = server
    vllm.next_steps[:] = [" search", " Done"]
    agent = builder(url, Never(messages=iter([]))).build("researcher")
    messages = agent.invoke({"messages": [{"role": "user", "content": "Who leads in sacks?"}]})["messages"]
    call, tool, reply = messages[1], messages[2], messages[3]
    assert call.tool_calls[0]["name"] == "search" and call.tool_calls[0]["args"] == {"query": "Who leads in sacks?"}
    assert isinstance(tool, ToolMessage) and tool.text == "found: Who leads in sacks?"
    assert reply.text == "Done: done" and len(messages) == 4
    said = reply.response_metadata["typed_readout"]
    assert said["contract"] == "researcher.next" and said["receipt_ref"] == "logprobs:chatcmpl-2+0"
    assert said["cells"]["response"]["state"] == "COMMITTED" and said["cells"]["response"]["declared_mass"] > 0.98
    first, second = vllm.chats
    assert first["messages"][0]["role"] == "system" and "Research the question." in first["messages"][0]["content"]
    assert [m["role"] for m in second["messages"][1:-1]] == ["user", "assistant", "tool"]


def test_an_unsure_or_busy_head_lets_the_model_decode(server, vllm):
    url, _ = server
    vllm.next_steps[:] = [[(" done", -0.9), (" search", -1.1)], "busy"]
    model = Decodes(messages=iter([AIMessage(content="Decoded: Myles Garrett."),
                                   AIMessage(content="Decoded again.")]))
    agent = builder(url, model).build("researcher")
    reply = agent.invoke({"messages": [{"role": "user", "content": "Who leads?"}]})["messages"][-1]
    said = reply.response_metadata["typed_readout"]
    assert reply.text == "Decoded: Myles Garrett." and said["decoded"] is True
    assert said["cells"]["response"]["state"] == "UNSTABLE"
    assert said["cells"]["response"]["margin"] == pytest.approx(0.2)
    reply = agent.invoke({"messages": [{"role": "user", "content": "And now?"}]})["messages"][-1]
    assert reply.text == "Decoded again." and "HTTP 409" in reply.response_metadata["typed_readout"]["error"]


def test_typed_records_cards_and_the_capability():
    agent = AgentVersion(agent_id="researcher", kind="deep-agent", description="d", model=MODEL, typed=CONTRACT)
    assert agent.typed["reply_slot"] == "response" and agent.typed["mass_floor"] == 0.013
    assert AgentVersion.from_record(agent.as_record()).contract() == agent.contract()
    with pytest.raises(ValueError, match="typed contract"):
        AgentVersion(agent_id="researcher", kind="deep-agent", description="d", model=MODEL,
                     typed={**CONTRACT, "replies": {"search": {"text": "x"}}})
    with pytest.raises(ValueError, match="graph kind"):
        AgentVersion(agent_id="echo", kind="graph", description="d", graph="m:f", typed=CONTRACT)
    super_ = FLEET["nemotron-3-super"]
    part = Typed().contribute(Build(replace(agent, model=super_.name), super_, None))
    first = part.middleware[0].head
    assert first.head is None                                   # made on the first typed read, not before
    head = first.make()
    assert isinstance(head, LogprobHead) and head.base_url == super_.url and head.model_id == super_.name
    assert isinstance(typed_head(FLEET["nemotron-3-nano-omni"]), LogprobHead)


def test_served_cards_read_their_window_from_the_server(server):
    url, _ = server
    cards = {MODEL: card(url), "plain-model": card(url, name="plain-model"), "absent": card(url, name="absent")}
    found = asyncio.run(served(cards, timeout=2))
    assert found.cards[MODEL].window == 32768 and found.cards["plain-model"].window == 16384
    assert found.cards["absent"].window == 32768 and set(found.errors) == {"absent"}


YES_NO = TypedSlot("c1", "Criterion 1: x\nIs it met? Answer yes or no:", (("pass", "yes"), ("fail", "no")))


def test_a_logprob_row_adds_up_a_words_tokens_and_bounds_the_unlisted():
    found = [(" Yes", -0.1), ("yes", -3.0), (" Sure", -2.5), ("No", -4.0)]
    listed = row(YES_NO, found)
    assert listed.logits["pass"] == pytest.approx(math.log(math.exp(-0.1) + math.exp(-3.0)))
    assert listed.logits["fail"] == -4.0 and listed.log_partition == 0.0
    unlisted = row(YES_NO, [(" Yes", -0.1), (" Sure", -2.5)])
    assert unlisted.logits["fail"] == -2.5  # the least listed: the margin over it is a lower bound
    contract = TypedResponseContract("c", (YES_NO,), {"pass": {"text": "p"}, "fail": {"text": "f"}}, reply_slot="c1")
    from agent_harness.typed.contract import TypedReadout
    cells = read_cells(contract, TypedReadout({"c1": listed}, "r", True, 1))
    assert cells["c1"]["value"] == "pass" and cells["c1"]["state"] == "COMMITTED"
    assert cells["c1"]["declared_mass"] == pytest.approx(math.exp(-0.1) + math.exp(-3.0) + math.exp(-4.0))


def test_any_server_reads_typed_checks_from_its_logprobs(server, vllm):
    url, _ = server
    head = typed_head(card(url, template={"enable_thinking": True, "low_effort": True}))
    assert isinstance(head, LogprobHead)
    found = check(head, [{"role": "user", "content": "The answer."}],
                  ["Names the leader", "wrong: Cites a source", "unsure: Is short"], question="Is it met?")
    assert found["verdict"] == "fail" and found["failing"] == ["wrong: Cites a source"]
    assert [row["state"] for row in found["criteria"]] == ["COMMITTED", "COMMITTED", "UNSTABLE"]
    assert found["receipts"][0].startswith("logprobs:chatcmpl-")
    assert len(vllm.chats) == 3  # one request per slot
    for body in vllm.chats:
        assert body["max_tokens"] == 1 and body["logprobs"] is True and body["top_logprobs"] == 20
        assert body["chat_template_kwargs"] == {"enable_thinking": False, "low_effort": True}
        assert body["messages"][0]["content"] == "The answer." and body["messages"][-1]["role"] == "user"
    assert sorted(b["messages"][-1]["content"] for b in vllm.chats)[0].startswith("Criterion 1: Names the leader")
