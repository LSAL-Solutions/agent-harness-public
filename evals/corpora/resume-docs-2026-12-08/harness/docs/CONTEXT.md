# Context: model cards and HarnessContext

`agent_harness.context` manages what an agent's context holds and keeps it inside its model's window. It
uses Deep Agents' own pieces:
- [profiles](https://docs.langchain.com/oss/python/deepagents/profiles);
- [runtime context](https://docs.langchain.com/oss/python/deepagents/context-engineering#runtime-context);
- [offloading](https://docs.langchain.com/oss/python/deepagents/context-engineering#offloading);
- [summarization](https://docs.langchain.com/oss/python/deepagents/context-engineering#summarization).

## Why

Deep Agents sizes summarization from the chat model's profile: 85% of `max_input_tokens`. Our models are served
by vLLM under our own names, so no profile knows them. Without one, Deep Agents summarizes at 170,000 tokens,
past every window but Super's, and offloads tool results over 20,000 tokens, most of Omni's window.

## Model cards (`context/fleet.py`)

A `ModelCard` is one served model as deployed:
- its URL;
- its window (`--max-model-len`) and the reserve kept free for a reply;
- its sampling and chat-template switches, in the one mode its card runs by default;
- its call timeout;
- its modalities.

Two things are read from the deployment, not written in code:

| What | From | How |
|---|---|---|
| The window | the model's own server | `await served(cards)`: `max_model_len` from vLLM's `/v1/models`. A server that can't be reached keeps the card's window and is named in `errors` |
| Request settings | `HARNESS_MODEL_FLEET` | `fleet()` lays each arm's `url`, `request`, `max_tokens`, `timeout_seconds` and optional `first_byte_timeout_seconds` over its model's card |

`FLEET` holds what the deployment doesn't say: modalities, each model card's reasoning and sampling, and fallback windows.

Each model reasons and samples as its Hugging Face card says. **No reply is capped:** a request asks for no
`max_tokens`, so vLLM gives the window less the prompt. Asking for the window itself is a 400 (vLLM refuses a
`max_tokens` that doesn't fit beside the prompt), and Deep Agents' summarization would take it off the input budget.
Omni alone asks, for its card's 20,480: its `generation_config.json` would cap an unasked reply at 16,384. The
reserve, the card's `max_tokens`, is kept free for the reply when a prompt is sized.

| Model | Node | Window | Reserve | Reasoning and sampling (its card) |
|---|---|---|---|---|
| `nemotron-3-nano-omni` | spark1 | 262,144, its native 256K | 20,480 | thinking on, `reasoning_budget` 16,384 plus a 1,024 grace (`thinking_token_budget` 17,408) |
| `nemotron-3.5-lightning` | spark2 | 1,048,576, its native 1M | 16,000 | thinking on with no budget; temperature 1.0, top_p 0.95; history thinking kept |
| `nemotron-3-super` | spark3 | 524,288 (planner, supervisor, judge) | 32,000 | full thinking with no budget (the card's normal mode); temperature 1.0, top_p 0.95, plus repetition_penalty 1.05 against runaway loops; 30-minute calls |

Qwen3.8-27B was dropped from the fleet on 2026-10-12 (owner: "drop qwen, kill it, do not need anymore"); Omni took
its repository and code work, in the general team and on the routes.

`chat_model(card)` makes a `ChatNVIDIA` with the card's settings and a profile:
- it asks for no `max_tokens` (Omni: 20,480), so the reply is bounded only by the deployment;
- `max_input_tokens` is the window less the reserve;
- it also gives `max_output_tokens`, tool calling, reasoning and modalities.

ChatNVIDIA, not ChatOpenAI: it sends a model's earlier `reasoning` back with its turn. Lightning's
`truncate_history_thinking: false` depends on that.

**Token usage.** The model is `FleetChat` (`context/nvidia.py`), a streaming `ChatNVIDIA` that bounds the first byte
by `first_byte_timeout_seconds` (60 seconds by default), retains the card's total call timeout, and keeps all
of vLLM's `usage`.
ChatNVIDIA alone reads only input, output and total tokens into a reply's `usage_metadata`. vLLM 0.31 also reports:
- the prompt tokens its prefix cache served (`prompt_tokens_details.cached_tokens`, with
  `--enable-prompt-tokens-details`), kept as `input_token_details.cache_read`;
- the reply's reasoning tokens (`completion_tokens_details.reasoning_tokens`, on a server with a reasoning parser),
  kept as `output_token_details.reasoning`.

Invoked and streamed replies both carry them: ChatNVIDIA asks vLLM for a stream's usage
(`stream_options.include_usage`). LangChain's `get_usage_metadata_callback()` adds them up by model, and
agent-protocol counts every run's tokens that way (its run records, traces and `runs.<status>` events).

`register_fleet(cards)` registers each card once at startup:
- with `langchain-nvidia-ai-endpoints`;
- as a Deep Agents harness profile (`NVIDIA:<name>`), when the card has prompt or tool settings;
- as a provider profile (`nvidia:<name>`), so `create_deep_agent(model="nvidia:nemotron-3-super")` builds the same
  model.

## No effort levels

The harness has no reasoning-effort levels. A generic low / medium / high ladder doesn't line up with how these
models are switched: Super has two modes (full thinking, and its card's lighter `low_effort`), Omni a reasoning
budget, and Lightning thinking on or off. So every model runs in the one mode its
card runs by default, the same for every agent, every run, a route's judge and a team's members. Agent records
saved with an `effort` still read; the field is dropped (`records.RETIRED`). The frontier model takes the
deployment's own provider settings (`HARNESS_FRONTIER`'s `settings`, such as Anthropic's `effort`), or the
provider's defaults.

## HarnessContext (`context/harness_context.py`)

`HarnessContext(card, backend=, compaction=)` sizes an agent's context to **its own model**. Super's
agents get Super's window and Omni's get Omni's. The budget is the card's `max_input_tokens`.

| Piece | Deep Agents middleware | Sized |
|---|---|---|
| Offloading | `FilesystemMiddleware`: a large tool result or message is saved to the backend and replaced by its path and a preview | 15% of the budget for tool results, 40% for a person's message, at most 20,000 and 50,000 tokens (Deep Agents' own) |
| Summarization | `SummarizationMiddleware`: older messages are summarized, the full history kept at `/conversation_history/` | at 85% of the budget, keeping the last 10% |
| `compact_conversation` | `SummarizationToolMiddleware`, with `compaction=True` | the same engine |
| Runtime context | `context_schema=RunContext` | who the run is for: tenant, team, platform, visitor, acting-for |

The middleware keep the stock names, so they replace Deep Agents' own in place. The summarizer is the agent's own
model: the summary prompt holds the messages being summarized, so a smaller model can't summarize a larger
model's context.

`subagent(spec, model, card)` gives a subagent the same management, sized to its own model. Deep Agents'
subagents don't inherit middleware. A router moves a turn to another model only when the context fits there
(`card.fits(tokens)`).

| Model | Budget | Offload | Summarize at | Keep |
|---|---|---|---|---|
| Omni | 241,664 | 20,000 | 205,414 | 24,166 |
| Lightning | 1,032,576 | 20,000 | 877,689 | 103,257 |
| Super | 492,288 | 20,000 | 418,444 | 49,228 |

## Using it

```python
from deepagents import create_deep_agent

from agent_harness.context import HarnessContext, RunContext, chat_model, fleet, register_fleet
from agent_harness.context.fleet import served

cards = (await served(fleet())).cards     # windows as served, settings as deployed
register_fleet(cards.values())
model = chat_model(cards["nemotron-3-super"])
context = HarnessContext(cards["nemotron-3-super"], backend=backend)
agent = create_deep_agent(model=model, backend=backend, middleware=context.middleware(model),
                          context_schema=RunContext)
agent.invoke({"messages": [...]}, context=RunContext(tenant_id="acme", team_id="research",
                                                     acting_for="[internal]"))
```

A registry agent gets this from its `Context` capability, on the card its record (or its route) names
([AGENTS.md](AGENTS.md)).
