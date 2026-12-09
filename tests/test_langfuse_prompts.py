"""scripts/langfuse_prompts.py against a fake Langfuse (httpx.MockTransport) that keeps prompt versions and moves labels as
Langfuse 4.94 does: what it imports, that an agent's prompt is the instructions the harness composes, the payloads and paths
it sends, that a second import writes nothing, that a changed piece is one new version, the labels (`harness-<sha>`,
`production`), the revision the server runs, the dry run, and what it refuses and what fails. No network and no Langfuse."""

import base64
import copy
import json
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

import httpx
import pytest

from agent_harness.agents import profiles
from agent_harness.backend.skills import SKILLS_DIR
from evals_support import load

lp = load("scripts/langfuse_prompts.py", "langfuse_prompts")
KEYS = {"LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-secret-value", "LANGFUSE_BASE_URL": "http://lf.test"}
HEAD, OLD, NEWER = "3d17ec8" + "0" * 33, "e284d11" + "0" * 33, "abc1234" + "0" * 33
DEPLOYMENTS = [         # the cluster's, in short: every shipped group, a quantlay-research group on two tenants, and a route and arms
    {"tenant": "estate-internal", "profiles": ["estate", "harness", "quantmodel", "quantmodel-data", "marketing", "engineering",
                                                "general", "core"],
     "models": {"lead": "nemotron-3-super"}, "tools": {"estate-ops": ["harness.events", "mcp.github.*"]}},
    {"tenant": "axis-learning-lab", "profiles": ["axis-learning"]},
    {"tenant": "quantlay-readers", "profiles": ["quantlay"], "routes": {"quantlay-desk": "haiku"}},
    {"tenant": "quantlay-research-lab", "profiles": ["quantlay-research"], "routes": {"quantlay-report-writer": "haiku"}},
    {"tenant": "quantlay-research-prod", "profiles": ["quantlay-research"], "routes": {"quantlay-report-writer": "haiku"}},
    {"tenant": "resume-visitors", "profiles": ["resume"], "routes": {"resume-ask": "haiku"}, "tools": {"resume-ask": ["harness.sandbox"]},
     "arms": {"resume-ask": {"haiku": {"route": "haiku"}, "super": {"model": "nemotron-3-super"}}}},
    {"tenant": "household-private", "profiles": ["family"], "tools": {"family-assistant": ["harness.sandbox"]}},
]


PROFILES = {"HARNESS_AGENT_PROFILES": json.dumps(DEPLOYMENTS)}


class Langfuse:
    """A fake Langfuse Prompt Management: versions by name, labels unique across a prompt's versions, `latest` moved by every
    create, tags the prompt's (the latest create sets them), and no dedupe of equal content (the real one makes a version)."""

    def __init__(self, *, running=None, refuse=(), keys=(("pk-test", "sk-secret-value"),)):
        self.keys, self.running, self.refuse = dict(keys), running, set(refuse)
        self.store, self.requests = {}, []

    def handler(self, request):
        self.requests.append(request)
        if request.url.host == "agent.test":
            return httpx.Response(200, json={"host": {"revision_id": self.running}}) if self.running else httpx.Response(500)
        user, _, secret = base64.b64decode(request.headers.get("authorization", "Basic ")[6:]).decode().partition(":")
        if self.keys.get(user) != secret:
            return httpx.Response(401, json={"message": "Invalid credentials"})
        raw, method = request.url.raw_path.decode().split("?")[0], request.method
        query = dict(request.url.params)
        if raw == "/api/public/v2/prompts" and method == "GET":
            return self.listing(int(query.get("page", 1)), int(query.get("limit", 50)))
        if raw == "/api/public/v2/prompts" and method == "POST":
            return self.create(json.loads(request.content))
        found = re.fullmatch(r"/api/public/v2/prompts/([^/]+)(?:/versions/(\d+))?", raw)
        if not found:
            return httpx.Response(404, text="<html>no route</html>")      # an unencoded `/` in the name lands here
        name = urllib.parse.unquote(found[1])
        if found[2] is None and method == "GET":
            return self.read(name, query)
        if found[2] and method == "PATCH":
            return self.relabel(name, int(found[2]), json.loads(request.content)["newLabels"])
        return httpx.Response(405)

    def listing(self, page, limit):
        names = sorted(self.store)
        data = [{"name": n, "type": self.store[n][-1]["type"], "versions": [v["version"] for v in self.store[n]],
                 "labels": sorted({label for v in self.store[n] for label in v["labels"]}), "tags": self.store[n][-1]["tags"],
                 "lastConfig": self.store[n][-1]["config"]} for n in names[(page - 1) * limit:page * limit]]
        pages = -(-len(names) // limit)
        return httpx.Response(200, json={"data": data, "meta": {"page": page, "limit": limit, "totalPages": pages,
                                                                "totalItems": len(names)}})

    def read(self, name, query):
        versions = self.store.get(name, [])
        if "version" in query:
            found = next((v for v in versions if v["version"] == int(query["version"])), None)
        else:
            label = query.get("label", "production")
            found = next((v for v in versions if label in v["labels"]), None)
        return httpx.Response(200, json=found) if found else httpx.Response(404, json={"message": f"Prompt not found: {name}"})

    def create(self, body):
        name = body["name"]
        if name in self.refuse:
            return httpx.Response(400, json={"message": "refused"})
        kind = body.get("type")
        assert kind in ("text", "chat"), body
        if kind == "chat":
            assert [m["role"] for m in body["prompt"]] == ["system"] and all(m["type"] == "chatmessage" for m in body["prompt"])
        else:
            assert isinstance(body["prompt"], str)
        versions = self.store.setdefault(name, [])
        made = {"name": name, "version": len(versions) + 1, "type": kind, "prompt": body["prompt"], "config": body["config"],
                "labels": [], "tags": body.get("tags") or [], "commitMessage": body.get("commitMessage")}
        versions.append(made)
        for v in versions:
            v["tags"] = made["tags"]
        self.assign(name, made, [*(body.get("labels") or []), "latest"])
        return httpx.Response(201, json=made)

    def relabel(self, name, version, labels):
        made = next((v for v in self.store.get(name, []) if v["version"] == version), None)
        if made is None:
            return httpx.Response(404, json={})
        self.assign(name, made, [*made["labels"], *labels])
        return httpx.Response(200, json=made)

    def assign(self, name, version, labels):
        for other in self.store[name]:
            other["labels"] = [label for label in other["labels"] if label not in labels or other is version]
        version["labels"] = sorted(set(labels))

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def writes(self):
        return [(r.method, urllib.parse.unquote(r.url.raw_path.decode())) for r in self.requests if r.method in ("POST", "PATCH")]

    def labels(self, name):
        return {v["version"]: v["labels"] for v in self.store[name]}


@pytest.fixture(scope="module")
def real():
    return lp.inventory(DEPLOYMENTS)


@pytest.fixture
def at(monkeypatch, real):
    """Run the import as the checkout at HEAD, its inventory `real` (a copy), the revisions it names as `revisions`."""
    state = {"head": HEAD, "dirty": False, "inventory": copy.deepcopy(real), "revisions": {"OLD": OLD, "NEWER": NEWER, "HEAD": HEAD},
             "older": {}}
    monkeypatch.setattr(lp, "checkout", lambda repo=lp.ROOT: (state["head"], state["dirty"]))
    monkeypatch.setattr(lp, "inventory", lambda deployments=None: copy.deepcopy(state["inventory"]))
    monkeypatch.setattr(lp, "inventory_at", lambda revision, deployments, repo=lp.ROOT: copy.deepcopy(state["older"][revision]))

    def rev_parse(*args, repo=lp.ROOT):
        """`git rev-parse --verify <rev>^{commit}`: a name of `revisions` or a commit of theirs."""
        rev = args[2].split("^")[0]
        if rev in state["revisions"].values():
            return rev
        if rev in state["revisions"]:
            return state["revisions"][rev]
        raise SystemExit(f"git {' '.join(args)}: fatal: Needed a single revision")
    monkeypatch.setattr(lp, "git", rev_parse)
    monkeypatch.setattr(lp.langfuse_push, "pause", lambda seconds: None)
    return state


def go(lf, *argv, env=None, **more):
    lines = []
    env = {**PROFILES, **KEYS} if env is None else env
    code = lp.main(["--server", "http://agent.test", *argv], env=env, client=lf.client(), say=lines.append, **more)
    return code, lines


def edited(inventory, name, **changes):
    """`inventory` with one piece's text changed (a chat prompt's system message, or a text)."""
    piece = inventory[name]
    if piece["type"] == "chat":
        piece["prompt"][0]["content"] += "\nEdited."
    else:
        piece["prompt"] += "\nEdited."
    piece["config"].update(changes)


# ---- the pieces ----

def test_every_context_piece_the_harness_holds_is_a_prompt_and_each_name_is_one(real):
    kinds = {}
    for name, piece in real.items():
        kinds.setdefault(piece["config"]["kind"], []).append(name)
        assert re.fullmatch(r"[a-z0-9][a-z0-9/_.-]*", name) and len(name) <= 255, name
        assert piece["config"]["managed_by"] == lp.MANAGED_BY
        assert f"kind:{piece['config']['kind']}" in piece["tags"] and any(t.startswith("group:") for t in piece["tags"])
    catalog = profiles.catalog()
    agents = [spec["agent_id"] for bundle in catalog.values() for spec in bundle["agents"]]
    assert len(agents) == 26 and sorted(kinds["agent"]) == sorted(f"agents/{a}" for a in agents)
    assert sorted(kinds["prompt"]) == sorted(f"prompts/{a}" for a in agents)
    assert sorted(kinds["persona"]) == ["persona"]
    assert sorted(kinds["context"]) == sorted(f"contexts/{g}" for g in catalog)
    assert sorted(kinds["campaign"]) == sorted(f"campaigns/{g}" for g in catalog if catalog[g].get("campaign"))
    assert sorted(kinds["memory"]) == sorted(["organization", "agent-memory",
                                              *(f"memory/{p.stem}" for p in (profiles.ROOT / "memory").iterdir())])
    shipped = [p for p in SKILLS_DIR.rglob("SKILL.md") if p.parent.relative_to(SKILLS_DIR).parts[0] not in lp.VENDORED]
    assert len(kinds["skill"]) == len(shipped) and "skills/knowledge" in real and "skills/marketing/seo-audit" in real
    arms = [n for n in real if "-eval-" in n and n.startswith(("agents/", "prompts/"))]
    assert not arms, "an eval arm shares the live agent's instructions: it is no prompt of its own"


def test_an_agents_prompt_is_the_instructions_the_harness_composes_as_one_system_message(real):
    made = profiles._shared([a for d in DEPLOYMENTS for a in profiles.definitions(
        d["profiles"], tenant=d["tenant"], **{k: d[k] for k in lp.DEPLOYMENT_KEYS if k in d})])
    live = [a for a in made if "eval_of" not in a.metadata]
    assert {f"agents/{a.agent_id}" for a in live} == {n for n in real if n.startswith("agents/")} and len(live) == 26
    for agent in live:
        piece = real[f"agents/{agent.agent_id}"]
        assert piece["type"] == "chat"
        assert piece["prompt"] == [{"type": "chatmessage", "role": "system", "content": agent.instructions}]
        # the persona, then the role prompt: the components are each a prompt of their own
        assert agent.instructions == real["persona"]["prompt"] + "\n\n" + real[f"prompts/{agent.agent_id}"]["prompt"]


def test_an_agents_config_is_its_record_the_deployments_and_the_pieces_it_reads(real):
    config = real["agents/resume-ask"]["config"]
    assert (config["route"], config["tools"], config["memory"], config["profile_group"], config["audience"]) == (
        "haiku", ["harness.sandbox"], ["project", "library"], "resume", "public-visitor")
    assert "model" not in config and config["tenants"] == ["resume-visitors"] and config["agent_kind"] == "deep-agent"
    assert config["libraries"] == ["resume", "resume-archive", "resume-docs"]
    assert config["retrieve_first"] == ["/library/resume/", "/library/resume-docs/"] and config["retrieve_first_ranker"] == "cosine"
    assert config["skill_sources"] == ["/skills/resume/"]
    assert config["eval_arms"] == [{"agent_id": "resume-ask-eval-haiku", "arm": "haiku", "route": "haiku"},
                                   {"agent_id": "resume-ask-eval-super", "arm": "super", "model": "nemotron-3-super"}]
    same = profiles.definitions(["resume"], tenant="resume-visitors", routes={"resume-ask": "haiku"}, tools={"resume-ask": ["harness.sandbox"]},
                                arms={"resume-ask": {"haiku": {"route": "haiku"}}})
    assert config["eval_record_hash"] == profiles.record_hash(same[0])
    parts = {c["name"]: c for c in config["components"]}
    assert list(parts) == ["persona", "prompts/resume-ask", "memory/resume", "contexts/resume", "campaigns/resume"]
    assert parts["memory/resume"]["mount"] == "/memories/project/AGENTS.md" and parts["persona"]["role"] == "instructions"
    assert all(c["sha256"] == lp.sha256(real[n]["prompt"]) for n, c in parts.items())
    lead = real["agents/lead"]["config"]
    assert lead["model"] == "nemotron-3-super" and lead["members"] == ["worker", "omni"] and "workflows" in lead["memory"]
    assert real["agents/estate-ops"]["config"]["tools"] == ["harness.agents", "harness.changes", "harness.events", "mcp.github.*"]
    assert {c["name"] for c in lead["components"]} >= {"organization", "agent-memory", "memory/core", "contexts/core"}
    assert "memory/core-team" not in {c["name"] for c in lead["components"]}


def test_a_skill_carries_its_frontmatter_name_and_description_and_the_libraries_and_groups_that_load_it(real):
    skill = real["skills/marketing/seo-audit"]
    assert skill["type"] == "text" and skill["prompt"] == (SKILLS_DIR / "marketing/seo-audit/SKILL.md").read_text(encoding="utf-8")
    assert skill["config"]["skill"] == "seo-audit" and skill["config"]["library"] == "marketing"
    assert skill["config"]["description"].startswith("When the user wants to audit") and skill["config"]["license"] == "MIT"
    assert "library:marketing" in skill["tags"] and "group:marketing" in skill["tags"] and "kind:skill" in skill["tags"]
    assert "group:resume" in real["skills/resume/resume-evidence-answer"]["tags"]
    assert not any(t.startswith("library:") for t in real["skills/knowledge"]["tags"]) and "library" not in real["skills/knowledge"]["config"]
    assert real["skills/pytorch/docstring"]["tags"][1] == "group:none" and not real["skills/pytorch/docstring"]["production"]
    assert real["persona"]["tags"] == ["kind:persona", "group:all"]
    assert real["contexts/estate"]["tags"] == ["kind:context", "group:estate"]
    assert real["memory/general-team"]["config"]["mount"] == "/memories/team/AGENTS.md" and "group:general" in real["memory/general-team"]["tags"]
    assert real["organization"]["config"]["mount"] == "/policies/AGENTS.md" and real["organization"]["tags"][0] == "kind:memory"


def test_a_group_the_deployment_does_not_run_has_its_pieces_but_no_production_and_no_agents():
    only = lp.inventory([{"tenant": "estate-internal", "profiles": ["estate"]}])
    assert "agents/quantlay-desk" not in only and only["prompts/quantlay-desk"]["production"] is False
    assert only["contexts/quantlay"]["production"] is False and only["contexts/estate"]["production"] is True
    assert only["agents/estate-ops"]["production"] is True and only["persona"]["production"] is True
    assert only["skills/quantlay/quantlay-source-explanation"]["production"] is False
    assert only["skills/shared/context-packet"]["production"] is True
    assert len([n for n in only if n.startswith("agents/")]) == 1 and len(only) == len(lp.inventory())- 25


def test_the_fingerprint_follows_text_config_and_tags_but_not_where_it_came_from(real):
    piece = real["persona"]
    base = lp.fingerprint(piece)
    stamped = {**piece, "config": {**piece["config"], "harness_commit": "x" * 40, "content_sha256": "y"}}
    assert lp.fingerprint(stamped) == base
    assert lp.fingerprint({**piece, "prompt": piece["prompt"] + "."}) != base
    assert lp.fingerprint({**piece, "config": {**piece["config"], "path": "elsewhere"}}) != base
    assert lp.fingerprint({**piece, "tags": [*piece["tags"], "group:new"]}) != base
    assert lp.fingerprint(json.loads(json.dumps(piece))) == base, "the same through the child process's JSON"


def test_the_inventory_of_a_revision_is_the_checkouts_when_nothing_changed():
    commit, dirty = lp.checkout()
    if dirty:
        pytest.skip("uncommitted changes in src/agent_harness: HEAD's tree is not the checkout's")
    loose = [p for p in lp.pinned(commit) if Path(lp.ROOT, p).is_dir() and any(Path(lp.ROOT, p).iterdir())
             and not Path(lp.ROOT, p, ".git").exists()]
    if loose:
        pytest.skip(f"{loose} has files without its repository: git cannot archive them")
    here = lp.inventory(DEPLOYMENTS)
    there = lp.inventory_at(commit, DEPLOYMENTS)
    assert set(here) == set(there)
    assert all(lp.fingerprint(here[n]) == lp.fingerprint(there[n]) and here[n]["production"] == there[n]["production"] for n in here)


def test_without_a_deployment_the_catalogs_defaults_are_used_and_the_run_says_so(at):
    lf = Langfuse(running=HEAD)
    code, lines = go(lf, "--dry-run", env=KEYS)
    assert code == 0 and lines[0].startswith("no deployment") and "tenant agent-harness" in lines[0]


def test_a_revisions_tree_has_its_submodules_read_from_the_checkouts_own_repository(tmp_path):
    def run(where, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where), *args], check=True, capture_output=True)

    parent, module = tmp_path / "parent", tmp_path / "parent/src/agent_harness/skills/lib"
    (module / "skills/s").mkdir(parents=True)
    (module / "skills/s/SKILL.md").write_text("---\nname: s\n---\nbody", encoding="utf-8")
    run(module, "init", "-q")
    run(module, "add", ".")
    run(module, "commit", "-q", "-m", "module")
    commit = subprocess.run(["git", "-C", str(module), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (parent / "src/agent_harness").mkdir(exist_ok=True)
    (parent / "src/agent_harness/x.txt").write_text("x", encoding="utf-8")
    run(parent, "init", "-q")
    run(parent, "add", "src/agent_harness/x.txt")
    run(parent, "update-index", "--add", "--cacheinfo", f"160000,{commit},src/agent_harness/skills/lib")
    run(parent, "commit", "-q", "-m", "parent")
    assert lp.pinned("HEAD", parent) == {"src/agent_harness/skills/lib": commit}
    lp.tree_at("HEAD", tmp_path / "out", parent)
    assert (tmp_path / "out/src/agent_harness/x.txt").read_text() == "x"
    assert (tmp_path / "out/src/agent_harness/skills/lib/skills/s/SKILL.md").read_text().endswith("body")
    shutil.rmtree(module / ".git")        # a submodule the checkout does not have is left out, not an error
    lp.tree_at("HEAD", tmp_path / "bare", parent)
    assert (tmp_path / "bare/src/agent_harness/x.txt").exists() and not list((tmp_path / "bare/src/agent_harness/skills/lib").iterdir())


def test_the_inventory_flag_prints_the_pieces_as_json(capsys, monkeypatch, tmp_path):
    asked = tmp_path / "deployments.json"
    asked.write_text(json.dumps(DEPLOYMENTS), encoding="utf-8")
    assert lp.main(["--inventory", "--deployments", str(asked)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed) == set(lp.inventory(DEPLOYMENTS)) and printed["agents/resume-ask"]["config"]["route"] == "haiku"


def test_deployments_come_from_a_file_or_the_environment_and_are_checked(tmp_path):
    assert lp.read_deployments(None, {}) is None
    assert lp.read_deployments(None, {"HARNESS_AGENT_PROFILES": json.dumps(DEPLOYMENTS)}) == DEPLOYMENTS
    asked = tmp_path / "d.json"
    asked.write_text(json.dumps(DEPLOYMENTS[:1]), encoding="utf-8")
    assert lp.read_deployments(str(asked), {"HARNESS_AGENT_PROFILES": "[]"}) == DEPLOYMENTS[:1]
    with pytest.raises(SystemExit, match="HARNESS_AGENT_PROFILES"):
        lp.read_deployments(None, {"HARNESS_AGENT_PROFILES": '[{"tenant": "x"}]'})


# ---- the states a prompt must hold ----

def piece(text="a", production=True, **config):
    made = lp.make("persona", "persona", text, config, None, deployed=production)
    return made


def test_the_checkout_alone_is_one_state_with_its_commit_label_and_no_production():
    plan = lp.states_for({"persona": piece()}, HEAD)
    [state] = plan["persona"]
    assert state["labels"] == ["harness-3d17ec8"] and state["piece"]["config"]["harness_commit"] == HEAD
    assert state["piece"]["config"]["content_sha256"] == lp.fingerprint(piece())


def test_the_deployed_revision_being_the_checkout_makes_one_version_with_production():
    both = {"persona": piece()}
    [state] = lp.states_for(both, HEAD, both, HEAD)["persona"]
    assert state["labels"] == ["production", "harness-3d17ec8"]


def test_equal_content_at_two_commits_is_one_version_labelled_with_both():
    [state] = lp.states_for({"persona": piece()}, HEAD, {"persona": piece()}, OLD)["persona"]
    assert state["labels"] == ["production", "harness-e284d11", "harness-3d17ec8"]
    assert state["piece"]["config"]["harness_commit"] == OLD, "the version was first made from the older commit"


def test_other_content_at_the_deployed_revision_is_its_own_version_made_first_and_the_checkouts_follows():
    old, new = lp.states_for({"persona": piece("new")}, HEAD, {"persona": piece("old")}, OLD)["persona"]
    assert (old["piece"]["prompt"], old["labels"]) == ("old", ["production", "harness-e284d11"])
    assert (new["piece"]["prompt"], new["labels"]) == ("new", ["harness-3d17ec8"])


def test_a_piece_the_deployment_does_not_run_gets_no_production_and_one_only_the_server_has_is_kept():
    [state] = lp.states_for({"persona": piece(production=False)}, HEAD, {"persona": piece(production=False)}, OLD)["persona"]
    assert state["labels"] == ["harness-e284d11", "harness-3d17ec8"]
    plan = lp.states_for({}, HEAD, {"gone": {**piece(), "name": "gone"}}, OLD)
    assert [s["labels"] for s in plan["gone"]] == [["production", "harness-e284d11"]]


def test_uncommitted_content_is_labelled_dirty_and_never_production():
    old, new = lp.states_for({"persona": piece("edited")}, HEAD, {"persona": piece("old")}, HEAD, dirty=True)["persona"]
    assert old["labels"] == ["production", "harness-3d17ec8"] and new["labels"] == ["harness-3d17ec8-dirty"]
    [same] = lp.states_for({"persona": piece("old")}, HEAD, {"persona": piece("old")}, HEAD, dirty=True)["persona"]
    assert same["labels"] == ["production", "harness-3d17ec8"], "equal to the committed content: no dirty label"


# ---- the import ----

def test_the_first_import_makes_every_prompt_as_chat_or_text_with_its_config_tags_and_labels(at):
    lf = Langfuse(running=HEAD)
    code, lines = go(lf)
    n = len(at["inventory"])
    assert code == 0 and len(lf.store) == n and all(len(v) == 1 for v in lf.store.values())
    assert lines[0].startswith(f"checkout   3d17ec8; {n} pieces: 26 agent") and lines[1].startswith("deployed   3d17ec8  what the agent")
    assert lines[-8].startswith(f"{n} prompts: {n} created")
    agent = lf.store["agents/resume-ask"][0]
    assert agent["type"] == "chat" and agent["prompt"] == at["inventory"]["agents/resume-ask"]["prompt"]
    assert agent["config"]["harness_commit"] == HEAD and agent["config"]["content_sha256"] and agent["config"]["route"] == "haiku"
    assert agent["tags"] == ["kind:agent", "group:resume"] and agent["labels"] == ["harness-3d17ec8", "latest", "production"]
    assert agent["commitMessage"] == "agent-harness 3d17ec8"
    persona = lf.store["persona"][0]
    assert persona["type"] == "text" and persona["prompt"] == at["inventory"]["persona"]["prompt"]
    assert lf.store["skills/pytorch/docstring"][0]["labels"] == ["harness-3d17ec8", "latest"], "no profile loads pytorch"
    assert lf.store["skills/marketing/seo-audit"][0]["labels"] == ["harness-3d17ec8", "latest", "production"]
    assert all(m == "POST" for m, _ in lf.writes())
    assert [r for r in lf.requests if r.method == "DELETE"] == []


def test_a_name_with_a_folder_is_url_encoded_in_the_path(at):
    lf = Langfuse(running=HEAD)
    go(lf)
    go(lf)
    paths = [r.url.raw_path.decode() for r in lf.requests if r.method == "GET" and "/prompts/" in r.url.path]
    assert paths and all("/prompts/" in p and p.split("/prompts/")[1].count("/") == 0 for p in paths)
    assert any("agents%2Fresume-ask" in p for p in paths)


def test_a_second_import_of_the_same_content_sends_no_write_and_makes_no_version(at):
    lf = Langfuse(running=HEAD)
    go(lf)
    before = {n: copy.deepcopy(v) for n, v in lf.store.items()}
    lf.requests.clear()
    code, lines = go(lf)
    assert code == 0 and lf.writes() == [] and lf.store == before
    assert any(line.startswith(f"{len(at['inventory'])} prompts: {len(at['inventory'])} unchanged") for line in lines)
    assert not [line for line in lines if line.startswith("  unchanged")], "unchanged prompts are counted, not listed"


def test_a_new_commit_with_the_same_content_only_adds_its_label_to_each_latest_version(at):
    lf = Langfuse(running=HEAD)
    go(lf)
    at["head"], at["revisions"]["HEAD"] = NEWER, NEWER
    lf.requests.clear()
    code, lines = go(lf, "--deployed-revision", "none")
    assert code == 0 and {m for m, _ in lf.writes()} == {"PATCH"} and len(lf.writes()) == len(at["inventory"])
    assert all(len(v) == 1 for v in lf.store.values())
    assert lf.store["persona"][0]["labels"] == ["harness-3d17ec8", "harness-abc1234", "latest", "production"]
    assert any(line.startswith(f"{len(at['inventory'])} prompts: {len(at['inventory'])} labelled") for line in lines)


def test_a_changed_piece_is_one_new_version_and_the_rest_are_left_alone(at):
    lf = Langfuse(running=HEAD)
    go(lf)
    edited(at["inventory"], "skills/marketing/seo-audit")
    at["head"], at["revisions"]["HEAD"] = NEWER, NEWER
    lf.requests.clear()
    code, lines = go(lf, "--deployed-revision", "none")
    posts = [w for w in lf.writes() if w[0] == "POST"]
    assert code == 0 and posts == [("POST", "/api/public/v2/prompts")] and len(lf.store["skills/marketing/seo-audit"]) == 2
    assert sum(len(v) for v in lf.store.values()) == len(at["inventory"]) + 1
    first, second = lf.store["skills/marketing/seo-audit"]
    assert second["prompt"].endswith("\nEdited.") and second["config"]["harness_commit"] == NEWER
    assert second["labels"] == ["harness-abc1234", "latest"] and first["labels"] == ["harness-3d17ec8", "production"]
    assert any(line.startswith("  updated   skills/marketing/seo-audit  v2 made") for line in lines)


def test_a_changed_config_is_a_new_version_and_a_changed_deployment_changes_the_agents_config(at):
    lf = Langfuse(running=HEAD)
    go(lf)
    edited(at["inventory"], "agents/lead")
    at["inventory"]["agents/worker"]["config"]["model"] = "nemotron-3-super"
    lf.requests.clear()
    go(lf, "--deployed-revision", "none")
    assert [len(lf.store[n]) for n in ("agents/lead", "agents/worker", "agents/omni")] == [2, 2, 1]


def test_production_stays_on_the_version_the_server_runs_while_latest_follows_the_checkout(at):
    """The server runs OLD's content; the checkout (HEAD) has changed one skill since."""
    old = copy.deepcopy(at["inventory"])
    at["older"][OLD] = old
    edited(at["inventory"], "skills/shared/context-packet")
    lf = Langfuse(running=OLD)
    code, lines = go(lf)
    assert code == 0 and lines[1].startswith("deployed   e284d11") and "1 of its pieces differ" in lines[1]
    one = lf.labels("skills/shared/context-packet")
    assert one == {1: ["harness-e284d11", "production"], 2: ["harness-3d17ec8", "latest"]}
    assert lf.store["skills/shared/context-packet"][0]["config"]["harness_commit"] == OLD
    assert lf.labels("persona") == {1: ["harness-3d17ec8", "harness-e284d11", "latest", "production"]}
    # a second import changes nothing
    lf.requests.clear()
    assert go(lf)[0] == 0 and lf.writes() == []
    # the server moves to HEAD: only a label moves, from version 1 to version 2
    lf.running = HEAD
    lf.requests.clear()
    code, lines = go(lf)
    assert lf.writes() == [("PATCH", "/api/public/v2/prompts/skills/shared/context-packet/versions/2")]
    assert lf.labels("skills/shared/context-packet") == {1: ["harness-e284d11"], 2: ["harness-3d17ec8", "latest", "production"]}


def test_a_piece_the_checkout_has_lost_since_the_deployed_revision_is_kept_as_production(at):
    old = copy.deepcopy(at["inventory"])
    at["older"][OLD] = old
    del at["inventory"]["skills/estate/estate-operations"]
    lf = Langfuse(running=OLD)
    go(lf)
    assert lf.labels("skills/estate/estate-operations") == {1: ["harness-e284d11", "latest", "production"]}


def test_a_server_that_cannot_say_its_revision_gives_no_production_label(at):
    lf = Langfuse(running=None)
    code, lines = go(lf)
    assert code == 0 and "could not be read" in lines[1]
    assert all("production" not in v[0]["labels"] for v in lf.store.values())


def test_a_deployed_revision_the_checkout_does_not_have_is_an_error_that_says_how_to_go_on(at, monkeypatch):
    def missing(*args, repo=lp.ROOT):
        raise SystemExit("fatal: Needed a single revision")
    monkeypatch.setattr(lp, "git", missing)
    lf = Langfuse(running=None)
    with pytest.raises(SystemExit, match="git fetch"):
        go(lf, "--deployed-revision", "OLD")
    assert lf.writes() == []


def test_content_that_differs_from_what_is_committed_is_refused_unless_allowed_and_then_labelled_dirty(at):
    at["older"][HEAD] = copy.deepcopy(at["inventory"])          # HEAD's committed tree, which the server runs
    edited(at["inventory"], "persona")                          # the working tree is not it
    at["dirty"] = True
    lf = Langfuse(running=HEAD)
    with pytest.raises(SystemExit, match="--allow-dirty"):
        go(lf)
    assert lf.writes() == []
    code, lines = go(lf, "--allow-dirty")
    assert code == 0 and "(uncommitted changes)" in lines[0]
    assert lf.labels("persona") == {1: ["harness-3d17ec8", "production"], 2: ["harness-3d17ec8-dirty", "latest"]}
    assert lf.labels("organization") == {1: ["harness-3d17ec8", "latest", "production"]}, "unchanged content is the commit's own"


def test_the_dry_run_reads_and_writes_nothing_and_says_what_it_would_do(at):
    lf = Langfuse(running=HEAD)
    code, lines = go(lf, "--dry-run")
    assert code == 0 and lf.store == {} and lf.writes() == []
    n = len(at["inventory"])
    assert lines[-8].startswith(f"dry run: {n} prompts: {n} created") and any("v1 would be made" in line for line in lines)
    go(lf)
    edited(at["inventory"], "persona")
    lf.requests.clear()
    snapshot = copy.deepcopy(lf.store)
    code, lines = go(lf, "--dry-run")
    assert lf.writes() == [] and lf.store == snapshot
    assert any("  updated   persona  v2 would be made" in line for line in lines)


def test_a_library_an_agent_loads_that_has_no_skills_in_the_checkout_is_a_warning(at):
    lf = Langfuse(running=HEAD)
    for name in [n for n, p in at["inventory"].items() if p["config"].get("library") == "shared"]:
        del at["inventory"][name]
    code, lines = go(lf, "--dry-run")
    warning = [line for line in lines if line.startswith("warning: no skills in")]
    assert code == 0 and len(warning) == 1 and "shared" in warning[0].split("(")[0]


def test_the_dry_run_without_keys_works_offline_and_an_import_without_keys_names_what_to_set(at):
    lf = Langfuse(running=HEAD)
    code, lines = go(lf, "--dry-run", env=PROFILES)
    assert code == 0 and not [r for r in lf.requests if "prompts" in r.url.path] and "no Langfuse keys" in "\n".join(lines)
    with pytest.raises(SystemExit) as stopped:
        go(lf, env=PROFILES)
    assert "LANGFUSE_PUBLIC_KEY" in str(stopped.value) and "sk-" not in str(stopped.value)


def test_only_limits_the_import_to_the_prompts_it_names(at):
    lf = Langfuse(running=HEAD)
    code, lines = go(lf, "--only", "agents/*", "--only", "persona")
    assert code == 0 and sorted(lf.store) == sorted(["persona", *(n for n in at["inventory"] if n.startswith("agents/"))])


def test_a_prompt_that_is_not_the_scripts_is_left_alone_and_the_rest_are_imported(at):
    lf = Langfuse(running=HEAD)
    lf.store["persona"] = [{"name": "persona", "version": 1, "type": "text", "prompt": "someone else's", "config": {"a": 1},
                            "labels": ["latest", "production"], "tags": []}]
    code, lines = go(lf)
    assert code == 1 and len(lf.store["persona"]) == 1 and lf.store["persona"][0]["prompt"] == "someone else's"
    assert len(lf.store) == len(at["inventory"]) and any(line.startswith("  refused   persona") and "left alone" in line for line in lines)
    assert any("1 refused" in line for line in lines)


def test_a_prompt_langfuse_refuses_is_counted_and_the_others_go_on(at):
    lf = Langfuse(running=HEAD, refuse={"skills/knowledge"})
    code, lines = go(lf)
    assert code == 1 and "skills/knowledge" not in lf.store and len(lf.store) == len(at["inventory"]) - 1
    assert any(line.startswith("  failed    skills/knowledge") and "400" in line for line in lines)
    assert any("1 failed" in line for line in lines)
    lf.refuse.clear()
    assert go(lf)[0] == 0 and len(lf.store) == len(at["inventory"])


def test_refused_keys_end_the_import_and_no_key_is_printed(at, capsys):
    lf = Langfuse(running=HEAD)
    with pytest.raises(SystemExit) as stopped:
        go(lf, env={**PROFILES, **KEYS, "LANGFUSE_SECRET_KEY": "sk-wrong"})
    assert "refused" in str(stopped.value) and "sk-wrong" not in str(stopped.value)
    code, lines = go(lf)
    shown = "\n".join(lines) + capsys.readouterr().out
    assert "sk-secret-value" not in shown and "pk-test" not in shown


def test_langfuse_host_is_the_base_url_when_langfuse_base_url_is_not_set():
    assert lp.settings({"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s", "LANGFUSE_HOST": "http://h"}) == ("p", "s", "http://h")
    assert lp.settings({"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s"}) is None
