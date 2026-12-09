"""The model fleet as the harness's agents see it: one `ModelCard` per served model, made into `ChatNVIDIA` models.

A card says what its model needs to be called right and to have its context managed right: where it is served,
its context window and how much of it to keep free for a reply, and the sampling and chat-template switches its
model card asks for. There are no effort levels: each model runs in the mode its card runs by default.
`max_input_tokens` (the window less the reply's reserve) becomes the chat model's profile, which is how Deep Agents'
summarization knows when a context is full.

**A card is its model's deployed config.** Two things are read from the deployment rather than written here:

- the **window**, from the model's own server: `served()` reads `max_model_len` from vLLM's `/v1/models`, which is
  the deployment's `--max-model-len` (quantlay-infra `platform/llm/`). When the deployment changes, so does the card;
- the **request settings**, from the harness's deployed fleet (`HARNESS_MODEL_FLEET`): `fleet()` lays each arm's
  `url`, `request` and timeouts over its model's card.

Every model's typed slots are read from its logprobs (`typed_head`, `typed.LogprobHead`).

What stays here is what the deployment doesn't say: a model's modalities, and each model card's reasoning and
sampling. `FLEET`'s windows are only the fallback for a server that can't be reached.

The models are `ChatNVIDIA` (`langchain-nvidia-ai-endpoints`), not `ChatOpenAI`: ChatOpenAI drops vLLM's
`reasoning` field, while ChatNVIDIA keeps a model's reasoning and sends it back with its turn. Lightning
(`truncate_history_thinking: false`) is configured to build on its own earlier reasoning across a tool loop, which
only works when it comes back. `chat_model` makes them `nvidia.FleetChat`, which
also keeps vLLM's token details: each reply's `usage_metadata` counts its prefix-cache hits
(`input_token_details.cache_read`) and its reasoning (`output_token_details.reasoning`).

`register_fleet` registers each card once at startup:

- with `langchain-nvidia-ai-endpoints`, so ChatNVIDIA knows the model, its endpoint and that it calls tools;
- as a Deep Agents harness profile (`NVIDIA:<name>`): the card's prompt and tool settings, and no
  general-purpose subagent (`task`), since the harness's agents hand work to async members, not regular subagents;
- as a provider profile (`nvidia:<name>`), so `create_deep_agent(model="nvidia:nemotron-3-super")` builds the same model.

`register_frontier` gives the frontier model, for an agent that runs on it alone, the same: no general-purpose subagent.

The fleet as deployed. Each model reasons and samples as its Hugging Face card says. No reply is capped: a request
asks for no max_tokens, so vLLM gives the window less the prompt (Omni asks for its card's 20,480, since its
generation config would cap an unasked reply at 16,384). The reserve is the card's `max_tokens`, kept free for the
reply when a prompt is sized.

| Model | Window (`--max-model-len`) | Reserve | Reasoning and sampling (its card) |
|---|---|---|---|
| `nemotron-3-nano-omni` (text, images, video) | 262,144, its native 256K, on spark1 | 20,480 | thinking on, `reasoning_budget` 16,384 with a 1,024 grace (`thinking_token_budget` 17,408) |
| `nemotron-3.5-lightning` | 1,048,576, its native 1M, on spark2 | 16,000 | thinking on with no budget, temperature 1.0, top_p 0.95, history thinking kept |
| `nemotron-3-super` | 524,288, for its role as planner, supervisor and judge (the model takes up to 1M) | 32,000 | full thinking with no budget (the card's normal mode); temperature 1.0, top_p 0.95, plus repetition_penalty 1.05 against runaway loops; a 30-minute call timeout |

Qwen3.8-27B was dropped from the fleet on 2026-10-12 (owner: "drop qwen, kill it, do not need anymore"): its
repository and code work went to Omni.
"""

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field, replace

log = logging.getLogger(__name__)

FLEET_ENV = "HARNESS_MODEL_FLEET"
SAMPLING = ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty", "seed")


@dataclass(frozen=True)
class ModelCard:
    """One served model: where it is, its window, and the request settings its model card asks for."""

    name: str                                     # vLLM's --served-model-name
    url: str                                      # its OpenAI-compatible base URL, ending /v1
    window: int                                   # vLLM's --max-model-len: prompt and reply together
    output: int                                   # the room a prompt leaves for the reply (the card's max_tokens)
    max_tokens: int | None = None                 # what a request asks for; None asks nothing, so vLLM gives the
                                                  # window less the prompt (an explicit ask must fit beside it)
    sampling: dict = field(default_factory=dict)  # temperature, top_p, top_k, min_p, presence/repetition penalty
    template: dict = field(default_factory=dict)  # chat_template_kwargs
    extra: dict = field(default_factory=dict)     # other request fields vLLM reads (thinking_token_budget)
    timeout_seconds: float = 600.0                # a whole call, reasoning and reply
    modalities: tuple = ("text",)
    images_per_prompt: int | None = None          # vLLM's --limit-mm-per-prompt images; None: no limit
    prompt_suffix: str | None = None              # added after the agent's instructions (a harness profile)
    tool_descriptions: dict = field(default_factory=dict)
    excluded_tools: frozenset = frozenset()
    first_byte_timeout_seconds: float = 60.0
    idle_timeout_seconds: float = 120.0           # the longest silence in a reply that has begun (a dead stream)

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or any(c.isspace() for c in self.name):
            raise ValueError(f"model card name {self.name!r}: the served model name")
        if not isinstance(self.url, str) or not self.url.startswith(("http://", "https://")):
            raise ValueError(f"model card {self.name}: url is an http(s) base URL")
        for name in ("window", "output"):
            if not isinstance(getattr(self, name), int) or getattr(self, name) < 1:
                raise ValueError(f"model card {self.name}: {name} is a positive integer")
        unknown = set(self.sampling) - set(SAMPLING)
        if unknown:
            raise ValueError(f"model card {self.name}: unknown sampling settings {sorted(unknown)}")
        if self.sampling.get("temperature") == 0:
            raise ValueError(f"model card {self.name}: greedy decoding (temperature 0) is not a model card setting")
        if (not isinstance(self.first_byte_timeout_seconds, (int, float))
                or not 0 < self.first_byte_timeout_seconds < float("inf")):
            raise ValueError(f"model card {self.name}: first_byte_timeout_seconds must be positive")
        if (not isinstance(self.idle_timeout_seconds, (int, float))
                or not 0 < self.idle_timeout_seconds < float("inf")):
            raise ValueError(f"model card {self.name}: idle_timeout_seconds must be positive")
        if self.max_tokens is not None and not 0 < self.max_tokens <= self.output:
            raise ValueError(f"model card {self.name}: max_tokens fits in the room a prompt leaves (output)")
        if self.output >= self.window:
            raise ValueError(f"model card {self.name}: the reply's reserve must leave room for a prompt")
        object.__setattr__(self, "modalities", tuple(self.modalities))
        object.__setattr__(self, "excluded_tools", frozenset(self.excluded_tools))

    def max_input_tokens(self):
        """The most a prompt may take: the window less the reply's reserve."""
        return self.window - self.output

    def request(self):
        """What a call sends beyond the messages and tools: sampling, chat-template switches and extra fields."""
        body = {k: v for k, v in self.sampling.items() if k not in ("temperature", "top_p", "seed")}
        body.update(self.extra)
        if self.template:
            body["chat_template_kwargs"] = dict(self.template)
        return body

    def fits(self, tokens):
        """Whether a context of `tokens` fits this model: what a router checks before moving a turn here."""
        return tokens <= self.max_input_tokens()


def _vllm(arm, port):
    return f"http://vllm-{arm}.llm.svc.cluster.local:{port}/v1"


# Reasoning and sampling as each model's card on Hugging Face gives them (the snapshot each arm serves), in the one
# mode the card runs by default: no harness effort levels, which don't line up with how any of these models is
# switched. `output` is the card's max_tokens, kept free for the reply when a prompt is sized. A request asks for no
# max_tokens, so vLLM gives the window less the prompt: the deployed length. (Asking for the window itself is a 400:
# vLLM refuses a max_tokens that doesn't fit beside the prompt.) Omni's generation_config caps an unasked reply at
# 16384, below its card's 20480, so Omni asks for 20480, which always fits: its prompts leave that much room. The
# timeout is the whole call's, long enough for full reasoning.
FLEET = {card.name: card for card in (
    # Thinking mode: temperature 0.6, top_p 0.95 (generation_config, vLLM's defaults), max_tokens 20480,
    # reasoning_budget 16384 with a 1024-token grace (thinking_token_budget = budget + grace).
    ModelCard(name="nemotron-3-nano-omni", url=_vllm("omni", 8600), window=262_144, output=20480, max_tokens=20480,
              modalities=("text", "image", "video"), images_per_prompt=2,
              extra={"thinking_token_budget": 16384 + 1024},
              template={"enable_thinking": True, "reasoning_budget": 16384}),
    # Thinking on (the default), no budget; temperature 1.0, top_p 0.95; max_tokens 16000.
    ModelCard(name="nemotron-3.5-lightning", url=_vllm("lightning", 8601), window=1_048_576, output=16000,
              sampling={"temperature": 1.0, "top_p": 0.95},
              template={"enable_thinking": True, "force_nonempty_content": True,
                        "truncate_history_thinking": False}),
    # Full thinking (the card's normal mode; `low_effort` is its other), no budget; temperature 1.0, top_p 0.95;
    # max_tokens 32000. repetition_penalty 1.05 is not the card's: it stops runaway loops.
    ModelCard(name="nemotron-3-super", url=_vllm("super", 8602), window=524_288, output=32000,
              sampling={"temperature": 1.0, "top_p": 0.95, "repetition_penalty": 1.05}, timeout_seconds=1800),
)}
"""The fleet as deployed (quantlay-infra `platform/llm/` and `HARNESS_MODEL_FLEET`), before `fleet()` and
`served()` read the deployment itself."""


def _split(request):
    """A deployed request body as a card's sampling, chat-template switches and other fields."""
    rest = dict(request or {})
    template = rest.pop("chat_template_kwargs", None) or {}
    sampling = {k: rest.pop(k) for k in list(rest) if k in SAMPLING}
    return sampling, template, rest


def deployed(card, arm):
    """`card` with a deployed arm (`HARNESS_MODEL_FLEET`) laid over it: its URL, its request and its timeouts.

    An arm's `request` is split into sampling, `chat_template_kwargs` and the other fields vLLM reads
    (`thinking_token_budget`); its `max_tokens` is the room a prompt leaves for the reply. An arm has no efforts:
    one that still lists them is logged, with what to set instead, and they are not used."""
    sampling, template, extra = _split(arm.get("request"))
    changes = {"url": arm.get("url") or card.url, "sampling": {**card.sampling, **sampling},
               "template": {**card.template, **template}, "extra": {**card.extra, **extra}}
    if arm.get("max_tokens"):
        changes["output"] = arm["max_tokens"]
    if arm.get("timeout_seconds"):
        changes["timeout_seconds"] = arm["timeout_seconds"]
    if "first_byte_timeout_seconds" in arm:
        changes["first_byte_timeout_seconds"] = arm["first_byte_timeout_seconds"]
    if "idle_timeout_seconds" in arm:
        changes["idle_timeout_seconds"] = arm["idle_timeout_seconds"]
    if "images_per_prompt" in arm:
        changes["images_per_prompt"] = arm["images_per_prompt"]
    if "efforts" in arm:
        log.warning("%s: the %s arm lists efforts, which the harness no longer has; they are not used. Put its "
                    "request and timeout_seconds on the arm itself (the model card's own mode)", FLEET_ENV,
                    arm.get("model"))
    return replace(card, **changes)


def fleet(env=None):
    """The model cards as deployed: `FLEET`, with each arm of `HARNESS_MODEL_FLEET` laid over its model's card.
    An arm whose model has no card is left out, and logged."""
    env = os.environ if env is None else env
    cards = dict(FLEET)
    if not env.get(FLEET_ENV):
        return cards
    record = json.loads(env[FLEET_ENV])
    arms = record.get("arms") if isinstance(record, dict) else None
    if not isinstance(arms, list) or not all(isinstance(a, dict) for a in arms):
        raise ValueError(f"{FLEET_ENV} is a JSON object with a list of arms")
    for arm in arms:
        if arm.get("model") in cards:
            cards[arm["model"]] = deployed(cards[arm["model"]], arm)
        else:
            log.warning("%s: no model card for %r; its arm is left out", FLEET_ENV, arm.get("model"))
    return cards


@dataclass(frozen=True)
class Served:
    """The cards with their served windows, and the servers that couldn't say (name -> why)."""

    cards: dict
    errors: dict


async def served(cards, *, timeout=5.0):
    """The cards with each window as its server reports it. vLLM's `/v1/models` gives `max_model_len`, the
    deployment's `--max-model-len`. A server that can't be reached keeps its card and is named in `errors`."""
    import httpx

    async def one(client, card):
        try:
            response = await client.get(card.url.rstrip("/") + "/models")
            response.raise_for_status()
            entry = next((m for m in response.json().get("data", ()) if m.get("id") == card.name), None)
            window = entry.get("max_model_len") if entry else None
            if not isinstance(window, int):
                raise LookupError(f"{card.url} doesn't list {card.name} with a max_model_len")
            return replace(card, window=window), None
        except Exception as error:  # unreachable, or a window the card's reply doesn't fit: keep the card
            return card, f"{type(error).__name__}: {error}"

    cards = dict(cards)
    async with httpx.AsyncClient(timeout=timeout) as client:
        results = await asyncio.gather(*(one(client, card) for card in cards.values()))
    for (name, card), (found, error) in zip(list(cards.items()), results, strict=True):
        cards[name] = found
        if error:
            log.warning("model %s: window not read from its server (%s); keeping %d", name, error, card.window)
    return Served(cards, {name: error for name, (_, error) in zip(cards, results, strict=True) if error})


def chat_model(card, *, api_key=None):
    """The card's model as a `ChatNVIDIA` (`nvidia.FleetChat`, which keeps vLLM's token details), with its window as
    the model profile."""
    from agent_harness.context.nvidia import FleetChat
    known(card)
    # None: no max_tokens is sent, and vLLM gives the window less the prompt (FleetChat clears ChatNVIDIA's 1024)
    return FleetChat(base_url=card.url, model=card.name, api_key=api_key or "unused",
                     max_completion_tokens=card.max_tokens, timeout=card.timeout_seconds,
                     first_byte_timeout_seconds=card.first_byte_timeout_seconds,
                     idle_timeout_seconds=card.idle_timeout_seconds,
                     images_per_prompt=card.images_per_prompt,
                     **{k: card.sampling[k] for k in ("temperature", "top_p", "seed") if k in card.sampling},
                     model_kwargs=card.request(),
                     profile={"max_input_tokens": card.max_input_tokens(), "max_output_tokens": card.output,
                              "tool_calling": True, "reasoning_output": True,
                              "image_inputs": "image" in card.modalities,
                              "video_inputs": "video" in card.modalities,
                              "image_tool_message": False})   # vLLM takes images in user turns only (middleware.images)


def typed_head(card, *, api_key=None):
    """What reads typed slots on the card's server: its logprobs (`typed.LogprobHead`, one request per slot)."""
    from agent_harness.typed.logprobs import LogprobHead
    return LogprobHead.of(card, api_key=api_key)


def known(card):
    """Tell `langchain-nvidia-ai-endpoints` about the card's model: its endpoint, and that it calls tools."""
    from langchain_nvidia_ai_endpoints import Model, register_model
    from langchain_nvidia_ai_endpoints._statics import MODEL_TABLE
    if card.name not in MODEL_TABLE:
        register_model(Model(id=card.name, model_type="chat", client="ChatNVIDIA",
                             endpoint=card.url.rstrip("/") + "/chat/completions", supports_tools=True,
                             supports_structured_output=True))


def register_fleet(cards):
    """Register each card with ChatNVIDIA and as Deep Agents profiles. Safe to call again."""
    from deepagents import (
        GeneralPurposeSubagentProfile, HarnessProfile, ProviderProfile, register_harness_profile,
        register_provider_profile,
    )
    for card in cards:
        known(card)
        register_harness_profile(f"NVIDIA:{card.name}", HarnessProfile(
            system_prompt_suffix=card.prompt_suffix, tool_description_overrides=dict(card.tool_descriptions),
            excluded_tools=card.excluded_tools, general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))
        register_provider_profile(f"nvidia:{card.name}", ProviderProfile(init_kwargs_factory=_built(card)))


def register_frontier(spec):
    """Register the Deep Agents harness profile of the frontier model (`<provider>:<model>`, as `HARNESS_FRONTIER`
    names it) for an agent that runs on it alone: no general-purpose subagent (`task`), as on the fleet. Nothing else of
    the profile is set, so the provider's own defaults hold, and no `ModelCard` is made for it. Safe to call again."""
    from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, register_harness_profile
    register_harness_profile(spec, HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))


def _built(card):
    def kwargs():
        # ChatNVIDIA's own max_tokens is 1024 when none is given: a None in model_kwargs becomes its max_tokens
        asked = ({"max_completion_tokens": card.max_tokens} if card.max_tokens is not None else {})
        return {"base_url": card.url, "api_key": "unused", **asked,
                "timeout": card.timeout_seconds,
                **{k: card.sampling[k] for k in ("temperature", "top_p", "seed") if k in card.sampling},
                "model_kwargs": {**card.request(), **({} if asked else {"max_tokens": None})},
                "profile": {"max_input_tokens": card.max_input_tokens(), "max_output_tokens": card.output,
                            "tool_calling": True, "reasoning_output": True}}
    return kwargs
