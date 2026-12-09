import json
import subprocess
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from agent_harness.backend import AgentSandbox, HarnessBackend, MountTable, ToolCallScope


class LocalSandbox:
    """The k8s_agent_sandbox.Sandbox surface AgentSandbox uses, run on this machine: commands in the root, files
    relative to it, as sandboxd does."""

    claim_name = "local"

    def __init__(self, root):
        self.root, self.ran = root, []
        self.commands = SimpleNamespace(run=self._run)
        self.files = SimpleNamespace(read=lambda p: (root / p).read_bytes(), exists=lambda p: (root / p).exists(),
                                     write=self._write)

    def _run(self, command, timeout=60):
        self.ran.append(command)
        done = subprocess.run(["/bin/sh", "-c", command], cwd=self.root, capture_output=True, text=True, timeout=timeout)
        return SimpleNamespace(stdout=done.stdout, stderr=done.stderr, exit_code=done.returncode)

    def _write(self, path, content):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(content.encode() if isinstance(content, str) else content)


def in_call(call_id, run):
    return ToolCallScope().wrap_tool_call(SimpleNamespace(tool_call={"id": call_id}), lambda _request: run())


def test_the_file_tools_work_in_the_workspace_and_say_where_it_is(tmp_path):
    sandbox = AgentSandbox(LocalSandbox(tmp_path), root=str(tmp_path))
    notes = f"{tmp_path}/notes/today.md"
    assert sandbox.write(notes, "hello sandbox").error is None
    assert sandbox.read(notes).file_data["content"] == "hello sandbox"
    assert sandbox.edit(notes, "sandbox", "workspace").occurrences == 1
    assert [m["path"] for m in sandbox.grep("workspace", str(tmp_path)).matches] == [notes]
    assert [m["path"] for m in sandbox.glob("**/*.md", str(tmp_path)).matches] == [notes]
    assert sandbox.download_files([notes])[0].content == b"hello workspace"
    outside = sandbox.write("/etc/elsewhere.md", "x").error
    assert "outside" in outside and str(tmp_path) in outside


def test_output_past_the_budget_is_cut_and_marked(tmp_path):
    sandbox = AgentSandbox(LocalSandbox(tmp_path), root=str(tmp_path), max_output_bytes=10)
    result = sandbox.execute("printf '%050d' 0")
    assert result.truncated and result.output == "0" * 10 and result.exit_code == 0


def test_a_rerun_of_the_same_tool_call_returns_its_recorded_result(tmp_path):
    local = LocalSandbox(tmp_path)
    sandbox = AgentSandbox(local, root=str(tmp_path))
    count = "echo once >> ran.txt; wc -l < ran.txt"
    first = in_call("call-1", lambda: sandbox.execute(count))
    again = in_call("call-1", lambda: sandbox.execute(count))
    assert first.output.strip() == again.output.strip() == "1" and len(local.ran) == 1
    assert in_call("call-2", lambda: sandbox.execute(count)).output.strip() == "2"
    assert json.loads((tmp_path / ".harness/runs/call-1.json").read_text())["exit_code"] == 0


def test_each_command_a_tool_call_runs_has_its_own_record(tmp_path):
    local = LocalSandbox(tmp_path)
    sandbox = AgentSandbox(local, root=str(tmp_path))
    (tmp_path / "old.txt").write_text("x")
    assert in_call("d1", lambda: sandbox.delete(f"{tmp_path}/old.txt")).error is None   # checks, then removes
    assert not (tmp_path / "old.txt").exists() and len(local.ran) == 2
    assert in_call("d1", lambda: sandbox.delete(f"{tmp_path}/old.txt")).error is None   # replayed, not run
    assert len(local.ran) == 2
    assert sorted(p.name for p in (tmp_path / ".harness/runs").iterdir()) == ["d1.1.json", "d1.json"]


def test_a_command_that_started_but_never_recorded_is_not_run_again(tmp_path):
    local = LocalSandbox(tmp_path)
    local.files.write(".harness/runs/call_1.json", json.dumps({"command": "make deploy"}))
    result = in_call("call.1", lambda: AgentSandbox(local, root=str(tmp_path)).execute("make deploy"))
    assert result.exit_code == 125 and "check its effects" in result.output and local.ran == []


def test_a_deep_agent_runs_code_in_the_sandbox_through_harness_backend(tmp_path):
    from deepagents import create_deep_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, ToolMessage

    class Scripted(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    def call(name, call_id, **args):
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])

    local = LocalSandbox(tmp_path)
    model = Scripted(messages=iter([
        call("write_file", "w1", file_path=f"{tmp_path}/answer.py", content="print(6 * 7)"),
        call("execute", "x1", command="python3 answer.py"),
        AIMessage(content="42")]))
    backend = HarnessBackend(MountTable(AgentSandbox(local, root=str(tmp_path))), artifacts_root=str(tmp_path))
    agent = create_deep_agent(model=model, backend=backend, middleware=[ToolCallScope()])
    messages = agent.invoke({"messages": [{"role": "user", "content": "What is 6 times 7?"}]})["messages"]
    results = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert "42" in results[1] and messages[-1].content == "42"
    assert json.loads((tmp_path / ".harness/runs/x1.json").read_text())["exit_code"] == 0


def test_claim_names_are_stable_hashes_a_cluster_accepts():
    from agent_harness.backend.claims import claim_name
    name = claim_name("estate-internal", "team/general", "7")
    assert name == claim_name("estate-internal", "team/general", "7") != claim_name("estate-internal", "team/general", "8")
    assert name.startswith("hx-") and len(name) == 27 and name == name.lower()


def test_releasing_a_sandbox_deletes_its_claim():
    deleted = []
    sandbox = AgentSandbox(SimpleNamespace(claim_name="hx-1", terminate=lambda: deleted.append("hx-1")))
    assert sandbox.id == "hx-1"
    sandbox.release()
    assert deleted == ["hx-1"]
