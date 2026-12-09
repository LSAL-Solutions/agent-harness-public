"""Store namespaces for an agent's memory and the curated libraries.

`StoreBackend` takes a factory that is called with the LangGraph runtime. A fixed namespace (`namespace`) ignores it,
so its scope is set when the backend is built and works inside a graph or outside one. Components are
checked when the factory is made, not on first use, against what both `StoreBackend` and LangGraph's store accept:
letters, digits and `-_@+:~`, with no dot (the store splits namespaces on dots).

An agent's memory (`agents.capabilities.Memory`) is scoped by whom each run is for, so its factories read the
runtime (`caller`): agent-protocol's `server_info` (the tenant and the person the run acts for), or the run's
`RunContext`. Every namespace starts with the tenant. A person's identity is an email, so it is kept as a `label`.

| Factory | Namespace | Mounted at |
|---|---|---|
| `user_memory()` | `(tenant, "user", label(person))` | `/memories/user/` |
| `user_memory(domain)` | `(tenant, "project-user", domain, label(person))` | `/memories/user/`, isolated domain |
| `project_memory(project_id)` | `(tenant, "project", project_id)` | `/memories/project/`, read-only |
| `scoped_team_memory(team_id)` | `(tenant, "team", team_id)` | `/memories/team/` |
| `agent_memory(agent_id)` | `(tenant, "agent", agent_id)` | `/memories/agent/` |
| `org_policies()` | `(tenant, "org", "policies")` | `/policies/`, read-only |
| `org_skills()` | `(tenant, "org", "skills")` | `/skills/org/`, read-only |
| `learned_skills(agent_id)` | `(tenant, "agent", agent_id, "skills")` | `/skills/learned/` |
| `user_skills(domain)` | `(tenant, "skill-user", domain, label(person))` | `/skills/learned/`, private to person/domain |
| `scoped_knowledge(base_id)` | `(tenant, "knowledge", base_id)`, with `files` and `passages` beneath | `/knowledge/`, searchable (`VectorBackend`) |
| `scoped_library(corpus_id)` | `(tenant, "library", corpus_id)`, the same | `/library/<corpus_id>/`, searchable and read-only |
| `traces()` | `("aps", "traces")`: agent-protocol's run traces, every tenant's | `/traces/`, read-only (the tuning loop) |
| `tuning_issues()` | `("aps", "tuning", "issues")` | `/issues/`, read-only; the tuning tools write it |
"""

import re

_COMPONENT = re.compile(r"[A-Za-z0-9\-_@+:~]{1,256}")
_LABEL_SAFE = frozenset(b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_@+:")


def label(value):
    """`value` as one namespace component: each byte outside letters, digits and `-_@+:` as `~XX`, so an email
    (`alice@acme.test` -> `alice@acme~2Etest`) or a visitor (`resume/v-1` -> `resume~2Fv-1`) is one label."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"a label is a non-empty string: {value!r}")
    return "".join(chr(b) if b in _LABEL_SAFE else f"~{b:02X}" for b in value.encode())


def _checked(parts):
    for part in parts:
        if not isinstance(part, str) or not _COMPONENT.fullmatch(part):
            raise ValueError(f"namespace component must match {_COMPONENT.pattern}: {part!r}")
    return tuple(parts)


def namespace(*parts):
    fixed = _checked(parts)
    return lambda _runtime: fixed


def library(tenant_id, corpus_id):
    """A tenant's curated corpus, fixed: where `backend.library` loads files (`scoped_library` mounts it)."""
    return namespace(tenant_id, "library", corpus_id)


def _field(found, key):
    if found is None:
        return None
    value = getattr(found, key, None)
    if value is None and isinstance(found, dict):
        value = found.get(key)
    return value


def caller(runtime):
    """`(tenant, person)` a run is for: agent-protocol's `server_info.user` (`tenant_id`, `acting_for`), or the
    run's `RunContext` (`tenant_id`, `acting_for`)."""
    user = _field(getattr(runtime, "server_info", None), "user")
    context = getattr(runtime, "context", None)
    tenant = _field(user, "tenant_id") or _field(context, "tenant_id")
    person = _field(user, "acting_for") or _field(user, "identity") or _field(context, "acting_for")
    if not tenant or not person:
        raise LookupError("memory needs to know whom the run is for: run it on agent-protocol, or give the run a "
                          "RunContext with tenant_id and acting_for")
    return _checked((tenant,))[0], person


def user_memory(domain=None):
    """A person's memory, optionally isolated to an explicit project/domain. Existing agents keep their scope."""
    if domain is not None:
        _checked((domain,))
        # StoreBackend searches namespace prefixes. Keep private files outside the
        # shared project namespace, so project ls/glob/grep cannot enumerate them.
        return lambda runtime: (caller(runtime)[0], "project-user", domain, label(caller(runtime)[1]))
    return lambda runtime: (caller(runtime)[0], "user", label(caller(runtime)[1]))


def project_memory(project_id):
    _checked((project_id,))
    return lambda runtime: (caller(runtime)[0], "project", project_id)


def scoped_team_memory(team_id):
    _checked((team_id,))
    return lambda runtime: (caller(runtime)[0], "team", team_id)


def agent_memory(agent_id):
    _checked((agent_id,))
    return lambda runtime: (caller(runtime)[0], "agent", agent_id)


def org_policies():
    return lambda runtime: (caller(runtime)[0], "org", "policies")


TRACES = ("aps", "traces")                 # agent-protocol keeps each run's trace here (its traces.py)
TUNING_ISSUES = ("aps", "tuning", "issues")


def traces():
    """agent-protocol's run traces, every tenant's: only the server reaches `aps`, never a client."""
    return namespace(*TRACES)


def tuning_issues():
    return namespace(*TUNING_ISSUES)


def scoped_knowledge(base_id):
    """A knowledge base in the run's tenant."""
    _checked((base_id,))
    return lambda runtime: (caller(runtime)[0], "knowledge", base_id)


def scoped_library(corpus_id):
    """A curated corpus in the run's tenant: the namespace `library` gives that tenant."""
    _checked((corpus_id,))
    return lambda runtime: (caller(runtime)[0], "library", corpus_id)


def org_skills():
    return lambda runtime: (caller(runtime)[0], "org", "skills")


def learned_skills(agent_id):
    _checked((agent_id,))
    return lambda runtime: (caller(runtime)[0], "agent", agent_id, "skills")


def user_skills(domain):
    """Skills created for one person in one domain; disjoint from every shared-memory prefix."""
    _checked((domain,))
    return lambda runtime: (caller(runtime)[0], "skill-user", domain, label(caller(runtime)[1]))
