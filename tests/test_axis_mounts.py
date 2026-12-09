"""Axis Learning's household as a mount (`backend.axis`): its guides at `/axis/`, read through Axis's own server for
the household the run acts for, only in Axis's calls; the `axis` memory scope; and the `axis-learning` profile group,
which keeps a tenant of its own."""

import io
import json
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

pytest.importorskip("deepagents")

from langchain.agents import create_agent  # noqa: E402
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel  # noqa: E402
from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402

from agent_harness.agents import AgentVersion, Memory  # noqa: E402
from agent_harness.agents.profiles import definitions, install_profiles  # noqa: E402
from agent_harness.backend.axis import AxisBackend, AxisRefusal, AxisServer, household_of, run_household  # noqa: E402
from agent_harness.settings import HarnessSettings  # noqa: E402

HOME = "11111111-2222-3333-4444-555555555555"
GUIDES = [{"id": "w42-regions", "title": "North Carolina's three regions", "subject": "Social Studies",
           "week": "2026-W42", "status": "ready", "updated": "2026-10-12T20:00:00Z"},
          {"id": "w42-spelling", "title": "Spelling", "status": "draft (writing)"}]
DOCS = {"w42-regions": {"id": "w42-regions", "title": "North Carolina's three regions",
                        "sections": [{"id": "learn", "title": "The Piedmont"}]},
        "w42-spelling": {"id": "w42-spelling", "title": "Spelling", "draft": {"status": "writing"}}}


class Response(io.BytesIO):
    def __init__(self, body, kind="application/json"):
        super().__init__(body)
        self.headers = {"Content-Type": kind}


class Axis:
    """Axis's internal read API in miniature: the opener the server's requests go to."""

    def __init__(self, fail=None):
        self.fail, self.asked = fail, []

    def __call__(self, request, timeout):
        self.asked.append((request.full_url, request.get_header("Authorization"), request.get_header("X-axis-household")))
        if self.fail == "key":
            raise HTTPError(request.full_url, 401, "unauthorized", {}, None)
        if self.fail == "down":
            raise URLError("connection refused")
        path = request.full_url.removeprefix("http://axis")
        if path == "/harness/guides":
            return Response(json.dumps({"guides": GUIDES}).encode())
        for gid, doc in DOCS.items():
            if path == f"/harness/guides/{gid}":
                return Response(json.dumps(doc).encode())
        raise HTTPError(request.full_url, 404, "not found", {}, None)


def server(axis=None):
    return AxisServer("http://axis/", "harness-key", opener=axis or Axis(), household=lambda: HOME)


def runtime(acting_for):
    return SimpleNamespace(server_info=SimpleNamespace(user={"acting_for": acting_for}))


def test_a_run_reads_only_the_household_its_axis_call_names():
    assert household_of(runtime(f"axis-learning/{HOME}")) == HOME
    for other in ("platform:axis-learning", "axis-learning/not-a-household", f"quantlay/{HOME}", "leo@example.com"):
        with pytest.raises(AxisRefusal, match="only in Axis Learning's calls for a household"):
            household_of(runtime(other))
    with pytest.raises(AxisRefusal, match="only in Axis Learning's calls"):
        run_household()                                              # outside a run: nobody to read for


def test_the_guides_are_files():
    axis = Axis()
    files = AxisBackend(server(axis))
    assert [e["path"] for e in files.ls("/").entries] == ["/README.md", "/guides/"]
    assert [e["path"] for e in files.ls("/guides/").entries] == ["/guides/w42-regions.json", "/guides/w42-spelling.json"]
    readme = files.read("/README.md").file_data["content"]
    assert "`guides/w42-regions.json`: North Carolina's three regions (Social Studies · 2026-W42 · ready)" in readme
    guide = json.loads(files.read("/guides/w42-regions.json").file_data["content"])
    assert guide["sections"][0]["title"] == "The Piedmont"
    assert "not found" in files.read("/guides/w42-missing.json").error
    assert "not found" in files.read("/elsewhere.txt").error
    assert {m["path"] for m in files.grep("Piedmont").matches} == {"/guides/w42-regions.json"}
    assert [m["path"] for m in files.glob("**/*.json").matches] == ["/guides/w42-regions.json", "/guides/w42-spelling.json"]
    assert files.download_files(["/guides/w42-spelling.json"])[0].content.startswith(b"{")
    assert {(key, home) for _, key, home in axis.asked} == {("Bearer harness-key", HOME)}  # Axis's key, the run's home


def test_what_axis_refuses_is_the_operations_error():
    assert AxisBackend(server(Axis(fail="key"))).ls("/").error == "Axis refused the harness's key"
    assert AxisBackend(server(Axis(fail="down"))).read("/guides/w42-regions.json").error == "Axis can't be reached"


def record(*scopes, **metadata):
    return AgentVersion(agent_id="axis-omni", kind="deep-agent", description="d", model="nemotron-3-nano-omni",
                        memory=scopes, metadata=metadata)


def test_the_scopes_mount_read_only_with_axis_named(monkeypatch):
    settings = HarnessSettings(axis_url="http://axis/", axis_key="harness-key")
    backend = Memory(settings=settings).contribute(SimpleNamespace(agent=record("axis"), backend=None)).backend
    mounts = backend.mounts.mounts
    assert isinstance(mounts["/axis/"].backend, AxisBackend) and not mounts["/axis/"].writable
    assert "read-only" in backend.write("/axis/guides/new.json", "{}").error
    for unnamed in (HarnessSettings(), HarnessSettings(axis_url="http://axis/")):           # no URL, or no key
        empty = Memory(settings=unnamed).contribute(SimpleNamespace(agent=record("axis"), backend=None))
        assert "/axis/" not in empty.backend.mounts.mounts
    named = Memory(settings=HarnessSettings(axis_key="harness-key")).contribute(
        SimpleNamespace(agent=record("axis", axis_url="http://elsewhere/"), backend=None))
    assert named.backend.mounts.mounts["/axis/"].backend.server.url == "http://elsewhere"   # the record's own URL


class Reads(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def test_an_axis_run_reads_its_households_guides_with_read_file():
    from deepagents.backends import StateBackend
    from deepagents.middleware.filesystem import FilesystemMiddleware

    from agent_harness.backend import HarnessBackend, MountTable
    axis = Axis()
    live = AxisServer("http://axis/", "harness-key", opener=axis)                # whom for: the run's own runtime
    backend = HarnessBackend(MountTable(StateBackend(), {"/axis/": AxisBackend(live)}))

    def run(acting_for):
        model = Reads(messages=iter([
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "read_file",
                                               "args": {"file_path": "/axis/guides/w42-regions.json"}}]),
            AIMessage(content="done")]))
        agent = create_agent(model=model, middleware=[FilesystemMiddleware(backend=backend)])
        user = SimpleNamespace(identity=acting_for, tenant_id="axis-learning-lab", acting_for=acting_for,
                               kind="platform", display_name="", permissions=[], is_authenticated=True)
        out = agent.invoke({"messages": [{"role": "user", "content": "Read the regions guide."}]},
                           {"configurable": {"langgraph_auth_user": user}})
        return next(m for m in out["messages"] if isinstance(m, ToolMessage)).text

    assert "The Piedmont" in run(f"axis-learning/{HOME}") and axis.asked[-1][2] == HOME
    assert "only in Axis Learning's calls for a household" in run("leo@example.com")


def test_the_axis_group_keeps_a_tenant_of_its_own():
    from langgraph.store.memory import InMemoryStore
    found = {a.agent_id: a for a in definitions(["axis-learning"], tenant="axis-learning-lab")}
    assert set(found) == {"axis-omni", "axis-lightning"}
    assert found["axis-omni"].memory == found["axis-lightning"].memory == ("project", "axis")
    assert found["axis-omni"].tools == () and found["axis-omni"].metadata["audience"] == "axis-learning-household"
    with pytest.raises(ValueError, match="Axis Learning's households need separate tenants"):
        install_profiles(InMemoryStore(), [{"tenant": "axis-learning-lab", "profiles": ["axis-learning", "general"]}])
