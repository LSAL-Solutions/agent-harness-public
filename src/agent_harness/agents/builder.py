"""The one place an agent becomes a graph: `AgentBuilder.build(ref)`, from its record in the registry.

    builder = AgentBuilder(registry, fleet(), standard(found), server_url="http://agent-server:2026")
    graph = builder.build("ops-team@latest")

A `deep-agent` is `create_deep_agent` on its model card's chat model, with what each capability contributes
(`agents/capabilities.py`), in the capability list's order. An agent on a route (`agents/routing.py`: one it names,
or its kind's when it names no model) runs on the route's home model, the one with the largest window, and the
`Routing` capability routes each call among the route's models. A route whose only model is the frontier
(`HARNESS_FRONTIER`) runs the agent on that model alone: it is the agent's own model, made with `Frontier.chat_model()`,
and no fleet model is made or called for the agent (`Build.frontier_only`). A `team` is a deep agent too, its leader,
and each of its members is another agent in the registry, run as one of Deep Agents' async subagents: a background task on the
agent server, pinned to the version the team named when it was built. The leader starts, checks, updates and
cancels them (`start_async_task` and the rest) and keeps working while they run. Each member carries the token of
the run that starts it (`RunHeaders`), so it acts for the same person. A `graph` is its factory's graph.

`assemble` is the step every agent goes through: it folds the contributions (tools, middleware, the backend, memory
files, skill sources and filesystem rules), gives each local subagent the middleware that capabilities give
subagents, and makes the Deep Agent with `RunContext` as its runtime context.
"""

import importlib
from collections.abc import Mapping
from dataclasses import replace

from agent_harness.agents.capabilities import Build
from agent_harness.agents.records import parse
from agent_harness.agents.routing import Frontier, Routes



def assemble(model, parts, *, instructions=None, subagents=(), backend=None, store=None, checkpointer=None,
             name=None):
    """A Deep Agent from contributions, in their order. The last contribution with a backend gives the agent its
    backend, unless `backend` is given. Every contribution's skill sources go to one `SkillsMiddleware`, in order
    (a later source wins a name), with the tools their skills show."""
    from deepagents import create_deep_agent

    backend = backend or next((p.backend for p in reversed(parts) if p.backend is not None), None)
    memory = [path for p in parts for path in p.memory]
    skills = list(dict.fromkeys(path for p in parts for path in p.skills))
    middleware = [m for p in parts for m in p.middleware]
    resolvers = [resolve for p in parts for resolve in p.skill_tools]
    if resolvers:
        from deepagents.middleware import SkillsMiddleware

        def shown(name, runtime=None):
            return [found for resolve in resolvers for found in resolve(name, runtime)]
        # Named SkillsMiddleware, it takes the slot Deep Agents' own would have for `skills=`.
        middleware.append(SkillsMiddleware(backend=backend, sources=skills, tools=shown))
    from agent_harness.context import RunContext
    factories = [p.subagent_middleware for p in parts if p.subagent_middleware is not None]
    specs = []
    for spec in [*(s for p in parts for s in p.subagents), *subagents]:
        if "graph_id" in spec or "runnable" in spec or "model" in spec:
            specs.append(spec)  # async, compiled, or on its own model: it brings its own middleware
        else:
            specs.append({**spec, "middleware": [*(m for f in factories for m in f()), *spec.get("middleware", ())]})
    return create_deep_agent(model=model, tools=[t for p in parts for t in p.tools],
                             middleware=middleware, system_prompt=instructions,
                             subagents=specs or None, backend=backend, store=store, checkpointer=checkpointer,
                             context_schema=RunContext, name=name, memory=memory or None, skills=skills or None)


def parallel(graph):
    """A code-defined graph with its independent steps run at once: NVIDIA's LangGraph compiler
    (`langchain-nvidia-langgraph`, from github.com/langchain-ai/langchain-nvidia, `libs/langgraph`), in its
    parallel mode only. Its speculative mode gives up checkpoints, streaming and interrupts, which a served agent
    needs. A Deep Agent is one model-and-tools loop, so only a `graph` kind's own pipeline has steps to overlap."""
    try:
        from langchain_nvidia_langgraph.compile import compile_langgraph
        from langchain_nvidia_langgraph.graph import OptimizationConfig
    except ImportError as e:
        raise ValueError("middleware parallel needs langchain-nvidia-langgraph (langchain-nvidia's libs/langgraph) "
                         "installed") from e
    return compile_langgraph(graph, optimization=OptimizationConfig(enable_parallel=True),
                             checkpointer=getattr(graph, "checkpointer", None), store=getattr(graph, "store", None))


class RunHeaders(Mapping):
    """A team member's headers: the builder's own, and the leader's run token as `Authorization: Bearer`.

    agent-protocol gives every run a token (`configurable["aps_run_token"]`) that names its tenant and the person
    it acts for. Deep Agents makes a member's client when the leader first starts or checks it, inside the
    leader's run, and reads its headers then, so this reads the run's config at that moment: each run's members
    act for that run's person, and a client is kept per token. Outside a run, it is the builder's headers alone."""

    def __init__(self, fixed=None):
        self.fixed = dict(fixed or {})

    def _now(self):
        from langchain_core.runnables.config import var_child_runnable_config
        config = var_child_runnable_config.get() or {}
        configurable = config.get("configurable") or {}
        token = configurable.get("aps_run_token")
        token = getattr(token, "value", token)
        return {**self.fixed, **({"Authorization": f"Bearer {token}"} if isinstance(token, str) and token else {})}

    def __getitem__(self, key):
        return self._now()[key]

    def __iter__(self):
        return iter(self._now())

    def __len__(self):
        return len(self._now())

    def __repr__(self):
        return f"RunHeaders({sorted(self.fixed)} + the run's token)"


class AgentBuilder:
    def __init__(self, registry, cards, capabilities=(), *, server_url=None, member_headers=None, model_for=None,
                 backend=None, store=None, checkpointer=None, routes=None, profile_digests=None, grader=None):
        """`cards`: model cards by name (`context.fleet()`, with served windows). `server_url`: the agent server
        teams' members run on. `model_for(card)`: the chat model (`context.chat_model` by default).
        `routes`: the routes agents may run on (`routing.Routes`, the built-in ones by default). `grader`: the card
        that grades rubrics where a record names no grader (`HARNESS_GRADER`); the agent's own model when None."""
        self.registry, self.cards, self.capabilities = registry, dict(cards), list(capabilities)
        self.routes = routes if routes is not None else Routes()
        from agent_harness.context import register_fleet
        register_fleet(card for card in self.cards.values() if hasattr(card, "prompt_suffix"))
        self.server_url, self.member_headers = server_url, dict(member_headers or {})
        self.model_for = model_for
        self.backend, self.store, self.checkpointer = backend, store, checkpointer
        self.profile_digests = dict(profile_digests or {})
        if grader is not None and grader not in self.cards:
            raise ValueError(f"the grader {grader} has no model card")
        self.grader = grader

    def build(self, ref, *, backend=None, checkpointer=None):
        """The agent `ref` names (`ops-team`, `ops-team@4`, `ops-team@latest`) as a graph."""
        agent = self.registry.resolve(ref)
        if agent.kind == "graph":
            module, _, factory = agent.graph.partition(":")
            graph = getattr(importlib.import_module(module), factory)(agent)
            graph = parallel(graph) if agent.middleware.get("parallel") else graph
            return self._profile_metadata(graph, agent)
        route = self.routes.route_for(agent)
        if route is not None:
            card = self.routes.home(route, self.cards)
        elif agent.model not in self.cards:
            raise LookupError(f"{agent.ref} runs on {agent.model}, which has no model card")
        else:
            card = self.cards[agent.model]
        frontier = isinstance(card, Frontier)  # on the frontier model alone: nothing for it is made on the fleet
        if frontier:
            from agent_harness.context import register_frontier
            register_frontier(card.model)
        model = self._model(card)
        members = [self.member(ref) for ref in agent.members]
        build = Build(agent, card, model, backend=backend or self.backend, route=route, routes=self.routes,
                      cards=self.cards, model_for=self._frontier_only(agent) if frontier else self._model,
                      members=tuple(members), registry=self.registry, grader=self.grader,
                      server={"url": self.server_url, "headers": RunHeaders(self.member_headers)} if self.server_url
                      else None)
        parts = []
        for capability in self.capabilities:
            part = capability.contribute(build)
            parts.append(part)
            build = replace(build, backend=part.backend if part.backend is not None else build.backend,
                            tools=build.tools + part.tools)
        claimed = set().union(*(p.claims for p in parts)) if parts else set()
        unclaimed = sorted(set(agent.tools) - claimed)
        if unclaimed:
            raise ValueError(f"{agent.ref}: nothing provides {', '.join(unclaimed)}")
        graph = assemble(model, parts, instructions=agent.instructions, subagents=members, backend=build.backend,
                         store=self.store, checkpointer=checkpointer or self.checkpointer, name=agent.agent_id)
        return self._profile_metadata(graph, agent)

    def _profile_metadata(self, graph, agent):
        expected = self.profile_digests.get(agent.agent_id)
        if expected is None:
            return graph
        from agent_harness.agents.profiles import _content_digest
        return graph.with_config({"metadata": {"served_profile_content_sha256": _content_digest(agent),
                                                "effective_profile_content_sha256": expected}})

    def member(self, ref):
        """A team member as an async subagent: a background task on the agent server, on the version `ref` names
        now (a team built against `researcher@latest` keeps the version it was built with)."""
        if not self.server_url:
            raise ValueError("team members run on an agent server: give the builder its server_url")
        agent_id, _ = parse(ref)
        member = self.registry.resolve(ref)
        return {"name": agent_id, "description": member.description, "graph_id": member.ref,
                "url": self.server_url, "headers": RunHeaders(self.member_headers)}

    def _frontier_only(self, agent):
        """`model_for` for an agent on the frontier model alone: the frontier's chat model, and an error for a fleet
        card, so nothing built for the agent can reach a local model."""
        def only(card):
            if isinstance(card, Frontier):
                return card.chat_model()
            raise ValueError(f"{agent.ref} runs on the frontier model alone: no fleet model ({card.name}) is made for it")
        return only

    def _model(self, card):
        if isinstance(card, Frontier):
            return card.chat_model()  # a provider's model, never a fleet chat model
        if self.model_for is not None:
            return self.model_for(card)
        from agent_harness.context import chat_model
        return chat_model(card)
