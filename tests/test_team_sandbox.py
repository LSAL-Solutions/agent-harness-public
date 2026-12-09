"""`harness.sandbox`: the sandbox a served agent's team shares, and `fetch_repository`, which puts a GitHub
repository's files in it. Commands reach sandboxd's Execute over gRPC with no protobuf runtime (a real gRPC server
here); the team's sandbox is one per tenant and window, and a run keeps its window's; a repository is fetched by the
server (GitHub's API served by httpx's mock transport) and unpacked in the sandbox, which runs here on this machine."""

import asyncio
import io
import json
import subprocess
import tarfile
import time
from concurrent import futures
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.store.memory import InMemoryStore

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, Memory, Sandbox
from agent_harness.backend import AgentSandbox
from agent_harness.backend.claims import TEAM_LABEL, TeamSandbox, claim_name, claim_team_sandbox
from agent_harness.backend.sandbox import _field, _varint, execute_request, execute_response
from agent_harness.context import FLEET, RunContext
from agent_harness.tools import repositories
from agent_harness.tools.repositories import fetch
from agent_harness.settings import HarnessSettings

OMNI = "nemotron-3-nano-omni"
SHA = "0123456789abcdef0123456789abcdef01234567"


class LocalSandbox:
    """The k8s_agent_sandbox.Sandbox surface AgentSandbox uses, run on this machine: commands in the root, files
    relative to it, as sandboxd does; file writes take bytes or a binary file object."""

    claim_name = "local"

    def __init__(self, root):
        self.root, self.ran, self.streamed = root, [], []
        self.commands = SimpleNamespace(run=self._run)
        self.files = SimpleNamespace(read=lambda p: (root / p).read_bytes(), exists=lambda p: (root / p).exists(),
                                     write=self._write)

    def _run(self, command, timeout=60):
        self.ran.append(command)
        done = subprocess.run(["/bin/sh", "-c", command], cwd=self.root, capture_output=True, text=True,
                              timeout=timeout, check=False)
        return SimpleNamespace(stdout=done.stdout, stderr=done.stderr, exit_code=done.returncode)

    def _write(self, path, content, timeout=60):
        if hasattr(content, "read"):
            self.streamed.append(path)
            content = content.read()
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(content.encode() if isinstance(content, str) else content)


# Commands over gRPC, with no protobuf runtime.

def test_the_execute_messages_are_protobufs_wire_format():
    request = execute_request("echo hi")
    assert request == b"\n\x16\n\x07/bin/sh\n\x02-c\n\x07echo hi"
    reply = _varint(1 << 3) + _varint(3) + _field(2, b"out") + _field(3, b"err") + _varint(4 << 3 | 5) + b"\0" * 4
    assert execute_response(reply) == (3, b"out", b"err")
    assert execute_response(_varint(1 << 3) + _varint(-1)) == (-1, b"", b"")
    assert execute_response(b"") == (0, b"", b"")


def test_commands_reach_sandboxd_over_grpc(tmp_path):
    grpc = pytest.importorskip("grpc")

    def execute(request, context):
        command = request[request.index(b"-c") + 4:].decode()      # ExecuteRequest's third string: the command
        if command == "sleep":
            time.sleep(3)
        done = subprocess.run(["/bin/sh", "-c", command], cwd=tmp_path, capture_output=True, check=False)
        return (_varint(1 << 3) + _varint(done.returncode) + _field(2, done.stdout) + _field(3, done.stderr))

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
        "process.v1.ProcessService", {"Execute": grpc.unary_unary_rpc_method_handler(execute)}),))
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{port}")
    connector = SimpleNamespace(is_sandboxd=lambda: True, connect=lambda: None, grpc_channel=lambda: channel,
                                invalidate_sandboxd_transport=lambda used: None)
    try:
        sandbox = AgentSandbox(SimpleNamespace(connector=connector, claim_name="pod"), root=str(tmp_path))
        done = sandbox.execute("echo hi; echo oops >&2; exit 3")
        assert (done.output, done.exit_code) == ("hi\noops\n", 3)
        late = sandbox.execute("sleep", timeout=1)
        assert late.exit_code == 124 and "timed out after 1 seconds" in late.output
    finally:
        channel.close()
        server.stop(None)


# One sandbox per tenant, team and window.

class Claims:
    """A stand-in for claim_team_sandbox: each claim a sandbox of its own on this machine, at the root it is given
    (the pod's /workspace)."""

    def __init__(self):
        self.made = []

    def __call__(self, client, *, tenant_id, team, window, lifetime_seconds, pool, namespace, root, **options):
        self.made.append((tenant_id, team, window, lifetime_seconds))
        return AgentSandbox(LocalSandbox(Path(root)), root=root, **options)


def running(monkeypatch, tenant, thread):
    """Make the sandbox's next calls look like they come from `thread`, a run for `tenant`."""
    context = RunContext(tenant_id=tenant, team_id="general", acting_for="leo@example.test")
    monkeypatch.setattr("langgraph.runtime.get_runtime", lambda *args: SimpleNamespace(server_info=None,
                                                                                         context=context))
    monkeypatch.setattr("langgraph.config.get_config", lambda: {"configurable": {"thread_id": thread}})


def test_a_team_shares_one_sandbox_per_tenant_and_window(tmp_path, monkeypatch):
    claims, clock = Claims(), [7 * 3600.0]
    sandbox = TeamSandbox("general", client=object(), claim=claims, clock=lambda: clock[0], window_seconds=3600,
                          root=str(tmp_path))
    running(monkeypatch, "estate-internal", "planner-thread")
    planner = sandbox.current()
    running(monkeypatch, "estate-internal", "qwen-thread")
    assert sandbox.current() is planner                      # the team's members work in the planner's sandbox
    assert claims.made == [("estate-internal", "general", 7, 2 * 3600)]
    running(monkeypatch, "household-private", "qwen-thread")
    assert sandbox.current() is not planner                  # another tenant never shares it
    clock[0] = 8 * 3600 + 5
    running(monkeypatch, "estate-internal", "planner-thread")
    assert sandbox.current() is planner                      # a run keeps its window's sandbox to its end
    running(monkeypatch, "estate-internal", "new-thread")
    fresh = sandbox.current()
    assert fresh is not planner and claims.made[-1] == ("estate-internal", "general", 8, 2 * 3600 - 5)
    clock[0] = 10 * 3600
    running(monkeypatch, "estate-internal", "planner-thread")
    assert sandbox.current() is not planner                  # its claim has ended: the old run moves on
    assert sandbox.id == "team-sandbox:general"


def test_a_team_claim_is_named_for_its_tenant_team_and_window_and_labeled_by_team():
    made = []

    class Client:
        def create_sandbox(self, pool, namespace, *, claim_name, adopt_existing, shutdown_after_seconds, labels):
            made.append((pool, namespace, claim_name, adopt_existing, shutdown_after_seconds, labels))
            return SimpleNamespace(claim_name=claim_name)

    sandbox = claim_team_sandbox(Client(), tenant_id="estate-internal", team="general", window=7, lifetime_seconds=900)
    assert sandbox.id == claim_name("estate-internal", "team/general", "7")
    (pool, namespace, _name, adopt, lifetime, labels), = made
    assert (pool, namespace, adopt, lifetime) == ("harness-python", "harness-sandboxes", True, 900)
    assert list(labels) == [TEAM_LABEL]


# fetch_repository.

def archive(files, top=f"lcoleman0422-quantmodel-{SHA[:7]}"):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo(top + "/"))
        for name, body, mode in files:
            info = tarfile.TarInfo(f"{top}/{name}")
            if body is None:
                info.type, info.linkname = tarfile.SYMTYPE, "README.md"
            else:
                info.size, info.mode = len(body), mode
            tar.addfile(info, io.BytesIO(body) if body is not None else None)
    return out.getvalue()


QUANTMODEL = archive([("README.md", b"# Quantmodel\nScientific engine.\n", 0o644),
                      ("src/quantmodel/model.py", b"def simulate():\n    return 42\n", 0o644),
                      ("scripts/run.sh", b"#!/bin/sh\necho run\n", 0o755),
                      ("docs/link.md", None, 0o777)])


class GitHub:
    """GitHub's REST API and codeload, as much as fetch_repository reads."""

    def __init__(self, private=("lcoleman0422/quantmodel",), app=False):
        self.private, self.app, self.seen = set(private), app, []

    def __call__(self, request):
        self.seen.append((request.method, request.url.host, request.url.path, request.headers.get("authorization")))
        path, auth = request.url.path, request.headers.get("authorization")
        if path.startswith("/app/installations/77/access_tokens"):
            return httpx.Response(201, json={"token": "ghs_installation"})
        if path.endswith("/installation"):
            return httpx.Response(200, json={"id": 77})
        repo = "/".join(path.split("/")[2:4])
        if repo in self.private and auth != "Bearer ghs_installation" and request.url.host == "api.github.com":
            return httpx.Response(404, json={"message": "Not Found"})
        if "/commits/" in path:
            return httpx.Response(200, json={"sha": SHA, "commit": {"committer": {"date": "2026-10-08T12:00:00Z"}}})
        if "/tarball/" in path:
            return httpx.Response(302, headers={"location": f"https://codeload.github.com/{repo}/legacy.tar.gz/{SHA}"})
        if request.url.host == "codeload.github.com":
            return httpx.Response(200, content=QUANTMODEL)
        return httpx.Response(404)


@pytest.fixture
def sandbox(tmp_path):
    local = LocalSandbox(tmp_path)
    return AgentSandbox(local, root=str(tmp_path)), local


def fetching(sandbox, github, *args, env=None):
    return asyncio.run(fetch(sandbox, *args, env=env or {}, transport=httpx.MockTransport(github)))


def test_a_repository_is_fetched_into_the_sandbox_and_the_answer_says_where(sandbox, tmp_path):
    box, local = sandbox
    github = GitHub(private=())
    said = fetching(box, github, "https://github.com/lcoleman0422/quantmodel.git")
    where = tmp_path / "repos/lcoleman0422/quantmodel"
    assert f"Fetched lcoleman0422/quantmodel at {SHA[:12]} (its default branch" in said and f"into {where}/" in said
    assert "3 files" in said and "1 links and special files left out" in said
    assert (where / "src/quantmodel/model.py").read_text() == "def simulate():\n    return 42\n"
    assert (where / "scripts/run.sh").stat().st_mode & 0o111 and not (where / "docs/link.md").exists()
    note = json.loads((where / ".fetched.json").read_text())
    assert note["commit"] == SHA and note["repository"] == "lcoleman0422/quantmodel" and note["path"] is None
    assert local.streamed and not list((tmp_path / ".harness/fetch").iterdir())   # the archive went in and is gone
    assert [s[1] for s in github.seen] == ["api.github.com", "api.github.com", "codeload.github.com"]
    again = fetching(box, github, "lcoleman0422/quantmodel")
    assert again.startswith("Already in the sandbox: lcoleman0422/quantmodel at") and len(github.seen) == 4


def test_a_ref_sits_beside_the_default_branch_and_a_path_keeps_one_directory(sandbox, tmp_path):
    box, _ = sandbox
    said = fetching(box, GitHub(private=()), "lcoleman0422/quantmodel", "release/1.2", "src")
    where = tmp_path / "repos/lcoleman0422/quantmodel@release-1.2"
    assert "(release/1.2, committed 2026-10-08T12:00:00Z)" in said and "only src/" in said and "1 files" in said
    assert (where / "src/quantmodel/model.py").is_file() and not (where / "README.md").exists()
    assert "has no files under docs/missing" in fetching(box, GitHub(private=()), "lcoleman0422/quantmodel", "",
                                                         "docs/missing")


def test_a_repository_that_cant_be_fetched_says_why(sandbox):
    box, _ = sandbox
    github = GitHub()
    assert "private or doesn't exist, and the server has no GitHub App" in fetching(box, github,
                                                                                    "lcoleman0422/quantmodel")
    assert "give the repository as owner/name" in fetching(box, github, "quantmodel")
    assert "isn't a branch, tag or commit" in fetching(box, github, "lcoleman0422/quantmodel", "main..evil")
    assert "isn't a directory inside the repository" in fetching(box, github, "lcoleman0422/quantmodel", "", "../x")
    small = {"HARNESS_REPOS_MAX_BYTES": "100"}
    assert "archive is larger than 100 bytes" in fetching(box, GitHub(private=()), "lcoleman0422/quantmodel", env=small)
    few = {"HARNESS_REPOS_MAX_FILES_BYTES": "40"}
    assert "add up to more than 40 bytes" in fetching(box, GitHub(private=()), "lcoleman0422/quantmodel", env=few)


def test_the_servers_github_app_reads_private_repositories_and_its_token_stays_in_the_server(sandbox, tmp_path):
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    from cryptography.hazmat.primitives import serialization
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    repositories._tokens.clear()
    box, local = sandbox
    github = GitHub()
    env = {"HARNESS_REPOS_GITHUB_APP_ID": "1234", "HARNESS_REPOS_GITHUB_APP_KEY": key}
    said = fetching(box, github, "lcoleman0422/quantmodel", env=env)
    assert said.startswith("Fetched lcoleman0422/quantmodel")
    api = [auth for method, host, path, auth in github.seen if host == "api.github.com" and "/repos/" in path
           and not path.endswith("/installation")]
    assert api and set(api) == {"Bearer ghs_installation"}
    codeload = [auth for method, host, path, auth in github.seen if host == "codeload.github.com"]
    assert codeload == [None]                                 # httpx drops it on the redirect to another host
    files = [p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()]
    assert not any(b"ghs_installation" in body for body in files) and "ghs_" not in said
    assert not any("ghs_" in command for command in local.ran)
    repositories._tokens.clear()


# The capability, end to end: an agent fetches a repository, reads it and runs it.

class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def test_an_agent_with_the_sandbox_fetches_a_repository_reads_it_and_runs_it(tmp_path):
    where = f"{tmp_path}/repos/lcoleman0422/quantmodel"
    turns = [("fetch_repository", {"repository": "lcoleman0422/quantmodel"}),
             ("read_file", {"file_path": f"{where}/src/quantmodel/model.py"}),
             ("execute", {"command": f"cd {where} && sh scripts/run.sh"}),
             ("write_file", {"file_path": "/memories/team/notes.md", "content": "Quantmodel simulates."}),
             ("ls", {"path": "/"})]
    model = Scripted(messages=iter([AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": n, "args": a}])
                                    for i, (n, a) in enumerate(turns)] + [AIMessage(content="done")]))
    store, claims = InMemoryStore(), Claims()
    settings = HarnessSettings(sandbox_root=str(tmp_path), sandbox_team_seconds=10**9)
    registry = AgentRegistry(store)
    registry.save(AgentVersion(agent_id="general-qwen", kind="deep-agent", description="Reads repositories.",
                               model=OMNI, tools=("harness.sandbox",), memory=("team",),
                               metadata={"memory_team": "general"}))
    sandboxed = Sandbox(settings, {}, client=object(), claim=claims,
                        transport=httpx.MockTransport(GitHub(private=())))
    builder = AgentBuilder(registry, FLEET, [sandboxed, Memory(store, settings)], store=store,
                           model_for=lambda card: model)
    out = asyncio.run(builder.build("general-qwen").ainvoke(     # as agent-protocol runs it: fetch_repository is async
        {"messages": [{"role": "user", "content": "How does Quantmodel simulate?"}]},
        {"configurable": {"thread_id": "qwen-1"}},
        context=RunContext(tenant_id="estate-internal", team_id="general", acting_for="leo@example.test")))
    results = {m.tool_call_id: str(m.content) for m in out["messages"] if isinstance(m, ToolMessage)}
    assert results["c0"].startswith("Fetched lcoleman0422/quantmodel") and f"into {where}/" in results["c0"]
    assert "return 42" in results["c1"]
    assert "run" in results["c2"]
    assert store.get(("estate-internal", "team", "general"), "/notes.md") is not None
    assert "/skills/" in results["c4"] and "/memories/team/" in results["c4"]
    assert [made[:2] for made in claims.made] == [("estate-internal", "general")]   # one claim, the team's


def test_a_sandboxed_agent_stages_any_shipped_skill_and_runs_its_scripts(tmp_path):
    skill = "/skills/marketing/paid-ads"   # a library the agent doesn't load: the evaluations stage every one
    turns = [("inspect_skill", {"skill_path": skill}),
             ("stage_skill_resources", {"skill_path": skill}),
             ("execute", {"command": "python3 .harness/skills/*/paid-ads/scripts/roas_calculator.py --help"})]
    model = Scripted(messages=iter([AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": n, "args": a}])
                                    for i, (n, a) in enumerate(turns)] + [AIMessage(content="done")]))
    store, claims = InMemoryStore(), Claims()
    settings = HarnessSettings(sandbox_root=str(tmp_path), sandbox_team_seconds=10**9)
    registry = AgentRegistry(store)
    registry.save(AgentVersion(agent_id="general-qwen", kind="deep-agent", description="Evaluates skills.",
                               model=OMNI, tools=("harness.sandbox",), memory=("team",),
                               metadata={"memory_team": "general"}))
    builder = AgentBuilder(registry, FLEET, [Sandbox(settings, {}, client=object(), claim=claims),
                                             Memory(store, settings)], store=store,
                           model_for=lambda card: model)
    out = asyncio.run(builder.build("general-qwen").ainvoke(
        {"messages": [{"role": "user", "content": "Evaluate paid-ads."}]}, {"configurable": {"thread_id": "eval-1"}},
        context=RunContext(tenant_id="estate-internal", team_id="general", acting_for="leo@example.test")))
    results = {m.tool_call_id: str(m.content) for m in out["messages"] if isinstance(m, ToolMessage)}
    assert '"valid": true' in results["c0"] and "scripts/roas_calculator.py" in results["c0"]
    assert '"execution_ready": true' in results["c1"] and f"{tmp_path}/.harness/skills/" in results["c1"]
    assert "usage: roas_calculator.py" in results["c2"] and "exit code 0" in results["c2"]
