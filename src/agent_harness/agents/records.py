"""The agent registry: an agent is a named, versioned record, and every agent, team leader and member is one.

A version is immutable. Saving an agent writes its next version and moves `latest` to it; a rollback moves `latest`
back. This is LangGraph Agent Server's assistants model, so a version is what a run, a benchmark or a team pins.

| Field | What |
|---|---|
| `kind` | `deep-agent` (built from the record), `team` (a deep agent whose members are other agents, run as async subagents), or `graph` (a code-defined graph, `graph: "module:factory"`) |
| `model` | the model card it runs on (`context.FLEET`), as its card says |
| `route` | instead of one model, a route (`agents.routing`): the models its calls go to, picked per call by task type. A record with neither runs on its kind's route (`team` → `plan`). A route of the frontier model alone runs it on the provider's model and nothing on the fleet |
| `instructions` | its system prompt |
| `tools` | tool refs, each provided by a capability: `mcp.<server>.*`, `mcp.<server>.<tool>`, `harness.knowledge`, `harness.tuning`, `harness.events`, `harness.documents`, `harness.publish`, `harness.sandbox`, `harness.langsmith`, `harness.researcher_status` |
| `members` | for a team: agent refs (`researcher@3`, `reviewer@latest`) |
| `skills` | its A2A card's skills (`id`, `name`, `description`, `tags`, `examples`) |
| `skill_sources` | reviewed filesystem skill-library directories passed to Deep Agents' `skills=` |
| `typed` | a typed response contract (`typed.TypedResponseContract`, as a mapping): the agent replies from its model's typed head when the head is sure (`agent_harness.typed`) |
| `interrupt_on` | the tool calls a person approves first, as Deep Agents' `interrupt_on`: tool name → `true` (any decision), `false`, or `{allowed_decisions, description?, when?}`; `when` is a list of `{arg, matches}` / `{arg, not_matches}` globs, any of which pauses the call (`middleware.approvals`) |
| `memory` | the memory it keeps across threads, by scope: `user` (each person's own), `agent` (shared by everyone it works for), `org` (the organization's policies, read-only), `skills` (the organization's skills, read-only, and the ones it learns), `traces` and `issues` (agent-protocol's run traces and the tuning loop's issues, read-only: `tuning`), `knowledge` (a knowledge base it writes and searches, where documents people attach are kept), `library` (each of its skill libraries, read-only and searched by meaning), `libraries` (every shipped skill library, read-only; the general planner), `tensors` (a tensor store it browses and reads with the tensor tools, `Tensors`), `workflows` (the shipped workflows, read-only; a run that names one follows it, `Workflows`) and `board` (the estate console's Work board as files, changed as the agent: `backend.board_files`) (`agents.capabilities.Memory`) |
| `middleware` | the optional middleware it turns on, each off unless named (`agents.capabilities.Options`): `model_call_limit`, `tool_call_limit`, `pii`, `context_editing`, `tool_selector`, `rubric`, `tool_search`; a graph kind takes `parallel` alone |

`project` and `team` scopes use `metadata.memory_project` and `metadata.memory_team` respectively, and `knowledge`
uses `metadata.knowledge_base`. `library` reads the libraries `metadata.libraries` lists, else the skill libraries the
agent loads. Project context is read-only to model tools. Optional `metadata.memory_domain` separates person memory by project;
`metadata.memory_tenant` binds scoped reads to a configured tenant, and `metadata.memory_tenants` to each of several (a
profile group deployed to more than one tenant), each reading its own. These controls describe model file access,
not the protocol's tenant-wide administrative store API.

`user-skills` adds a person/domain skill library, authoring guidance, resource inspection/staging tools and
catalog refresh per run. It requires `metadata.memory_domain` and is an alternative to the shared `skills`
scope. With `org` memory it also reads the operator-maintained organization skill library.

Records live in the LangGraph store (`PostgresStore` in production): one namespace per agent, `("agents", id)`, with
a `v<n>` item per version and a `latest` item naming the current one.
"""

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace

KINDS = ("deep-agent", "team", "graph")
MEMORY_SCOPES = ("user", "agent", "org", "skills", "project", "team", "user-skills", "traces", "issues",
                 "knowledge", "library", "libraries", "tensors", "workflows", "board", "axis")
DECISIONS = ("approve", "edit", "reject", "respond")
# The middleware a record may turn on (`AgentVersion.middleware`), each with the settings it takes: LangChain's
# own parameter names, and `model` for a fleet card's name. A list takes one mapping per instance.
OPTIONS = {
    "model_call_limit": {"thread_limit", "run_limit", "exit_behavior"},
    "tool_call_limit": {"tool_name", "thread_limit", "run_limit", "exit_behavior"},
    "pii": {"pii_type", "strategy", "detector", "apply_to_input", "apply_to_output", "apply_to_tool_results"},
    "context_editing": {"trigger", "keep", "clear_at_least", "clear_tool_inputs", "exclude_tools", "placeholder"},
    "tool_selector": {"model", "max_tools", "always_include"},
    "rubric": {"rubric", "model", "max_iterations"},
    "tool_search": {"tools"},
}
LISTED = ("tool_call_limit", "pii")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
REF = re.compile(r"(?P<agent>[a-z0-9][a-z0-9-]{0,62})(?:@(?P<version>latest|[1-9][0-9]*))?")
NAMESPACE = "agents"
RETIRED = ("effort",)  # fields earlier releases saved that a record no longer has: read past, never written


@dataclass(frozen=True)
class AgentVersion:
    agent_id: str
    kind: str
    description: str
    instructions: str = ""
    model: str | None = None              # a model card's name; a graph kind has none
    tools: tuple = ()                     # tool refs
    members: tuple = ()                   # agent refs, for a team
    skills: tuple = ()                    # A2A skills: mappings with id, name, description, tags, examples
    graph: str | None = None              # "module:factory", for a graph kind
    compaction: bool = False              # the compact_conversation tool
    typed: Mapping | None = None          # a typed response contract (typed.TypedResponseContract.identity())
    memory: tuple = ()                    # memory scopes: user, agent, org, skills, project, team, user-skills
    metadata: Mapping = field(default_factory=dict)
    version: int = 0                      # set by the registry when it saves the record
    created_by: str | None = None
    skill_sources: tuple = ()             # filesystem libraries; appended to preserve positional compatibility
    route: str | None = None              # a route's name (agents.routing.ROUTES), instead of one model
    interrupt_on: Mapping = field(default_factory=dict)  # tool name -> true, false or an interrupt rule
    middleware: Mapping = field(default_factory=dict)  # the optional middleware it turns on (OPTIONS)

    def __post_init__(self):
        if not NAME.fullmatch(self.agent_id or ""):
            raise ValueError(f"agent id {self.agent_id!r}: lowercase letters, digits and dashes")
        if self.kind not in KINDS:
            raise ValueError(f"agent {self.agent_id}: kind is one of {', '.join(KINDS)}")
        for name in ("tools", "members", "skills", "memory", "skill_sources"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        object.__setattr__(self, "metadata", dict(self.metadata))
        if self.kind == "graph":
            if not self.graph or ":" not in self.graph:
                raise ValueError(f"agent {self.agent_id}: a graph kind names its factory, module:function")
            if self.model or self.route:
                raise ValueError(f"agent {self.agent_id}: a graph kind picks its own models")
        elif self.model and self.route:
            raise ValueError(f"agent {self.agent_id}: a {self.kind} runs on a model or a route, not both")
        if self.route is not None and not NAME.fullmatch(self.route):
            raise ValueError(f"agent {self.agent_id}: route {self.route!r}: lowercase letters, digits and dashes")
        if self.kind == "team" and not self.members:
            raise ValueError(f"agent {self.agent_id}: a team has members")
        if self.kind != "team" and self.members:
            raise ValueError(f"agent {self.agent_id}: only a team has members")
        for ref in self.members:
            parse(ref)
        unknown = sorted(set(self.memory) - set(MEMORY_SCOPES))
        if unknown:
            raise ValueError(f"agent {self.agent_id}: memory scopes are among {', '.join(MEMORY_SCOPES)}, "
                             f"not {', '.join(unknown)}")
        if (self.memory or self.skill_sources) and self.kind == "graph":
            raise ValueError(f"agent {self.agent_id}: a graph kind keeps its own memory")
        for scope, key in (("project", "memory_project"), ("team", "memory_team"), ("knowledge", "knowledge_base")):
            value = self.metadata.get(key)
            if scope in self.memory and (not isinstance(value, str) or not NAME.fullmatch(value)):
                raise ValueError(f"agent {self.agent_id}: {scope} memory needs metadata.{key}, a lowercase id")
        for key in ("memory_domain", "memory_tenant"):
            value = self.metadata.get(key)
            if key in self.metadata and (not isinstance(value, str) or not NAME.fullmatch(value)):
                raise ValueError(f"agent {self.agent_id}: metadata.{key} is a lowercase id")
        tenants = self.metadata.get("memory_tenants")
        if "memory_tenants" in self.metadata and (
                isinstance(tenants, str) or not isinstance(tenants, (list, tuple)) or len(set(tenants)) != len(tenants)
                or not all(isinstance(t, str) and NAME.fullmatch(t) for t in tenants)
                or self.metadata.get("memory_tenant") not in tenants):
            raise ValueError(f"agent {self.agent_id}: metadata.memory_tenants is a list of distinct lowercase ids, "
                             "metadata.memory_tenant among them")
        named = self.metadata.get("libraries")
        if "libraries" in self.metadata and (isinstance(named, str) or not isinstance(named, (list, tuple))
                                             or not all(isinstance(n, str) and NAME.fullmatch(n) for n in named)):
            raise ValueError(f"agent {self.agent_id}: metadata.libraries is a list of library ids")
        if "library" in self.memory and not self.libraries():
            raise ValueError(f"agent {self.agent_id}: library memory reads the libraries metadata.libraries names, "
                             "or else its skill libraries, and it has neither")
        if "user-skills" in self.memory:
            if not self.metadata.get("memory_domain"):
                raise ValueError(f"agent {self.agent_id}: user-skills needs metadata.memory_domain")
            if "skills" in self.memory:
                raise ValueError(f"agent {self.agent_id}: choose user-skills or shared skills, not both")
        for path in self.skill_sources:
            if not isinstance(path, str) or not re.fullmatch(r"/skills/(?:[a-z0-9][a-z0-9-]*/)*", path):
                raise ValueError(f"agent {self.agent_id}: skill_sources are directories under /skills/")
        if self.agent_id in {parse(ref)[0] for ref in self.members}:
            raise ValueError(f"agent {self.agent_id}: a team isn't its own member")
        for skill in self.skills:
            if not isinstance(skill, Mapping) or not {"id", "name", "description"} <= set(skill):
                raise ValueError(f"agent {self.agent_id}: a skill has an id, a name and a description")
        if self.interrupt_on and self.kind == "graph":
            raise ValueError(f"agent {self.agent_id}: a graph kind asks for approvals itself")
        object.__setattr__(self, "interrupt_on", {tool: interrupt_rule(self.agent_id, tool, value)
                                                  for tool, value in dict(self.interrupt_on).items()})
        object.__setattr__(self, "middleware", middleware_options(self.agent_id, self.kind, self.middleware))
        if self.typed is not None:
            if self.kind == "graph":
                raise ValueError(f"agent {self.agent_id}: a graph kind replies as its graph does, not typed")
            object.__setattr__(self, "typed", typed_contract(self.agent_id, self.typed).identity())

    def libraries(self):
        """The libraries the agent's `library` memory reads: `metadata.libraries`, else the skill libraries its
        `skill_sources` load (`/skills/<library>/...`)."""
        named = self.metadata.get("libraries")
        if named is not None:
            return tuple(named)
        return tuple(dict.fromkeys(path.split("/")[2] for path in self.skill_sources))

    def contract(self):
        """Its typed response contract, or None."""
        return typed_contract(self.agent_id, self.typed) if self.typed is not None else None

    @property
    def ref(self):
        return f"{self.agent_id}@{self.version}"

    def as_record(self):
        return asdict(self)

    @classmethod
    def from_record(cls, value):
        return cls(**{k: tuple(v) if k in ("tools", "members", "skills", "memory", "skill_sources") else v
                      for k, v in value.items() if k not in RETIRED})


def interrupt_rule(agent_id, tool, value):
    """An `interrupt_on` entry, checked: `True`, `False`, or `{allowed_decisions, description?, when?}`, where
    `when` is a list of `{arg, matches}` / `{arg, not_matches}` (shell-style globs on the call's argument)."""
    where = f"agent {agent_id}: interrupt_on {tool!r}"
    if not isinstance(tool, str) or not tool:
        raise ValueError(f"agent {agent_id}: interrupt_on names tools")
    if isinstance(value, bool):
        return value
    if not isinstance(value, Mapping) or set(value) - {"allowed_decisions", "description", "when"}:
        raise ValueError(f"{where}: true, false, or allowed_decisions with an optional description and when")
    decisions = list(value.get("allowed_decisions") or ())
    if not decisions or set(decisions) - set(DECISIONS) or len(set(decisions)) != len(decisions):
        raise ValueError(f"{where}: allowed_decisions are some of {', '.join(DECISIONS)}")
    rule = {"allowed_decisions": decisions}
    if "description" in value:
        if not isinstance(value["description"], str) or not value["description"]:
            raise ValueError(f"{where}: a description is text")
        rule["description"] = value["description"]
    if "when" in value:
        conditions = list(value["when"] or ())
        for condition in conditions:
            keys = set(condition) if isinstance(condition, Mapping) else set()
            if (keys not in ({"arg", "matches"}, {"arg", "not_matches"})
                    or not all(isinstance(v, str) and v for v in condition.values())):
                raise ValueError(f"{where}: each when condition is {{arg, matches}} or {{arg, not_matches}}")
        if not conditions:
            raise ValueError(f"{where}: when lists at least one condition (leave it out to ask every time)")
        rule["when"] = [dict(c) for c in conditions]
    return rule


def middleware_options(agent_id, kind, value):
    """`AgentVersion.middleware`, checked: each name one of `OPTIONS` (or `parallel` for a graph kind), with the
    settings it takes. `tool_call_limit` and `pii` take a list (one mapping per limit or type)."""
    where = f"agent {agent_id}: middleware"
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} maps names to settings")
    value = dict(value)
    if kind == "graph":
        if set(value) - {"parallel"} or not isinstance(value.get("parallel", False), bool):
            raise ValueError(f"{where}: a graph kind takes parallel (true or false) alone")
        return value
    unknown = sorted(set(value) - set(OPTIONS))
    if unknown:
        raise ValueError(f"{where}: {', '.join(unknown)} isn't one of {', '.join(OPTIONS)}")
    checked = {}
    for name, settings in value.items():
        entries = [settings] if name in LISTED and isinstance(settings, Mapping) else settings
        entries = list(entries) if name in LISTED else [settings]
        if not entries or not all(isinstance(e, Mapping) for e in entries):
            raise ValueError(f"{where}: {name} takes {'a list of ' if name in LISTED else ''}settings")
        entries = [dict(e) for e in entries]
        for entry in entries:
            extra = sorted(set(entry) - OPTIONS[name])
            if extra:
                raise ValueError(f"{where}: {name} takes {', '.join(sorted(OPTIONS[name]))}, not {', '.join(extra)}")
            _option(where, name, entry)
        if name in LISTED:
            key = "tool_name" if name == "tool_call_limit" else "pii_type"
            keys = [e.get(key) for e in entries]
            if len(set(keys)) != len(keys):
                raise ValueError(f"{where}: {name} names each {key} once")
        checked[name] = entries if name in LISTED else entries[0]
    return checked


def _option(where, name, entry):
    """One middleware's settings, checked against what its class takes."""
    def positive(key):
        if key in entry and (isinstance(entry[key], bool) or not isinstance(entry[key], int) or entry[key] < 1):
            raise ValueError(f"{where}: {name}.{key} is a positive whole number")

    def names(key):
        if key not in entry:
            return
        if isinstance(entry[key], str) or not all(isinstance(n, str) and n for n in entry[key]):
            raise ValueError(f"{where}: {name}.{key} is a list of tool names")
        entry[key] = list(entry[key])

    def text(key, required=False):
        if (required and key not in entry) or (key in entry and not (isinstance(entry[key], str) and entry[key])):
            raise ValueError(f"{where}: {name}.{key} is text{' (required)' if required else ''}")

    def one_of(key, allowed):
        if key in entry and entry[key] not in allowed:
            raise ValueError(f"{where}: {name}.{key} is one of {', '.join(allowed)}")

    if name in ("model_call_limit", "tool_call_limit"):
        positive("thread_limit")
        positive("run_limit")
        if "thread_limit" not in entry and "run_limit" not in entry:
            raise ValueError(f"{where}: {name} sets thread_limit, run_limit or both")
        one_of("exit_behavior", ("end", "error") if name == "model_call_limit" else ("continue", "error", "end"))
        if name == "tool_call_limit":
            text("tool_name")
    elif name == "pii":
        text("pii_type", required=True)
        one_of("strategy", ("block", "redact", "mask", "hash"))
        text("detector")
        if "detector" in entry:
            try:
                re.compile(entry["detector"])
            except re.error as e:
                raise ValueError(f"{where}: pii.detector is a regular expression ({e})") from None
        for key in ("apply_to_input", "apply_to_output", "apply_to_tool_results"):
            if key in entry and not isinstance(entry[key], bool):
                raise ValueError(f"{where}: pii.{key} is true or false")
    elif name == "context_editing":
        for key in ("trigger", "keep", "clear_at_least"):
            if key in entry and (isinstance(entry[key], bool) or not isinstance(entry[key], int) or entry[key] < 0):
                raise ValueError(f"{where}: context_editing.{key} is a whole number")
        if "clear_tool_inputs" in entry and not isinstance(entry["clear_tool_inputs"], bool):
            raise ValueError(f"{where}: context_editing.clear_tool_inputs is true or false")
        names("exclude_tools")
        text("placeholder")
    elif name == "tool_selector":
        text("model")
        positive("max_tools")
        names("always_include")
    elif name == "rubric":
        text("rubric", required=True)
        text("model")
        positive("max_iterations")
    elif name == "tool_search":
        names("tools")
        if not entry.get("tools"):
            raise ValueError(f"{where}: tool_search names the tools to defer")


def typed_contract(agent_id, value):
    """A typed contract from a mapping. The floors and reply slot may be left out: they take the contract's
    defaults (`reply_slot` "response", a 2.5 logit margin, 0.013 declared mass)."""
    from agent_harness.errors import InvalidRequest
    from agent_harness.typed.contract import TypedResponseContract
    defaults = {"reply_slot": "response", "margin_floor": 2.5, "mass_floor": 0.013}
    try:
        return TypedResponseContract.from_dict(json.loads(json.dumps({**defaults, **dict(value)})))
    except (InvalidRequest, TypeError) as error:
        raise ValueError(f"agent {agent_id}: typed contract: {error}") from None


def parse(ref):
    """An agent ref as (agent_id, version): `researcher@3` → ("researcher", 3); `researcher` and `researcher@latest`
    → ("researcher", None)."""
    found = REF.fullmatch(ref or "")
    if found is None:
        raise ValueError(f"agent ref {ref!r}: an agent id, optionally @version or @latest")
    version = found["version"]
    return found["agent"], (int(version) if version and version != "latest" else None)


class AgentRegistry:
    """Agent versions in a LangGraph store."""

    def __init__(self, store):
        self.store = store

    def save(self, agent: AgentVersion, *, by=None) -> AgentVersion:
        """Write `agent` as the next version of its id and make it the latest. Members must exist: a team never
        names an agent the registry doesn't have."""
        return self.save_all([agent], by=by)[0]

    def save_all(self, agents, *, by=None):
        """Write each of `agents` as the next version of its id, in order. Agents that hand work to each other (front
        ⇄ lead) name each other's new versions, so a member must exist or be one of the versions written here; every
        member is checked before anything is written."""
        coming = {f"{agent.agent_id}@{(self._latest(agent.agent_id) or 0) + 1}" for agent in agents}
        for agent in agents:
            for ref in agent.members:
                if ref not in coming:
                    self.resolve(ref)
        return [self._write(agent, by) for agent in agents]

    def _write(self, agent, by):
        latest = self._latest(agent.agent_id)
        saved = replace(agent, version=(latest or 0) + 1, created_by=by or agent.created_by)
        namespace = (NAMESPACE, agent.agent_id)
        if self.store.get(namespace, f"v{saved.version}") is not None:
            raise ValueError(f"{saved.ref} already exists")
        self.store.put(namespace, f"v{saved.version}", saved.as_record())
        self.store.put(namespace, "latest", {"version": saved.version})
        return saved

    def get(self, agent_id, version=None) -> AgentVersion:
        version = version if version is not None else self._latest(agent_id)
        item = self.store.get((NAMESPACE, agent_id), f"v{version}") if version is not None else None
        if item is None:
            raise LookupError(f"no agent {agent_id}" + (f"@{version}" if version is not None else ""))
        return AgentVersion.from_record(item.value)

    def resolve(self, ref) -> AgentVersion:
        """The version a ref names: its number, or the latest."""
        return self.get(*parse(ref))

    def rollback(self, agent_id, version):
        """Make an earlier version the latest again."""
        self.get(agent_id, version)
        self.store.put((NAMESPACE, agent_id), "latest", {"version": version})

    def versions(self, agent_id):
        found = self.store.search((NAMESPACE, agent_id), limit=10_000)
        return sorted(int(i.key[1:]) for i in found if i.key.startswith("v"))

    def agents(self):
        """Every agent at its latest version that this release can read. A record it can't (a newer release wrote
        it: a memory scope or a field this one doesn't know) is left out with a warning, so one record never takes
        down the others or the server's listing; asking for that agent by name still fails with the reason."""
        found = self.store.search((NAMESPACE,), limit=10_000)
        out = []
        for item in found:
            if item.key != "latest":
                continue
            try:
                out.append(self.get(item.namespace[1]))
            except (ValueError, TypeError) as exc:
                logging.getLogger(__name__).warning("agent %s is left out: its record doesn't read here (%s)",
                                                    item.namespace[1], exc)
        return out

    def _latest(self, agent_id):
        item = self.store.get((NAMESPACE, agent_id), "latest")
        return item.value["version"] if item is not None else None


def listing(registry):
    """Every agent in `registry` as a Markdown table: its latest version (and how many it has), kind, model or route,
    members and tools."""
    rows = ["| Agent | Latest | Kind | Model or route | Members | Tools |", "|---|---|---|---|---|---|"]
    for agent in sorted(registry.agents(), key=lambda a: a.agent_id):
        newest = max(registry.versions(agent.agent_id), default=agent.version)
        latest = f"@{agent.version}" + (f" of {newest}" if newest != agent.version else "")
        rows.append(f"| `{agent.agent_id}` | {latest} | {agent.kind} | {agent.route or agent.model or '-'} | "
                    f"{', '.join(agent.members) or '-'} | {', '.join(agent.tools) or '-'} |")
    return "\n".join(rows)


def history(registry, agent_id):
    """An agent's versions: when each was saved and by whom, and which is the latest."""
    latest = registry.get(agent_id).version
    rows = []
    for version in registry.versions(agent_id):
        item = registry.store.get((NAMESPACE, agent_id), f"v{version}")
        saved = item.created_at.isoformat(timespec="seconds") if getattr(item, "created_at", None) else "?"
        rows.append(f"{agent_id}@{version}  saved {saved} by {item.value.get('created_by') or '?'}"
                    + ("  <- latest" if version == latest else ""))
    return "\n".join(rows)


def main(argv=None):
    """`python -m agent_harness.agents.records`: the registry in agent-protocol's store (`APS_DATABASE`)."""
    import argparse
    import os

    parser = argparse.ArgumentParser(prog="python -m agent_harness.agents.records",
                                     description="The agent registry in agent-protocol's store (APS_DATABASE).")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every agent at its latest version")
    commands.add_parser("show", help="one version's record, as JSON").add_argument("ref", help="agent[@n]")
    commands.add_parser("history", help="an agent's versions, and which is the latest").add_argument("agent")
    back = commands.add_parser("rollback", help="make an earlier version the latest again")
    back.add_argument("agent")
    back.add_argument("version", type=int)
    args = parser.parse_args(argv)
    dsn = os.environ.get("APS_DATABASE")
    if not dsn:
        raise SystemExit("set APS_DATABASE: agent-protocol's Postgres, where the registry is kept")
    from agent_harness.backend.store import postgres_store
    with postgres_store(dsn) as store:
        registry = AgentRegistry(store)
        if args.command == "list":
            print(listing(registry))
        elif args.command == "show":
            print(json.dumps(registry.resolve(args.ref).as_record(), indent=2, sort_keys=True, default=str))
        elif args.command == "history":
            print(history(registry, args.agent))
        else:
            registry.rollback(args.agent, args.version)
            print(history(registry, args.agent))


if __name__ == "__main__":
    main()
