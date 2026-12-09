"""Reviewed platform personas, memory seeds and skill libraries for the existing AgentBuilder.

Installation uses the server's own store, never a new database. It is explicit, idempotent,
preserves learned memory (a seed someone has written since is never overwritten), and pins the marketing team's member
versions. Run installation
with one administrative writer; AgentRegistry's writes are not a multi-record transaction.
"""

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import replace
from importlib.resources import files

from agent_harness.agents.records import AgentRegistry, AgentVersion, NAME
from agent_harness.backend.skills import library_source

PACK = "platform-memory-v1"
ROOT = files("agent_harness").joinpath("agent_profiles")
DEFAULT_MODEL = "nemotron-3-nano-omni"
PROFILE_DIGEST = "profile_content_sha256"
TENANTS = "memory_tenants"  # a record a profile group deployed to several tenants shares, bound to each of them
# An eval arm is a sibling agent, `<agent>-eval-<arm>`, whose record is the live agent's but for its model, route or
# retrieve-first ranker. These metadata keys mark it, and tie it to the live agent by one hash of the record both share
# (`record_hash`).
EVAL_OF = "eval_of"
EVAL_ARM = "eval_arm"
EVAL_HASH = "eval_record_hash"
RANKER = "retrieve_first_ranker"    # which ranker orders what the agent retrieves first (`retrieval.rankers`)
ARM = re.compile(r"[a-z0-9][a-z0-9-]*")
LEGACY_GENERAL_INSTRUCTIONS = {
    "general-planner": "67e72f20f97772e838d8980bf4d05ce3c446ccb1a21f2a4a61cd9f450c5b2550",
    "general-lightning-1": "564ee4a24db29f2936581c8000201f84f3d9a2cbfcc04fa8571514832d4d4dbc",
    "general-lightning-2": "564ee4a24db29f2936581c8000201f84f3d9a2cbfcc04fa8571514832d4d4dbc",
    "general-omni": "5b7eb46d3e10eb71e51006b3ad756a5ff56d3cfc391f42973b797647672c820d",
    "general-qwen": "883f5a9da480685dc7439e1de8b1d2ef8c8453f1390511675b9d438923b74867",
}
LEGACY_GENERAL_PLANNER_RUBRIC = "\n".join((
    "- The answer does what the request or workflow asked, and says plainly what it did not do and why",
    "- Every fact in the answer and in the files it wrote cites a source read in this run, with its link and date",
    "- Each file the request or workflow named exists where it said, and holds what the answer says it holds",
    "- Where researchers' summaries disagreed, the answer says which source it followed and why",
    "- The answer lists what is still open",
))


def catalog():
    return json.loads(ROOT.joinpath("profiles.json").read_text(encoding="utf-8"))


def read_asset(path):
    return ROOT.joinpath(path).read_text(encoding="utf-8").strip()


def definitions(groups, *, tenant, model=DEFAULT_MODEL, tools=None, models=None, routes=None, rankers=None, arms=None):
    """Unregistered records. Tool grants, model choices and routes come from application configuration. `routes` gives
    an agent a route (`agents.routing`) in place of a model: `{"<agent id>": "<route name>"}`. `rankers` gives an agent
    that retrieves first (`retrieve_first`) a ranker for what it retrieves (`retrieval.rankers`): `{"<agent id>":
    "<ranker>"}`; one without is retrieved from in cosine order. `arms` adds eval-only sibling agents after the agent they
    copy, `{"<agent id>": {"<arm>": {"model": "<card>"} or {"route": "<route>"}, optionally with "ranker": "<ranker>"}}`
    (`_siblings`)."""
    if not isinstance(tenant, str) or not NAME.fullmatch(tenant) or tenant in {"public", "aps"}:
        raise ValueError("profile tenant is an explicit private tenant id, not public or aps")
    if (not isinstance(groups, (list, tuple)) or not groups or any(not isinstance(g, str) for g in groups)
            or len(set(groups)) != len(groups)):
        raise ValueError("profiles is a non-empty list of distinct profile groups")
    specs = catalog()
    unknown = set(groups) - set(specs)
    if unknown:
        raise ValueError(f"unknown profile groups: {sorted(unknown)}")
    selected = [s for group in groups for s in specs[group]["agents"]]
    ids = {s["agent_id"] for s in selected}
    if routes is not None and not isinstance(routes, dict):
        raise ValueError("routes is a mapping of agent id to route name")
    tools, models, routes = dict(tools or {}), dict(models or {}), dict(routes or {})
    if (set(tools) | set(models) | set(routes)) - ids:
        raise ValueError("tool/model/route overrides must name an agent in the selected groups")
    rankers = _rankers(rankers, ids)
    if any(not isinstance(name, str) or not NAME.fullmatch(name) for name in routes.values()):
        raise ValueError("a route is named in lowercase letters, digits and dashes")
    if set(models) & set(routes):
        raise ValueError(f"{sorted(set(models) & set(routes))} named in both models and routes: an agent runs on a "
                         "model or on a route, not both")
    arms = _arms(arms, ids)
    base = read_asset("persona.md")
    out = []
    for group in groups:
        bundle = specs[group]
        for spec in bundle["agents"]:
            agent_id = spec["agent_id"]
            default_tools = spec.get("tools", ())
            granted = tools.get(agent_id, ())
            if (not isinstance(default_tools, (list, tuple)) or any(not isinstance(t, str) for t in default_tools)
                    or not isinstance(granted, (list, tuple)) or any(not isinstance(t, str) for t in granted)):
                raise ValueError(f"{agent_id}: tools is a list of tool refs")
            granted = tuple(dict.fromkeys((*default_tools, *granted)))
            metadata = {"profile_pack": PACK, "profile_group": group, "memory_tenant": tenant,
                        "memory_domain": group, "memory_project": group, "knowledge_base": group,
                        "audience": bundle["audience"]}
            corpora = list(spec.get("corpora", ()))
            if corpora:
                metadata["libraries"] = corpora          # the libraries its `library` memory mounts (`/library/<name>/`)
            retrieved = list(spec.get("retrieve_first", ()))
            if set(retrieved) - set(corpora):
                raise ValueError(f"{agent_id}: retrieve_first names corpora the agent doesn't mount: {sorted(set(retrieved) - set(corpora))}")
            if retrieved:
                metadata["retrieve_first"] = [f"/library/{name}/" for name in retrieved]
            if agent_id in rankers:
                if not retrieved:
                    raise ValueError(f"{agent_id}: a ranker is for an agent that retrieves first (retrieve_first)")
                metadata[RANKER] = rankers[agent_id]
            if bundle.get("preload_context"):
                metadata["preload_context"] = True
            if bundle.get("team"):
                metadata["memory_team"] = bundle["team"]
            out.append(AgentVersion(
                agent_id=agent_id, kind="team" if spec.get("members") else "deep-agent",
                description=spec["description"], model=None if agent_id in routes else models.get(agent_id, model),
                route=routes.get(agent_id),
                instructions=base + "\n\n" + read_asset(f"prompts/{agent_id}.md"),
                tools=tuple(granted), members=tuple(spec.get("members", ())), middleware=spec.get("middleware", {}),
                memory=(*spec["memory"], *(("user-skills",) if bundle.get("author_skills") else ())),
                skill_sources=tuple(library_source(s) for s in spec["libraries"]),
                skills=({"id": agent_id, "name": spec["label"], "description": spec["description"]},),
                metadata=metadata,
            ))
    return _siblings(out, arms)


def _rankers(rankers, ids):
    """`rankers` checked, as {agent id: ranker}: each agent is one of `ids` and each ranker one `retrieval.rankers` has."""
    if rankers is None:
        return {}
    if not isinstance(rankers, dict):
        raise ValueError("rankers is a mapping of agent id to ranker name")
    if set(rankers) - ids:
        raise ValueError(f"rankers must name an agent in the selected groups, not {sorted(set(rankers) - ids)}")
    from agent_harness.retrieval import rankers as known
    for agent, name in rankers.items():
        try:
            known.check(name)
        except ValueError as error:
            raise ValueError(f"{agent}: {error}") from None
    return dict(rankers)


# What an arm may set: a model or a route (not both), a retrieve-first ranker, or a ranker with a model or a route.
ARM_SETTINGS = ({"model"}, {"route"}, {"ranker"}, {"model", "ranker"}, {"route", "ranker"})


def _arms(arms, ids):
    """`arms` checked, as {agent id: {arm: {"model": card, "route": route, "ranker": ranker}}}, each arm with the keys it
    sets. The agent is one of `ids`, each arm is named in lowercase letters, digits and dashes, sets one of a model or a
    route, or a ranker, or a ranker with a model or a route, and makes an agent id no profile already has."""
    if arms is None:
        return {}
    shape = ('arms is a mapping of agent id to {"<arm>": {"model": "<card>"} or {"route": "<route>"}, and/or '
             '{"ranker": "<ranker>"}}')
    if not isinstance(arms, dict):
        raise ValueError(shape)
    if set(arms) - ids:
        raise ValueError(f"arms must name an agent in the selected groups, not {sorted(set(arms) - ids)}")
    from agent_harness.retrieval import rankers as known
    taken = {spec["agent_id"] for bundle in catalog().values() for spec in bundle["agents"]}
    checked = {}
    for agent, named in arms.items():
        if not isinstance(named, dict) or not named:
            raise ValueError(f"{agent}: {shape}, with at least one arm")
        checked[agent] = {}
        for arm, setting in named.items():
            where = f"{agent} arm {arm!r}"
            if not isinstance(arm, str) or not ARM.fullmatch(arm):
                raise ValueError(f"{where}: an arm is named in lowercase letters, digits and dashes")
            if not isinstance(setting, dict) or set(setting) not in ARM_SETTINGS:
                raise ValueError(f"{where}: an arm sets exactly one of model or route, a ranker, or a ranker with one of them, "
                                 "and nothing else")
            for kind, value in setting.items():
                if kind == "ranker":
                    if value not in known.NAMES:
                        raise ValueError(f"{where}: its ranker is one of {', '.join(known.NAMES)}")
                elif not isinstance(value, str) or not value or (kind == "route" and not NAME.fullmatch(value)):
                    raise ValueError(f"{where}: its {kind} is " + ("a served model card's name" if kind == "model" else
                                     "named in lowercase letters, digits and dashes"))
            sibling = f"{agent}-eval-{arm}"
            if not NAME.fullmatch(sibling) or sibling in taken:
                raise ValueError(f"{where}: {sibling!r} is not a free agent id of at most 63 lowercase letters, "
                                 "digits and dashes")
            checked[agent][arm] = dict(setting)
    return checked


def _siblings(agents, arms):
    """`agents`, each followed by its eval arms. A sibling is the live agent's record with only its id, its model or
    route (the other None; the live agent's own when the arm sets a ranker alone), a description that says it is an
    eval-only arm, `metadata.eval_of` and `eval_arm`, and `metadata.retrieve_first_ranker` when the arm sets a ranker
    changed. Its prompt, tools, memory scopes, libraries, retrieve-first paths, skills and tenant are the live agent's, so
    it answers as the live agent does; the model, the route and the ranker are what an eval compares."""
    out = []
    for live in agents:
        out.append(live)
        for arm, setting in arms.get(live.agent_id, {}).items():
            if "ranker" in setting and not live.metadata.get("retrieve_first"):
                raise ValueError(f"{live.agent_id} arm {arm!r}: a ranker is for an agent that retrieves first "
                                 "(retrieve_first)")
            own = deepcopy(live)                 # nothing is shared with the live record
            moved = bool({"model", "route"} & set(setting))
            changed = [kind for kind in ("model", "route", "ranker") if kind in setting]
            out.append(replace(
                own, agent_id=f"{live.agent_id}-eval-{arm}", model=setting.get("model") if moved else live.model,
                route=setting.get("route") if moved else live.route,
                description=f"Eval-only arm {arm} of {live.agent_id}: its record with a different {' and '.join(changed)}, "
                            "for the evals and never for people.",
                metadata={**own.metadata, EVAL_OF: live.agent_id, EVAL_ARM: arm,
                          **({RANKER: setting["ranker"]} if "ranker" in setting else {})}))
    return out


def _tenants(agent):
    """The tenants a record is bound to: `metadata.memory_tenants`, or its one `memory_tenant`."""
    return list(agent.metadata.get(TENANTS) or [agent.metadata["memory_tenant"]])


def _shared(candidates):
    """One record per agent id, in the order the agents came. A profile group deployed to several tenants (a lab and a
    production tenant, say) is one record bound to each of them (`memory_tenants`); its memory stays each tenant's own,
    since every memory scope's namespace starts with the caller's tenant. The deployments must agree on the rest."""
    merged = {}
    for candidate in candidates:
        first = merged.get(candidate.agent_id)
        if first is None:
            merged[candidate.agent_id] = candidate
            continue
        tenants = list(dict.fromkeys([*_tenants(first), candidate.metadata["memory_tenant"]]))
        if _untenanted(first) != _untenanted(candidate):
            raise ValueError(f"{candidate.agent_id} differs between tenants {', '.join(tenants)}: an agent id has one "
                             "record per registry, so deployments that share a profile group need the same models, "
                             "routes and tools")
        merged[candidate.agent_id] = replace(first, metadata={**first.metadata, TENANTS: tenants})
    return list(merged.values())


def _untenanted(agent):
    value = agent.as_record()
    for key in ("memory_tenant", TENANTS):
        value["metadata"].pop(key, None)
    return value


def _content(agent):
    value = agent.as_record()
    for key in ("version", "created_by"):
        value.pop(key)
    value["metadata"].pop(PROFILE_DIGEST, None)
    return value


def _content_digest(agent):
    return _digest(json.dumps(_content(agent), sort_keys=True, separators=(",", ":")))


def record_hash(agent):
    """The hash an agent and its eval arms share (`metadata.eval_record_hash`): the SHA-256 of the agent's record as
    sorted-key JSON, with the fields an arm changes or the installer keeps taken out: `agent_id`, `model`, `route` and
    `description`; `version` and `created_by`; and the metadata keys `retrieve_first_ranker`, `eval_of`, `eval_arm`,
    `eval_record_hash` and `profile_content_sha256`. A live agent and its sibling hash alike when every other field is the
    same (prompt, tools, skills, memory scopes, libraries, retrieve-first paths, tenants, members), so a runner that
    compares the two hashes, or recomputes one from the stored record, knows an arm differs from the live agent only in
    its model, route and ranker."""
    value = _content(agent)
    for key in ("agent_id", "model", "route", "description"):
        value.pop(key)
    for key in (RANKER, EVAL_OF, EVAL_ARM, EVAL_HASH):
        value["metadata"].pop(key, None)
    return _digest(json.dumps(value, sort_keys=True, separators=(",", ":")))


def _saved_digests(agent):
    """The digests `agent`'s content had when saved: today's, and the one an earlier release wrote while records
    still carried the retired fields (`records.RETIRED`, each None), so a record it installed is still its own."""
    from agent_harness.agents.records import RETIRED
    before = {**_content(agent), **{name: None for name in RETIRED}}
    return {_content_digest(agent), _digest(json.dumps(before, sort_keys=True, separators=(",", ":")))}


def _legacy_general_matches(old, candidate, deployment_tools):
    historical_prompt = LEGACY_GENERAL_INSTRUCTIONS.get(old.agent_id)
    if historical_prompt is None or _digest(old.instructions) != historical_prompt:
        return False
    historical = _content(candidate)
    historical["instructions"] = old.instructions
    historical["tools"] = tuple(deployment_tools.get(old.agent_id, ()))
    if old.agent_id == "general-planner":
        historical["memory"] = ["org", "project", "team", "agent", "knowledge", "workflows"]
        historical["skill_sources"] = [library_source("shared")]
        historical["members"] = ["general-lightning-1@1", "general-lightning-2@1", "general-omni@1",
                                  "general-qwen@1"]
        historical["middleware"] = {"rubric": {"rubric": LEGACY_GENERAL_PLANNER_RUBRIC, "max_iterations": 3}}
    return _digest(json.dumps(historical, sort_keys=True, separators=(",", ":"))) == _content_digest(old)


# Beside each file the installer writes, the digest of the text it wrote: the file is still the installer's while its
# content matches, and a newer packaged text may replace it. A person's or an agent's edit changes the content and
# keeps the file theirs. A file seeded before the digest was kept is the installer's while it holds a text the
# installer shipped then (agent_profiles/seeds_before_digest.json: every earlier version of the seed files).
SEED = "seed_sha256"


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _shipped_before():
    return frozenset(json.loads(read_asset("seeds_before_digest.json"))["sha256"])


def _owned(item, shipped):
    """Whether a stored file is still the installer's own: its content is the text the installer wrote."""
    value = item.value or {}
    content = value.get("content")
    if not isinstance(content, str):
        return False
    return _digest(content) == value[SEED] if SEED in value else _digest(content) in shipped


def install_profiles(store, deployments, *, cards=None, routes=None, update=False, adopt=(), by="profile-bootstrap"):
    """Seed files and register records. Validate the whole plan before the first write.

    `deployments`: [{"tenant": "estate", "profiles": ["estate", "marketing"],
                     "model": "<served-card>", "tools": {"<agent>": ["mcp.server.tool"]}}].
    A deployment's `models` ({"<agent>": "<served-card>"}) gives agents their own models, and its `routes`
    ({"<agent>": "<route>"}) gives agents a route in place of one (an agent named in both is refused). With `cards`,
    each model must be a served card; an agent on a route has none, and with `routes` (`agents.routing.Routes`) each
    route must be one the deployment has, with a model served for it: the frontier model, for a route that has no other.
    A deployment's `rankers` ({"<agent>": "<ranker>"}) sets which ranker orders what an agent that retrieves first
    retrieves (`metadata.retrieve_first_ranker`; cosine order when unset).
    A deployment's `arms` ({"<agent>": {"<arm>": {"model": "<served-card>"} or {"route": "<route>"}, optionally with
    "ranker": "<ranker>"}}; a ranker alone keeps the agent's model or route) installs each named agent as it is and also an
    eval-only sibling per arm, `<agent>-eval-<arm>`, with the agent's own record but for that model, route or ranker
    (`_siblings`). The agent and its siblings carry one `metadata.eval_record_hash` (`record_hash`), which an eval refuses
    to run an arm without; the siblings' models and routes are checked as the agents' are, and a group deployed to several
    tenants sets the same arms in each.
    Records matching their saved installer digest are refreshed automatically; edits and unrecognized legacy records
    are reported as drift and left intact. `update=True` only refreshes installer-owned seeds. `adopt` names drifted
    records an operator reviewed: the installer takes them over (the profile replaces them, as a new version, and
    they keep their digest from then on); a name with no drifted record is ignored.
    """
    if not isinstance(deployments, list) or not deployments:
        raise ValueError("deployments is a non-empty list")
    candidates, deployment_tools = [], {}
    audiences = {}
    for config in deployments:
        if not isinstance(config, dict) or set(config) - {"tenant", "profiles", "model", "models", "routes", "rankers",
                                                           "tools", "arms"}:
            raise ValueError("a deployment sets tenant, profiles, and optionally model, models, routes, rankers, tools "
                             "and arms")
        candidates += definitions(config.get("profiles"), tenant=config.get("tenant"),
                                  model=config.get("model", DEFAULT_MODEL), tools=config.get("tools"),
                                  models=config.get("models"), routes=config.get("routes"),
                                  rankers=config.get("rankers"), arms=config.get("arms"))
        deployment_tools.update(config.get("tools") or {})
        for group in config["profiles"]:
            boundary = group if group in {"family", "resume", "quantlay", "axis-learning"} else "business"
            previous = audiences.setdefault(config["tenant"], boundary)
            if previous != boundary:
                raise ValueError("business, family, résumé visitors, Quantlay readers and Axis Learning's households "
                                 "need separate tenants")
    candidates = _shared(candidates)
    live_tenants = {a.agent_id: _tenants(a) for a in candidates}
    for arm in (a for a in candidates if EVAL_OF in a.metadata):
        if _tenants(arm) != live_tenants[arm.metadata[EVAL_OF]]:
            raise ValueError(f"{arm.agent_id} is an arm of {arm.metadata[EVAL_OF]}, which serves tenants "
                             f"{', '.join(live_tenants[arm.metadata[EVAL_OF]])}: every deployment of a profile group "
                             "sets the same arms")
    armed = {a.metadata[EVAL_OF] for a in candidates if EVAL_OF in a.metadata}
    if cards is not None:
        unknown = {a.model for a in candidates if a.route is None} - set(cards)
        if unknown:
            raise ValueError(f"profile models have no served cards: {sorted(unknown)}")
    if routes is not None:
        for candidate in (a for a in candidates if a.route is not None):
            try:
                found = routes.route_for(candidate)
                if cards is not None:
                    routes.home(found, cards)
            except LookupError as error:
                raise ValueError(f"profile routes are not served: {error}") from error
    registry = AgentRegistry(store)

    def plan(candidate, pinned):
        """`candidate` as this pass saves it, its members pinned to the versions they get: (candidate, changed, owned,
        backfill, version, drift entry or None, adopted)."""
        candidate = replace(candidate, members=tuple(pinned[ref.split("@")[0]] for ref in candidate.members))
        if candidate.agent_id in armed or EVAL_OF in candidate.metadata:   # the agent and its arms share one hash
            candidate = replace(candidate, metadata={**candidate.metadata, EVAL_HASH: record_hash(candidate)})
        try:
            old = registry.get(candidate.agent_id)
        except LookupError:
            old = None
        expected_digest = _content_digest(candidate)
        drifted, took_over = None, False
        if old is None:
            owned, backfill = True, False
        else:
            actual_digest = _content_digest(old)
            saved_digest = old.metadata.get(PROFILE_DIGEST)
            owned = saved_digest in _saved_digests(old) if saved_digest else (
                actual_digest == expected_digest or _legacy_general_matches(
                    old, candidate, deployment_tools))
            if not owned and old.agent_id in adopt:
                owned, took_over = True, True  # reviewed: taken over, whatever it holds
            backfill = owned and not saved_digest
            changed = actual_digest != expected_digest
            if not owned:
                drifted = {"agent_id": old.agent_id, "actual_digest": actual_digest,
                           "expected_digest": expected_digest}
            elif changed and max(registry.versions(old.agent_id)) != old.version:
                owned, took_over = False, False  # it serves an older version than its newest: someone pinned it back
                drifted = {"agent_id": old.agent_id, "actual_digest": actual_digest,
                           "expected_digest": expected_digest}
        changed = old is None or _content_digest(old) != expected_digest
        if old is not None and not owned:
            version = old.version
        else:
            version = (old.version + int(changed or backfill)) if old else 1
        return candidate, changed, owned, backfill, version, drifted, took_over

    # Agents can name each other as members (front ⇄ lead), so an agent can come before a member whose version this
    # pass settles. Each agent is planned on its own first, its members at the versions they serve now; then the
    # links are pinned to the versions the members get, again until no pin moves. An agent keeps its version or takes
    # the next, so this settles; in a list with no loop, the second pass only confirms the first.
    pinned = {}
    for candidate in candidates:
        try:
            pinned[candidate.agent_id] = registry.get(candidate.agent_id).ref
        except LookupError:
            pinned[candidate.agent_id] = f"{candidate.agent_id}@1"
    for _ in range(len(candidates) + 1):
        before, steps = dict(pinned), []
        for candidate in candidates:
            steps.append(plan(candidate, pinned))
            pinned[candidate.agent_id] = f"{candidate.agent_id}@{steps[-1][4]}"
        if pinned == before:
            break
    else:
        raise ValueError("the agents' member versions don't settle")
    planned = [step[:4] for step in steps]
    drift = [step[5] for step in steps if step[5]]
    adopted = [step[0].agent_id for step in steps if step[6]]
    # Reads for every seed happen before any mutation. Seeds are trusted, compact input,
    # while contexts/campaigns are accessed on demand rather than all injected in the prompt.
    seeds = {}
    specs = catalog()
    for candidate, _, _, _ in planned:
        group = candidate.metadata["profile_group"]
        bundle = specs[group]
        for tenant in _tenants(candidate):  # a record bound to several tenants seeds each one's memory
            project = (tenant, "project", group)
            seeds[project, "/AGENTS.md"] = read_asset(f"memory/{group}.md")
            seeds[project, "/context.md"] = read_asset(f"contexts/{group}.md")
            if bundle.get("campaign"):
                seeds[project, "/launch-campaign.md"] = read_asset(f"campaigns/{group}.md")
            if "org" in candidate.memory:
                seeds[(tenant, "org", "policies"), "/AGENTS.md"] = read_asset("organization.md")
            if "team" in candidate.memory:
                namespace = (tenant, "team", candidate.metadata["memory_team"])
                seeds[namespace, "/AGENTS.md"] = read_asset(f"memory/{group}-team.md")
            if "agent" in candidate.memory:
                seeds[(tenant, "agent", candidate.agent_id), "/AGENTS.md"] = read_asset("agent-memory.md")
    missing, refresh, kept, stale = [], [], [], []
    shipped = _shipped_before()
    for (ns, key), text in seeds.items():
        item = store.get(ns, key)
        if item is None:
            missing.append((ns, key, text))
        elif (item.value or {}).get("content") != text:
            target = refresh if update and _owned(item, shipped) else kept if update else stale
            target.append((ns, key, text))
    unchanged, expected_digests, saving = [], {}, []
    for candidate, changed, owned, backfill in planned:
        expected_digests[candidate.agent_id] = _content_digest(candidate)
        if owned and (changed or backfill):
            saving.append(replace(candidate, metadata={**candidate.metadata,
                                                       PROFILE_DIGEST: _content_digest(candidate)}))
        else:
            unchanged.append(candidate.agent_id)
    installed = {saved.agent_id: saved.ref for saved in registry.save_all(saving, by=by)}
    for ns, key, text in [*missing, *refresh]:
        store.put(ns, key, {"content": text, "encoding": "utf-8", SEED: _digest(text)})

    def named(entries):
        return [{"namespace": list(ns), "key": key} for ns, key, _ in entries]

    return {"installed": installed, "unchanged": unchanged, "expected_digests": expected_digests,
            "drift": drift, "adopted": adopted, "seeded": named(missing), "refreshed": named(refresh),
            "kept": named(kept), "stale": named(stale)}


def install_from_env(store, env, *, cards=None):
    """Optional source bootstrap. With no environment setting, existing serving is unchanged.
    `HARNESS_PROFILE_ADOPT`: a JSON list of drifted records an operator reviewed, for the installer to take over."""
    raw = env.get("HARNESS_AGENT_PROFILES")
    if not raw:
        return {"installed": {}, "unchanged": [], "expected_digests": {}, "drift": [], "adopted": [], "seeded": []}
    adopt = json.loads(env.get("HARNESS_PROFILE_ADOPT") or "[]")
    if not isinstance(adopt, list) or not all(isinstance(name, str) for name in adopt):
        raise ValueError("HARNESS_PROFILE_ADOPT is a JSON list of agent ids")
    from agent_harness.agents.routing import Routes
    return install_profiles(store, json.loads(raw), cards=cards, routes=Routes.from_env(env),
                            update=env.get("HARNESS_PROFILE_UPDATE") == "1", adopt=frozenset(adopt))


def catalog_table():
    """The shipped profiles as a Markdown table: group, agent, kind, members, memory scopes, skill libraries and what
    each does (docs/AGENT_REGISTRY.md). The deployment adds each one's tenant, model and tools."""
    rows = ["| Group | Agent | Kind | Members | Memory | Skill libraries | What it does |",
            "|---|---|---|---|---|---|---|"]
    for group, bundle in catalog().items():
        for spec in bundle["agents"]:
            memory = [*spec["memory"], *(("user-skills",) if bundle.get("author_skills") else ())]
            rows.append(f"| `{group}` | `{spec['agent_id']}` | {'team' if spec.get('members') else 'deep-agent'} | "
                        f"{', '.join(spec.get('members', ())) or '-'} | {', '.join(memory)} | "
                        f"{', '.join(spec['libraries']) or '-'} | {spec['description']} |")
    return "\n".join(rows)


if __name__ == "__main__":
    import sys
    if "--markdown" in sys.argv[1:]:
        print(catalog_table())
    else:
        print(json.dumps({group: [a["agent_id"] for a in spec["agents"]]
                          for group, spec in catalog().items()}, indent=2))
