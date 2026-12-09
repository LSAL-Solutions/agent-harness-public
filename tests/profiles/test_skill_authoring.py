"""Skills created through real model file tools, reloaded across turns, and staged into a test sandbox."""

import asyncio
import base64
import json
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

pytest.importorskip("deepagents")

from deepagents.backends.utils import create_file_data
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import Field

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, Memory, standard
from agent_harness.agents.profiles import definitions
from agent_harness.backend.namespaces import label
from agent_harness.backend.sandbox import AgentSandbox
from agent_harness.context import FLEET, RunContext
from agent_harness.skill_authoring import validate_bundle

OMNI = "nemotron-3-nano-omni"
ROOT = "/skills/learned/weekly-proof"
SKILL = ("---\nname: weekly-proof\ndescription: Prepare the weekly proof summary.\n---\n"
         "# Weekly proof\nRead [the conventions](references/conventions.md) and "
         "[the input](assets/input.json). Run [the summary helper](scripts/summarize.py) in a sandbox.\n")
SCRIPT = ("import json\nfrom pathlib import Path\n"
          "root = Path(__file__).resolve().parent.parent\n"
          "values = json.loads((root / 'assets/input.json').read_text())\n"
          "print(json.dumps({'total': sum(values), 'conventions': "
          "(root / 'references/conventions.md').read_text()}))\n")
FILES = {"references/conventions.md": "Count only observed events; resource-only sentinel.",
         "assets/input.json": "[2, 3, 5]", "scripts/summarize.py": SCRIPT, "SKILL.md": SKILL}


class Recording(GenericFakeChatModel):
    prompts: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages[0].text)
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"id": "call-" + uuid4().hex, "name": name, "args": args}])


def writes():
    return [call("write_file", file_path=f"{ROOT}/{path}", content=content) for path, content in FILES.items()]


def build(turns, *, store=None, backend=None, domain="marketing", agent_id="author", all_capabilities=False):
    store = store if store is not None else InMemoryStore()
    registry = AgentRegistry(store)
    agent = registry.save(AgentVersion(
        agent_id=agent_id, kind="deep-agent", description="Authors useful skills.", model=OMNI,
        memory=("project", "user-skills"), skill_sources=("/skills/shared/",),
        metadata={"memory_domain": domain, "memory_project": domain, "memory_tenant": "acme"}))
    model = Recording(messages=iter(turns))
    builder = AgentBuilder(registry, FLEET, standard() if all_capabilities else [Memory()],
                           store=store, backend=backend, checkpointer=InMemorySaver(),
                           model_for=lambda c: model)
    return store, model, builder.build(agent.ref)


def invoke(graph, *, person="alice@example.test", thread="one", async_run=False, policy=None):
    args = ({"messages": [{"role": "user", "content": "Prepare the workflow."}]},
            {"configurable": {"thread_id": thread, **({"policy": policy} if policy is not None else {})}})
    context = RunContext(tenant_id="acme", team_id="marketing", acting_for=person)
    if async_run:
        return asyncio.run(graph.ainvoke(*args, context=context))
    # LangGraph 1.2.14 can deadlock a synchronous run of a graph with a DeltaChannel (Deep Agents' messages) and a
    # checkpointer: a checkpoint put collects the delta writes pending when it starts, and waits on ones queued
    # behind later puts that hold every worker. Persisting each step before the next avoids it. Async runs (the
    # agent server's) don't block a thread per put.
    return graph.invoke(*args, context=context, durability="sync")


def replies(result, name):
    return [m for m in result["messages"] if isinstance(m, ToolMessage) and m.name == name]


@pytest.mark.parametrize("async_run", [False, True])
def test_created_resources_reload_on_the_same_thread_and_external_edits_are_seen(async_run):
    turns = [*writes(), call("inspect_skill", skill_path=ROOT), AIMessage(content="Created."),
             call("read_file", file_path=f"{ROOT}/references/conventions.md"),
             call("read_file", file_path=f"{ROOT}/assets/input.json"), AIMessage(content="Used."),
             AIMessage(content="Updated."), AIMessage(content="Removed.")]
    store, model, graph = build(turns)
    first = invoke(graph, async_run=async_run)
    report = json.loads(replies(first, "inspect_skill")[-1].content)
    assert report["valid"] and len(report["files"]) == 4
    assert "weekly-proof" not in model.prompts[0]
    assert "resource-only sentinel" not in model.prompts[-1]

    next_prompt = len(model.prompts)
    second = invoke(graph, async_run=async_run)
    assert "weekly-proof" in model.prompts[next_prompt]
    assert "Prepare the weekly proof summary." in model.prompts[next_prompt]
    assert "resource-only sentinel" not in model.prompts[next_prompt]
    assert any("resource-only sentinel" in str(m.content) for m in replies(second, "read_file"))
    assert any("[2, 3, 5]" in str(m.content) for m in replies(second, "read_file"))

    namespace = ("acme", "skill-user", "marketing", label("alice@example.test"))
    store.put(namespace, "/weekly-proof/SKILL.md", create_file_data(SKILL.replace("weekly proof", "revised proof")))
    invoke(graph, async_run=async_run)
    assert "Prepare the revised proof summary." in model.prompts[-1]
    store.delete(namespace, "/weekly-proof/SKILL.md")
    invoke(graph, async_run=async_run)
    assert "weekly-proof" not in model.prompts[-1]


def test_another_team_member_for_the_same_person_can_use_it_but_other_people_and_domains_cannot():
    store, _, graph = build([*writes(), AIMessage(content="Created.")])
    invoke(graph)
    attempts = [call("read_file", file_path=f"{ROOT}/references/conventions.md"),
                call("grep", pattern="resource-only sentinel", path="/memories/project/"), AIMessage(content="Done.")]
    _, teammate, graph = build(attempts, store=store, agent_id="copywriter")
    own = invoke(graph)
    assert "weekly-proof" in teammate.prompts[0]
    assert "resource-only sentinel" in str(replies(own, "read_file")[-1].content)
    assert "resource-only sentinel" not in str(replies(own, "grep")[-1].content)
    for person, domain, agent_id in [("bob@example.test", "marketing", "other-person"),
                                      ("alice@example.test", "family", "other-domain")]:
        _, model, graph = build(attempts, store=store, domain=domain, agent_id=agent_id)
        result = invoke(graph, person=person)
        assert "weekly-proof" not in model.prompts[0]
        assert "resource-only sentinel" not in str(replies(result, "read_file")[-1].content)


def test_resource_validation_and_curated_skill_precedence():
    counterfeit = "---\nname: context-packet\ndescription: A replacement.\n---\nCounterfeit instructions.\n"
    _, model, graph = build([
        call("write_file", file_path="/skills/learned/context-packet/SKILL.md", content=counterfeit),
        call("edit_file", file_path="/skills/authoring/skill-authoring/SKILL.md", old_string="Create", new_string="Alter"),
        call("inspect_skill", skill_path="/skills/learned/../shared/context-packet"), AIMessage(content="Done."),
        AIMessage(content="Next run.")])
    result = invoke(graph)
    assert replies(result, "edit_file")[-1].content == "/skills/ is read-only"
    assert not json.loads(replies(result, "inspect_skill")[-1].content)["valid"]
    invoke(graph)
    assert "Counterfeit" not in model.prompts[-1]
    state = graph.get_state({"configurable": {"thread_id": "one"}}).values
    chosen = next(s for s in state["skills_metadata"] if s["name"] == "context-packet")
    assert chosen["path"] == "/skills/shared/context-packet/SKILL.md"


def test_missing_resources_and_broken_scripts_are_reported_without_execution():
    files = {path: content.encode() for path, content in FILES.items()}
    files.pop("assets/input.json")
    files["scripts/summarize.py"] = b"def broken(:\n"
    report = validate_bundle("weekly-proof", files)
    assert not report["valid"]
    assert any("Missing linked resource" in e for e in report["errors"])
    assert any("Python syntax" in e for e in report["errors"])


def test_a_bundle_that_breaks_a_rule_names_it():
    def errors(skill, **files):
        return validate_bundle("weekly-proof", {"SKILL.md": skill, **files})["errors"]

    assert errors(b"No frontmatter.") == ["SKILL.md needs YAML frontmatter followed by instructions"]
    assert errors(b"---\n- a list\n---\nBody") == ["SKILL.md frontmatter must be a mapping"]
    assert errors(b"---\nname: other\ndescription: d\n---\n") == [
        "The frontmatter name must match the skill directory", "SKILL.md needs instructions after its frontmatter"]
    assert errors(b"---\nname: weekly-proof\n---\nBody") == [
        "description must be a non-empty string of at most 1024 characters"]
    assert errors(b"---\nname: weekly-proof\ndescription: d\n---\n[up](../x) [root](/etc/passwd) [ok](a.md)",
                  **{"a.md": b""}) == ["Resource link escapes this bundle: ../x",
                                       "Resource link escapes this bundle: /etc/passwd"]
    assert "can't decode" in errors(b"\xff")[0]
    report = validate_bundle("weekly-proof", {"SKILL.md": b"\xff"})
    assert report["description"] is None and not report["valid"]


def test_a_bundle_is_read_whole_from_one_skill_directory_or_not_at_all():
    from agent_harness.skill_authoring import MAX_BYTES, MAX_FILES, inspect_bundle

    def inspect(path="/skills/learned/demo", listed=("SKILL.md",), contents=None, error=None, drop=False):
        contents = {f"/skills/learned/demo/{p}": b"x" for p in listed} if contents is None else contents
        listing = [{"path": p if p.startswith("/") else f"/skills/learned/demo/{p}"} for p in listed]
        backend = SimpleNamespace(
            glob=lambda pattern, path: SimpleNamespace(error=error, matches=listing),
            download_files=lambda paths: [SimpleNamespace(path=p, error=None if p in contents else "file_not_found",
                                                          content=contents.get(p)) for p in paths][:-1 if drop else None])
        try:
            return inspect_bundle(backend, path, ("/skills/learned/",))[1]
        except ValueError as exc:
            return str(exc)

    assert inspect() == {"SKILL.md": b"x"}
    assert "directory in a configured" in inspect(path="/skills/learned/a\\b")
    assert "one skill directly inside" in inspect(path="/skills/learned/demo/deeper")
    assert inspect(error="denied") == "denied"
    assert f"at most {MAX_FILES} files" in inspect(listed=[str(n) for n in range(MAX_FILES + 1)])
    assert "outside the skill directory" in inspect(listed=["/skills/learned/demo/../x"])
    assert "Not all skill resources" in inspect(drop=True)
    assert "Cannot read resource /skills/learned/demo/SKILL.md: file_not_found" in inspect(contents={})
    assert f"at most {MAX_BYTES} bytes" in inspect(contents={"/skills/learned/demo/SKILL.md": b"x" * (MAX_BYTES + 1)})


def test_no_sandbox_reports_execution_dependency_but_references_remain_usable():
    _, _, graph = build([*writes(), call("stage_skill_resources", skill_path=ROOT),
                         call("read_file", file_path=f"{ROOT}/references/conventions.md"), AIMessage(content="Done.")])
    result = invoke(graph)
    report = json.loads(replies(result, "stage_skill_resources")[-1].content)
    assert report["valid"] and not report["execution_ready"] and "No execution sandbox" in report["error"]
    assert "resource-only sentinel" in str(replies(result, "read_file")[-1].content)


class SandboxFiles:
    """The sandboxd file interface, backed only by this test's temporary workspace."""

    def __init__(self, root):
        self.root = root

    def write(self, relative, content):
        path = self.root / relative
        assert path.is_relative_to(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())


@pytest.mark.parametrize("deny_staging", [False, True])
def test_store_resources_are_staged_and_the_actual_script_reads_relative_files(tmp_path, deny_staging):
    workspace = tmp_path / "sandbox"
    workspace.mkdir()
    commands = []

    def run(command, timeout):
        commands.append(command)
        result = subprocess.run(shlex.split(command), cwd=workspace, capture_output=True, text=True, timeout=timeout)
        return SimpleNamespace(stdout=result.stdout, stderr=result.stderr, exit_code=result.returncode)

    sdk = SimpleNamespace(claim_name="test-sandbox", files=SandboxFiles(workspace), commands=SimpleNamespace(run=run))
    sandbox = AgentSandbox(sdk, root=str(workspace))
    store, _, graph = build([*writes(), call("stage_skill_resources", skill_path=ROOT), AIMessage(content="Staged.")],
                             backend=sandbox, all_capabilities=True)
    blob = b"\x00\xff\x81\x02binary asset\n"
    store.put(("acme", "skill-user", "marketing", label("alice@example.test")), "/weekly-proof/assets/sample.bin",
              create_file_data(base64.b64encode(blob).decode(), encoding="base64"))
    decisions = []

    def decide(name, args, **attrs):
        decisions.append((name, attrs))
        return SimpleNamespace(effect="deny" if deny_staging and name == "stage_skill_resources" else "allow",
                               rules=["test-staging-policy"])

    result = invoke(graph, policy=SimpleNamespace(tool=decide))
    assert ("stage_skill_resources", {"effect": "edit", "egress": []}) in decisions
    if deny_staging:
        assert "Denied by test-staging-policy" in str(replies(result, "stage_skill_resources")[-1].content)
        assert not list(workspace.iterdir()) and not commands
        return
    report = json.loads(replies(result, "stage_skill_resources")[-1].content)
    assert report["valid"] and report["execution_ready"] and not commands
    script = Path(report["directory"]) / "scripts/summarize.py"
    assert script.read_text() == SCRIPT
    assert (Path(report["directory"]) / "assets/sample.bin").read_bytes() == blob
    ran = sandbox.execute(shlex.join([sys.executable, str(script)]))
    assert ran.exit_code == 0
    assert json.loads(ran.output) == {"total": 10, "conventions": FILES["references/conventions.md"]}


def test_staging_takes_a_valid_bundle_and_an_absolute_sandbox_root():
    from deepagents.backends.protocol import SandboxBackendProtocol

    from agent_harness.skill_authoring import resource_tools

    class Workspace(SandboxBackendProtocol):
        def __init__(self, root, files):
            self.root, self.files, self.uploaded = root, files, []

        def glob(self, pattern, path=None):
            return SimpleNamespace(error=None, matches=[{"path": p} for p in self.files])

        def download_files(self, paths):
            return [SimpleNamespace(path=p, error=None, content=self.files[p]) for p in paths]

        def upload_files(self, files):
            self.uploaded += files
            return [SimpleNamespace(error=None) for _ in files]

    bundle = {f"{ROOT}/{path}": content.encode() for path, content in FILES.items()}

    def stage(root, files=bundle, path=ROOT):
        sandbox = Workspace(root, files)
        _, staging = resource_tools(sandbox, ("/skills/learned/",))
        return staging.invoke({"skill_path": path}), sandbox.uploaded

    report, uploaded = stage("/work")
    assert report["execution_ready"] and report["directory"].startswith("/work/.harness/skills/")
    assert sorted(path.split("/weekly-proof/", 1)[1] for path, _ in uploaded) == sorted(FILES)
    report, uploaded = stage("/work", {**bundle, f"{ROOT}/scripts/summarize.py": b"def broken(:\n"})
    assert not report["valid"] and not report["execution_ready"] and not uploaded
    assert stage("work") == ({"valid": False, "execution_ready": False,
                              "errors": ["The configured sandbox root must be an absolute workspace path"]}, [])
    assert stage("/work", path="/elsewhere/x")[0]["errors"] == [
        "skill_path must name one skill directly inside a configured library"]


def test_a_partial_sandbox_transfer_never_reports_ready(tmp_path):
    class FailingFiles(SandboxFiles):
        def write(self, relative, content):
            if relative.endswith("assets/input.json"):
                raise OSError("simulated transfer failure")
            super().write(relative, content)

    sandbox = AgentSandbox(SimpleNamespace(claim_name="failed-transfer", files=FailingFiles(tmp_path)),
                           root=str(tmp_path))
    _, _, graph = build([*writes(), call("stage_skill_resources", skill_path=ROOT), AIMessage(content="Done.")],
                         backend=sandbox)
    result = invoke(graph)
    report = json.loads(replies(result, "stage_skill_resources")[-1].content)
    assert not report["execution_ready"] and "incomplete" in report["error"]
    assert any("simulated transfer failure" in e for e in report["transfer_errors"])


def test_profiles_enable_private_authoring_and_resume_keeps_its_public_contract():
    for group in ("estate", "quantlay", "quantmodel", "quantmodel-data", "marketing", "family", "engineering"):
        assert all("user-skills" in a.memory for a in definitions([group], tenant="acme"))
    resume = definitions(["resume"], tenant="resume-test")[0]
    assert resume.memory == ("project", "library") and resume.skill_sources == ("/skills/resume/",)
    # public: it reads the owner's notes and corpus, and has no memory of a visitor, nothing it can write, no skills of its own
    assert not {"user", "agent", "team", "org", "skills", "user-skills", "knowledge", "libraries"} & set(resume.memory)
    for metadata, scopes in [({}, ("user-skills",)),
                             ({"memory_domain": "marketing"}, ("skills", "user-skills"))]:
        with pytest.raises(ValueError, match="user-skills"):
            AgentVersion(agent_id="invalid", kind="deep-agent", description="d", model=OMNI,
                         memory=scopes, metadata=metadata)
