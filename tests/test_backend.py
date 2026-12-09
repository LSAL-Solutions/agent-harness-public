import asyncio

import pytest

pytest.importorskip("deepagents")

from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse, _supports_delete
from deepagents.backends.sandbox import BaseSandbox
from langgraph.store.memory import InMemoryStore

from agent_harness.backend import HarnessBackend, Mount, MountTable, namespace

EVIDENCE, ARTIFACTS, MEMORIES, SCRATCH = ("t", "evidence", "goal", "task"), ("t", "attempt", "a1"), ("t", "team", "research"), ("t", "scratch")


def mounts(store, default=None):
    return MountTable(default or StoreBackend(store=store, namespace=namespace(*SCRATCH)), {
        "/inputs/": Mount(StoreBackend(store=store, namespace=namespace(*EVIDENCE)), writable=False),
        "/artifacts/": StoreBackend(store=store, namespace=namespace(*ARTIFACTS)),
        "/memories/": StoreBackend(store=store, namespace=namespace(*MEMORIES)),
    })


def stored(store, ns):
    return sorted(item.key for item in store.search(ns))


def reading_graph(backend, *, with_files=False):
    from langgraph.graph import END, START, MessagesState, StateGraph
    from langgraph.prebuilt import ToolNode

    from agent_harness.agents.capabilities import reading_tools

    if with_files:
        class ReadingState(MessagesState):
            files: dict

        state = ReadingState
    else:
        state = MessagesState
    graph = StateGraph(state)
    graph.add_node("tools", ToolNode(reading_tools(backend)))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    return graph.compile()


def tool_call(name, args, call_id):
    from langchain_core.messages import AIMessage

    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def tool_result(state):
    from langchain_core.messages import ToolMessage

    return next(message.content for message in state["messages"] if isinstance(message, ToolMessage))


class Sandbox(BaseSandbox):
    def __init__(self):
        self.commands = []

    @property
    def id(self):
        return "fixture"

    def execute(self, command, *, timeout=None):
        self.commands.append(command)
        return ExecuteResponse(output="ran: " + command, exit_code=0)

    def upload_files(self, files):
        return [FileUploadResponse(path=p) for p, _ in files]

    def download_files(self, paths):
        return [FileDownloadResponse(path=p, content=b"") for p in paths]


def test_each_prefix_routes_to_its_own_store_namespace():
    store = InMemoryStore()
    backend = HarnessBackend(mounts(store))
    assert isinstance(backend, CompositeBackend) and _supports_delete(backend)
    for path, text in (("/artifacts/report.md", "report"), ("/memories/fact.md", "fact"), ("/notes.md", "notes")):
        assert backend.write(path, text).error is None
        assert backend.read(path).file_data["content"] == text
    assert stored(store, ARTIFACTS) == ["/report.md"] and stored(store, MEMORIES) == ["/fact.md"]
    assert stored(store, SCRATCH) == ["/notes.md"] and stored(store, EVIDENCE) == []


def test_a_read_only_mount_refuses_every_change_and_still_reads():
    store = InMemoryStore()
    StoreBackend(store=store, namespace=namespace(*EVIDENCE)).write("/brief.md", "evidence")
    backend = HarnessBackend(mounts(store))
    assert backend.read("/inputs/brief.md").file_data["content"] == "evidence"
    for result in (backend.write("/inputs/new.md", "x"), backend.edit("/inputs/brief.md", "evidence", "forged"),
                   backend.delete("/inputs/brief.md"), backend.upload_files([("/inputs/up.md", b"x")])[0]):
        assert "/inputs/ is read-only" in result.error
    assert stored(store, EVIDENCE) == ["/brief.md"] and backend.read("/inputs/brief.md").file_data["content"] == "evidence"


def test_delete_works_on_the_default_mount_only():
    store = InMemoryStore()
    backend = HarnessBackend(mounts(store))
    backend.write("/artifacts/report.md", "cited")
    backend.write("/scratch.md", "draft")
    assert "can't be deleted" in backend.delete("/artifacts/report.md").error
    assert backend.read("/artifacts/report.md").file_data["content"] == "cited"
    assert backend.delete("/scratch.md").error is None and stored(store, SCRATCH) == []


@pytest.mark.parametrize("path", ["notes.md", "/a/../etc/passwd", "/./x", "/x\x00y", "/x\\y", "/" + "a" * 600])
def test_malformed_paths_are_refused_before_any_store_is_touched(path):
    store = InMemoryStore()
    backend = HarnessBackend(mounts(store))
    assert backend.write(path, "x").error and backend.read(path).error and backend.ls(path).error
    assert all(stored(store, ns) == [] for ns in (EVIDENCE, ARTIFACTS, MEMORIES, SCRATCH))


def test_writes_over_the_budget_are_refused_and_batches_keep_their_order():
    store = InMemoryStore()
    backend = HarnessBackend(mounts(store), max_file_bytes=16)
    assert "limited to 16" in backend.write("/artifacts/big.md", "x" * 17).error
    assert backend.write("/artifacts/fits.md", "x" * 16).error is None
    results = backend.upload_files([("/artifacts/a.md", b"ok"), ("/artifacts/b.md", b"x" * 17), ("/inputs/c.md", b"ok"),
                                    ("relative.md", b"ok"), ("/artifacts/d.md", b"ok")])
    assert [r.path for r in results] == ["/artifacts/a.md", "/artifacts/b.md", "/inputs/c.md", "relative.md", "/artifacts/d.md"]
    assert [bool(r.error) for r in results] == [False, True, True, True, False]
    assert stored(store, ARTIFACTS) == ["/a.md", "/d.md", "/fits.md"]
    downloads = backend.download_files(["/artifacts/a.md", "/a/../b"])
    assert downloads[0].content == b"ok" and downloads[1].error and downloads[1].content is None
    # Deep Agents' own offloads are over any limit by nature: a tool result too big for context, the history
    # summarization moves out. Refusing them would keep the result in context, or lose the history.
    assert backend.write("/large_tool_results/call-1", "x" * 17).error is None
    assert backend.write("/conversation_history/thread.md", "x" * 17).error is None
    assert "limited to 16" in backend.write("/large_tool_results.md", "x" * 17).error


def test_commands_run_in_the_default_sandbox():
    store, sandbox = InMemoryStore(), Sandbox()
    backend = HarnessBackend(mounts(store, default=sandbox))
    assert backend.execute("echo hi").output == "ran: echo hi" and sandbox.commands == ["echo hi"]
    assert backend.write("/artifacts/report.md", "first").error is None and stored(store, ARTIFACTS) == ["/report.md"]


def test_the_async_twins_apply_the_same_checks():
    async def run():
        store = InMemoryStore()
        backend = HarnessBackend(mounts(store), max_file_bytes=8)
        assert "read-only" in (await backend.awrite("/inputs/x.md", "x")).error
        assert "limited to 8" in (await backend.awrite("/artifacts/x.md", "x" * 9)).error
        assert (await backend.awrite("/artifacts/x.md", "fine")).error is None
        assert (await backend.aread("/artifacts/x.md")).file_data["content"] == "fine"
        assert "can't be deleted" in (await backend.adelete("/artifacts/x.md")).error
        uploads = await backend.aupload_files([("/artifacts/y.md", b"y"), ("/inputs/z.md", b"z")])
        assert uploads[0].error is None and "read-only" in uploads[1].error
        assert "is not an absolute path" in (await backend.als("relative")).error
    asyncio.run(run())


def test_rubric_reading_tools_list_and_search_mounts_without_files_channel():
    store = InMemoryStore()
    StoreBackend(store=store, namespace=namespace(*MEMORIES)).write("/team/skill-evals.md", "mounted rubric needle")
    backend = HarnessBackend(mounts(store, default=StateBackend()))
    graph = reading_graph(backend)
    ls = tool_result(graph.invoke({"messages": [tool_call("ls", {"path": "/"}, "ls-sync")]}))
    grep = tool_result(graph.invoke({"messages": [tool_call("grep", {"pattern": "needle"}, "grep-sync")]}))
    glob = tool_result(graph.invoke({"messages": [tool_call("glob", {"pattern": "*.md"}, "glob-sync")]}))
    assert "/inputs/" in ls and "/memories/" in ls
    assert "/memories/team/skill-evals.md" in grep
    assert "/memories/team/skill-evals.md" in glob
    assert "mounted rubric needle" in tool_result(graph.invoke({
        "messages": [tool_call("read_file", {"file_path": "/memories/team/skill-evals.md"}, "read-sync")]}))

    async def run_async():
        ls_result = tool_result(await graph.ainvoke({"messages": [tool_call("ls", {"path": "/"}, "ls-async")]}))
        grep_result = tool_result(await graph.ainvoke({"messages": [tool_call("grep", {"pattern": "needle"}, "grep-async")]}))
        glob_result = tool_result(await graph.ainvoke({"messages": [tool_call("glob", {"pattern": "*.md"}, "glob-async")]}))
        assert "/inputs/" in ls_result and "/memories/" in ls_result
        assert "/memories/team/skill-evals.md" in grep_result
        assert "/memories/team/skill-evals.md" in glob_result
        assert "mounted rubric needle" in tool_result(await graph.ainvoke({
            "messages": [tool_call("read_file", {"file_path": "/memories/team/skill-evals.md"}, "read-async")]}))

    asyncio.run(run_async())


def test_rubric_reading_tools_keep_state_files_when_files_channel_is_present():
    store = InMemoryStore()
    backend = HarnessBackend(mounts(store, default=StateBackend()))
    graph = reading_graph(backend, with_files=True)
    state = {"content": "state needle", "encoding": "utf-8"}
    ls = tool_result(graph.invoke({"messages": [tool_call("ls", {"path": "/"}, "state-ls")],
                                  "files": {"/state.txt": state}}))
    grep = tool_result(graph.invoke({"messages": [tool_call("grep", {"pattern": "needle"}, "state-grep")],
                                    "files": {"/state.txt": state}}))
    assert "/state.txt" in ls
    assert "/state.txt" in grep


def test_unrelated_default_backend_errors_still_propagate():
    class BrokenStateBackend(StateBackend):
        def ls(self, path):
            raise RuntimeError("backend unavailable")

    backend = HarnessBackend(mounts(InMemoryStore(), default=BrokenStateBackend()))
    with pytest.raises(RuntimeError, match="backend unavailable"):
        backend.ls("/")


def test_namespaces_and_mount_prefixes_are_checked_when_built():
    assert namespace("tenant", "team", "research")(None) == ("tenant", "team", "research")
    for bad in (("t", "a/b"), ("t", "*"), ("t", ""), ("t", 3)):
        with pytest.raises(ValueError):
            namespace(*bad)
    for prefix in ("memories", "/memories", "/", "/a/../b/", "//x/"):
        with pytest.raises(ValueError):
            MountTable(StateBackend(), {prefix: StateBackend()})


def test_a_deep_agent_works_through_it_and_reads_its_refusals():
    from deepagents import create_deep_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, ToolMessage

    class Scripted(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    def call(name, **args):
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name + "-" + str(len(args))}])

    store = InMemoryStore()
    StoreBackend(store=store, namespace=namespace(*EVIDENCE)).write("/brief.md", "the evidence")
    model = Scripted(messages=iter([
        call("read_file", file_path="/inputs/brief.md"),
        call("write_file", file_path="/inputs/brief.md", content="forged"),
        call("write_file", file_path="/artifacts/report.md", content="a report"),
        AIMessage(content="done")]))
    agent = create_deep_agent(model=model, backend=HarnessBackend(mounts(store, default=StateBackend())))
    messages = agent.invoke({"messages": [{"role": "user", "content": "Summarize the brief."}]})["messages"]
    results = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert "the evidence" in results[0] and "read-only" in results[1] and "report" in results[2]
    assert stored(store, ARTIFACTS) == ["/report.md"] and messages[-1].content == "done"
