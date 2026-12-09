"""Switchyard routing as agent middleware: each model call goes to the model a NeMo Switchyard algorithm picks.

The integration LangChain documents for Deep Agents (`langchain-nvidia-switchyard`), on Switchyard 0.3.0's API:
`create_deep_agent(model=..., middleware=[SwitchyardRoutingMiddleware(...)])`. That package is written against
Switchyard's August API (`LlmTarget`, `Algorithm.run`), which 0.3.0 removed: there the algorithm runs over the
models it is given with each call (`Algorithm.run_stream`), and the host makes the call it decides on.

    router = algorithms.stage_router(picker="efficient_first", confidence_threshold=0.5, recent_window=3)
    routing = SwitchyardRoutingMiddleware(router, {"capable": [sonnet], "efficient": [nemotron]})
    agent = create_deep_agent(model=nemotron, middleware=[routing])

The harness's agents get it from their route (`agents.routing`): which models, and which algorithm.

How a model call runs:
- The algorithm reads the call as a Switchyard request: the agent's instructions, the conversation and the tools,
  as text and tool calls. Other content (images, files) is named, not sent. The call carries the thread and its
  user turn as Switchyard's session (`x-switchyard-session-id`), so a classifier with session affinity judges each
  new user turn once and keeps that turn's tool calls on its pick.
- It may ask for calls while it decides (`Step.CallModel`):
  - a judge call (a classifier's forecast, an escalation judge's verdict) goes to a `judge` model, with the judge's
    JSON schema as structured output;
  - a serving call (escalation routing serving the turn on the efficient model first) goes through the agent's own
    model handler with that model.
- Its outcome (`Step.Done`) names the models, best first. The call goes to the first that can serve it: one that
  takes the call's images, video or audio and whose window fits the context (`cards`, a model's `ModelCard`), and
  to the next one that can when that call fails (once). The agent's handler makes the call, so tool binding, streaming, structured
  output and the other middleware work as without routing, and the model receives all the content. When a serving
  call already produced the answer, that answer is the result.
- Without an algorithm, the call goes to the first group's models in that order, the same way.
- Routing may add to the request (a tier's system prompt before the agent's instructions, a handoff note after the
  conversation). The call carries both.
- A model gets another model's earlier turns as text and tool calls: provider blocks (signed thinking) and reasoning
  go back only to the model that wrote them.
- The decision is on the answer, as `response_metadata["switchyard"]`: the model, its category and group, the models
  in order, the ones passed over and why, the algorithm, the outcome id and its evidence. A routing error fails the
  call: there is no silent default.

Models are given by category, best first, each a chat model or a `(model_id, chat model)` pair: `capable`,
`efficient`, `judge`, or a group a custom classifier names. `any` (every model a decision may pick) is every model
outside `judge` unless it is given.
"""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.utils.function_calling import convert_to_openai_tool

SESSION_HEADER = "x-switchyard-session-id"
MODALITIES = {"image": "image", "video": "video", "audio": "audio"}
FAILOVER = 2  # the models a call tries: the pick, and the next one that can serve it when the pick fails
LABELS = 4096  # the user turns whose judged group is remembered


class SwitchyardRoutingMiddleware(AgentMiddleware):
    """Route each of an agent's model calls with a Switchyard algorithm over the given models."""

    def __init__(self, algorithm, models: Mapping[str, Sequence[BaseChatModel | tuple[str, BaseChatModel]]], *,
                 cards: Mapping | None = None):
        """`algorithm`: a Switchyard algorithm, or None to serve the first group in order. `cards`: by model id,
        what a model takes and holds (`modalities`, `fits(tokens)`); a model without one is assumed to take any
        call."""
        super().__init__()
        self.algorithm = algorithm
        self.models: dict[str, BaseChatModel] = {}
        self.categories: dict[str, list[str]] = {}
        for category, entries in models.items():
            self.categories[category] = [self._add(entry) for entry in entries]
        if "any" not in self.categories:
            pool = [i for category, ids in self.categories.items() if category != "judge" for i in ids]
            self.categories["any"] = list(dict.fromkeys(pool))
        self.judges = set(self.categories.get("judge", ()))
        self.cards = dict(cards or {})
        self._labels: OrderedDict = OrderedDict()  # session -> the group a judge picked for it

    def _add(self, entry):
        model_id, model = entry if isinstance(entry, tuple) else (None, entry)
        for known, existing in self.models.items():
            if existing is model:
                return known
        name = model_id or next((value for value in (getattr(model, "model_name", None), getattr(model, "model", None))
                                 if isinstance(value, str) and value), model._llm_type)
        model_id, n = name, 1
        while model_id in self.models:
            n += 1
            model_id = f"{name}#{n}"
        self.models[model_id] = model
        return model_id

    @property
    def groups(self):
        return {c: ids for c, ids in self.categories.items() if c not in ("any", "judge")}

    def category(self, model_id):
        return next((c for c, ids in self.categories.items() if c != "any" and model_id in ids), "any")

    def group(self, selected, verdict=None, session=None):
        """The group a decision picked: the one its judge named (now, or earlier in the same user turn), else the
        group whose models lead the selection."""
        matches = [g for g, ids in self.groups.items() if list(selected[:len(ids)]) == ids]
        named = [v for v in (verdict or {}).values() if isinstance(v, str) and v in matches]
        if named:
            if session:
                self._labels[session] = named[0]
                while len(self._labels) > LABELS:
                    self._labels.popitem(last=False)
            return named[0]
        if session in self._labels and self._labels[session] in matches:
            return self._labels[session]
        return max(matches, key=lambda g: len(self.groups[g])) if matches else self.category(selected[0])

    async def awrap_model_call(self, request, handler):
        return await self._route(request, handler)

    def wrap_model_call(self, request, handler):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            async def call(routed):
                return handler(routed)
            return asyncio.run(self._route(request, call))
        raise RuntimeError("Switchyard routing inside a running event loop needs the async API (ainvoke, astream)")

    async def _route(self, request: ModelRequest, handler: Callable):
        from switchyard.libsy import Step
        sent = switchyard_request(request)
        if self.algorithm is None:
            group = next(iter(self.groups))
            response, chosen, passed = await self._answer(request, sent, sent, self.groups[group], handler)
            return self._decided(response, chosen, group, passed, list(self.groups[group]), None)
        served, verdicts = {}, []
        session = session_key(request)
        headers = {SESSION_HEADER: session} if session else None
        async for step in self.algorithm.run_stream(sent, self.categories, headers=headers):
            match step:
                case Step.CallModel(call):
                    await self._serve(call, request, sent, handler, served, verdicts)
                case Step.Done(outcome):
                    selected = list(outcome.selected_model_ids)
                    group = self.group(selected, verdicts[-1] if verdicts else None, session)
                    if outcome.response is not None:
                        chosen = selected[0]
                        if chosen not in served:
                            raise RuntimeError(f"Switchyard answered with {chosen}, which this middleware never called")
                        response, passed = served[chosen], []
                    else:
                        response, chosen, passed = await self._answer(request, sent, outcome.request, selected,
                                                                       handler)
                    return self._decided(response, chosen, group, passed, selected, outcome.metadata)
        raise RuntimeError("Switchyard ended without a routing outcome")

    async def _answer(self, request, sent, routed, selected, handler):
        """The call on the first selected model that can serve it, then the next ones in turn if it fails:
        (response, the model that answered, [{model, reason}] for the ones passed over)."""
        from langgraph.errors import GraphBubbleUp
        tokens, needs = context_tokens(request), modalities(request.messages)
        able = [m for m in selected if m not in self.judges and self._takes(m, needs) and self._fits(m, tokens)]
        passed = [{"model": m, "reason": "content" if not self._takes(m, needs) else "context"}
                  for m in selected if m not in self.judges and m not in able]
        if not able:  # nothing takes it all: the best that holds the context, else the first pick
            fitting = [m for m in selected if m not in self.judges and self._fits(m, tokens)]
            able = fitting[:1] or [m for m in selected if m not in self.judges][:1]
        able = able[:FAILOVER]
        for model_id in able:
            try:
                return await handler(self._call(request, sent, routed, model_id)), model_id, passed
            except GraphBubbleUp:
                raise
            except Exception as error:
                if model_id == able[-1]:
                    raise
                passed.append({"model": model_id, "reason": f"failed: {type(error).__name__}: {error}"[:300]})
        raise RuntimeError("Switchyard routing found no model to call")

    def _takes(self, model_id, needs):
        card = self.cards.get(model_id)
        return card is None or needs <= set(getattr(card, "modalities", ("text",)))

    def _fits(self, model_id, tokens):
        card = self.cards.get(model_id)
        return card is None or tokens is None or card.fits(tokens)

    def _call(self, request, sent, routed, model_id):
        call = rewritten(request, sent, routed)
        return call.override(model=self.models[model_id], messages=for_model(call.messages, model_id))

    async def _serve(self, call, request, sent, handler, served, verdicts):
        from switchyard.libsy import LlmResponse
        model_id = call.models[0]
        try:
            if model_id in self.judges:
                text = await judge(self.models[model_id], call.request)
                verdicts.append(parsed(text))
                call.respond(LlmResponse.Agg(switchyard_response(model_id, AIMessage(content=text))))
            else:
                response = await handler(self._call(request, sent, call.request, model_id))
                served[model_id] = response
                call.respond(LlmResponse.Agg(switchyard_response(model_id, last_answer(response))))
        except Exception as error:  # noqa: BLE001 - any failure goes back to the algorithm, which decides
            call.fail(error)

    def _decided(self, response, chosen, group, passed, selected, metadata):
        message = last_answer(response)
        message.response_metadata = {**message.response_metadata, "switchyard": {
            "model": chosen, "category": self.category(chosen), "group": group, "models": selected,
            "passed": passed, "algorithm": metadata.algorithm if metadata else "fixed",
            "outcome_id": metadata.outcome_id if metadata else None,
            "evidence": metadata.evidence if metadata else None}}
        return response


def session_key(request):
    """The thread and its user turn: `<thread id>:<user messages so far>`, or None outside a thread."""
    try:
        from langgraph.config import get_config
        thread = (get_config().get("configurable") or {}).get("thread_id")
    except RuntimeError:
        thread = None
    if not thread:
        return None
    return f"{thread}:{sum(isinstance(m, HumanMessage) for m in request.messages)}"


def parsed(text):
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def context_tokens(request):
    """The call's context, approximately: the system message, the messages and the tools."""
    from langchain_core.messages.utils import count_tokens_approximately
    messages = [*([request.system_message] if request.system_message is not None else []), *request.messages]
    try:
        return count_tokens_approximately(messages, tools=list(request.tools) or None)
    except Exception:  # noqa: BLE001 - an unmeasurable context is taken to fit
        return None


def modalities(messages):
    """What a call's messages hold beyond text: image, video, audio."""
    found = set()
    for message in messages:
        for block in message.content_blocks:
            kind = MODALITIES.get(block.get("type"))
            if kind:
                found.add(kind)
    return found


# LangChain → Switchyard: what the algorithm reads.

def switchyard_request(request: ModelRequest) -> dict:
    """The model call as a Switchyard request: instructions, conversation and tools, as text and tool calls."""
    instructions = [] if request.system_message is None else [instruction(request.system_message)]
    turns = []
    for message in request.messages:
        if isinstance(message, SystemMessage):
            instructions.append(instruction(message))
        else:
            turns.append(turn(message))
    tools = []
    for tool in request.tools:
        function = convert_to_openai_tool(tool)["function"]
        tools.append({"name": function["name"], "description": function.get("description", ""),
                      "parameters": function.get("parameters", {"type": "object", "properties": {}})})
    return {"model": "auto", "instructions": instructions, "messages": turns, "tools": tools, "stream": False}


def instruction(message: SystemMessage) -> dict:
    return {"role": "system", "content": text_blocks(message)}


def turn(message: BaseMessage) -> dict:
    if isinstance(message, ToolMessage):
        return {"role": "tool", "content": [{"type": "tool_result", "tool_call_id": message.tool_call_id,
                                             "content": text_blocks(message), "is_error": message.status == "error"}]}
    if isinstance(message, AIMessage):
        calls = [{"type": "tool_call", "id": c["id"], "name": c["name"], "arguments": c["args"]}
                 for c in message.tool_calls]
        text = [{"type": "text", "text": message.text}] if message.text or not calls else []
        return {"role": "assistant", "content": text + calls}
    return {"role": "user", "content": text_blocks(message)}


def text_blocks(message: BaseMessage) -> list[dict]:
    """A message's text. Other content (images, files) is named, not sent: routing reads text and tool calls."""
    blocks = [{"type": "text", "text": block["text"]} if block["type"] == "text" else
              {"type": "text", "text": f"[{block['type']}]"}
              for block in message.content_blocks if block["type"] not in ("reasoning", "tool_call")]
    return blocks or [{"type": "text", "text": ""}]


def switchyard_response(model_id: str, message: AIMessage) -> dict:
    """A model's answer as Switchyard reads it."""
    usage = message.usage_metadata
    return {"model": model_id,
            "outputs": [{"role": "assistant", "content": turn(message)["content"],
                         "stop_reason": "tool_use" if message.tool_calls else "end_turn"}],
            "usage": {key: usage[key] for key in ("input_tokens", "output_tokens", "total_tokens")} if usage else {}}


# Switchyard → LangChain: what the models receive.

async def judge(model: BaseChatModel, request: Mapping) -> str:
    """A judge call: the judge's instructions and the conversation it reviews, answered as JSON when asked."""
    messages = [SystemMessage(content=plain(i)) for i in request.get("instructions") or ()]
    messages += [AIMessage(content=plain(m)) if m.get("role") == "assistant" else HumanMessage(content=plain(m))
                 for m in request.get("messages") or ()]
    response_format = (request.get("output") or {}).get("response_format") or {}
    if response_format.get("type") == "json_schema":
        spec = response_format["json_schema"]
        answer = await model.with_structured_output({"title": spec["name"], **spec["schema"]}).ainvoke(messages)
        return json.dumps(answer)
    return (await model.ainvoke(messages)).text


def plain(entry: Mapping) -> str:
    return "\n".join(block["text"] for block in entry.get("content") or () if block.get("type") == "text")


def rewritten(request: ModelRequest, sent: dict, routed: Mapping) -> ModelRequest:
    """The request with what routing added: instructions before the agent's own, messages after the conversation."""
    known = {plain(entry) for entry in sent["instructions"]}
    added = [plain(entry) for entry in routed.get("instructions") or () if plain(entry) not in known]
    turns = list(routed.get("messages") or ())
    if len(turns) < len(sent["messages"]):
        raise ValueError("Switchyard shortened the conversation, which the middleware cannot apply")
    extra = [AIMessage(content=plain(m)) if m.get("role") == "assistant" else HumanMessage(content=plain(m))
             for m in turns[len(sent["messages"]):]]
    if not added and not extra:
        return request
    system = request.system_message
    if added:
        prefix = [{"type": "text", "text": text} for text in added]
        system = SystemMessage(content=prefix + (system.content_blocks if system else []))
    return request.override(system_message=system, messages=[*request.messages, *extra])


def for_model(messages: Sequence[BaseMessage], model_id: str) -> list[BaseMessage]:
    """Another model's turns as text and tool calls: provider blocks and reasoning go back only to their model."""
    out = []
    for message in messages:
        decision = message.response_metadata.get("switchyard") if isinstance(message, AIMessage) else None
        if decision and decision.get("model") != model_id:
            kwargs = {k: v for k, v in message.additional_kwargs.items() if k not in ("reasoning", "reasoning_content")}
            if not isinstance(message.content, str) or kwargs != message.additional_kwargs:
                message = message.model_copy(update={"content": message.text, "additional_kwargs": kwargs})
        out.append(message)
    return out


def last_answer(response) -> AIMessage:
    if isinstance(response, AIMessage):
        return response
    return next(m for m in reversed(response.result) if isinstance(m, AIMessage))
