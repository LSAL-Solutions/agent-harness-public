#!/usr/bin/env python3
"""Import the harness's context pieces into a self-hosted Langfuse's Prompt Management (v4), as code: each agent's composed
instructions, and every piece an agent's context is made of, each versioned on its own. Idempotent, never deletes, and writes
only prompts it made (their config says `managed_by`).

    python scripts/langfuse_prompts.py --dry-run                     # the plan: what would be created, relabelled or left
    python scripts/langfuse_prompts.py                               # import
    python scripts/langfuse_prompts.py --only 'agents/*' --only persona

What becomes a prompt (names use Langfuse's `/` folders; the pieces are the levels of `docs/AGENT_MEMORY_AND_SKILLS.md`):

    agents/<agent id>        chat prompt, one system message: the agent's `instructions`, as `agents.profiles.definitions`
                             composes them (the persona, then the role prompt) and the builder passes them as the `system_prompt`.
                             `config`: model or route, tools, members, memory scopes, libraries, retrieve_first and its ranker,
                             skill sources, middleware, tenants, profile group, audience, the eval arms (`<agent>-eval-<arm>`
                             share the live agent's instructions and are no prompts of their own), and the pieces it reads, each
                             with its hash and where it is mounted
    persona                  agent_profiles/persona.md            organization    organization.md (`/policies/AGENTS.md`)
    agent-memory             agent-memory.md                      prompts/<agent> the role prompt, prompts/<agent>.md
    contexts/<group>         contexts/<group>.md                  memory/<group>[-team]   the project's and the team's AGENTS.md
    campaigns/<group>        campaigns/<group>.md                 skills/<path of the skill's directory>   its SKILL.md, with
                             its frontmatter name and description in config (a skill's scripts and references are not prompts)

Each prompt's `config` has `content_sha256` (the hash of its type, text, tags and config, without `harness_commit`) and
`harness_commit` (the commit its version was made from). A new version is made only when that hash differs from the latest
version's. Labels: `latest` (Langfuse's), `harness-<short sha>` on the version current at each commit imported, and `production`
on the version the deployed agent server runs. The server says its revision (`/info`, `host.revision_id`); when the checkout is
another commit, that revision's own tree is composed (`git archive` into a temporary directory, the inventory taken there):
its versions get `production`, and the checkout's become `latest`. Tags: `kind:<kind>`, `group:<profile group>` (`group:all` for
what every group shares), and `library:<library>` on a skill.

Which agents exist, with which model, route and tools, is the deployment's: `--deployments FILE` or `HARNESS_AGENT_PROFILES`
(the JSON the profiles Job installs: `[{"tenant", "profiles", "model", "models", "routes", "tools", "rankers", "arms"}]`), run
through the same `definitions` the installer uses. With neither, every shipped group on one tenant, with the catalog's defaults.

Where it goes: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (else `LANGFUSE_HOST`), the keys of one
project; they are never printed. `--dry-run` reads (with the keys) and writes nothing.

The endpoints, each checked against the generated client in the installed langfuse SDK (5.3.0, `langfuse/api/`):

    GET   api/public/v2/prompts                             prompts/raw_client.py         `list`: page, limit; names with versions and labels
    GET   api/public/v2/prompts/{name}?label=|version=      prompts/raw_client.py         `get`: the `/` of a name is URL-encoded (%2F); 404 when absent
    POST  api/public/v2/prompts                             prompts/raw_client.py         `create` a version: CreateChatPromptRequest or
                                                            CreateTextPromptRequest (name, type, prompt, config, labels, tags, commitMessage)
    PATCH api/public/v2/prompts/{name}/versions/{version}   prompt_version/raw_client.py  `update` labels: newLabels, removeLabels

Seen on Langfuse 4.94 (2026-12-08): a label is unique across a prompt's versions, so creating a version with a label, or adding
one with PATCH, moves it from where it was; `tags` belong to the prompt, and the latest create sets them; and the server keeps
a version for every create, equal text or not, so "unchanged" is decided here, by the hash.
"""

import argparse
import fnmatch
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import httpx
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import langfuse_push  # noqa: E402   (its Langfuse client: basic auth, retries, and a SystemExit for refused keys)

MANAGED_BY = "agent-harness/scripts/langfuse_prompts.py"
VOLATILE = ("content_sha256", "harness_commit")      # in a version's config, left out of its hash
LATEST, PRODUCTION = "latest", "production"
DEFAULT_TENANT = "agent-harness"                      # the tenant of the default deployment: the catalog on its own
DEPLOYMENT_KEYS = ("model", "models", "routes", "tools", "rankers", "arms")
VENDORED = ("nvidia",)       # a library vendored whole from NVIDIA/skills (~400 skills, a git submodule): no profile loads it
CONTENT = "src/agent_harness"     # what the pieces are made from; a change here that is not committed makes a label untrue
# Where the installer seeds each file an agent reads (`agents.profiles.install_profiles`): its namespace in the store, and
# where the agent sees it.
SEEDS = {
    "memory": ("(tenant, \"project\", <group>) /AGENTS.md", "/memories/project/AGENTS.md"),
    "contexts": ("(tenant, \"project\", <group>) /context.md", "/memories/project/context.md"),
    "campaigns": ("(tenant, \"project\", <group>) /launch-campaign.md", "/memories/project/launch-campaign.md"),
    "team": ("(tenant, \"team\", <memory_team>) /AGENTS.md", "/memories/team/AGENTS.md"),
    "organization": ("(tenant, \"org\", \"policies\") /AGENTS.md", "/policies/AGENTS.md"),
    "agent-memory": ("(tenant, \"agent\", <agent id>) /AGENTS.md", "/memories/agent/AGENTS.md"),
}
FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.DOTALL)


class Rejected(Exception):
    """A request Langfuse refused."""


class Foreign(Rejected):
    """A prompt of the same name that this script did not make."""


# ---- the pieces: everything that can be known without the server ----

def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(piece):
    """The hash a version is compared by: its type, text, tags and config, without the fields that only say where it came from."""
    config = {k: v for k, v in piece["config"].items() if k not in VOLATILE}
    return sha256(compact({"type": piece["type"], "prompt": piece["prompt"], "config": config, "tags": sorted(piece["tags"])}))


def frontmatter(text):
    """A SKILL.md's YAML frontmatter as a mapping; empty when it has none that parses."""
    found = FRONTMATTER.match(text)
    try:
        meta = yaml.safe_load(found[1]) if found else None
    except yaml.YAMLError:
        return {}
    return meta if isinstance(meta, dict) else {}


def make(name, kind, prompt, config, groups, *, tags=(), chat=False, deployed=False):
    """One piece. `prompt` is the text (for a chat prompt, the one system message's text); `groups` the profile groups that use
    it (None: every group; none at all: `group:none`); `deployed` whether the deployment runs it, which is whether its version
    may be `production`."""
    groups = ["all"] if groups is None else sorted(set(groups)) or ["none"]
    return {"name": name, "type": "chat" if chat else "text",
            "prompt": [{"type": "chatmessage", "role": "system", "content": prompt}] if chat else prompt,
            "config": {"kind": kind, "managed_by": MANAGED_BY, **config},
            "tags": [f"kind:{kind}", *(f"group:{g}" for g in groups), *tags], "production": bool(deployed)}


def read_deployments(path=None, env=None):
    """The deployment's profile list: `path` (a JSON file), else `HARNESS_AGENT_PROFILES`, else None (the catalog's defaults)."""
    env = os.environ if env is None else env
    raw = Path(path).read_text(encoding="utf-8") if path else env.get("HARNESS_AGENT_PROFILES")
    if not raw:
        return None
    found = json.loads(raw)
    if not isinstance(found, list) or not found or not all(isinstance(d, dict) and d.get("profiles") and d.get("tenant")
                                                           for d in found):
        raise SystemExit("deployments are a JSON list of {tenant, profiles, ...}, as HARNESS_AGENT_PROFILES is")
    return found


def library_users(catalog):
    """`{skill library or capability skill: the profile groups that load it}`, from the catalog: a profile's libraries, the
    authoring library with its `user-skills` scope, and the `knowledge` and `tensors` skills their capabilities bring."""
    users = {}
    for group, bundle in catalog.items():
        for spec in bundle["agents"]:
            named = [*spec["libraries"], *(["authoring"] if bundle.get("author_skills") else [])]
            named += ["knowledge"] if {"knowledge", "library", "libraries"} & set(spec["memory"]) else []
            named += ["tensors"] if "tensors" in spec["memory"] else []
            for name in named:
                users.setdefault(name, set()).add(group)
    return users


def inventory(deployments=None):
    """Every piece the importable `agent_harness` holds: `{name: piece}`. The agents are the deployment's own records
    (`agents.profiles.definitions` for each deployment, merged as the installer merges them), so what a prompt holds is what
    `AgentBuilder` passes as the agent's `system_prompt`."""
    from agent_harness.agents import profiles
    from agent_harness.backend.skills import SKILLS_DIR
    catalog = profiles.catalog()
    deployments = deployments or [{"tenant": DEFAULT_TENANT, "profiles": list(catalog)}]
    records = []
    for d in deployments:
        records += profiles.definitions(d["profiles"], tenant=d["tenant"], **{k: d[k] for k in DEPLOYMENT_KEYS if k in d})
    records = profiles._shared(records)
    live = [a for a in records if "eval_of" not in a.metadata]
    arms = {}
    for a in records:
        if "eval_of" in a.metadata:
            arms.setdefault(a.metadata["eval_of"], []).append(
                {k: v for k, v in {"agent_id": a.agent_id, "arm": a.metadata["eval_arm"], "model": a.model, "route": a.route,
                                   "ranker": a.metadata.get("retrieve_first_ranker")}.items() if v})
    deployed = {a.metadata["profile_group"] for a in live}
    group_of = {spec["agent_id"]: group for group, bundle in catalog.items() for spec in bundle["agents"]}
    assets = Path(str(profiles.ROOT))
    pieces = {}

    def add(piece):
        assert piece["name"] not in pieces, piece["name"]
        pieces[piece["name"]] = piece

    def seeded(name, path, kind, seed, group=None):
        namespace, mount = SEEDS[seed]
        add(make(name, kind, profiles.read_asset(path), {"path": f"agent_profiles/{path}", "namespace": namespace, "mount": mount,
                                                         **({"profile_group": group} if group else {})},
                 [group] if group else None, deployed=group in deployed if group else bool(deployed)))

    add(make("persona", "persona", profiles.read_asset("persona.md"),
             {"path": "agent_profiles/persona.md", "used": "the first part of every agent's instructions"}, None,
             deployed=bool(deployed)))
    seeded("organization", "organization.md", "memory", "organization")
    seeded("agent-memory", "agent-memory.md", "memory", "agent-memory")
    for path in sorted(assets.joinpath("prompts").glob("*.md")):
        agent, group = path.stem, group_of.get(path.stem)
        add(make(f"prompts/{agent}", "prompt", profiles.read_asset(f"prompts/{path.name}"),
                 {"path": f"agent_profiles/prompts/{path.name}", "agent_id": agent,
                  **({"profile_group": group} if group else {}), "used": "the second part of the agent's instructions"},
                 [group] if group else [], deployed=group in deployed))
    for folder, kind in (("contexts", "context"), ("memory", "memory"), ("campaigns", "campaign")):
        for path in sorted(assets.joinpath(folder).glob("*.md")):
            team = folder == "memory" and path.stem.endswith("-team") and path.stem[:-5] in catalog
            group = path.stem[:-5] if team else path.stem
            group = group if group in catalog else None
            seeded(f"{folder}/{path.stem}", f"{folder}/{path.name}", kind, "team" if team else folder, group)
    users = library_users(catalog)
    skills = Path(SKILLS_DIR)
    for path in sorted(skills.rglob("SKILL.md")):
        where = path.parent.relative_to(skills)
        if where.parts[0] in VENDORED or "__pycache__" in where.parts:
            continue
        body = path.read_text(encoding="utf-8")
        meta = frontmatter(body)
        library = where.parts[0] if len(where.parts) > 1 else None
        groups = users.get(where.parts[0], set())
        config = {"path": f"skills/{where.as_posix()}/SKILL.md", "library": library, "skill": str(meta.get("name") or where.name),
                  "description": str(meta.get("description") or ""),
                  "license": str(meta["license"]) if meta.get("license") else None}
        add(make(f"skills/{where.as_posix()}", "skill", body, {k: v for k, v in config.items() if v is not None}, groups,
                 tags=[f"library:{library}"] if library else [], deployed=bool(groups & deployed)))
    for agent in live:
        group = agent.metadata["profile_group"]
        scopes = set(agent.memory)
        read = [("persona", "instructions"), (f"prompts/{agent.agent_id}", "instructions")]
        if "project" in scopes:
            read += [(f"memory/{group}", "memory"), (f"contexts/{group}", "memory")]
            read += [(f"campaigns/{group}", "memory")] if f"campaigns/{group}" in pieces else []
        read += [("organization", "memory")] if "org" in scopes else []
        read += [(f"memory/{group}-team", "memory")] if "team" in scopes and f"memory/{group}-team" in pieces else []
        read += [("agent-memory", "memory")] if "agent" in scopes else []
        read = [(n, role) for n, role in read if n in pieces]
        record_hash = getattr(profiles, "record_hash", None)
        ranked = agent.metadata.get("retrieve_first")
        config = {
            "agent_id": agent.agent_id, "agent_kind": agent.kind, "description": agent.description, "profile_group": group,
            "audience": agent.metadata.get("audience"),
            "tenants": list(agent.metadata.get("memory_tenants") or [agent.metadata["memory_tenant"]]),
            "model": agent.model, "route": agent.route, "tools": list(agent.tools), "members": list(agent.members),
            "memory": list(agent.memory), "libraries": list(agent.metadata.get("libraries", ())),
            "retrieve_first": list(ranked or ()), "retrieve_first_ranker": (agent.metadata.get("retrieve_first_ranker") or "cosine")
            if ranked else None,
            "skill_sources": list(agent.skill_sources), "middleware": dict(agent.middleware), "eval_arms": arms.get(agent.agent_id),
            "eval_record_hash": record_hash(agent) if record_hash and agent.agent_id in arms and not agent.members else None,
            "components": [{"name": n, "role": role, "sha256": sha256(pieces[n]["prompt"]),
                            **({"mount": pieces[n]["config"]["mount"]} if "mount" in pieces[n]["config"] else {})}
                           for n, role in read]}
        add(make(f"agents/{agent.agent_id}", "agent", agent.instructions, {k: v for k, v in config.items() if v is not None},
                 [group], chat=True, deployed=True))
    return pieces


# ---- the revision a piece is imported from ----

def git(*args, repo=ROOT):
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    if run.returncode:
        raise SystemExit(f"git {' '.join(args)}: {run.stderr.strip() or run.returncode}")
    return run.stdout.strip()


def checkout(repo=ROOT):
    """`(commit, dirty)`: HEAD, and whether the content the pieces are made from has uncommitted or untracked files."""
    return git("rev-parse", "HEAD", repo=repo), bool(git("status", "--porcelain", "--", CONTENT, repo=repo))


def pinned(revision, repo=ROOT):
    """`{path: commit}` of the submodules `revision` pins under `src/agent_harness` (the vendored skill libraries)."""
    found = {}
    for line in git("ls-tree", "-r", revision, "--", CONTENT, repo=repo).splitlines():
        meta, _, path = line.partition("\t")
        mode, _, commit = meta.split()
        if mode == "160000":
            found[path] = commit
    return found


def extract(archive, into):
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(into, filter="data")


def tree_at(revision, into, repo=ROOT):
    """`src/agent_harness` as `revision` has it, in `into`: out of `git archive`, which leaves out submodules, so each one the
    revision pins is read from the checkout's own submodule repository at that commit (a vendored library no profile loads is
    not), and is left out when the checkout does not have it."""
    archive = subprocess.run(["git", "-C", str(repo), "archive", revision, CONTENT], capture_output=True, timeout=120)
    if archive.returncode:
        raise SystemExit(f"git archive {revision}: {archive.stderr.decode(errors='replace').strip()}")
    extract(archive.stdout, into)
    for path, commit in pinned(revision, repo).items():
        if Path(path).name in VENDORED:
            continue
        module = subprocess.run(["git", "-C", str(Path(repo, path)), "archive", commit], capture_output=True, timeout=120)
        if module.returncode == 0:
            extract(module.stdout, Path(into, path))


def inventory_at(revision, deployments, repo=ROOT):
    """The inventory of another revision: its tree (`tree_at`) in a temporary directory, and the inventory taken by a child
    process that has that tree first on PYTHONPATH, so it is that revision's own `definitions`, prompts and skills that
    compose it. The result is read back as JSON."""
    with tempfile.TemporaryDirectory(prefix="langfuse-prompts-") as tree:
        tree_at(revision, tree, repo)
        asked = Path(tree, "deployments.json")
        asked.write_text(json.dumps(deployments or []), encoding="utf-8")
        run = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--inventory", "--deployments", str(asked)],
                             capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": str(Path(tree, "src"))})
    if run.returncode:
        raise SystemExit(f"the inventory of {revision} failed: {run.stderr.strip()[-600:]}")
    return json.loads(run.stdout)


def served_revision(server, client=None):
    """The harness commit the agent server runs (`/info`, `host.revision_id`), or None when it can't be read."""
    try:
        info = (client or httpx).get(f"{server.rstrip('/')}/info", timeout=15).json()
        return (info.get("host") or {}).get("revision_id") or None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


def label_of(commit, dirty=False):
    return f"harness-{commit[:7]}" + ("-dirty" if dirty else "")


def states_for(current, head, deployed=None, running=None, dirty=False):
    """`{name: [state]}`, in the order to apply them: what each prompt must hold. `current` are the pieces of the checkout at
    `head`; `deployed` those of the revision `running`, which the server runs (None when unknown, and then nothing is
    `production`). A state is one version's content and the labels it carries; the same content from both revisions is one
    state, `production` and both `harness-` labels together. The last state of a name that is in the checkout is the checkout's:
    the version that must be the latest."""
    plan = {}
    for name in sorted(set(current) | set(deployed or {})):
        found = []
        for commit, piece, live, uncommitted in ((running, (deployed or {}).get(name), True, False),
                                                 (head, current.get(name), False, dirty)):
            if piece is None:
                continue
            piece = {**piece, "config": {**piece["config"], "harness_commit": commit}}
            piece["config"]["content_sha256"] = fingerprint(piece)
            state = next((s for s in found if s["piece"]["config"]["content_sha256"] == piece["config"]["content_sha256"]), None)
            if state is None:
                state = {"piece": piece, "labels": []}
                found.append(state)
            elif commit == running:
                uncommitted = False         # the same content as the committed tree the server runs: that commit's label is true
            label = label_of(commit, uncommitted)
            state["labels"] += [] if label in state["labels"] else [label]
            if live and piece["production"] and PRODUCTION not in state["labels"]:
                state["labels"].insert(0, PRODUCTION)
        plan[name] = found
    return plan


# ---- the server ----

class Prompts:
    """The few Prompt Management calls the import makes, over `langfuse_push.Langfuse`."""

    def __init__(self, lf):
        self.lf = lf

    @staticmethod
    def path(name, tail=""):
        return f"/api/public/v2/prompts/{quote(name, safe='')}{tail}"      # a name's `/` must be %2F, or the route is not found

    @staticmethod
    def settle(response, what):
        if response.status_code >= 400:
            raise Rejected(f"{what}: {response.status_code} {response.text[:200]}")
        try:
            return response.json()
        except ValueError:
            raise Rejected(f"{what}: not JSON: {response.text[:200]}") from None

    def known(self):
        """`{name: {versions, labels, tags, type, ...}}` of every prompt in the project (`GET api/public/v2/prompts`, paged)."""
        found, page = {}, 1
        while True:
            body = self.settle(self.lf.call("GET", "/api/public/v2/prompts", params={"page": page, "limit": 100}), "listing prompts")
            found.update({m["name"]: m for m in body.get("data") or []})
            if page >= (body.get("meta") or {}).get("totalPages", 0):
                return found
            page += 1

    def get(self, name, **query):
        """One version, by `label` or `version`; None when there is none."""
        response = self.lf.call("GET", self.path(name), params=query)
        return None if response.status_code == 404 else self.settle(response, f"reading {name} {query}")

    def create(self, body):
        return self.settle(self.lf.call("POST", "/api/public/v2/prompts", json=body), f"creating a version of {body['name']}")

    def relabel(self, name, version, labels):
        return self.settle(self.lf.call("PATCH", self.path(name, f"/versions/{version}"), json={"newLabels": labels}),
                           f"labelling {name} v{version}")

    def locate(self, name, meta, wanted, skip):
        """The version of `name` whose hash is `wanted`: the one labelled production, then the others newest first (25 at most)."""
        tried = {skip["version"]} if skip else set()
        for query in ({"label": PRODUCTION}, *({"version": v} for v in sorted((meta or {}).get("versions", ()), reverse=True)[:25])):
            if query.get("version") in tried:
                continue
            found = self.get(name, **query)
            if found is None or found["version"] in tried:
                continue
            tried.add(found["version"])
            if (found.get("config") or {}).get("content_sha256") == wanted:
                return found
        return None


def sync(prompts, name, states, meta, *, write=True):
    """Bring one prompt to its states. The checkout's state must be carried by the latest version: when the latest holds other
    content a new version is made, equal to an older one or not. An earlier state (the deployed revision's) may be any version
    that holds its content, and is made when none does. Labels are added, never taken off but by moving them. Returns
    `{"created": [versions], "labelled": {version: [labels]}}`; with `write=False` nothing is sent and the versions are the
    ones that would be made."""
    done = {"created": [], "labelled": {}}
    latest = prompts.get(name, label=LATEST) if meta else None
    if meta and latest is None:
        raise Rejected(f"{name} is listed but has no latest version")
    if latest and (latest.get("config") or {}).get("managed_by") != MANAGED_BY:
        raise Foreign(f"{name} is not this script's (its config does not say managed_by): left alone")
    for i, state in enumerate(states):
        piece, labels = state["piece"], state["labels"]
        wanted = piece["config"]["content_sha256"]
        found = latest if latest and (latest.get("config") or {}).get("content_sha256") == wanted else None
        if found is None and meta and i < len(states) - 1:
            found = prompts.locate(name, meta, wanted, latest)
        if found is None:
            body = {"name": name, "type": piece["type"], "prompt": piece["prompt"], "config": piece["config"], "labels": labels,
                    "tags": piece["tags"], "commitMessage": f"agent-harness {piece['config']['harness_commit'][:7]}"}
            found = (prompts.create(body) if write else
                     {"version": (latest or {}).get("version", 0) + 1, "labels": [LATEST, *labels], "config": piece["config"]})
            done["created"].append(found["version"])
            latest = found
            continue
        missing = [label for label in labels if label not in found.get("labels", ())]
        if missing:
            moved = (prompts.relabel(name, found["version"], missing) if write else
                     {**found, "labels": [*found.get("labels", ()), *missing]})
            done["labelled"][found["version"]] = missing
            if latest and moved["version"] == latest["version"]:
                latest = moved
    return done


def outcome(done, meta):
    """The word for what a sync did: created (a first version), updated (a new one), labelled, or unchanged."""
    if done["created"]:
        return "updated" if meta else "created"
    return "labelled" if done["labelled"] else "unchanged"


# ---- the command ----

def settings(env):
    """`(public key, secret key, base URL)` from the environment, or None when any is missing."""
    found = (env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY"), env.get("LANGFUSE_BASE_URL") or env.get("LANGFUSE_HOST"))
    return found if all(found) else None


def run(args, *, env=None, client=None, say=print, repo=ROOT):
    """The import `args` ask for; returns the exit code (1 when a prompt was refused or failed)."""
    env = os.environ if env is None else env
    deployments = read_deployments(args.deployments, env)
    head, dirty = checkout(repo)
    if dirty and not args.allow_dirty:
        raise SystemExit(f"{CONTENT} has uncommitted changes: commit them (a label names a commit), or pass --allow-dirty")
    current = inventory(deployments)
    if deployments is None:
        say(f"no deployment (--deployments, HARNESS_AGENT_PROFILES): every shipped group on tenant {DEFAULT_TENANT}, the catalog's tools, "
            "the default model")
    running, deployed, source = None, None, "--deployed-revision none: no `production` label"
    wish = args.deployed_revision
    if wish == "auto":
        wish = served_revision(args.server, client) or "none"
        source = (f"what the agent server's /info says ({args.server})" if wish != "none"
                  else f"unknown, {args.server}/info could not be read: no `production` label")
    elif wish != "none":
        source = "--deployed-revision"
    if wish != "none":
        try:
            running = git("rev-parse", "--verify", f"{wish}^{{commit}}", repo=repo)
        except SystemExit:
            raise SystemExit(f"the deployed revision {wish} is not in this checkout: git fetch, or --deployed-revision none") from None
        deployed = current if running == head and not dirty else inventory_at(running, deployments, repo)
    plan = states_for(current, head, deployed, running, dirty)
    plan = {n: s for n, s in plan.items() if not args.only or any(fnmatch.fnmatchcase(n, p) for p in args.only)}
    differs = sum(1 for n in current if deployed and n in deployed and fingerprint(current[n]) != fingerprint(deployed[n]))
    say(f"checkout   {head[:7]}{' (uncommitted changes)' if dirty else ''}; {len(current)} pieces: "
        + ", ".join(f"{n} {k}" for k, n in sorted(Counter(p["config"]["kind"] for p in current.values()).items())))
    say(f"deployed   {running[:7] if running else '-'}  {source}"
        + (f"; {differs} of its pieces differ from the checkout's, {len(set(deployed) - set(current))} are not in the checkout, "
           f"{len(set(current) - set(deployed))} are new" if deployed and running != head else ""))
    loaded = {path.split("/")[2] for p in current.values() if p["config"]["kind"] == "agent"
              for path in p["config"].get("skill_sources", ())}
    empty = sorted(loaded - {p["config"]["library"] for p in current.values() if p["config"].get("library")})
    if empty:
        say(f"warning: no skills in {', '.join(empty)}, a library an agent loads (a git submodule that is not checked out?): its "
            "skills are not imported, and the agents' skill sources are the checkout's")
    keys = settings(env)
    if keys is None and not args.dry_run:
        raise SystemExit("set LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL (or LANGFUSE_HOST): the project the "
                         "prompts go to")
    prompts, known = None, {}
    if keys:
        prompts = Prompts(langfuse_push.Langfuse(keys[2], keys[0], keys[1], client=client))
        try:
            known = prompts.known()
        except (Rejected, langfuse_push.Failed) as error:
            raise SystemExit(f"cannot read the project's prompts: {error}") from None
    elif args.dry_run:
        say("no Langfuse keys: the dry run lists every prompt as new")
    results, tally = [], Counter()
    for name, states in plan.items():
        kind = states[-1]["piece"]["config"]["kind"]
        try:
            done = sync(prompts, name, states, known.get(name), write=not args.dry_run) if prompts else {
                "created": [1] * len(states), "labelled": {}}
            word = outcome(done, known.get(name))
        except (Rejected, langfuse_push.Failed) as error:
            word, done = ("refused" if isinstance(error, Foreign) else "failed"), {"error": str(error)}
        tally[kind, word] += 1
        results.append((name, word, done))
        if word != "unchanged":
            what = done.get("error") or "; ".join(
                [f"v{v} " + ("would be made" if args.dry_run else "made") for v in done["created"]] +
                [f"v{v} + {' '.join(labels)}" for v, labels in done["labelled"].items()])
            labels = [label for state in states for label in state["labels"]]
            say(f"  {word:<9} {name}  {what}" + (f"  [{' '.join(dict.fromkeys(labels))}]" if word in ("created", "updated") else ""))
    words = ("created", "updated", "labelled", "unchanged", "refused", "failed")
    say(("dry run: " if args.dry_run else "") + f"{len(results)} prompts: "
        + ", ".join(f"{n} {w}" for w in words if (n := sum(c for (_, x), c in tally.items() if x == w))))
    for kind in sorted({k for k, _ in tally}):
        say(f"  {kind:<9} " + ", ".join(f"{tally[kind, w]} {w}" for w in words if tally[kind, w]))
    return 1 if any(word in ("refused", "failed") for _, word, _ in results) else 0


def main(argv=None, *, env=None, client=None, say=print, repo=ROOT):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="read, plan and print; write nothing")
    p.add_argument("--only", action="append", metavar="PATTERN", help="only prompts whose name matches (fnmatch), as 'agents/*'")
    p.add_argument("--deployments", metavar="FILE", help="the deployment's profile list (default: HARNESS_AGENT_PROFILES)")
    p.add_argument("--deployed-revision", default="auto", metavar="REV",
                   help="the harness commit the server runs: auto (its /info), none (no production label), or a commit")
    p.add_argument("--server", default=os.environ.get("HARNESS_AGENT_SERVER", "http://agent-server.harness.internal:2026"),
                   help="the agent server whose /info says its revision")
    p.add_argument("--allow-dirty", action="store_true", help="import uncommitted content, its commit label ending -dirty")
    p.add_argument("--inventory", action="store_true", help=argparse.SUPPRESS)       # the pieces as JSON (inventory_at's child)
    args = p.parse_args(argv)
    if args.inventory:
        print(json.dumps(inventory(read_deployments(args.deployments, env))))
        return 0
    return run(args, env=env, client=client, say=say, repo=repo)


if __name__ == "__main__":
    sys.exit(main())
