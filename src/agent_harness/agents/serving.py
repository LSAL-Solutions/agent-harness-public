"""The registry's agents, served by agent-protocol: `APS_AGENT_SOURCE=agent_harness.agents.serving:source`.

agent-protocol lists the agents the registry holds, the latest version of each, and builds the version a run names
when it first runs it: `researcher` and `researcher@latest` name the latest version, and `researcher@3` names
version 3. A version never changes once saved, so the server builds each one once and keeps it. A thread stays on
the version it started on. A team's members are other agents on the same server, so a member's run is a run of
`researcher@3` there.

| Variable | Default | What |
|---|---|---|
| `HARNESS_AGENT_SERVER` | `APS_PUBLIC_URL` | where team leaders reach their members: this server, inside the cluster |
| `HARNESS_MODEL_FLEET` | the cards as written | the model arms (`context.fleet()`); windows are read from the servers |
| `HARNESS_LLM_NAMESPACE` | `llm` | where the vLLM Deployments are, whose `--max-num-seqs` are each model's rooms in agent-protocol's run queue (`context.rooms`) |
| `HARNESS_MCP` | none | the MCP servers (`tools.McpServer`) agents' `mcp.*` tool refs name |
| `HARNESS_GRADER` | the agent's own model | the fleet card that grades a run's rubric where the agent's record names no grader: a platform call's, a workflow's, one the run brings (`agents.capabilities.Platforms`) |
| `HARNESS_ROUTES`, `HARNESS_FRONTIER` | the built-in routes | the routes agents run on, and the frontier model their groups may name (`agents.routing`) |
| `HARNESS_AGENT_PROFILES` | unset | explicit JSON deployment list for reviewed profile bootstrap, with one administrative writer |
| `HARNESS_PROFILE_UPDATE` | unset | `1` refreshes installer-owned memory files; edited agent records remain intact and are reported as drift |
| `HARNESS_EMBED_*` | `settings.HarnessSettings` | the embedding model behind `/knowledge/` and `/library/`: its prompts here, and the server store's vector index (`backend.store.server_index`, agent-protocol's `APS_STORE_INDEX`) |
| `HARNESS_RERANK_*`, `HARNESS_RANKER_AUTHORITY` | `settings.HarnessSettings` | the cross-encoder behind the `rerank` retrieve-first ranker (its URL, served model and timeout), and each mount's authority for `euler_frenet` (`retrieval.rankers`) |
| `HARNESS_MAX_FILE_BYTES` | `131072` | the largest file an agent writes through its `HarnessBackend` |
"""

import logging
import os

from agent_harness.agents.builder import AgentBuilder
from agent_harness.agents.capabilities import standard
from agent_harness.agents.records import AgentRegistry, parse
from agent_harness.agents.routing import Frontier, Routes

SERVER_ENV = "HARNESS_AGENT_SERVER"


class RegistrySource:
    """What agent-protocol asks of an agent source: the agents to list, the exact version a ref names now, and
    that version's graph; and, for its run queue, the model each agent calls (`arm`) and how many rooms that
    model's server has free (`rooms`, `context.rooms`)."""

    def __init__(self, builder, rooms=None):
        self.builder, self.served_rooms = builder, rooms

    def arm(self, metadata):
        """The model an agent calls, as its listing says (`describe`): its own, or its route's home model."""
        return metadata.get("arm") or metadata.get("model")

    async def rooms(self, arm):
        """How many more requests `arm`'s server takes now; without a reading, as many as wait."""
        if self.served_rooms is None:
            return 1 << 16
        return await self.served_rooms.rooms(arm)

    def listed(self):
        """The latest version of each agent, as it is listed (no graph)."""
        return [self.describe(agent) for agent in self.builder.registry.agents()]

    def pin(self, ref):
        """The exact version `ref` names now (`researcher` -> `researcher@3`), or None when there is none."""
        try:
            parse(ref)
            return self.builder.registry.resolve(ref).ref
        except (LookupError, ValueError):
            return None

    def spec(self, pinned):
        """The version `pinned` names, with its graph, under its pinned id."""
        agent = self.builder.registry.resolve(pinned)
        return {**self.describe(agent), "agent_id": agent.ref, "graph": self.builder.build(agent.ref)}

    def model_of(self, agent):
        """The fleet model an agent's calls go to: its own model, or its route's home (the largest window); None for
        an agent that picks its own models (a graph) and one that runs on the frontier model alone, which has no
        server of the fleet's whose rooms the run queue could count."""
        if agent.model:
            return agent.model
        try:
            route = self.builder.routes.route_for(agent)
            if route is None:
                return None
            home = self.builder.routes.home(route, self.builder.cards)
            return None if isinstance(home, Frontier) else home.name
        except (LookupError, ValueError):
            return None

    def describe(self, agent):
        """The agent as agent-protocol lists it. `metadata.tenants` names the tenants it serves (its `memory_tenants`,
        or its one `memory_tenant`), which the server's A2A card tags its skills with, so an agent handing it work
        knows the tenant to name (`tools.agents`)."""
        tenants = agent.metadata.get("memory_tenants") or [
            t for t in (agent.metadata.get("memory_tenant"),) if t]
        return {"agent_id": agent.agent_id, "name": agent.agent_id, "description": agent.description,
                "metadata": {**agent.metadata, "kind": agent.kind, "version": agent.version,
                             **({"model": agent.model} if agent.model else {}),
                             **({"arm": arm} if (arm := self.model_of(agent)) else {}),
                             **({"route": agent.route} if agent.route else {}),
                             **({"tenants": list(tenants)} if tenants else {})},
                "skills": [dict(skill) for skill in agent.skills]}


async def source(store, env=None):
    """The source agent-protocol serves: the registry in the server's store, models with their served windows,
    and the MCP tools found at startup."""
    from agent_harness.context import fleet
    from agent_harness.context.fleet import served
    from agent_harness.settings import HarnessSettings
    from agent_harness.tools import McpServer, load_mcp_tools

    env = os.environ if env is None else env
    cards = (await served(fleet(env))).cards
    profile_digests = {}
    if env.get("HARNESS_AGENT_PROFILES"):
        import asyncio
        from agent_harness.agents.profiles import install_from_env
        report = await asyncio.to_thread(install_from_env, store, env, cards=cards)
        profile_digests = report["expected_digests"]
        for entry in report["drift"]:
            logging.getLogger(__name__).warning("agent profile drift: %s actual=%s expected=%s",
                                                entry["agent_id"], entry["actual_digest"],
                                                entry["expected_digest"])
    found = await load_mcp_tools(McpServer.from_env(env), env)
    server_url = env.get(SERVER_ENV) or env.get("APS_PUBLIC_URL", "http://localhost:2026")
    capabilities = standard(found, settings=HarnessSettings.from_env(env))
    from agent_harness.context.rooms import Rooms
    return RegistrySource(AgentBuilder(AgentRegistry(store), cards, capabilities, server_url=server_url,
                                       routes=Routes.from_env(env), profile_digests=profile_digests,
                                       grader=env.get("HARNESS_GRADER") or None),
                          Rooms(cards, env))
