# Per-turn model routing with Switchyard

## Routes by task type

An agent in the registry names a **route** instead of a model (`AgentVersion.route`), or runs on its kind's route
when it names neither: team leaders on `plan`, other deep agents on `task`. Code: `agents/routing.py` (the routes),
`agents/capabilities.py` (`Routing`), `middleware/switchyard.py` (`SwitchyardRoutingMiddleware`).

| Route | Groups, best first | How a call picks |
|---|---|---|
| `plan` | Super | always Super: planning, orchestration, complex multi-step work, team leaders |
| `research` | Lightning | always Lightning: research, RAG, exploration, small tool-calling turns |
| `vision` | Omni | the one that takes the call's images or video |
| `code` | `efficient`: Omni; `capable`: Super, the frontier model | Switchyard's stage router: easy to moderate work on Omni; failures and spinning escalate to Super; a judge (Lightning) forecasts the task when the signals are unsure |
| `task` | `plan`, `research`, `vision`, `code-easy` (Omni), `code-hard` (Super, frontier) | a judge (Lightning) labels each new user turn's task; the turn's tool calls stay on that group |

So routing follows the agent: a team's config is its records. A marketing team's leader runs on `plan`, its
researcher on `research`, its creative reviewer on `vision`; each member's record names its own route, and a member
on `task` is routed by the work it is given.

**Within a group**, a call goes to the first model that takes its content (images, video, audio, by the model
card's `modalities`) and whose window holds its context, and to the next one when that call fails. A transient
failure first retries on the same model, and an agent pinned to one model falls back to the fleet's models that
take its content and hold its window ([MIDDLEWARE.md](MIDDLEWARE.md#on-every-agent)). The decision is
on the answer as `response_metadata["switchyard"]`: model, group, the models in order, the ones passed over and
why, the algorithm and its evidence.

**A judge per user turn.** The thread and its user turn are Switchyard's session (`x-switchyard-session-id`), and
the classifiers keep their verdict for the session, so the judge runs once per user message, not once per tool
call.

**Deploying.** `HARNESS_ROUTES` (JSON) adds or replaces routes and kind defaults; `HARNESS_FRONTIER` (JSON,
`{"model": "<provider>:<model>", "window": ..., "output": ..., "modalities": [...], "settings": {...}}`) is the
frontier model a group's `frontier` names, made with `init_chat_model`; its key stays in the provider's own
environment variable. Without it, `frontier` is left out. A routed agent's context is sized to the route's largest
fleet window, and a call moves to a model that fits.

## The frontier model alone

A route whose only model is `frontier` runs an agent on the provider's model and nothing on the fleet. It is for an
agent behind a public site that has no fleet to call. Claude Haiku 5.5 on the Anthropic key:

```
HARNESS_FRONTIER = {"model": "anthropic:claude-haiku-5-5", "window": 200000, "output": 16384,
                    "modalities": ["text", "image"], "settings": {"output_config": {"effort": "low"}}}
HARNESS_ROUTES   = {"routes": {"haiku": {"groups": {"main": ["frontier"]}}}}
ANTHROPIC_API_KEY  (from a secret)
```

The route is `fixed` with one group and no judge, because a judge is a fleet model. An agent gets it from its record
(`route`), or from the deployment's `routes` key in `HARNESS_AGENT_PROFILES`
([PLATFORM_AGENT_INTEGRATION.md](PLATFORM_AGENT_INTEGRATION.md#bind-tools-and-models-explicitly)).

The frontier is then the agent's own model, where a fleet agent has a model card:

- Its context is sized to the frontier's window less its `output` (183,616 tokens here), and the frontier writes
  its summaries.
- Its chat model comes from `init_chat_model`. No `FleetChat` is made.
- Nothing local is built or called for it. No judge labels its turns. A failed call retries on the frontier, the
  transient failures any model retries, and never moves to a fleet model. The deployment's `HARNESS_GRADER` is not
  its grader: its own model grades a rubric. A record that names a fleet card in its `middleware` (`model`) or gives
  an agent a typed contract is refused when the agent is built, since a typed head reads a fleet model's logprobs.
- It has no general-purpose subagent, as on the fleet.
- The run queue lists it with no `arm`, as for a graph: there is no fleet server whose rooms it waits on.

Retrieval is the one thing left that may be local. The `library` and `knowledge` scopes are searched through the
store's own embedding index (`HARNESS_EMBED_*`), which is not a fleet card.

A route that mixes fleet cards and the frontier is as it was: its home is the fleet card with the largest window,
however large the frontier's.

**Anthropic's settings.** `settings` are `init_chat_model` arguments, and `ChatAnthropic` reads them as its own
fields. Effort is `output_config`: `{"output_config": {"effort": "low"}}`. (langchain-anthropic 1.7.5 also takes
`effort` and sends the same `output_config`.) Thinking is `thinking`. Claude Haiku 5.5 takes no `temperature`,
`top_p` or `top_k` at a non-default value and no assistant prefill. The harness sends none of them, and `settings`
must not. The model's thinking blocks stay in the thread as it wrote them, signature included, and go back with its
next turn. Nothing in the harness rewrites a reply that has them, except two things: summarization, which folds old
turns into a summary when the context is full, and a reader agent's guard (`middleware.reader`), which replaces a
final reply that recommends a wager with a fixed refusal.

## Models run as their cards say

There are no effort levels. Every model on a route, its failover and the judge that labels or forecasts a turn
run in the one mode their model cards run by default. The frontier model takes `HARNESS_FRONTIER`'s `settings`,
`init_chat_model` arguments in the provider's own terms. See [No effort levels](CONTEXT.md#no-effort-levels).

## Switchyard

The routes run NVIDIA NeMo [Switchyard](https://github.com/NVIDIA-NeMo/Switchyard)'s algorithms inside the agent
(`SwitchyardRoutingMiddleware`): Switchyard decides, and the agent's own model handler makes every call, so tool
binding, streaming and the other middleware work as they do without routing. Install the extra:
`pip install agent-harness[switchyard]` (`nemo-switchyard` 0.3.0, Apache-2.0, pinned because its API changes before
1.0). Linux wheels need an x86-64-v3 (AVX2) or Neoverse N1-class CPU.

**The stage router** (the `code` route) escalates to the capable group on hard signals: the same call failing
repeatedly (two identical failing calls in 0.3.0), critical errors, or spinning without reading or writing. It
stays on the efficient group while the agent produces edits, and the judge forecasts the task when the signals are
unsure. See Switchyard's
[stage router guide](https://github.com/NVIDIA-NeMo/Switchyard/blob/main/docs/routing_algorithms/stage_router_routing.md).

**Mixing models.** A model sees its own earlier replies unchanged, so Anthropic's signed thinking stays intact;
another model's replies reach it as text and tool calls. Switching models costs prefill: the newly picked model
processes the conversation it has not seen. Measure complete tasks against single-model baselines before moving an
agent to a route; a cheaper call is not a cheaper finished task. Switchyard's thresholds were calibrated on coding
benchmarks.

## Not used

Switchyard's proxy server (demo-grade upstream) and gateway plugins: model calls stay in the agent, with its own
providers and middleware, and each answer carries its routing decision.
