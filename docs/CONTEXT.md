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
                                                     acting_for="coach@example.com"))
```

A registry agent gets this from its `Context` capability, on the card its record (or its route) names
([AGENTS.md](AGENTS.md)).

## Context in Langfuse

An agent's context is made of pieces: a persona, a role prompt, memory and context seeds, a campaign, skills. The harness keeps
them as files, and `scripts/langfuse_prompts.py` imports them into the self-hosted Langfuse's **Prompt Management** (v4), so each
is browsable and versioned on its own, and each agent's composed instructions are one prompt. It is code: rerun it and a piece
that has not changed makes no new version; it never deletes, and it writes only prompts it made (their config says
`managed_by`; a prompt of the same name that it did not make is left alone and reported).

| Prompt name | Type | Made from |
|---|---|---|
| `agents/<agent id>` | chat, one `system` message | the agent's `instructions`, composed by `agents.profiles.definitions` (the persona, then the role prompt) and passed by `AgentBuilder` as the `system_prompt` |
| `persona` | text | `agent_profiles/persona.md` |
| `prompts/<agent id>` | text | `agent_profiles/prompts/<agent id>.md`, the role prompt |
| `organization`, `agent-memory` | text | `organization.md` (`/policies/AGENTS.md`), `agent-memory.md` (`/memories/agent/AGENTS.md`) |
| `memory/<group>`, `memory/<group>-team` | text | the project's and the team's `AGENTS.md` seeds |
| `contexts/<group>`, `campaigns/<group>` | text | the project's `/context.md` and `/launch-campaign.md` seeds |
| `skills/<path of the skill's directory>` | text | each `SKILL.md`, its frontmatter `name` and `description` in `config` (a skill's scripts and references are not prompts) |

The agents are the deployment's own: `definitions` runs per deployment as the installer runs it (`--deployments FILE` or
`HARNESS_AGENT_PROFILES`, the JSON the profiles Job installs), so `config` has the model or route, tools, memory scopes, members,
libraries, `retrieve_first` and its ranker, skill sources, middleware, tenants, profile group and audience that deployment gives
it. An eval arm (`<agent>-eval-<arm>`) shares the live agent's instructions and is no prompt: it is listed in the live agent's
`config.eval_arms`, with `eval_record_hash`. `config.components` lists the pieces the agent reads (the persona and role prompt as
its instructions; the seeds as its memory, with their mount) and each one's hash, so a change to a seed is a new version of the
agent too. What the model finally receives is more than the chat prompt: Deep Agents adds its own guidance, the seeds in
`/memories/` and `/policies/`, and the skills' names and descriptions (`docs/AGENT_MEMORY_AND_SKILLS.md`). The seeds in the store
may since have been edited by a person or the agent; the prompt is what the installer seeds. Four skills hold `{{...}}` text;
Langfuse lists it as a template variable, which changes nothing unless the prompt is compiled.

**Versions.** `config.content_sha256` is the hash of a prompt's type, text, tags and config (not `harness_commit`, the commit the
version was made from). A new version is made only when it differs from the latest version's. Langfuse itself keeps a version for
every create, so the hash is what makes a rerun idempotent.

**Labels.** `latest` is Langfuse's. `harness-<short sha>` goes on the version current at each commit imported, also when the
version is older: a rerun at a new commit adds its label and makes no version. `production` goes on the version the deployed
agent server runs: the script reads the server's revision (`/info`, `host.revision_id`) and, when the checkout is another
commit, composes that revision's own tree (`git archive` in a temporary directory, a submodule read from its own repository at
the commit pinned) and labels its versions `production` while the checkout's become `latest`. Content that is the same at both
is one version with both labels. Nothing is `production` when the revision is unknown (`--deployed-revision none`), or for a piece
no deployed agent loads (the `pytorch` and `design` skill libraries, a group the deployment does not run). Labels are unique
across a prompt's versions, so each move takes the label off the old one. Uncommitted content is refused unless `--allow-dirty`,
which labels it `harness-<sha>-dirty`.

**Tags** (on the prompt, not a version): `kind:agent|persona|prompt|memory|context|campaign|skill`, `group:<profile group>`
(`group:all` for what every group shares, `group:none` for a skill no profile loads), `library:<library>` on a skill. A skill
library that is a git submodule is imported when it is checked out (`flux`: three skills, the `worker` agent's); `nvidia`, whose
~400 skills no profile loads, is not.

```sh
python scripts/langfuse_prompts.py --dry-run --deployments profiles.json    # the plan: created, updated, labelled, unchanged
python scripts/langfuse_prompts.py --deployments profiles.json --server http://agent-server.harness.internal:2026
python scripts/langfuse_prompts.py --only 'agents/*' --only persona          # a part
```

It reads `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (else `LANGFUSE_HOST`), never printed, and uses
Langfuse's public API over `httpx` (`GET/POST api/public/v2/prompts`, `GET api/public/v2/prompts/{name}`, `PATCH
api/public/v2/prompts/{name}/versions/{version}`; the file names the SDK's generated client for each). The deployment is the
profiles Job's `HARNESS_AGENT_PROFILES` (`kubectl -n agent-harness get job agent-server-profiles -o json | jq -r
'.spec.template.spec.containers[0].env[] | select(.name=="HARNESS_AGENT_PROFILES").value'`); without one, every shipped group runs
on one tenant with the catalog's defaults. Rerun it after a deploy, so `production` follows the server. `tests/test_langfuse_prompts.py`
runs it against a fake Langfuse, and checks that each agent's prompt is the composed instructions.

**Not yet: a generation linked to its prompt version.** Langfuse links a generation to a prompt when the generation carries
the prompt's name and version (`langfuse.observation.prompt.name` and `.version`); the LangChain handler sets them from a
`langfuse_prompt` entry in the metadata of a chain run above the model call. agent-protocol's `RunTrace` handler
(`server/ap_server/langfuse_traces.py`) strips every `langfuse_*` metadata key, so nothing is linked yet. The change is there: look
the run's agent up (`agents/<agent id>`; an eval arm's `eval_of`) at the version labelled `harness-<its revision>`, off the event
loop and cached, and have `RunTrace.on_chain_start` add it as `metadata["langfuse_prompt"]` after `clean_metadata`.
