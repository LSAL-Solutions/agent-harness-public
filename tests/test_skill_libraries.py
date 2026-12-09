"""The shipped skill libraries pass the harness's own validator and the gates ported from the imported collections.

The checks live in `scripts/skill_libraries.py` (also a CLI): the Agent Skills frontmatter, names unique across
libraries, links and paths that stay inside each bundle, the inspection/staging limits, no foreign packaging or
model identifiers, and every skill script answering --help (and printing JSON for its --sample, where it offers
one) in a scratch copy of its skill, with no network. Node scripts also parse (`node --check`) and import there.
"""

import ast
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("deepagents")

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("skill_libraries", ROOT / "scripts" / "skill_libraries.py")
libraries = importlib.util.module_from_spec(_spec)
sys.modules["skill_libraries"] = libraries
_spec.loader.exec_module(libraries)

from agent_harness.skill_authoring import validate_bundle

SKILLS = libraries.skills()
SCRIPTS = libraries.scripts()
NODE_SCRIPTS = [(s, p) for s, p in SCRIPTS if p.suffix == ".mjs"]


def ids(items):
    return [item.id for item in items]


def test_every_library_ships_skills_and_the_imports_are_where_profiles_find_them():
    found = {}
    for skill in SKILLS:
        found.setdefault(skill.library, set()).add(skill.name)
    assert {"engineering", "project-management", "productivity"} <= set(found)
    assert {"kubernetes-specialist", "flutter-expert", "fine-tuning-expert", "devops-engineer", "gh-fix-ci", "ml-pipeline",
            "playwright-expert", "prompt-engineer", "python-pro"} == found["engineering"]
    assert {"inbox-setup", "inbox-triage", "fable-goal", "reflect"} == found["productivity"]
    assert len(found["project-management"]) == 9 and "pm-skills" in found["project-management"]
    assert {"marketing-research", "campaign-planning", "market-research", "video-content-strategist",
            "marketing-skills"} <= found["marketing"] and len(found["marketing"]) == 71
    assert libraries.check_layout() == []


def test_a_vendored_library_is_read_from_its_repository_skills_directory():
    """nvidia is github.com/NVIDIA/skills as a submodule: profiles read /skills/nvidia/skills/, every skill there has the
    name and description Deep Agents lists it by, and none of its names shadows a curated skill (check_layout)."""
    from agent_harness.backend.skills import library_source
    vendored = [p for p in libraries.libraries() if libraries.vendored(p)]
    if not vendored:
        pytest.skip("no vendored library checked out (git submodule update --init)")
    assert library_source("engineering") == "/skills/engineering/"
    for library in vendored:
        assert library_source(library.name) == f"/skills/{library.name}/skills/"
        found = [s for s in libraries.vendored_skills() if s.library == library.name]
        assert found, f"{library.name}: no skills under {library.name}/skills/"
        bad = [s.name for s in found if not (s.frontmatter() or {}).get("name") or not (s.frontmatter() or {}).get("description")]
        assert bad == []


@pytest.mark.parametrize("skill", SKILLS, ids=ids(SKILLS))
def test_every_skill_passes_the_harness_validator(skill):
    report = validate_bundle(skill.name, skill.files())
    assert report["errors"] == [] and report["valid"]


def test_skill_names_are_unique_across_libraries():
    names = [skill.name for skill in SKILLS]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("skill", SKILLS, ids=ids(SKILLS))
def test_frontmatter_follows_the_agent_skills_spec_and_imports_name_their_source(skill):
    assert libraries.check_frontmatter(skill) == []


@pytest.mark.parametrize("skill", SKILLS, ids=ids(SKILLS))
def test_links_and_named_paths_resolve_inside_each_bundle(skill):
    assert libraries.check_paths(skill) == []


@pytest.mark.parametrize("skill", SKILLS, ids=ids(SKILLS))
def test_bundles_fit_staging_and_carry_no_packaging_or_model_identifiers(skill):
    assert libraries.check_bundle(skill) == []


def test_imported_skills_carry_license_source_and_author():
    imported = [s for s in SKILLS if str((s.frontmatter().get("metadata") or {}).get("source", "")).startswith(
        tuple(libraries.UPSTREAMS))]
    assert len(imported) == 109   # 89 MIT (3 LangSmith), 18 PyTorch (BSD-3-Clause), frontend-design, brainstorming
    for skill in imported:
        meta = skill.frontmatter()
        upstream = next(u for u in libraries.UPSTREAMS if meta["metadata"]["source"].startswith(u))
        assert meta["license"] == libraries.UPSTREAMS[upstream] and meta["metadata"]["author"]


def test_the_video_and_instagram_skills_ship_in_the_marketing_library():
    marketing = {skill.name for skill in SKILLS if skill.library == "marketing"}
    assert {"make-video", "edit-video"} <= marketing
    assert len({name for name in marketing if name.startswith("ig-")}) == 13
    assert [libraries.script_key(s, p) for s, p in NODE_SCRIPTS] == [
        f"marketing/make-video/scripts/{name}.mjs" for name in
        ("analyze-codebase", "capture-demo", "fetch-assets", "normalize-transcript", "plan-scenes", "validate-brief")]


@pytest.mark.parametrize("script", [p for _, p in SCRIPTS], ids=[libraries.script_key(s, p) for s, p in SCRIPTS])
def test_every_skill_script_parses(script, tmp_path):
    if script.suffix == ".mjs":
        ok, detail = libraries.node_syntax(script, tmp_path)  # node --check; Node 22 is on PATH here and on CI
        assert ok, detail
    else:
        ast.parse(script.read_bytes(), filename=str(script))


@pytest.mark.parametrize(("skill", "script"), NODE_SCRIPTS, ids=[libraries.script_key(s, p) for s, p in NODE_SCRIPTS])
def test_node_scripts_import_offline_without_running_their_main(skill, script, tmp_path):
    ok, detail = libraries.node_load(skill, script, tmp_path)
    assert ok, detail
    # Run from the scripts folder, a main would have left its output there (analyze-codebase writes facts.json).
    assert sorted(p.name for p in (tmp_path / skill.id / "scripts").iterdir()) == sorted(
        p.name for p in skill.scripts())


def test_node_scripts_run_offline_with_the_interpreters_library_path(monkeypatch, tmp_path):
    monkeypatch.setenv("LD_LIBRARY_PATH", str(tmp_path / "lib"))
    env = libraries.node_env(tmp_path)
    assert env["LD_LIBRARY_PATH"] == str(tmp_path / "lib") and env["HOME"] == str(tmp_path / ".home")
    assert {env[k] for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")} == {"http://127.0.0.1:9"}
    assert env["NO_PROXY"] == "" and env["NODE_USE_ENV_PROXY"] == "1"
    monkeypatch.undo()
    # Node honours the dead proxy: fetch and http both meet it, not the host.
    probe = ("const why = e => [e.cause?.code ?? e.code, e.cause?.port ?? e.port].join(' ');"
             "await fetch('https://example.com/').then(() => console.log('reached'), e => console.log(why(e)));"
             "const http = await import('node:http');"
             "await new Promise(done => http.get('http://example.com/', () => done(console.log('reached')))"
             ".on('error', e => done(console.log(why(e)))));")
    ran = libraries._node(["--input-type=module", "--eval", probe], tmp_path, tmp_path)
    assert (ran.returncode, ran.stdout.splitlines()) == (0, ["ECONNREFUSED 9", "ECONNREFUSED 9"]), ran.stderr


@pytest.fixture(scope="module")
def answers():
    return libraries.smoke()


@pytest.mark.parametrize("key", [libraries.script_key(s, p) for s, p in SCRIPTS])
def test_every_skill_script_answers_help_offline(answers, key):
    if key in libraries.HELP_EXCEPTIONS:
        assert key not in answers
        return
    ok, detail = answers[key]["help"]
    assert ok, detail


def test_scripts_offering_a_sample_print_json_for_it(answers):
    samples = {key: runs["sample"] for key, runs in answers.items() if "sample" in runs}
    assert len(samples) >= 10
    assert {key: detail for key, (ok, detail) in samples.items() if not ok} == {}


def test_scripts_run_with_the_interpreters_library_path(tmp_path, monkeypatch):
    # A shared-library Python, as setup-python installs on CI's runner, finds libpython through this variable,
    # so the test adds to what this interpreter already has instead of replacing it.
    path = os.pathsep.join(p for p in (os.environ.get("LD_LIBRARY_PATH"), "/opt/python/lib") if p)
    monkeypatch.setenv("LD_LIBRARY_PATH", path)
    bundle = tmp_path / "lib" / "probe"
    (bundle / "scripts").mkdir(parents=True)
    (bundle / "scripts" / "probe.py").write_text("import os\nprint(os.environ.get('LD_LIBRARY_PATH'))\n")
    skill = libraries.Skill("lib", bundle)
    ran = libraries.run_script(skill, bundle / "scripts" / "probe.py", tmp_path / "scratch")
    assert ran.returncode == 0 and ran.stdout.strip() == path


def test_a_capabilitys_own_skill_ships_beside_the_libraries_but_is_not_one(tmp_path, monkeypatch):
    # knowledge and tensors: a skill at skills/<name>/SKILL.md, read through the /skills/ source
    skills, profiles = tmp_path / "skills", tmp_path / "profiles"
    (skills / "cap").mkdir(parents=True)
    (skills / "cap" / "SKILL.md").write_text("---\nname: cap\ndescription: d\n---\nx\n")
    profiles.mkdir()
    (profiles / "profiles.json").write_text(json.dumps({"g": {"agents": [{"agent_id": "a", "libraries": ["cap"]}]}}))
    monkeypatch.setattr(libraries, "SKILLS", skills)
    monkeypatch.setattr(libraries, "PROFILES", profiles)
    assert libraries.check_layout() == ["a names 'cap' as a library, but it is a capability's own skill"]


def test_help_exceptions_name_real_scripts_with_a_reason():
    keys = {libraries.script_key(s, p) for s, p in SCRIPTS}
    for key, reason in libraries.HELP_EXCEPTIONS.items():
        assert key in keys and reason.strip()


def test_the_gates_catch_what_they_are_for(tmp_path, monkeypatch):
    family = "sonnet"
    model = f"claude-{family}-0"  # assembled, so no identifier ships in this file either
    bundle = tmp_path / "lib" / "bad-skill"
    (bundle / "references").mkdir(parents=True)
    (bundle / "scripts").mkdir()
    (bundle / "scripts" / "run.mjs").write_text(f"// calls {model}\n")
    (bundle / ".claude-plugin").mkdir()
    (bundle / ".claude-plugin" / "plugin.json").write_text("{}")
    (bundle / "references" / "notes.md").write_text("See [the parent](../../other/SKILL.md) and [x](gone.md).\n"
                                                    "```\n[ignored](../fenced.md)\n```\n")
    (bundle / "SKILL.md").write_text(
        "---\nname: bad-skill\ndescription: Use when testing.\ntriggers: [a]\nlicense: MIT\nmetadata:\n"
        "  source: https://github.com/alirezarezvani/claude-skills/tree/19392f7/x/other-name\n  version: 1.0\n---\n"
        f"Run `scripts/missing.py` and `scripts/missing.mjs`, read `/skills/marketing/no-such-skill/SKILL.md`, "
        f"call {model}.\n")
    skill = libraries.Skill("lib", bundle)
    assert [p.name for p in skill.scripts()] == ["run.mjs"]
    frontmatter = libraries.check_frontmatter(skill)
    assert any("'triggers'" in e for e in frontmatter) and any("metadata.version" in e for e in frontmatter)
    assert any("author" in e for e in frontmatter) and any("does not end in" in e for e in frontmatter)
    paths = libraries.check_paths(skill)
    assert any("leaves the bundle" in e for e in paths) and any("missing linked resource" in e for e in paths)
    assert any("scripts/missing.py" in e for e in paths) and any("no-such-skill" in e for e in paths)
    assert any("scripts/missing.mjs" in e for e in paths) and not any("fenced" in e for e in paths)
    packaging = libraries.check_bundle(skill)
    assert any(".claude-plugin" in e for e in packaging) and any("model identifier" in e for e in packaging)
    assert any(e.startswith("scripts/run.mjs:1: model identifier") for e in packaging)

    (tmp_path / "learned" / "dup").mkdir(parents=True)
    (tmp_path / "learned" / "dup" / "SKILL.md").write_text("---\nname: dup\ndescription: d\n---\nx\n")
    (tmp_path / "lib" / "dup").mkdir()
    (tmp_path / "lib" / "dup" / "SKILL.md").write_text("---\nname: dup\ndescription: d\n---\nx\n")
    (tmp_path / "lib" / "stray").mkdir()
    monkeypatch.setattr(libraries, "SKILLS", tmp_path)
    layout = libraries.check_layout()
    assert any("'dup' is used 2 times" in e for e in layout)
    assert any("memory mount" in e for e in layout) and any("lib/stray" in e for e in layout)
