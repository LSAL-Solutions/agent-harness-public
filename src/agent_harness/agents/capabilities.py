"""Capabilities: each piece an agent can have contributes its tools, middleware and subagents to the agent's build.

The builder (`agents/builder.py`) folds the contributions in the order its capability list gives, so the order of
the pieces is written once, there, rather than in every place an agent is made:

| Capability | Contributes | When |
|---|---|---|
| `ToolErrors` | a tool that raises tells the model instead of ending the run (`middleware.recovery`, LangChain's `ToolErrorMiddleware`) | always; first, so it wraps every other tool middleware |
| `Sandbox` | a sandbox the agent's team shares (`backend.claims.TeamSandbox`): its files at `/workspace/`, `execute` there, and `fetch_repository`, which puts a GitHub repository's files in it (`tools.repositories`); the backend `Memory` mounts the scopes over, and with it `inspect_skill` and `stage_skill_resources` for every shipped skill library | `harness.sandbox`; before `Memory` |
| `LangSmith` | LangSmith with the server's own key (`tools.langsmith`): the tracing project's runs, a dataset file uploaded, a code evaluator created, a dataset run through this server's agents as an experiment; and the skill corpus's own tools (`tools.skill_evals`): which agents load a library, and a skill's typed examples written into its dataset with the stock evaluators | `harness.langsmith`; after `Memory` |
| `ResearcherStatus` | the latest run and last AI message of a researcher task from an earlier planner run (`incomplete` when its last reply stayed blank or announced an unperformed step after retry) | `harness.researcher_status` |
| `Memory` | the agent's backend, with its memory scopes routed to the store by whom each run is for, the memory files it reads first, its skill sources and what it may not write | the record has `memory` scopes |
| `Context` | offloading and summarization sized to the agent's model (`context.HarnessContext`), to it and its local subagents | always |
| `Mcp` | the MCP tools its `mcp.<server>.*` / `mcp.<server>.<tool>` refs name (`tools.load_mcp_tools`) | per ref |
| `Knowledge` | the knowledge skill, its `chunk-analyst` and grounding rubric (`retrieval.HarnessRetrieval`) | `harness.knowledge` |
| `Tensors` | the tensor tools over the agent's tensor stores (`TensorBackend` mounts): browse, read through index transforms, summarise, query a population's paths, check; create and write where a store takes changes (`tools.tensors`), and the `tensors` skill | `harness.tensors`, or a `tensors` memory scope |
| `Tuning` | the tuning loop's tools: scan the traces into issues, move an issue on, propose a fix as a draft PR (`tuning.tools`) | `harness.tuning` |
| `Events` | the event tools: subscribe to what happens (a pull request merged, checks that finished, a run that ended, a webhook), read it back, and report on it in its kind's shape (`events.tools`) | `harness.events` |
| `Agents` | the agents online in the estate, in the prompt (`tools.agents.KnowsAgents`), and handing one work over A2A: `agents_online`, `wake_agent`, `agent_task`, `answer_agent` (`tools.agents`) | `harness.agents` |
| `Changes` | change management: a tool that changes the estate (effect `mutate`) runs only inside a change a person approved once, asked for with `request_change` (plan, check, rollback) and closed with `close_change` (`middleware.changes`) | `harness.changes` |
| `Documents` | `read_documents`: the text of documents at links, page by page, extracted in-process with NeMo Retriever (`tools.documents`) | `harness.documents` |
| `SkillTools` | the tools a skill library brings (`tools.skill_tools`), shown once the model reads the skill that lists them: `check_guide` of the `axis-learning` library | the record loads the library |
| `Platforms` | what the run's platform adds to the system message, and a call's rubric for a run whose input names one of the platform's calls (`middleware.platforms`); the grader that grades a run that brings a rubric, where neither the record nor `Workflows` gives one | always |
| `Workflows` | a run that names a shipped workflow starts with its steps as the to-do list and its rubric as the run's (`middleware.workflows`); the grader that checks it, where the record has none | a `workflows` memory scope |
| `Typed` | replies read from the model's typed head when the head is sure (`typed.TypedResponseMiddleware`): the platform call's contract, which is only read, never decoded; else the record's | always; it reads only for a call or record with a contract |
| `ToolRetries` | retries of a transient failure for the read-only tools before it (`middleware.recovery.ReadToolRetry`) | always, after every tool contributor |
| `Planning` | the to-do list (`write_todos`, LangChain's `TodoListMiddleware`) | team leaders, agents on the `plan` route, and agents that run workflows |
| `Members` | a leader's async task tools: bounded waits, protected updates and cancellations, and members' questions (`middleware.members.MemberWaits`) | teams |
| `Approvals` | the run's Cedar policy on every tool call, and the record's `interrupt_on` (`middleware.PolicyApprovalMiddleware`), over the tools before it | always, after every tool contributor |
| `Options` | the middleware the record turns on (`AgentVersion.middleware`): call limits, PII, context editing, tool selection, a rubric (graded by a grader that reads the agent's files) | each one the record names; after `Approvals`, so a call over a limit never waits for a person |
| `Routing` | which model serves each call, and how: the route's pick (`middleware.SwitchyardRoutingMiddleware`), or the fallback for an agent pinned to one model; then model retries and the record's `tool_search` | always; put it last, so it routes the call the model receives |

A capability sees what came before it: `Build.tools` holds the tools contributed so far, which is how `Approvals`
knows each tool's effect, and `Build.backend` the backend so far, which `Memory` replaces. A capability that
provides a tool ref claims it; the builder refuses a ref nothing claims. `Emulated` isn't in `standard()`: a bench
adds it last, so an LLM answers for the tools it names (LangChain's `LLMToolEmulator`).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Build:
    """What a capability builds for: the agent's record, its model card and chat model, its backend, and the tools
    contributed before it. A routed agent's card and model are its route's home
    model (the largest window), and `route`, `routes`, `cards` and `model_for` give the rest of the route. On a route
    of the frontier model alone, the card is the frontier (`routing.Frontier`), which reads as a card."""

    agent: Any                      # records.AgentVersion
    card: Any                       # context.ModelCard, or routing.Frontier on a route of the frontier alone
    model: Any                      # the chat model
    backend: Any = None
    tools: tuple = ()
    route: Any = None               # routing.Route, when the agent runs on one
    routes: Any = None              # routing.Routes
    members: tuple = ()             # a team's async subagent specs (AgentBuilder.member)
    server: Mapping | None = None   # the agent server, as members reach it: {"url", "headers"} (AgentBuilder)
    registry: Any = None            # the agent records (records.AgentRegistry): who else is on the server
    cards: Mapping = field(default_factory=dict)
    model_for: Callable | None = None   # card -> chat model
    grader: str | None = None       # the fleet card that grades rubrics by default (AgentBuilder, HARNESS_GRADER)

    @property
    def frontier_only(self):
        """Whether the agent runs on the frontier model alone (a route whose only model is `frontier`): its card is the
        frontier's. Nothing is made or called for it on the fleet: no judge, grader, typed head or fallback."""
        from agent_harness.agents.routing import Frontier
        return isinstance(self.card, Frontier)


@dataclass(frozen=True)
class Contribution:
    tools: tuple = ()
    middleware: tuple = ()
    subagents: tuple = ()           # local subagent specs (Deep Agents' SubAgent dicts)
    subagent_middleware: Callable[[], Sequence] | None = None  # fresh middleware for each local subagent
    claims: frozenset = field(default_factory=frozenset)      # the tool refs this contribution provides
    backend: Any = None             # the agent's backend from here on (None: unchanged)
    memory: tuple = ()              # memory files Deep Agents loads into the prompt (`memory=`)
    skills: tuple = ()              # skill sources (`skills=`)
    skill_tools: tuple = ()         # resolvers for the tools a skill shows once read (`SkillsMiddleware(tools=)`)


class Capability(Protocol):
    def contribute(self, build: Build) -> Contribution: ...


def sized(context, model) -> Contribution:
    """A `HarnessContext` as a contribution: its middleware for the agent, and the same for each local subagent."""
    return Contribution(middleware=tuple(context.middleware(model)),
                        subagent_middleware=lambda: context.middleware(model))


def knowing(retrieval, *, bound=()) -> Contribution:
    """A `HarnessRetrieval` as a contribution: the `knowledge` skill (the shipped skills at `/skills/`) with the
    tools it shows, the rubric, and the chunk analyst. `bound` names the tools the model has from its first call,
    not only once it has read the skill (Deep Agents shows a skill's tools after that, and answers a call to one
    before it "is not a valid tool"); the skill still lists them."""
    return Contribution(tools=tuple(found for name in bound for found in retrieval.resolve_tools(name)),
                        middleware=tuple(retrieval.middleware()), skills=("/skills/",),
                        skill_tools=(retrieval.resolve_tools,), subagents=tuple(retrieval.subagents()),
                        claims=frozenset({"harness.knowledge"}))


class Memory:
    """The agent's memory across threads (`AgentVersion.memory`), in the store, by whom each run is for.

    | Scope | Mounted at | Namespace | The agent |
    |---|---|---|---|
    | `user` | `/memories/user/` | `(tenant, "user", label(person))` | reads and writes it, for that person only |
    | `agent` | `/memories/agent/` | `(tenant, "agent", agent_id)` | reads and writes it, for everyone it works for |
    | `org` | `/policies/` | `(tenant, "org", "policies")` | reads it; people write it through the store API |
    | `skills` | `/skills/org/`, `/skills/learned/` | `(tenant, "org", "skills")`, `(tenant, "agent", agent_id, "skills")` | reads the organization's, and writes its own |
    | `project` | `/memories/project/` | `(tenant, "project", metadata.memory_project)` | reads reviewed context |
    | `team` | `/memories/team/` | `(tenant, "team", metadata.memory_team)` | reads and writes shared task context |
    | `user-skills` | `/skills/learned/` | `(tenant, "skill-user", metadata.memory_domain, label(person))` | creates reusable skills and resources for that person/domain |
    | `traces` | `/traces/` | `("aps", "traces")` | reads agent-protocol's run traces, every tenant's (the tuning loop) |
    | `issues` | `/issues/` | `("aps", "tuning", "issues")` | reads the tuning loop's issues; its tools change them |
    | `knowledge` | `/knowledge/` | `(tenant, "knowledge", metadata.knowledge_base)` | writes what it finds, and finds it again by meaning; documents people attach are kept under `/knowledge/uploads/` |
| `library` | `/library/<name>/`, one per library | `(tenant, "library", name)`, for each of `metadata.libraries`, else each skill library it loads | finds passages in its skill libraries by meaning, read-only; `backend.library` loads files into one |
| `libraries` | `/library/<name>/`, one per shipped skill library | `(tenant, "library", name)` | finds passages in every shipped skill library by meaning, read-only (the general planner) |
    | `tensors` | `/tensors/` | the tensor store at `metadata.tensorstore` or `HARNESS_TENSORSTORE_URL` (`TensorBackend`) | browses it as files and reads its tensors with the tensor tools (`Tensors`); read-only unless `HARNESS_TENSORSTORE_WRITABLE` |
    | `workflows` | `/workflows/` | the shipped workflows (`backend.workflows`), not the store | reads them; a run that names one follows it (`Workflows`) |
    | `board` | `/board/` | the estate console's Work board in Postgres (`backend.board`), not the store | reads it, and changes it as itself by editing its files (`BoardBackend`) |
    | `axis` | `/axis/` | Axis Learning's household the run acts for, through Axis's read API (`HARNESS_AXIS_URL`, `backend.axis`), not the store | reads its guides as files (`AxisBackend`), read-only; only in Axis's calls for a household |

    Whom a run is for comes from the runtime (`backend.namespaces.caller`): agent-protocol's `server_info`, or the
    run's `RunContext`. Each scope's `AGENTS.md` is loaded into the prompt (Deep Agents' `memory=`), and the agent
    updates it with `edit_file`. A version keeps what earlier versions learned: the namespace has the agent's id,
    not its version. Without a backend of its own, the agent also gets the shipped skills at `/skills/`, read-only.
    The scopes are mounts on one `HarnessBackend` (`backend/`), over the agent's backend or the thread's state: a
    read-only mount refuses writes, a store mount keeps its files (no delete), and a file the model writes is at
    most 128 KiB. `knowledge` and `library` are `VectorBackend`s, searched with `search_knowledge` (`Knowledge`);
    they need a store with a vector index. An agent with no scopes still works on a `HarnessBackend`, with no mounts."""

    def __init__(self, store=None, settings=None, board=None):
        """`store`: the store the scopes live in; None is the graph's own (agent-protocol's), at run time.
        `settings`: the embedding model's prompts and the file limit (`settings.HarnessSettings`, from the environment
        by default). `board`: the Work board (`backend.board.Board`), or a stand-in; by default the deployment's
        (`backend.board.database_address()`, read when the board is first used)."""
        self.store, self.settings, self.board = store, settings, board

    def contribute(self, build):
        from deepagents.backends import StateBackend, StoreBackend

        from agent_harness.backend import (
            HarnessBackend,
            Mount,
            MountTable,
            VectorBackend,
            namespaces,
        )
        from agent_harness.backend.claims import TeamSandbox
        from agent_harness.backend.skills import SKILLS_PREFIX, skills_backend
        from agent_harness.backend.workflows import WORKFLOWS_PREFIX, workflows_backend
        from agent_harness.settings import HarnessSettings

        settings = self.settings or HarnessSettings.from_env()
        scopes = build.agent.memory
        # On a team sandbox (`Sandbox`), the agent's own files and Deep Agents' offloads go in its workspace, and it
        # still gets the shipped skills.
        sandboxed = isinstance(build.backend, TeamSandbox)
        artifacts_root = build.backend.root if sandboxed else "/"
        if not scopes and not build.agent.skill_sources:
            if isinstance(build.backend, HarnessBackend):
                return Contribution()
            routes = {SKILLS_PREFIX: Mount(skills_backend(), writable=False)} if sandboxed else {}
            return Contribution(backend=HarnessBackend(MountTable(build.backend or StateBackend(), routes),
                                                       max_file_bytes=settings.max_file_bytes,
                                                       artifacts_root=artifacts_root))

        # The tenants the agent serves: `memory_tenant`, or each of `memory_tenants` (a profile group deployed to
        # several); every scope's namespace starts with the caller's tenant, so each keeps its own memory.
        bound = build.agent.metadata.get("memory_tenants") or [
            t for t in (build.agent.metadata.get("memory_tenant"),) if t is not None]

        def tenants(factory):
            def checked(runtime):
                if bound and namespaces.caller(runtime)[0] not in bound:
                    raise PermissionError(f"{build.agent.agent_id}: memory belongs to a different tenant")
                return factory(runtime)
            return checked

        def kept(factory, writable=True):
            return Mount(StoreBackend(store=self.store, namespace=tenants(factory)), writable=writable)

        def searched(factory, writable=True):
            return Mount(VectorBackend(self.store, tenants(factory), query_prefix=settings.query_prefix,
                                       passage_prefix=settings.passage_prefix), writable=writable)

        agent_id = build.agent.agent_id
        routes, memory, skills = {}, [], list(build.agent.skill_sources)
        if "user" in scopes:
            routes["/memories/user/"] = kept(namespaces.user_memory(build.agent.metadata.get("memory_domain")))
            memory.append("/memories/user/AGENTS.md")
        if "project" in scopes:
            routes["/memories/project/"] = kept(namespaces.project_memory(build.agent.metadata["memory_project"]),
                                                writable=False)
            memory.append("/memories/project/AGENTS.md")
            if build.agent.metadata.get("preload_context"):
                memory.append("/memories/project/context.md")
        if "team" in scopes:
            routes["/memories/team/"] = kept(namespaces.scoped_team_memory(build.agent.metadata["memory_team"]))
            memory.append("/memories/team/AGENTS.md")
        if "agent" in scopes:
            routes["/memories/agent/"] = kept(namespaces.agent_memory(agent_id))
            memory.append("/memories/agent/AGENTS.md")
        if "org" in scopes:
            routes["/policies/"] = kept(namespaces.org_policies(), writable=False)
            memory.append("/policies/AGENTS.md")
        if "traces" in scopes:
            routes["/traces/"] = kept(namespaces.traces(), writable=False)
        if "issues" in scopes:
            routes["/issues/"] = kept(namespaces.tuning_issues(), writable=False)
        if "knowledge" in scopes:
            routes["/knowledge/"] = searched(namespaces.scoped_knowledge(build.agent.metadata["knowledge_base"]))
        if "libraries" in scopes:
            from agent_harness.backend.skills import skill_libraries
            for name in skill_libraries():
                routes[f"/library/{name}/"] = searched(namespaces.scoped_library(name), writable=False)
        elif "library" in scopes:
            for name in build.agent.libraries():
                routes[f"/library/{name}/"] = searched(namespaces.scoped_library(name), writable=False)
        if "tensors" in scopes:
            where = build.agent.metadata.get("tensorstore") or settings.tensorstore_url
            if where:
                from agent_harness.backend.tensors import TensorBackend
                routes["/tensors/"] = Mount(TensorBackend(where, writable=settings.tensorstore_writable),
                                            writable=settings.tensorstore_writable)
        if "workflows" in scopes:
            routes[WORKFLOWS_PREFIX] = Mount(workflows_backend(), writable=False)
        if "board" in scopes:
            from agent_harness.backend.board import Board
            from agent_harness.backend.board_files import BoardBackend
            routes["/board/"] = Mount(BoardBackend(self.board or Board(), actor=agent_id))
        if "axis" in scopes:
            from agent_harness.backend.axis import AxisBackend, AxisServer
            axis = AxisServer.of(build.agent.metadata.get("axis_url") or settings.axis_url, settings.axis_key)
            if axis is not None:
                routes["/axis/"] = Mount(AxisBackend(axis), writable=False)
        if "skills" in scopes:
            routes["/skills/org/"] = kept(namespaces.org_skills(), writable=False)
            routes["/skills/learned/"] = kept(namespaces.learned_skills(agent_id))
            skills += ["/skills/org/", "/skills/learned/"]
        if "user-skills" in scopes:
            routes["/skills/learned/"] = kept(namespaces.user_skills(build.agent.metadata["memory_domain"]))
            if "org" in scopes:
                routes["/skills/org/"] = kept(namespaces.org_skills(), writable=False)
            # Curated sources come last: a learned name cannot replace their instructions.
            skills = ["/skills/learned/", *(("/skills/org/",) if "org" in scopes else ()),
                      *skills, "/skills/authoring/"]
        if build.backend is None or sandboxed or build.agent.skill_sources or "user-skills" in scopes:
            routes[SKILLS_PREFIX] = Mount(skills_backend(), writable=False)
        backend = HarnessBackend(MountTable(build.backend or StateBackend(), routes),
                                 max_file_bytes=settings.max_file_bytes, artifacts_root=artifacts_root)
        tools, middleware = (), ()
        if "user-skills" in scopes:
            from agent_harness.skill_authoring import (
                RefreshSkillCatalog,
                resource_tools,
            )
            tools = resource_tools(backend, skills)
            middleware = (RefreshSkillCatalog(),)
        elif sandboxed:   # a team sandbox: inspect any shipped skill, and stage it there to run its scripts
            from agent_harness.backend.skills import library_source, skill_libraries
            from agent_harness.skill_authoring import resource_tools
            tools = resource_tools(backend, [library_source(name) for name in skill_libraries()])
        if "knowledge" in scopes:
            from agent_harness.middleware.uploads import KeepUploads
            middleware = (*middleware, KeepUploads(backend))
        return Contribution(backend=backend, memory=tuple(memory), skills=tuple(skills), tools=tools,
                            middleware=middleware)


class Sandbox:
    """`harness.sandbox`: a sandbox the agent's team shares (`backend.claims.TeamSandbox`, one per tenant and team,
    from the harness's warm pool), as the agent's backend: its own files at `/workspace/`, `execute` for commands
    there, and `fetch_repository` (`tools.repositories`), which puts a GitHub repository's files in it for the whole
    team. Put it before `Memory`, which mounts the agent's scopes over it. The team is the record's
    `metadata.memory_team`, else the agent itself."""

    def __init__(self, settings=None, env=None, *, client=None, claim=None, transport=None):
        """`settings`: `settings.HarnessSettings` (from the environment by default); `env`: where `fetch_repository`
        reads its settings; `client`, `claim`: the sandbox client and claim function (`backend.claims`), or
        stand-ins; `transport`: httpx's, for tests."""
        self.settings, self.env, self.client, self.claim, self.transport = settings, env, client, claim, transport

    def contribute(self, build):
        if "harness.sandbox" not in build.agent.tools:
            return Contribution()
        from agent_harness.backend.claims import TeamSandbox, claim_team_sandbox
        from agent_harness.backend.sandbox import ToolCallScope
        from agent_harness.settings import HarnessSettings
        from agent_harness.tools.repositories import repository_tools

        settings = self.settings or HarnessSettings.from_env()
        sandbox = TeamSandbox(build.agent.metadata.get("memory_team") or build.agent.agent_id, client=self.client,
                              claim=self.claim or claim_team_sandbox, window_seconds=settings.sandbox_team_seconds,
                              root=settings.sandbox_root, pool=settings.sandbox_pool,
                              namespace=settings.sandbox_namespace, default_timeout=settings.command_timeout_seconds,
                              max_output_bytes=settings.max_output_bytes)
        return Contribution(backend=sandbox, tools=repository_tools(sandbox, self.env, transport=self.transport),
                            middleware=(ToolCallScope(),), claims=frozenset({"harness.sandbox"}))


class LangSmith:
    """`harness.langsmith`: LangSmith with the server's own key (`tools.langsmith`): read the tracing project's runs,
    upload a dataset file the agent wrote, create a code evaluator from one, and run a dataset through the agents on
    this server as an experiment, scored by the agent's evaluators in its sandbox. The key stays in the server's
    process; the model and its sandbox never see it. With them come the skill corpus's tools (`tools.skill_evals`),
    which read the agent records (`Build.registry`) for the agents that load each library. Put it after `Memory`:
    its tools read the agent's files."""

    def __init__(self, env=None, *, client=None, agents=None):
        """`env`: where the key, project and endpoint are (the process's environment by default); `client`: a
        `langsmith.Client`, or a stand-in; `agents`: a LangGraph SDK client for the agent server, or a stand-in (the
        builder's server by default)."""
        self.env, self.client, self.agents = env, client, agents

    def contribute(self, build):
        if "harness.langsmith" not in build.agent.tools:
            return Contribution()
        from agent_harness.tools.langsmith import langsmith_tools
        from agent_harness.tools.skill_evals import skill_eval_tools
        return Contribution(tools=(*langsmith_tools(build.backend, self.env, client=self.client, server=build.server,
                                                    agents=self.agents, registry=build.registry),
                                   *skill_eval_tools(build.backend, build.registry)),
                            claims=frozenset({"harness.langsmith"}))


class ResearcherStatus:
    """Read a research task's latest run across planner threads."""

    def __init__(self, *, agents=None):
        self.agents = agents

    def contribute(self, build):
        if "harness.researcher_status" not in build.agent.tools:
            return Contribution()
        from agent_harness.tools.researcher_status import researcher_status_tools
        return Contribution(tools=researcher_status_tools(server=build.server, agents=self.agents),
                            claims=frozenset({"harness.researcher_status"}))


class Context:
    """Context sized to the agent's own model (`context.HarnessContext`)."""

    def contribute(self, build):
        from agent_harness.context import HarnessContext
        return sized(HarnessContext(build.card, backend=build.backend, compaction=build.agent.compaction),
                     build.model)


class Mcp:
    """The MCP tools an agent's refs name, from what `tools.load_mcp_tools` found."""

    def __init__(self, found):
        self.found = found
        self.servers = {t.metadata["harness"]["server"] for t in found.tools} | set(found.errors)

    def contribute(self, build):
        chosen, claimed = {}, set()
        for ref in build.agent.tools:
            parts = ref.split(".", 2)
            if parts[0] != "mcp":
                continue
            if len(parts) != 3 or not parts[2]:
                raise ValueError(f"tool ref {ref!r}: mcp.<server>.<tool> or mcp.<server>.*")
            _, server, tool = parts
            if server not in self.servers:
                continue  # not claimed: the builder names it
            claimed.add(ref)
            prefix = server.replace("-", "_") + "_"
            for t in self.found.tools:
                if t.metadata["harness"]["server"] == server and (tool == "*" or t.name == prefix + tool):
                    chosen[t.name] = t
        return Contribution(tools=tuple(chosen.values()), claims=frozenset(claimed))


def searchable_mounts(build):
    """A served agent's searchable mounts (`Memory`'s `knowledge`, and each `/library/<name>/` of `library` or
    `libraries`) as knowledge bases."""
    mounts = getattr(build.backend, "mounts", None)
    if mounts is None:
        return []
    from agent_harness.retrieval import BackendRetriever, KnowledgeBase
    described = {"/knowledge/": ("knowledge", "/knowledge/: what this team found and wrote down, and the documents "
                                              "people attached (/knowledge/uploads/).")}
    for prefix in mounts.mounts:
        if prefix.startswith("/library/") and prefix.count("/") == 3:
            name = prefix.split("/")[2]
            if name.endswith("-archive"):       # `backend.library`: what a newer file superseded, and nothing until one does
                what = (f"the earlier versions of {name.removesuffix('-archive')}'s files that a newer file superseded, for "
                        "questions about what changed; empty when nothing was superseded.")
            else:
                what = f"the research corpus for the {name} skill library, one entry per skill, with its sources."
            described[prefix] = (f"library-{name}", f"{prefix}: {what}")
    return [KnowledgeBase(name, text, BackendRetriever(backend=build.backend, path=prefix))
            for prefix, (name, text) in described.items()
            if prefix in mounts.mounts and callable(getattr(mounts.mounts[prefix].backend, "search", None))]


class Knowledge:
    """The knowledge skill (`harness.knowledge`): `search_knowledge`, and `ask_knowledge` for a RAG Blueprint base,
    over the agent's searchable mounts, which give it the skill whether or not its record names it, and any `bases`
    given. The tools are skill tools: the model has them once it has read `/skills/knowledge/SKILL.md`. An agent that
    retrieves first (`metadata.retrieve_first`) has `search_knowledge` from its first call: its retrieve-first block, and
    a prompt or skill written for it, send the model to that tool without the skill read first."""

    def __init__(self, bases=(), *, offload=False, grader=None):
        self.bases, self.offload, self.grader = tuple(bases), offload, grader

    def contribute(self, build):
        named = "harness.knowledge" in build.agent.tools
        bases = [*searchable_mounts(build), *(self.bases if named else ())]
        if not bases:
            if named:
                raise ValueError(f"{build.agent.agent_id} names harness.knowledge, and there are no knowledge bases")
            return Contribution()
        from agent_harness.retrieval import HarnessRetrieval
        bound = ("search_knowledge",) if build.agent.metadata.get("retrieve_first") else ()
        return knowing(HarnessRetrieval(bases, backend=build.backend, offload=self.offload, grader=self.grader),
                       bound=bound)


class Retrieves:
    """Retrieval before the model (`middleware.retrieve_first`), for an agent whose record names the mounts to search in
    `metadata.retrieve_first` (`["/library/resume/"]`): the visitor's question is searched there before the run, and the
    passages that fit the budget go in front of the model on each call, so an answer doesn't wait on the model choosing
    to search. Each named mount must be one the agent has and can search by meaning. The archive of a library's earlier
    versions is never searched here; when the agent has one (`/library/<name>-archive/`), the block names its knowledge
    base, and the model reaches it with `search_knowledge`.

    `metadata.retrieve_first_ranker` orders each mount's candidates before the budget meets them (`retrieval.rankers`:
    `cosine`, the default and the search's own order, `rerank`, a cross-encoder, or `euler_frenet`, an evidence graph); a
    name that is not a ranker is refused when the agent is built. `settings`: the rerank server, the embedding prompts and
    each mount's authority (`settings.HarnessSettings`, from the environment by default); the default ranker reads none."""

    def __init__(self, settings=None):
        self.settings = settings

    def contribute(self, build):
        paths = build.agent.metadata.get("retrieve_first")
        if not paths:
            return Contribution()
        mounts = getattr(build.backend, "mounts", None)
        searchable = {prefix for prefix, mount in (mounts.mounts.items() if mounts is not None else ())
                      if callable(getattr(mount.backend, "search", None))}
        missing = [path for path in paths if path not in searchable]
        if missing:
            raise ValueError(f"{build.agent.agent_id}: retrieve_first names {missing}, which are not searchable mounts "
                             f"(it has {sorted(searchable) or 'none'}; the library and knowledge memory scopes mount them)")
        from agent_harness.middleware.retrieve_first import RetrieveFirst
        from agent_harness.retrieval import rankers
        name = build.agent.metadata.get(rankers.KEY) or rankers.COSINE
        try:
            rankers.check(name)
        except ValueError as error:
            raise ValueError(f"{build.agent.agent_id}: {rankers.KEY} {error}") from None
        archives = tuple(f"library-{path.strip('/').split('/', 1)[1]}-archive" for path in paths
                         if path.startswith("/library/") and f"{path.rstrip('/')}-archive/" in searchable)
        if name != rankers.COSINE:
            from agent_harness.settings import HarnessSettings
            settings = self.settings or HarnessSettings.from_env()
        else:
            settings = None
        return Contribution(middleware=(RetrieveFirst(build.backend, tuple(paths), archives=archives, ranker=name,
                                                      settings=settings),))


class Tensors:
    """The tensor tools (`harness.tensors`, `tools.tensors`) over the agent's tensor stores: every mount whose backend is
    a `TensorBackend` (`Memory`'s `tensors` scope), which gives them whether or not the record names the ref, and the
    `tensors` skill that says how to use them. The changing tools come only where a store takes changes."""

    def contribute(self, build):
        named = "harness.tensors" in build.agent.tools
        backend = build.backend
        mounts = backend.tensor_mounts() if callable(getattr(backend, "tensor_mounts", None)) else {}
        if not mounts:
            if named:
                raise ValueError(f"{build.agent.agent_id} names harness.tensors, and no tensor store is mounted "
                                 "(the tensors memory scope, HARNESS_TENSORSTORE_URL)")
            return Contribution()
        from agent_harness.tools.tensors import tensor_tools
        return Contribution(tools=tensor_tools(backend, mounts), skills=("/skills/",),
                            claims=frozenset({"harness.tensors"}))


class Tuning:
    """The tuning loop's tools (`harness.tuning`, `tuning.tools`): `scan_traces`, `update_issue`, `propose_fix`. The
    agent reads what they work on through its `traces` and `issues` memory scopes."""

    def __init__(self, env=None, *, transport=None):
        """`env`: where the tools read their settings (the process's environment by default); `transport`:
        httpx's, for tests."""
        self.env, self.transport = env, transport

    def contribute(self, build):
        if "harness.tuning" not in build.agent.tools:
            return Contribution()
        from agent_harness.tuning.tools import tuning_tools
        return Contribution(tools=tuning_tools(self.env, transport=self.transport),
                            claims=frozenset({"harness.tuning"}))


class Events:
    """The event tools (`harness.events`, `events.tools`): subscribe to what happens (a pull request merged, checks
    that finished, a run that ended, a webhook), read it back, and report on it in the shape its kind calls for. They
    work through the run's handle on agent-protocol's JetStream (`aps_events`)."""

    def contribute(self, build):
        if "harness.events" not in build.agent.tools:
            return Contribution()
        from agent_harness.events import event_tools
        return Contribution(tools=event_tools(), claims=frozenset({"harness.events"}))


class Agents:
    """`harness.agents` (`tools.agents`): the agents online in the estate, read from the agent server's A2A card and
    put into the agent's prompt, and the tools that hand one of them work over A2A and follow it. Calls go to the
    builder's server with the calling run's token, so the woken run acts for the same person."""

    def __init__(self, *, a2a=None):
        """`a2a`: a `tools.agents.A2A`, or a stand-in (the builder's server by default)."""
        self.a2a = a2a

    def contribute(self, build):
        if "harness.agents" not in build.agent.tools:
            return Contribution()
        from agent_harness.tools.agents import A2A, KnowsAgents, agent_tools
        if self.a2a is None and not (build.server or {}).get("url"):
            raise ValueError(f"{build.agent.agent_id} names harness.agents, and its builder has no agent server")
        a2a = self.a2a or A2A(build.server["url"], build.server["headers"])
        return Contribution(tools=tuple(agent_tools(a2a)), middleware=(KnowsAgents(a2a, build.agent.agent_id),),
                            claims=frozenset({"harness.agents"}))


class Changes:
    """`harness.changes` (`middleware.changes`): change management. The agent asks for a change once, with its plan,
    how it was checked and its rollback, and a person approves it; inside the approved change its tools that change
    the estate (effect `mutate`) run, and outside one they don't. Reading, the sandbox, its own files, the board and
    pull requests are never gated."""

    def contribute(self, build):
        if "harness.changes" not in build.agent.tools:
            return Contribution()
        from agent_harness.middleware.changes import ChangeManagement
        return Contribution(middleware=(ChangeManagement(),), claims=frozenset({"harness.changes"}))


class Documents:
    """`read_documents` (`harness.documents`, `tools.documents`): the text of PDFs, web pages and text files at links,
    page by page, extracted in this process with NeMo Retriever (the `retriever` extra)."""

    def __init__(self, env=None, *, transport=None):
        """`env`: where the tool reads its settings (the process's environment by default); `transport`: httpx's,
        for tests."""
        self.env, self.transport = env, transport

    def contribute(self, build):
        if "harness.documents" not in build.agent.tools:
            return Contribution()
        from agent_harness.tools.documents import document_tools
        return Contribution(tools=document_tools(self.env, transport=self.transport),
                            claims=frozenset({"harness.documents"}))


def reading_tools(backend):
    """Read-only file tools over the agent's backend (`ls`, `read_file`, `glob`, `grep`), for a grader that checks
    the files the agent wrote rather than take the transcript's word for them."""
    from deepagents.backends import StateBackend
    from deepagents.middleware.filesystem import FilesystemMiddleware
    return tuple(FilesystemMiddleware(backend=backend or StateBackend(),
                                      tools=["ls", "read_file", "glob", "grep"]).tools)


def rubric_grader(build, settings):
    """Deep Agents' `RubricMiddleware` for the agent: its grader on the fleet card `settings["model"]` names, else
    the deployment's grader (`Build.grader`), else the route's judge or the agent's own model (the agent's own, always,
    on the frontier model alone); replying as long as its card and the deployment allow, with `reading_tools`, and a
    tool that fails telling the grader rather than ending its turn. It grades only a run that has a rubric, reads the
    agent's final answer whole (`WholeFinalAnswer`: the SDK cuts each message it shows its grader to 4,000
    characters), and leaves a team lead's turn alone while its members still work (`patience.TeamGrader`): that turn
    is a pause, and their answers wake the lead."""
    from agent_harness.middleware.grader_view import WholeFinalAnswer
    from agent_harness.middleware.patience import TeamGrader
    from agent_harness.middleware.recovery import tool_errors
    settings = dict(settings)
    settings.setdefault("prepare_messages_for_grader", WholeFinalAnswer())
    return TeamGrader(model=chosen_model(build, settings.pop("model", None) or None, build.grader),
                      tools=list(reading_tools(build.backend)), grader_middleware=(tool_errors(),),
                      **settings)


class SkillTools:
    """The tools a skill library brings (`tools.skill_tools`): the agent that loads the library is shown them once it
    reads the skill whose `metadata.include_tools` lists them (Deep Agents' `SkillsMiddleware`), and not before. An
    agent that loads none of the libraries gets nothing from this."""

    def contribute(self, build):
        from agent_harness.tools.skill_tools import tools_for
        tools = tools_for(build.agent.skill_sources)
        if not tools:
            return Contribution()
        return Contribution(skill_tools=(lambda name, runtime=None: [tools[name]] if name in tools else [],))


class Platforms:
    """A platform's calls (`middleware.platforms`): what the run's platform adds to the system message, and for a run
    whose input names one of its calls (`{"call": "guide"}`), that call's text and its rubric as the run's. Every
    agent has a grader, so any run that brings a rubric (its own, a call's) is graded: the record's (`Options`) or
    the workflow's (`Workflows`) or the knowledge base's (`Knowledge`, built with a grader) where they give one, else
    this one, on the deployment's grader. Before both, so a call's rubric is the run's before a grader reads it."""

    def __init__(self, *, knowledge_grades=False):
        """`knowledge_grades`: `Knowledge` brings its own grader to the agents with `harness.knowledge`."""
        self.knowledge_grades = knowledge_grades

    def contribute(self, build):
        from agent_harness.middleware.platforms import PlatformCalls
        graded = ((build.agent.middleware or {}).get("rubric") or "workflows" in build.agent.memory
                  or (self.knowledge_grades and "harness.knowledge" in build.agent.tools))
        return Contribution(middleware=(PlatformCalls(), *([] if graded else [rubric_grader(build, {})])))


class Workflows:
    """A run that follows a shipped workflow (`backend.workflows`, `middleware.workflows`), for an agent with the
    `workflows` memory scope: a run whose input names one (`{"workflow": "skill-corpus", ...}`) starts with its steps
    as the to-do list (`Planning` gives the agent one). A workflow that has a rubric is graded against it by the
    record's grader (`Options`), or by one with the default settings; a workflow without one is not graded."""

    def contribute(self, build):
        if "workflows" not in build.agent.memory:
            return Contribution()
        from agent_harness.middleware.workflows import FollowWorkflow
        own = (build.agent.middleware or {}).get("rubric")
        follow = FollowWorkflow(own["rubric"] if own else None)
        return Contribution(middleware=(follow,) if own else (follow, rubric_grader(build, {})))


class Publishing:
    """`publish_report` (`harness.publish`, `tools.publish`): the last step of a workflow that names where its report
    goes (`publish:` in WORKFLOW.md): the agent writes the report to a file and calls the tool with its path; the report goes
    to that target's database for the run's tenant; nothing else steers the run."""

    def __init__(self, env=None):
        """`env`: where publishing reads `HARNESS_PUBLISH_DSNS` (the process's environment by default)."""
        self.env = env

    def contribute(self, build):
        if "harness.publish" not in build.agent.tools:
            return Contribution()
        from agent_harness.tools.publish import Publisher
        return Contribution(tools=Publisher(self.env, backend=build.backend).tools(), claims=frozenset({"harness.publish"}))


class Typed:
    """A typed contract read from the model's typed head at each model call: the platform call's
    (`<call>.typed.json`, `middleware.platforms`) for a run that names one, else the agent's own
    (`AgentVersion.typed`). When every cell is committed, the contract's template is the reply. Otherwise the agent's
    own contract lets the model decode, and a call's never does: its reply has no text, since its caller reads the
    cells. The readout is on the reply either way. The head is made on the first typed read. An agent on the frontier
    model alone has no head to read (a provider's model gives no logprobs): it has no typed contract, and a platform
    call's contract is not read for it."""

    def __init__(self, head_for=None, *, bindings=None):
        """`head_for(card)`: what reads the card's typed slots (`context.typed_head` by default: the server's
        logprobs). `bindings(request)`: trusted values for the templates' `$binding`s."""
        self.head_for, self.bindings = head_for, bindings

    def contribute(self, build):
        from agent_harness.middleware.platforms import call_contract
        from agent_harness.typed.middleware import TypedResponseMiddleware
        if build.frontier_only:  # a head reads a fleet model's logprobs: a provider's model has none
            if build.agent.contract() is not None:
                raise ValueError(f"{build.agent.ref}: a typed contract is read from a fleet model's logprobs, and the "
                                 "agent runs on the frontier model alone")
            return Contribution()
        if self.head_for is not None:
            make = self.head_for
        else:
            from agent_harness.context import typed_head as make
        return Contribution(middleware=(TypedResponseMiddleware(
            FirstRead(lambda: make(build.card)), build.agent.contract(), bindings=self.bindings,
            contract_for=call_contract),))


class FirstRead:
    """A typed head made on its first read, so an agent that never reads one doesn't make it."""

    def __init__(self, make):
        self.make, self.head = make, None

    def read_slots(self, *args, **kwargs):
        if self.head is None:
            self.head = self.make()
        return self.head.read_slots(*args, **kwargs)


class ToolErrors:
    """A tool that raises becomes an error message the model reads (`middleware.recovery.tool_errors`). First in
    `standard()`, so it wraps every other tool middleware and catches what they raise too."""

    def contribute(self, build):
        from agent_harness.middleware.recovery import tool_errors
        return Contribution(middleware=(tool_errors(),))


class ToolRetries:
    """Retries of a transient failure for the read-only tools contributed before it, and Deep Agents' own
    (`middleware.recovery.read_tool_retries`). Put it after every tool contributor."""

    def contribute(self, build):
        from agent_harness.middleware.recovery import read_tool_retries
        return Contribution(middleware=(read_tool_retries(build.tools),))


class Planning:
    """The to-do list (`write_todos`, LangChain's `TodoListMiddleware`) where planning happens: team leaders, agents
    on the `plan` route, and agents that run workflows (whose steps start it). Deep Agents no longer adds it to every
    agent."""

    def contribute(self, build):
        planning = (build.agent.kind == "team" or (build.route is not None and build.route.name == "plan")
                    or "workflows" in build.agent.memory)
        if not planning:
            return Contribution()
        from langchain.agents.middleware import TodoListMiddleware
        return Contribution(middleware=(TodoListMiddleware(),))


class Members:
    """A team leader's protected async task tools and view of members that stop for a person
    (`middleware.members.MemberWaits`)."""

    def contribute(self, build):
        if not build.members:
            return Contribution()
        from agent_harness.middleware.members import MemberWaits
        return Contribution(middleware=(MemberWaits(build.members),))


# The tools Deep Agents gives every agent (files, to-dos, subagents, async members, compaction): an
# `interrupt_on` entry may name them as well as the agent's own tools.
DEEP_AGENT_TOOLS = frozenset({
    "ls", "read_file", "write_file", "edit_file", "glob", "grep", "delete", "execute", "write_todos", "task",
    "start_async_task", "check_async_task", "update_async_task", "cancel_async_task", "list_async_tasks",
    "compact_conversation",
})


class Approvals:
    """The run's policy on each tool call (allow, deny, or ask a person), and the tool calls the record's
    `interrupt_on` asks a person about, in one interrupt per turn. Put it after every tool contributor: an
    `interrupt_on` entry that names no tool the agent has is refused, so a typo doesn't silently skip a person."""

    def __init__(self, decisions=None):
        self.decisions = decisions  # what a person may answer; LangChain's four when None

    def contribute(self, build):
        from agent_harness.middleware.approvals import (
            DECISIONS,
            PolicyApprovalMiddleware,
        )
        rules = dict(getattr(build.agent, "interrupt_on", None) or {})
        unknown = sorted(set(rules) - DEEP_AGENT_TOOLS - {tool.name for tool in build.tools})
        if unknown:
            raise ValueError(f"{build.agent.ref}: interrupt_on names tools it doesn't have: {', '.join(unknown)}")
        return Contribution(middleware=(PolicyApprovalMiddleware(build.tools, decisions=self.decisions or DECISIONS,
                                                                 interrupt_on=rules),))


class ReaderSafety:
    """Guard final replies against wager recommendations for reader-audience agents."""

    def contribute(self, build):
        if build.agent.metadata.get("audience") != "reader":
            return Contribution()
        from agent_harness.middleware.reader import ReaderWagerGuard
        return Contribution(middleware=(ReaderWagerGuard(),))


def chosen_model(build, name, default=None):
    """The chat model a record's middleware names by fleet card (`model`), else the deployment's `default` card, else
    the route's judge, else the agent's own model. An agent on the frontier model alone uses its own: a fleet card
    its record names is an error, and the deployment's default (the grader) and a judge are not made for it."""
    if build.frontier_only:
        if name is not None:
            raise ValueError(f"{build.agent.ref}: middleware names {name}, a fleet model, and the agent runs on the "
                             "frontier model alone")
        return build.model
    name = default if name is None else name
    if name is not None:
        if name not in build.cards:
            raise ValueError(f"{build.agent.ref}: middleware names {name}, which has no model card")
        return build.model_for(build.cards[name])
    judge = build.routes.judge(build.route, build.cards) if build.route is not None else None
    return build.model_for(judge) if judge is not None else build.model


class Options:
    """The middleware the record turns on (`AgentVersion.middleware`), each off unless named: LangChain's call
    limits, PII detection, context editing and tool selection, and Deep Agents' rubric grading. A setting that
    names a tool must name one the agent has. After `Approvals`: its `after_model` runs first, so a call over a
    limit is stopped before anyone is asked about it."""

    def contribute(self, build):
        config = dict(build.agent.middleware or {})
        config.pop("tool_search", None)  # Routing's: it defers tools on the calls that can search them
        if not config:
            return Contribution()
        from langchain.agents.middleware import (
            ClearToolUsesEdit,
            ContextEditingMiddleware,
            LLMToolSelectorMiddleware,
            ModelCallLimitMiddleware,
            PIIMiddleware,
            ToolCallLimitMiddleware,
        )
        known = DEEP_AGENT_TOOLS | {tool.name for tool in build.tools}
        named = [limit["tool_name"] for limit in config.get("tool_call_limit", ()) if limit.get("tool_name")]
        named += [*config.get("context_editing", {}).get("exclude_tools", ()),
                  *config.get("tool_selector", {}).get("always_include", ())]
        unknown = sorted(set(named) - known)
        if unknown:
            raise ValueError(f"{build.agent.ref}: middleware names tools it doesn't have: {', '.join(unknown)}")
        found = []
        if "model_call_limit" in config:
            found.append(ModelCallLimitMiddleware(**config["model_call_limit"]))
        found += [ToolCallLimitMiddleware(**limit) for limit in config.get("tool_call_limit", ())]
        for rule in config.get("pii", ()):
            rule = dict(rule)
            found.append(PIIMiddleware(rule.pop("pii_type"), **rule))
        if "context_editing" in config:
            edit = dict(config["context_editing"])
            edit["exclude_tools"] = tuple(edit.get("exclude_tools", ()))
            found.append(ContextEditingMiddleware(edits=[ClearToolUsesEdit(**edit)]))
        if "tool_selector" in config:
            selector = dict(config["tool_selector"])
            found.append(LLMToolSelectorMiddleware(model=chosen_model(build, selector.pop("model", None)),
                                                   **selector))
        if "rubric" in config:
            from agent_harness.middleware.options import RecordRubric
            rubric = dict(config["rubric"])
            found += [RecordRubric(rubric.pop("rubric")), rubric_grader(build, rubric)]
        return Contribution(middleware=tuple(found))


class Routing:
    """Which model serves each call, and how it gets there. Outermost, a reply's text is as the model meant it
    (`middleware.recovery.ReplyText`; nothing asks the model again). On a route (`agents.routing`): a Switchyard routing
    middleware over the route's models (a route with one model is the agent's own, and on the frontier model alone
    nothing falls back to the fleet). Pinned to one model: a fallback to the fleet's models that take its content and
    reply at least as long (`recovery.fallbacks`). Then model retries
    (`middleware.recovery.model_retries`), so a transient non-timeout failure retries on that model; an endpoint
    circuit breaker skips repeatedly failing models; and the record's `tool_search` (`middleware.options`), which
    needs the call's model. Innermost, a run's images (Deep Agents' standard blocks, a tool's results) become what the
    model's chat template takes, as many as it takes (`middleware.images.ChatImages`). Every model runs as its card
    says: there is no effort to pick."""

    def contribute(self, build):
        from agent_harness.middleware.images import ChatImages
        from agent_harness.middleware.recovery import (
            EndpointCircuitBreaker,
            model_retries,
            reply_text,
        )
        found = [reply_text(), *self.serving(build), model_retries(), EndpointCircuitBreaker()]
        search = (build.agent.middleware or {}).get("tool_search")
        if search:
            unknown = sorted(set(search["tools"]) - {tool.name for tool in build.tools})
            if unknown:
                raise ValueError(f"{build.agent.ref}: tool_search names tools it doesn't have: {', '.join(unknown)}")
            from agent_harness.middleware.options import FrontierToolSearch
            found.append(FrontierToolSearch(searchable_tools=list(search["tools"])))
        found.append(ChatImages())  # innermost: a run's images, as the model the call goes to takes them
        return Contribution(middleware=tuple(found))

    def serving(self, build):
        route = build.route
        if build.frontier_only:  # the frontier is the one model: no routing, no judge, and no fallback to the fleet
            return []
        if route is None:
            from agent_harness.middleware.recovery import fallbacks, model_fallback
            spares = fallbacks(build.card, build.cards) if build.model_for else []
            fallback = model_fallback([build.model_for(card) for card in spares])
            return [fallback] if fallback is not None else []
        from agent_harness.agents.routing import Frontier
        from agent_harness.middleware.switchyard import SwitchyardRoutingMiddleware
        groups = build.routes.served(route, build.cards)
        if len({card.name for cards in groups.values() for card in cards}) == 1:
            return []
        models, cards = {}, {}

        def entry(card):
            if card.name not in models:
                if card is build.card:
                    models[card.name] = build.model
                elif isinstance(card, Frontier):
                    models[card.name] = card.chat_model()
                else:
                    models[card.name] = build.model_for(card)
                cards[card.name] = card
            return card.name, models[card.name]

        categories = {group: [entry(card) for card in served] for group, served in groups.items()}
        judge = build.routes.judge(route, build.cards)
        if judge is not None:  # its own model, so a judge that also serves a group isn't taken for a judge there
            categories["judge"] = [(f"judge:{judge.name}", build.model_for(judge))]
        return [SwitchyardRoutingMiddleware(route.switchyard(), categories, cards=cards)]


class Emulated:
    """An LLM answers for the tools named (all of them when None), for a bench run that shouldn't search the web
    or send anything (LangChain's `LLMToolEmulator`). Not in `standard()`: a bench adds it last, so it is the
    innermost tool middleware. `model`: the fleet card that answers (the agent's own model by default)."""

    def __init__(self, tools=None, *, model=None):
        self.tools, self.model = (list(tools) if tools is not None else None), model

    def contribute(self, build):
        from langchain.agents.middleware import LLMToolEmulator
        return Contribution(middleware=(LLMToolEmulator(tools=self.tools, model=chosen_model(build, self.model)),))


def standard(found=None, *, bases=(), grader=None, offload=False, store=None, settings=None):
    """The capabilities every harness agent has, in their order. `store`: where `Memory` keeps its scopes (the
    graph's own store when None); `settings`: its embedding prompts and file limit (`settings.HarnessSettings`)."""
    return [ToolErrors(), Sandbox(settings), Memory(store, settings), LangSmith(), ResearcherStatus(), Context(),
            *([Mcp(found)] if found is not None else []),
            Knowledge(bases, offload=offload, grader=grader), Retrieves(settings), Tensors(), Tuning(), Events(), Agents(), Changes(),
            Documents(), SkillTools(), Platforms(knowledge_grades=grader is not None), Workflows(), Publishing(),
            Typed(), ToolRetries(), Planning(), Members(), Approvals(), ReaderSafety(), Options(), Routing()]
