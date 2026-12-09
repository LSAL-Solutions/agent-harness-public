"""Routes: which models an agent's model calls go to, picked per call by task type.

An agent names a route instead of a model (`AgentVersion.route`), or runs on its kind's route when it names neither
(`team` → `plan`, `deep-agent` → `task`). A route is groups of models, best first, and how a call picks a group:

| Route | Groups | Picks by |
|---|---|---|
| `plan` | Super | always Super: planning, orchestration, complex multi-step work, team leaders |
| `research` | Lightning | always Lightning: research, RAG, exploration, small tool-calling turns |
| `vision` | Omni | the one that takes the call's images or video |
| `code` | `efficient`: Omni; `capable`: Super, then the frontier model | Switchyard's stage router: easy to moderate work on Omni, escalated to Super (and the frontier model) on failures and spinning, with a judge forecasting the task when the signals are unsure |
| `task` | `plan`, `research`, `vision`, `code-easy` (Omni), `code-hard` (Super, frontier) | a judge (Lightning) labels each new user turn's task, and the turn's tool calls stay on that group |

Within the picked group, a call goes to the first model that takes its content (images, video) and fits its
context, and moves to the next if that model fails (`middleware.switchyard`).

**Deploying routes.** `HARNESS_ROUTES` (JSON) adds or replaces routes and kind defaults:
`{"routes": {"marketing": {"groups": {"plan": ["nemotron-3-super"]}}}, "kinds": {"deep-agent": "research"}}`.
`HARNESS_FRONTIER` (JSON) is the frontier model `frontier` names in a group:
`{"model": "<provider>:<model>", "window": 200000, "modalities": ["text", "image"]}`, made with LangChain's
`init_chat_model`; its key stays in the provider's own environment variable. Without it, `frontier` is left out of
its groups. Its `settings` are `init_chat_model` arguments, as the provider names them (Anthropic's `output_config`,
OpenAI's `reasoning_effort`, ...); without them it runs at the provider's defaults.

**No effort levels.** Every model on a route, its judge included, runs as its model card says (`context.fleet`).

**Context.** A routed agent's context is sized to the route's largest fleet window (its summarizer is that model), so
a long context is never cut for a smaller model: a call moves to a model that fits instead.

**The frontier model alone.** A route whose only model is `frontier` runs an agent on the provider's model and nothing
on the fleet: `{"routes": {"haiku": {"groups": {"main": ["frontier"]}}}}`. It is `fixed` and has no judge, since a
judge is a fleet model. The frontier is the agent's own model (`Routes.home`): `Frontier.chat_model()` makes it, its
context is sized to its window, and it writes its summaries. No fleet model is built or called for the agent: no judge,
no fleet fallback when a call fails (it retries on the frontier), no fleet grader. A deployment gives an agent such a
route with `"routes": {"<agent>": "<route>"}` in `HARNESS_AGENT_PROFILES`. A route that mixes fleet models and the
frontier is as before.

**Anthropic.** `settings` are `ChatAnthropic` fields: `{"output_config": {"effort": "low"}}`, or `thinking`. Claude
Haiku 5.5 takes no `temperature`, `top_p` or `top_k` at a non-default value and no assistant prefill. The harness sends
none, and `settings` must not. The model's thinking blocks stay in the thread as it wrote them.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

ROUTES_ENV = "HARNESS_ROUTES"
FRONTIER_ENV = "HARNESS_FRONTIER"
FRONTIER = "frontier"
ALGORITHMS = ("fixed", "task", "stage")

SUPER, LIGHTNING, OMNI = "nemotron-3-super", "nemotron-3.5-lightning", "nemotron-3-nano-omni"

TASK_PROMPT = """You label the task an agent is working on, so the right model serves it.
Read the opening request, the latest user message and any recent turns, and answer with one label:
- plan: planning, orchestration, coordinating other agents, complex multi-step work
- research: research, retrieval and RAG, exploration, small tool calls that need no long answer
- vision: the task needs looking at images or video
- code-easy: easy to moderate coding: a small change, a script, a clear bug
- code-hard: intermediate to complex coding: design, many files, subtle bugs, performance"""


@dataclass(frozen=True)
class Route:
    """Groups of models (by name, best first) and how a call picks one."""

    name: str
    groups: Mapping[str, tuple]              # group -> model card names (or "frontier"), best first
    algorithm: str = "fixed"                 # fixed: the one group; task: a judge's label; stage: Switchyard's stage router
    judge: str | None = None                 # the model that labels tasks (task) or forecasts them (stage)
    default: str | None = None               # task: the group when the judge's label can't be routed
    prompt: str | None = None                # task: the judge's instructions

    def __post_init__(self):
        object.__setattr__(self, "groups", {g: tuple(models) for g, models in dict(self.groups).items()})
        if self.algorithm not in ALGORITHMS:
            raise ValueError(f"route {self.name}: algorithm is one of {', '.join(ALGORITHMS)}")
        if not self.groups or not all(self.groups.values()):
            raise ValueError(f"route {self.name}: each group names at least one model")
        if {"judge", "any"} & set(self.groups):
            raise ValueError(f"route {self.name}: 'judge' and 'any' aren't group names")
        if self.algorithm == "fixed" and len(self.groups) != 1:
            raise ValueError(f"route {self.name}: a fixed route has one group")
        if self.algorithm == "stage" and set(self.groups) != {"efficient", "capable"}:
            raise ValueError(f"route {self.name}: a stage route has an efficient and a capable group")
        if self.algorithm == "task" and (not self.judge or self.default not in self.groups):
            raise ValueError(f"route {self.name}: a task route has a judge and a default group")
        if self.frontier_only and (self.algorithm != "fixed" or self.judge):
            raise ValueError(f"route {self.name}: a route on the frontier model alone is fixed and has no judge, "
                             "which would be a fleet model")

    @property
    def models(self):
        """Every model a call may go to, in the groups' order."""
        return tuple(dict.fromkeys(m for models in self.groups.values() for m in models))

    @property
    def frontier_only(self):
        """Whether the frontier model is the only model a call may go to: nothing on the fleet serves the route."""
        return self.models == (FRONTIER,)

    def switchyard(self):
        """The route's Switchyard algorithm, or None for a fixed route."""
        if self.algorithm == "fixed":
            return None
        from switchyard.libsy import (
            CustomClassifierConfig,
            LlmClassifierConfig,
            LlmFallback,
            TaskClassifierConfig,
            algorithms,
        )
        if self.algorithm == "stage":
            classifier = LlmFallback(config=TaskClassifierConfig(0.5, session_affinity=True)) if self.judge else None
            return algorithms.stage_router(picker="efficient_first", confidence_threshold=0.5, recent_window=3,
                                           classifier=classifier)
        schema = {"type": "object", "additionalProperties": False, "required": ["task_type"],
                  "properties": {"task_type": {"type": "string", "enum": list(self.groups)}}}
        config = CustomClassifierConfig(self.prompt or TASK_PROMPT, schema, "/task_type", session_affinity=True)
        return algorithms.llm_classifier(LlmClassifierConfig.custom(default_target=self.default, config=config))

    @classmethod
    def from_dict(cls, name, value):
        known = {"groups", "algorithm", "judge", "default", "prompt"}
        if not isinstance(value, Mapping) or set(value) - known:
            raise ValueError(f"route {name}: a mapping of {', '.join(sorted(known))}")
        return cls(name=name, **dict(value))


ROUTES = {route.name: route for route in (
    Route("plan", {"plan": (SUPER,)}),
    Route("research", {"research": (LIGHTNING,)}),
    Route("vision", {"vision": (OMNI,)}),
    Route("code", {"efficient": (OMNI,), "capable": (SUPER, FRONTIER)}, algorithm="stage", judge=LIGHTNING),
    Route("task", {"plan": (SUPER,), "research": (LIGHTNING,), "vision": (OMNI,), "code-easy": (OMNI,),
                   "code-hard": (SUPER, FRONTIER)}, algorithm="task", judge=LIGHTNING, default="plan"),
)}
KINDS = {"team": "plan", "deep-agent": "task"}


@dataclass(frozen=True)
class Frontier:
    """The deployment's frontier model, as a route sees it: a provider model with its window and modalities, and
    the `init_chat_model` arguments the deployment gives it (`settings`), in the provider's own terms. It has what the
    harness reads of a model card (`name`, `window`, `output`, `modalities`, `max_input_tokens()`, `fits()`) and no
    prompt suffix, tool descriptions or sampling, so an agent that runs on it alone has it as its card."""

    model: str                                # init_chat_model's "<provider>:<model>"
    window: int = 200_000
    output: int = 16_384
    modalities: tuple = ("text", "image")
    name: str = FRONTIER
    settings: Mapping = field(default_factory=dict)  # init_chat_model arguments (Anthropic's effort, ...)

    def __post_init__(self):
        object.__setattr__(self, "modalities", tuple(self.modalities))
        if ":" not in self.model or self.output >= self.window:
            raise ValueError("the frontier model is '<provider>:<model>', with a window larger than its output")
        if not isinstance(self.settings, Mapping):
            raise ValueError("the frontier model's settings are init_chat_model arguments")

    def max_input_tokens(self):
        return self.window - self.output

    def fits(self, tokens):
        return tokens <= self.max_input_tokens()

    def chat_model(self):
        from langchain.chat_models import init_chat_model
        return init_chat_model(self.model, max_tokens=self.output, **dict(self.settings))


@dataclass(frozen=True)
class Routes:
    """The routes agents may name, the route each kind runs on when it names neither model nor route, and the
    frontier model."""

    routes: Mapping = field(default_factory=lambda: dict(ROUTES))
    kinds: Mapping = field(default_factory=lambda: dict(KINDS))
    frontier: Frontier | None = None

    def __post_init__(self):
        unknown = sorted(set(self.kinds.values()) - set(self.routes))
        if unknown:
            raise ValueError(f"kind routes name routes that don't exist: {', '.join(unknown)}")

    @classmethod
    def from_env(cls, env=None):
        """The built-in routes with `HARNESS_ROUTES` laid over them, and `HARNESS_FRONTIER`."""
        env = os.environ if env is None else env
        deployed = json.loads(env.get(ROUTES_ENV) or "{}")
        routes = {**ROUTES, **{name: Route.from_dict(name, value)
                               for name, value in (deployed.get("routes") or {}).items()}}
        frontier = json.loads(env.get(FRONTIER_ENV) or "null")
        if isinstance(frontier, dict) and "efforts" in frontier:
            raise ValueError(f"{FRONTIER_ENV}: efforts are gone; give the frontier model one `settings` object of "
                             "init_chat_model arguments in the provider's own terms (Anthropic's effort, ...)")
        return cls(routes, {**KINDS, **(deployed.get("kinds") or {})},
                   Frontier(**frontier) if frontier else None)

    def route_for(self, agent):
        """The route an agent runs on: the one it names, else its kind's when it names no model either, else
        None (it runs on its model)."""
        name = agent.route or (None if agent.model else self.kinds.get(agent.kind))
        if name is None:
            if agent.model is None:
                raise ValueError(f"{agent.ref}: names no model or route, and a {agent.kind} has no default route")
            return None
        if name not in self.routes:
            raise LookupError(f"{agent.ref}: no route {name}")
        return self.routes[name]

    def served(self, route, cards):
        """The route's groups as the models that serve them: model cards (and the frontier model) by group, best
        first. A model with no card, or the frontier model when none is deployed, is left out; a group left with
        none is an error."""
        groups = {}
        for group, names in route.groups.items():
            found = [self.frontier if name == FRONTIER else cards.get(name) for name in names]
            groups[group] = [model for model in found if model is not None]
            if not groups[group]:
                raise LookupError(f"route {route.name}: no served model for its {group} group ({', '.join(names)})")
        return groups

    def judge(self, route, cards):
        if route.judge is None:
            return None
        if route.judge not in cards:
            raise LookupError(f"route {route.name}: its judge {route.judge} has no model card")
        return cards[route.judge]

    def home(self, route, cards):
        """The route's model with the largest window: the agent's own model, which its context is sized to and
        its summaries are written by. A fleet model card is a home, and the frontier is only on a route that has no
        other model: a route that mixes them keeps its fleet model as its home, whatever the frontier's window. The
        frontier is as a card to the harness: it has the window, output, modalities and `max_input_tokens()` the
        harness reads of one, and no prompt suffix, tool descriptions or sampling."""
        served = [m for models in self.served(route, cards).values() for m in models]
        local = [m for m in served if m is not self.frontier]
        if local:
            return max(local, key=lambda card: card.window)
        if not served:
            raise LookupError(f"route {route.name}: none of its models is served")
        return self.frontier
