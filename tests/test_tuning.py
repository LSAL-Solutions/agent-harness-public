"""The harness tuning loop: failures in the runs' traces become issues, a closed issue that comes back reopens, and
the engineer proposes a fix with its regression test as a draft PR, which it never merges."""

import asyncio
import base64
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from langchain_core.messages import AIMessage
from langgraph.store.memory import InMemoryStore
from test_agents import Scripted

from agent_harness.agents import (
    AgentBuilder,
    AgentRegistry,
    AgentVersion,
    Build,
    Memory,
    Tuning,
)
from agent_harness.agents.profiles import definitions
from agent_harness.backend.namespaces import TRACES
from agent_harness.context import FLEET
from agent_harness.tuning import github, issues
from agent_harness.tuning.signals import Signal, signals
from agent_harness.tuning.tools import Edit, NewFile, tuning_tools

OMNI = "nemotron-3-nano-omni"
FAILED = ("read_page failed with TimeoutError, and may not have finished. Check before repeating a call that changes "
          "or sends something; try again, try another way, or say what you need.")


BASE = datetime.now(UTC) - timedelta(days=1)


def at(minutes=0):
    return (BASE + timedelta(minutes=minutes)).isoformat()


def trace(run_id, *, agent="researcher@3", status="success", error=None, messages=(), answers=(), started=None):
    return {"run_id": run_id, "thread_id": "t", "agent": agent, "agent_metadata": {}, "tenant": "estate-internal",
            "caller": "person", "platform": None, "started_at": started or at(), "ended_at": started or at(),
            "status": status, "error": error, "errors": [], "input": {}, "answers": list(answers),
            "messages": list(messages), "asked": []}


def keep(store, value, created_at):
    """A trace, kept as agent-protocol keeps it (its traces.py)."""
    path = f"/{created_at[:10]}/{value['agent'].partition('@')[0]}/{value['run_id']}.json"
    store.put(TRACES, path, {"content": json.dumps(value), "encoding": "utf-8", "created_at": created_at,
                             "modified_at": created_at, "ts": datetime.fromisoformat(created_at).timestamp()})
    return path


def tool_error(name="read_page"):
    return {"type": "tool", "name": name, "status": "error", "content": FAILED, "tool_call_id": "c1"}


# ---- signals ----

def test_each_kind_of_failure_is_a_signal_and_a_clean_run_has_none():
    assert signals(trace("ok", messages=[{"type": "human", "content": "hi"}, {"type": "ai", "content": "hello"}])) == []
    assert signals(trace("e", status="error", error="RuntimeError: the source is down")) == [
        Signal("run_error", "RuntimeError", "RuntimeError: the source is down")]
    [tool] = signals(trace("t", messages=[tool_error(), {"type": "ai", "content": "sorry"}]))
    assert (tool.kind, tool.detail) == ("tool_error", "read_page: TimeoutError")
    rejected, edited = signals(trace("a", answers=[
        {"tool": "send_email", "args": {"to": "x"}, "decision": {"type": "reject", "message": "wrong person"}},
        {"tool": "scale", "args": {"replicas": 9}, "decision": {"type": "edit",
                                                              "edited_action": {"name": "scale", "args": {"replicas": 2}}}},
        {"tool": "read_page", "args": {}, "decision": {"type": "approve"}}]))
    assert (rejected.kind, rejected.detail, edited.kind, edited.detail) == ("rejected", "send_email", "edited", "scale")
    assert "wrong person" in rejected.evidence
    limits = signals(trace("l", messages=[
        {"type": "ai", "content": "Model call limits exceeded: run limit (30/30)"},
        {"type": "tool", "name": "search", "status": "error",
         "content": "Tool call limit exceeded. Do not call 'search' again."}]))
    assert sorted((s.kind, s.detail) for s in limits) == [("call_limit", "model"), ("call_limit", "tool search")]
    assert signals(trace("x", messages=[{"type": "ai", "content": "", "invalid_tool_calls": [{"name": "grep"}]}])
                   )[0].kind == "invalid_tool_call"
    assert [s.kind for s in signals(trace("empty", messages=[{"type": "ai", "content": "  "}]))] == ["empty_answer"]


# ---- issues ----

def test_scans_group_failures_into_issues_once_and_a_closed_one_reopens_when_it_comes_back():
    store = InMemoryStore()
    keep(store, trace("r1", messages=[tool_error(), tool_error()]), at(1))     # once per trace, not per message
    keep(store, trace("r2", messages=[tool_error()]), at(2))
    keep(store, trace("r3", status="error", error="ValueError: bad route"), at(3))
    found = asyncio.run(issues.scan(store))
    assert found["scanned"] == 3 and len(found["new"]) == 2
    top = found["open"][0]
    assert (top["agent"], top["kind"], top["detail"], top["count"]) == ("researcher", "tool_error",
                                                                       "read_page: TimeoutError", 2)
    issue = asyncio.run(issues.read(store, f"/{top['id']}.json"))
    assert issue["traces"] == [f"/traces/{at(i)[:10]}/researcher/r{i}.json" for i in (1, 2)]
    assert asyncio.run(issues.scan(store))["scanned"] == 0                    # the cursor: nothing new
    asyncio.run(issues.update(store, top["id"], "closed", "fix merged"))
    other = next(i for i in found["new"] if i != top["id"])
    asyncio.run(issues.update(store, other, "dismissed", "the route was misconfigured on purpose"))
    keep(store, trace("r4", messages=[tool_error()], started=at(90)), datetime.now(UTC).isoformat())
    keep(store, trace("r5", status="error", error="ValueError: bad route"), datetime.now(UTC).isoformat())
    again = asyncio.run(issues.scan(store))
    assert again["reopened"] == [top["id"]]                                   # the regression came back
    reopened = asyncio.run(issues.read(store, f"/{top['id']}.json"))
    assert reopened["status"] == "open" and reopened["reopened"] == 1 and reopened["count"] == 3
    assert asyncio.run(issues.read(store, f"/{other}.json"))["status"] == "dismissed"
    with pytest.raises(ValueError):
        asyncio.run(issues.update(store, top["id"], "fixed"))


def test_a_heldout_eval_run_is_never_read_and_is_counted_as_skipped():
    store = InMemoryStore()
    held = {**trace("h1", messages=[tool_error()]), "metadata": {"eval_split": "heldout", "dataset": "ask-grounding"}}
    dev = {**trace("d1", messages=[tool_error()]), "metadata": {"eval_split": "dev", "dataset": "ask-grounding"}}
    keep(store, held, at(1))
    keep(store, {**trace("h2", status="error", error="ValueError: only the held-out run saw this"),
                 "metadata": {"eval_split": "heldout"}}, at(2))
    keep(store, dev, at(3))
    keep(store, trace("plain", messages=[tool_error()]), at(4))                  # no metadata at all: scanned as before
    found = asyncio.run(issues.scan(store))
    assert found["scanned"] == 4 and found["skipped_heldout"] == 2
    [issue] = found["open"]
    assert issue["detail"] == "read_page: TimeoutError" and issue["count"] == 2           # the dev run and the plain one
    stored = asyncio.run(issues.read(store, f"/{issue['id']}.json"))
    assert stored["traces"] == [f"/traces/{at(i)[:10]}/researcher/{r}.json" for i, r in ((3, "d1"), (4, "plain"))]
    assert not [i for i in asyncio.run(issues.issues(store)) if "held-out" in json.dumps(i)]    # nothing of it in any issue
    again = asyncio.run(issues.scan(store))                                       # the cursor moved past the skipped runs too
    assert again["scanned"] == 0 and again["skipped_heldout"] == 0


def test_old_traces_are_dropped_and_their_issues_keep_counting():
    store = InMemoryStore()
    keep(store, trace("old", messages=[tool_error()]), (datetime.now(UTC) - timedelta(days=40)).isoformat())
    found = asyncio.run(issues.scan(store, keep_days=30))
    assert found["dropped"] == 1 and found["open"][0]["count"] == 1
    assert store.search(TRACES) == []


# ---- draft PRs ----

class FakeGitHub:
    """GitHub's REST API for one repository, `o/r`. `branches` maps each branch to its head (by default only `main`,
    the default branch, at `head1`); `files` are the same at every head unless `files_at` has that head's own."""

    def __init__(self, files=None, branches=None, default="main", files_at=None):
        self.files = files or {"src/x.py": "def f():\n    return 1\n"}
        self.branches = {"main": "head1"} if branches is None else branches
        self.default, self.files_at = default, files_at or {}
        self.sent = []

    def __call__(self, request):
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        self.sent.append((method, path, body))
        if path == "/repos/o/r/installation":
            return httpx.Response(200, json={"id": 9})
        if path == "/app/installations/9/access_tokens":
            assert request.headers["authorization"].startswith("Bearer ey")    # a signed App assertion
            return httpx.Response(201, json={"token": "ghs_installation"})
        assert request.headers["authorization"] == "Bearer ghs_installation"
        if path == "/repos/o/r":
            return httpx.Response(200, json={"default_branch": self.default})
        if path.startswith("/repos/o/r/git/ref/heads/"):
            head = self.branches.get(path.removeprefix("/repos/o/r/git/ref/heads/"))
            if head is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"object": {"sha": head}})
        if path.startswith("/repos/o/r/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": f"tree-of-{path.rsplit('/', 1)[-1]}"}})
        if path.startswith("/repos/o/r/contents/"):
            name = path.removeprefix("/repos/o/r/contents/")
            files = self.files_at.get(request.url.params["ref"], self.files)
            if name not in files:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"content": base64.b64encode(files[name].encode()).decode()})
        if path == "/repos/o/r/git/trees":
            return httpx.Response(201, json={"sha": "tree2"})
        if path == "/repos/o/r/git/commits":
            return httpx.Response(201, json={"sha": "commit2"})
        if path == "/repos/o/r/git/refs":
            return httpx.Response(201, json={"ref": body["ref"]})
        if path == "/repos/o/r/pulls":
            return httpx.Response(201, json={"number": 7, "html_url": "https://github.com/o/r/pull/7"})
        return httpx.Response(404, json={"message": f"unexpected {method} {path}"})

    def posted(self, path):
        return [body for method, p, body in self.sent if method == "POST" and p == path]


def test_a_proposal_is_one_commit_on_a_new_branch_and_a_draft_pr():
    hub = FakeGitHub()
    pr = asyncio.run(github.propose(
        "ghs_installation", "o/r", branch="tuning/x", title="Return 2", body="why",
        edits=[{"path": "src/x.py", "old": "return 1", "new": "return 2"}],
        files=[{"path": "tests/test_x.py", "content": "def test_f(): ..."}], transport=httpx.MockTransport(hub)))
    assert pr == {"repo": "o/r", "number": 7, "url": "https://github.com/o/r/pull/7", "branch": "tuning/x",
                  "base": "main", "fallback": False}                           # no base asked: the default branch
    [tree] = hub.posted("/repos/o/r/git/trees")
    assert tree["base_tree"] == "tree-of-head1"
    assert {e["path"]: e["content"] for e in tree["tree"]} == {"src/x.py": "def f():\n    return 2\n",
                                                               "tests/test_x.py": "def test_f(): ..."}
    assert hub.posted("/repos/o/r/git/commits") == [{"message": "Return 2", "tree": "tree2", "parents": ["head1"]}]
    assert hub.posted("/repos/o/r/git/refs") == [{"ref": "refs/heads/tuning/x", "sha": "commit2"}]
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["draft"] is True and opened["base"] == "main" and opened["head"] == "tuning/x"
    assert not [p for _, p, _ in hub.sent if "merge" in p]                   # it never merges


def propose(hub, base, **kwargs):
    return asyncio.run(github.propose(
        "ghs_installation", "o/r", branch="tuning/x", title="Return 2", body="why", base=base,
        edits=[{"path": "src/x.py", "old": "return 1", "new": "return 2"}], transport=httpx.MockTransport(hub),
        **kwargs))


def test_a_proposal_is_cut_from_the_bases_head_and_its_pr_targets_and_names_the_base():
    hub = FakeGitHub({"src/x.py": "return 1\n"}, branches={"main": "main1", "development": "dev1"},
                     files_at={"main1": {"src/x.py": "return 1\nreturn 1\n"}})   # main has it twice, development once
    pr = propose(hub, "development")
    assert pr["base"] == "development" and pr["fallback"] is False
    [tree] = hub.posted("/repos/o/r/git/trees")
    assert tree["base_tree"] == "tree-of-dev1"                                # development's tree, not main's
    assert [e["content"] for e in tree["tree"]] == ["return 2\n"]            # the edit applied to development's file
    assert hub.posted("/repos/o/r/git/commits") == [{"message": "Return 2", "tree": "tree2", "parents": ["dev1"]}]
    assert hub.posted("/repos/o/r/git/refs") == [{"ref": "refs/heads/tuning/x", "sha": "commit2"}]
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["draft"] is True and opened["base"] == "development" and opened["head"] == "tuning/x"
    assert opened["body"].startswith("why") and opened["body"].endswith("Base branch: `development`.")
    assert ("GET", "/repos/o/r", None) not in hub.sent                        # the default branch wasn't needed


def test_a_repository_without_the_base_falls_back_to_its_default_branch_and_says_so():
    hub = FakeGitHub(default="trunk", branches={"trunk": "trunk1"})
    pr = propose(hub, "development")
    assert pr == {"repo": "o/r", "number": 7, "url": "https://github.com/o/r/pull/7", "branch": "tuning/x",
                  "base": "trunk", "fallback": True}
    assert hub.posted("/repos/o/r/git/commits") == [{"message": "Return 2", "tree": "tree2", "parents": ["trunk1"]}]
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["draft"] is True and opened["base"] == "trunk"
    assert "`development` doesn't exist in `o/r`" in opened["body"]
    assert "merging it lands on `trunk` directly" in opened["body"]
    assert propose(FakeGitHub(), "main")["fallback"] is False                 # `main` is there, the default or not


def test_only_a_missing_base_falls_back_and_a_lookup_that_fails_still_fails():
    denied = httpx.MockTransport(lambda request: httpx.Response(403, json={"message": "Resource not accessible"}))
    with pytest.raises(httpx.HTTPStatusError, match="403"):
        asyncio.run(github.propose("ghs_installation", "o/r", branch="b", title="t", body="", base="development",
                                   edits=[{"path": "src/x.py", "old": "a", "new": "b"}], transport=denied))


def test_a_base_that_is_not_a_branch_name_is_refused_before_any_request():
    hub = FakeGitHub()
    for bad in ("", "a b", "../main", "x?y", "-d"):
        with pytest.raises(github.ProposalError, match="a branch name"):
            propose(hub, bad)
    assert hub.sent == []


def test_a_proposal_that_cannot_apply_writes_nothing():
    for edits, files, problem in (
            ([{"path": "src/x.py", "old": "return", "new": "x"}], [], "appears 2 times"),
            ([{"path": "src/y.py", "old": "a", "new": "b"}], [], "doesn't exist"),
            ([], [{"path": "src/x.py", "content": "x"}], "already exists"),
            ([{"path": "../etc/x", "old": "a", "new": "b"}], [], "inside the repository")):
        hub = FakeGitHub({"src/x.py": "return 1\nreturn 2\n"})
        with pytest.raises(github.ProposalError, match=problem):
            asyncio.run(github.propose("ghs_installation", "o/r", branch="b", title="t", body="", edits=edits,
                                       files=files, transport=httpx.MockTransport(hub)))
        assert not [m for m, *_ in hub.sent if m == "POST"]


# ---- the engineer ----

def app_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


def engineer(store, script, env, transport=None):
    registry = AgentRegistry(store)
    registry.save(AgentVersion(agent_id="harness-engineer", kind="deep-agent", description="Tunes the harness.",
                               model=OMNI, tools=("harness.tuning",), memory=("traces", "issues")))
    model = Scripted(messages=iter(script))
    return AgentBuilder(registry, FLEET, [Memory(), Tuning(env, transport=transport)], store=store,
                        model_for=lambda card: model).build("harness-engineer")


def run(graph):
    return asyncio.run(graph.ainvoke({"messages": [{"role": "user", "content": "Scan and work the open issues."}]}))


def tool_results(result):
    return {m.name: m.text for m in result["messages"] if m.type == "tool"}


def test_the_engineer_scans_reads_a_trace_and_opens_a_draft_pr_for_review():
    store = InMemoryStore()
    path = keep(store, trace("r1", messages=[tool_error()]), at(1))
    issue = issues.issue_id("researcher", Signal("tool_error", "read_page: TimeoutError", ""))
    fix = {"issue_id": issue, "repo": "o/r", "title": "Retry read_page's timeouts",
           "diagnosis": "src/x.py:2 returns before the retry.",
           "edits": [{"path": "src/x.py", "old": "return 1", "new": "return 2"}],
           "new_files": [{"path": "tests/test_x.py", "content": "def test_f(): ..."}]}
    script = [AIMessage(content="", tool_calls=[{"id": "c1", "name": "scan_traces", "args": {}}]),
              AIMessage(content="", tool_calls=[{"id": "c2", "name": "read_file", "args": {"file_path": f"/traces{path}"}}]),
              AIMessage(content="", tool_calls=[{"id": "c3", "name": "write_file",
                                                 "args": {"file_path": f"/traces{path}", "content": "{}"}}]),
              AIMessage(content="", tool_calls=[{"id": "c4", "name": "propose_fix", "args": fix}]),
              AIMessage(content="Proposed.")]
    hub = FakeGitHub(branches={"main": "head1", "development": "dev1"})
    env = {"HARNESS_GITHUB_APP_ID": "1", "HARNESS_GITHUB_APP_KEY": app_key(), "HARNESS_TUNING_REPOS": "o/r"}
    result = run(engineer(store, script, env, httpx.MockTransport(hub)))
    said = tool_results(result)
    assert json.loads(said["scan_traces"])["open"][0]["id"] == issue
    assert "read_page failed with TimeoutError" in said["read_file"]          # the trace, read at /traces/
    assert said["write_file"] == "/traces/ is read-only"
    assert said["propose_fix"] == "Opened draft PR https://github.com/o/r/pull/7 for review, against `development`."
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["draft"] is True and issue in opened["body"] and "never merges" in opened["body"]
    assert opened["base"] == "development"                                    # the default base, with none set
    kept = asyncio.run(issues.read(store, f"/{issue}.json"))
    assert kept["status"] == "proposed" and kept["fix"]["url"] == "https://github.com/o/r/pull/7"
    assert kept["fix"]["base"] == "development" and kept["fix"]["fallback"] is False


def test_without_an_app_the_proposal_stays_in_its_issue_and_a_fix_needs_its_test():
    store = InMemoryStore()
    keep(store, trace("r1", messages=[tool_error()]), at(1))
    asyncio.run(issues.scan(store))
    issue = issues.issue_id("researcher", Signal("tool_error", "read_page: TimeoutError", ""))
    untested = {"issue_id": issue, "repo": "o/r", "title": "t", "diagnosis": "d",
                "edits": [{"path": "src/x.py", "old": "return 1", "new": "return 2"}], "new_files": []}
    tested = {**untested, "new_files": [{"path": "tests/test_x.py", "content": "def test_f(): ..."}]}
    elsewhere = {**tested, "repo": "someone/else"}
    script = [AIMessage(content="", tool_calls=[{"id": "c1", "name": "propose_fix", "args": untested}]),
              AIMessage(content="", tool_calls=[{"id": "c2", "name": "propose_fix", "args": elsewhere}]),
              AIMessage(content="", tool_calls=[{"id": "c3", "name": "propose_fix", "args": tested}]),
              AIMessage(content="done")]
    result = run(engineer(store, script, {"HARNESS_TUNING_REPOS": "o/r"}))
    answers = [m.text for m in result["messages"] if m.type == "tool"]
    assert answers[0] == "Not opened: add the regression test (under tests/) that fails without the fix"
    assert answers[1] == "Not opened: a fix goes to one of o/r"
    assert answers[2].startswith("Kept in the issue, not opened (no GitHub App")
    kept = asyncio.run(issues.read(store, f"/{issue}.json"))
    assert kept["status"] == "proposed" and kept["fix"]["url"] is None
    assert kept["fix"]["edits"] == untested["edits"]


# The tool itself, called without a model: `propose_fix.coroutine` is the function the model's call runs.

def proposing(env, hub, repo="o/r", app=True):
    """Run `propose_fix` for a fresh issue (with a GitHub App, unless `app` is false); returns what it answered and
    the issue as the store kept it."""
    store = InMemoryStore()
    keep(store, trace("r1", messages=[tool_error()]), at(1))
    asyncio.run(issues.scan(store))
    issue = issues.issue_id("researcher", Signal("tool_error", "read_page: TimeoutError", ""))
    key = {"HARNESS_GITHUB_APP_ID": "1", "HARNESS_GITHUB_APP_KEY": app_key()} if app else {}
    _, _, propose_fix = tuning_tools({**key, **env}, transport=httpx.MockTransport(hub))
    said = asyncio.run(propose_fix.coroutine(
        issue_id=issue, repo=repo, title="Return 2", diagnosis="src/x.py:2 returns early.",
        edits=[Edit(path="src/x.py", old="return 1", new="return 2")],
        new_files=[NewFile(path="tests/test_x.py", content="def test_f(): ...")], runtime=SimpleNamespace(store=store)))
    return said, asyncio.run(issues.read(store, f"/{issue}.json"))


BOTH = {"main": "head1", "development": "dev1"}


def test_a_fix_goes_to_development_unless_the_loop_is_told_another_base():
    for env in ({"HARNESS_TUNING_REPOS": "o/r"}, {"HARNESS_TUNING_REPOS": "o/r", "HARNESS_TUNING_BASE": "  "}):
        hub = FakeGitHub(branches=BOTH)
        said, kept = proposing(env, hub)
        assert said == "Opened draft PR https://github.com/o/r/pull/7 for review, against `development`."
        assert hub.posted("/repos/o/r/git/commits")[0]["parents"] == ["dev1"]
        [opened] = hub.posted("/repos/o/r/pulls")
        assert opened["base"] == "development" and "Base branch: `development`." in opened["body"]
        assert kept["status"] == "proposed" and kept["fix"]["base"] == "development" and not kept["fix"]["fallback"]
    # the base can be set, and `main` still works: the fix is made from main's head though development exists
    hub = FakeGitHub(branches=BOTH)
    said, kept = proposing({"HARNESS_TUNING_REPOS": "o/r", "HARNESS_TUNING_BASE": "main"}, hub)
    assert said == "Opened draft PR https://github.com/o/r/pull/7 for review, against `main`."
    assert hub.posted("/repos/o/r/git/commits")[0]["parents"] == ["head1"]
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["base"] == "main" and opened["body"].endswith("Base branch: `main`.")
    assert kept["fix"]["base"] == "main" and kept["fix"]["fallback"] is False
    hub = FakeGitHub(branches={"main": "head1", "release": "rel1"})
    said, _ = proposing({"HARNESS_TUNING_REPOS": "o/r", "HARNESS_TUNING_BASE": "release"}, hub)
    assert said.endswith("against `release`.") and hub.posted("/repos/o/r/pulls")[0]["base"] == "release"


def test_without_a_development_branch_the_fix_still_opens_on_the_default_branch_and_says_so():
    hub = FakeGitHub()                                                        # only main
    said, kept = proposing({"HARNESS_TUNING_REPOS": "o/r"}, hub)
    assert said == ("Opened draft PR https://github.com/o/r/pull/7 for review, against `main`, the default branch: "
                    "`development` doesn't exist in o/r, so merging it lands there directly.")
    [opened] = hub.posted("/repos/o/r/pulls")
    assert opened["draft"] is True and opened["base"] == "main"
    assert "`development` doesn't exist in `o/r`" in opened["body"] and "lands on `main` directly" in opened["body"]
    assert hub.posted("/repos/o/r/git/commits")[0]["parents"] == ["head1"]
    assert kept["status"] == "proposed" and kept["fix"]["base"] == "main" and kept["fix"]["fallback"] is True
    said, _ = proposing({"HARNESS_TUNING_REPOS": "o/r", "HARNESS_TUNING_BASE": "main"}, FakeGitHub())
    assert said.endswith("against `main`.")                                   # asked for main, got main: no fallback


def test_the_repositories_a_fix_may_go_to_are_the_lsal_solutions_ones_by_default():
    hub = FakeGitHub()
    for elsewhere in ("o/r", "lcoleman0422/agent-harness", "lcoleman0422/agent-protocol"):
        said, _ = proposing({}, hub, repo=elsewhere, app=False)
        assert said == "Not opened: a fix goes to one of LSAL-Solutions/agent-harness, LSAL-Solutions/agent-protocol"
    for repo in ("LSAL-Solutions/agent-harness", "LSAL-Solutions/agent-protocol"):
        said, kept = proposing({}, hub, repo=repo, app=False)                 # allowed: it goes on, to need the App
        assert said.startswith("Kept in the issue, not opened (no GitHub App")
        assert kept["fix"]["repo"] == repo and kept["fix"]["base"] == "development" and kept["fix"]["url"] is None
    said, _ = proposing({"HARNESS_TUNING_REPOS": "o/r"}, hub, repo="LSAL-Solutions/agent-harness", app=False)
    assert said == "Not opened: a fix goes to one of o/r"                     # the variable still replaces the default
    assert hub.sent == []


def test_the_scopes_mount_read_only_and_the_profile_installs_the_engineer():
    agent = AgentVersion(agent_id="harness-engineer", kind="deep-agent", description="d", model=OMNI,
                         memory=("traces", "issues"))
    made = Memory().contribute(Build(agent, FLEET[OMNI], None))
    assert {"/traces/", "/issues/"} <= set(made.backend.routes)
    assert not made.backend.mounts.mount("/traces/").writable and not made.backend.mounts.mount("/issues/").writable
    [record] = definitions(["harness"], tenant="estate-internal",
                           tools={"harness-engineer": ["harness.tuning", "mcp.github.*"]},
                           models={"harness-engineer": "nemotron-3-super"})
    assert record.agent_id == "harness-engineer" and record.model == "nemotron-3-super"
    assert set(record.memory) == {"traces", "issues", "project", "agent", "library"}
    assert record.libraries() == ("engineering",)
    assert "propose_fix" in record.instructions and "never merge" in record.instructions
    assert "`LSAL-Solutions/agent-harness`" in record.instructions and "lcoleman0422" not in record.instructions
    assert "on `development`" in record.instructions                          # it reads the source where the fix lands
    assert "Merged into its base branch (`development`" in record.instructions   # that merge closes the issue
