"""`harness.langsmith`: LangSmith with the server's own key. The tools read the agent's files, upload a dataset in
place of the old examples, create or update a code evaluator, and read the project's runs; the key never comes back."""

import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StoreBackend
from langgraph.store.memory import InMemoryStore

from agent_harness.tools.langsmith import langsmith_tools

KEY = "lsv2_pt_0123456789abcdef_secret"


class Evaluators:
    def __init__(self):
        self.made, self.updated = [], []

    async def _listing(self, name):
        for evaluator in self.made:
            if name in evaluator.name:
                yield evaluator

    def list(self, *, name_contains, type):
        return self._listing(name_contains)

    async def create(self, *, name, type, code_evaluator):
        made = SimpleNamespace(id=f"ev-{len(self.made)}", name=name, code=code_evaluator)
        self.made.append(made)
        return SimpleNamespace(evaluator=made)

    async def update(self, evaluator_id, *, code_evaluator):
        self.updated.append((evaluator_id, code_evaluator))


class LangSmithClient:
    """The `langsmith.Client` calls the tools make, kept in memory."""

    def __init__(self):
        self.datasets, self.examples, self.evaluators = {}, {}, Evaluators()

    def has_dataset(self, *, dataset_name):
        return dataset_name in self.datasets

    def read_dataset(self, *, dataset_name):
        return self.datasets[dataset_name]

    def create_dataset(self, name, *, description=None):
        self.datasets[name] = SimpleNamespace(id=f"ds-{name}", name=name, url=f"https://smith.test/{name}")
        return self.datasets[name]

    def list_examples(self, *, dataset_id):
        return [SimpleNamespace(id=n) for n, _ in enumerate(self.examples.get(dataset_id, []))]

    def delete_examples(self, ids):
        raise_if = [i for i in ids if not isinstance(i, int)]
        assert not raise_if
        self.examples = {k: [] for k in self.examples}

    def create_examples(self, *, dataset_id, examples):
        self.examples.setdefault(dataset_id, []).extend(examples)

    def list_runs(self, *, project_name, is_root=None, limit=None, filter=None, trace_id=None, run_type=None):
        if trace_id:
            return [SimpleNamespace(name="execute", start_time=2), SimpleNamespace(name="read_file", start_time=1)]
        if filter == "boom":
            raise RuntimeError(f"bad filter (API Key: {KEY[:12]}...) with {KEY}")
        return [SimpleNamespace(id="r1", trace_id="t1", name="marketing-team", status="success", start_time=0,
                                inputs={"messages": ["x" * 5000]}, outputs={"answer": "done"}, error=None)]


def tools_over(files):
    store = InMemoryStore()
    backend = StoreBackend(store=store, namespace=lambda _runtime: ("t", "knowledge", "general"))
    backend.upload_files([(path, content.encode()) for path, content in files.items()])
    client = LangSmithClient()
    found = {t.name: t for t in langsmith_tools(backend, {"LANGSMITH_API_KEY": KEY, "LANGSMITH_PROJECT": "agent_harness"},
                                                client=client)}
    return found, client


def call(tool, **args):
    return asyncio.run(tool.ainvoke(args))


def test_a_dataset_file_is_uploaded_and_replaces_the_old_examples():
    examples = [{"inputs": {"agent": "marketing-team", "messages": [{"role": "user", "content": "Plan a launch."}]},
                 "outputs": {"skill": "marketing/launch-strategy", "should_use_skill": True},
                 "metadata": {"kind": "task"}, "extra": "dropped"}]
    tools, client = tools_over({"/skill-evals/marketing/dataset.json": json.dumps(examples * 3)})
    upload = tools["langsmith_upload_dataset"]
    said = call(upload, file_path="/skill-evals/marketing/dataset.json", name="Skills: marketing")
    assert said.startswith("Uploaded 3 examples") and "https://smith.test/Skills: marketing" in said
    call(upload, file_path="/skill-evals/marketing/dataset.json", name="Skills: marketing")
    kept = client.examples["ds-Skills: marketing"]
    assert len(kept) == 3 and set(kept[0]) == {"inputs", "outputs", "metadata"}   # replaced, not appended
    assert "Not uploaded" in call(upload, file_path="/skill-evals/none.json", name="x")
    tools, _ = tools_over({"/bad.json": json.dumps([{"outputs": {}}])})
    assert "has no inputs" in call(tools["langsmith_upload_dataset"], file_path="/bad.json", name="x")


def test_a_code_evaluator_is_created_then_updated_by_name():
    code = "def perform_eval(run, example):\n    return {'score': 1}\n"
    tools, client = tools_over({"/e/skill_used.py": code, "/e/nothing.py": "x = 1\n", "/e/broken.py": "def ("})
    make = tools["langsmith_code_evaluator"]
    assert "Created the code evaluator 'skill_used' (ev-0)" in call(make, name="skill_used", file_path="/e/skill_used.py")
    assert "Updated" in call(make, name="skill_used", file_path="/e/skill_used.py")
    assert client.evaluators.updated[0] == ("ev-0", {"code": code, "language": "python"})
    assert "defines no top-level perform_eval" in call(make, name="n", file_path="/e/nothing.py")
    assert "isn't valid Python" in call(make, name="b", file_path="/e/broken.py")


def test_traces_show_each_runs_tools_in_order_and_errors_never_show_the_key():
    tools, _ = tools_over({})
    read = json.loads(call(tools["langsmith_traces"], limit=50))
    assert read["project"] == "agent_harness" and read["runs"][0]["tools"] == ["read_file", "execute"]
    assert read["runs"][0]["inputs"].endswith("characters)")   # truncated
    failed = call(tools["langsmith_traces"], filter="boom")
    assert failed.startswith("LangSmith traces weren't read") and KEY not in failed and KEY[:12] not in failed


def test_without_a_key_the_tools_say_so():
    store = InMemoryStore()
    backend = StoreBackend(store=store, namespace=lambda _runtime: ("t", "knowledge", "general"))
    traces = {t.name: t for t in langsmith_tools(backend, {})}["langsmith_traces"]
    assert "LangSmith isn't configured on this server" in call(traces)


def test_an_agent_granted_harness_langsmith_gets_the_tools_over_its_own_files():
    from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, LangSmith, Memory
    from agent_harness.context import FLEET
    store = InMemoryStore()
    registry = AgentRegistry(store)
    registry.save(AgentVersion(agent_id="general-planner", kind="deep-agent", description="Writes the evaluations.",
                               model="nemotron-3-nano-omni", tools=("harness.langsmith",), memory=("knowledge",),
                               metadata={"knowledge_base": "general"}))
    registry.save(AgentVersion(agent_id="plain", kind="deep-agent", description="No LangSmith.",
                               model="nemotron-3-nano-omni"))
    builder = AgentBuilder(registry, FLEET, [Memory(store), LangSmith({"LANGSMITH_API_KEY": KEY},
                                                                        client=LangSmithClient())], store=store)
    graph = builder.build("general-planner")
    names = set(graph.nodes["tools"].bound.tools_by_name)
    assert {"langsmith_traces", "langsmith_upload_dataset", "langsmith_code_evaluator",
            "langsmith_run_experiment", "skill_eval_library", "skill_eval_examples"} <= names
    assert "langsmith_traces" not in set(builder.build("plain").nodes["tools"].bound.tools_by_name)


# The experiment: examples run as runs on the agent server (a stand-in LangGraph SDK client), recorded as a LangSmith
# experiment (a stand-in client), and scored by the agent's evaluators in its sandbox (a real shell here).

SKILL = "/skills/marketing/launch-strategy/SKILL.md"


def ai(text="", *calls):
    return {"type": "ai", "content": text, "tool_calls": [{"name": n, "args": a, "id": f"c{i}"}
                                                           for i, (n, a) in enumerate(calls)]}


def test_a_runs_outputs_are_its_answer_tool_calls_skills_read_and_errors():
    from agent_harness.tools.langsmith import run_outputs
    messages = [{"type": "human", "content": "Plan a launch."},
                ai("", ("read_file", {"file_path": SKILL}), ("read_file", {"file_path": "/notes.md"})),
                {"type": "tool", "name": "read_file", "status": "success", "content": "..."},
                ai([{"type": "text", "text": "Let me run it."}], ("execute", {"command": "python3 plan.py"})),
                {"type": "tool", "name": "execute", "status": "error", "content": "No module named pandas"},
                ai([{"type": "text", "text": "The plan: "}, {"type": "text", "text": "three phases."}])]
    assert run_outputs(messages) == {"answer": "The plan: three phases.",
                                     "tool_calls": ["read_file", "read_file", "execute"], "skills_read": [SKILL],
                                     "errors": ["execute: No module named pandas"]}
    assert run_outputs([]) == {"answer": "", "tool_calls": [], "skills_read": [], "errors": []}


class Refused(Exception):
    """An HTTP refusal, as the LangGraph SDK raises one (httpx's error, with its response)."""

    def __init__(self, message, status):
        super().__init__(message)
        self.response = SimpleNamespace(status_code=status)


class AgentServer:
    """The LangGraph SDK calls the experiment makes on the agent server: `slow-agent` never finishes, `asks-agent`
    pauses for a person, `quantlay-desk` isn't in the tenant, `flaky-agent`'s start is lost on the way, and
    `marketing-team` reads the skill and answers."""

    def __init__(self):
        self.agent_of, self.started, self.cancelled, self.tried = {}, [], [], []
        self.runs, self.threads = SimpleNamespace(), SimpleNamespace()
        self.threads.create, self.threads.get = self._new_thread, self._thread
        self.runs.create, self.runs.get, self.runs.cancel = self._start, self._run, self._cancel

    async def _new_thread(self, *, metadata):
        thread_id = f"t{len(self.agent_of)}"
        self.agent_of[thread_id] = None
        return {"thread_id": thread_id}

    async def _start(self, thread_id, assistant_id, *, input, metadata, config):
        self.tried.append(assistant_id)
        if assistant_id == "quantlay-desk":
            raise Refused(f"404: no agent quantlay-desk in this tenant (x-api-key {KEY})", 404)
        if assistant_id == "flaky-agent":
            raise RuntimeError("connection reset by peer")
        self.agent_of[thread_id] = assistant_id
        self.started.append((assistant_id, input, config))
        return {"run_id": f"run-{thread_id}", "status": "pending"}

    async def _run(self, thread_id, run_id):
        status = {"slow-agent": "running", "asks-agent": "interrupted"}
        return {"status": status.get(self.agent_of[thread_id], "success")}

    async def _cancel(self, thread_id, run_id):
        self.cancelled.append(run_id)

    async def _thread(self, thread_id):
        if self.agent_of[thread_id] != "marketing-team":
            return {"values": {"messages": [ai("Working on it")]}}
        return {"values": {"messages": [ai("", ("read_file", {"file_path": SKILL})), ai("Launch in three phases.")]}}


class Experiments(LangSmithClient):
    """The experiment's LangSmith calls, on top of the dataset ones."""

    def __init__(self, examples):
        super().__init__()
        self.dataset = SimpleNamespace(id="ds-1", name="Skills: marketing")
        self.listed = [SimpleNamespace(id=f"ex-{n}", **example) for n, example in enumerate(examples)]
        self.projects, self.runs, self.feedback = {}, [], []

    def read_dataset(self, *, dataset_name):
        assert dataset_name == "Skills: marketing"
        return self.dataset

    def list_examples(self, *, dataset_id):
        assert dataset_id == "ds-1"
        return list(self.listed)

    def has_project(self, name):
        return name in self.projects

    def read_project(self, *, project_name):
        return self.projects[project_name]

    def create_project(self, name, *, reference_dataset_id, description, metadata):
        self.projects[name] = SimpleNamespace(id=f"p-{name}", name=name, url=f"https://smith.test/p/{name}",
                                              dataset=reference_dataset_id, metadata=metadata)
        return self.projects[name]

    def list_runs(self, *, project_id=None, is_root=None, **kwargs):
        if project_id is None:
            return super().list_runs(**kwargs)
        return [SimpleNamespace(id=r["id"], reference_example_id=r["reference_example_id"], outputs=r["outputs"],
                                error=r["error"], extra=r["extra"])
                for r in self.runs if f"p-{r['project_name']}" == project_id]

    def create_run(self, name, inputs, run_type, *, project_name, revision_id, **fields):
        self.runs.append({"name": name, "inputs": inputs, "project_name": project_name, "revision_id": revision_id,
                          **fields})

    def create_feedback(self, run_id, key, **fields):
        self.feedback.append((run_id, key, fields))


SKILL_USED = '''\
def perform_eval(run, example):
    used = any(path.endswith("/launch-strategy/SKILL.md") for path in run.outputs["skills_read"])
    return {"score": used == example.outputs.should_use_skill, "comment": "read it" if used else "never read it"}
'''


def test_a_dataset_runs_through_the_agents_as_an_experiment_scored_in_the_sandbox(tmp_path, monkeypatch):
    from deepagents.backends import CompositeBackend, LocalShellBackend

    import agent_harness.tools.langsmith as module
    monkeypatch.setattr(module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(module, "RUN_SECONDS", 0.3)
    task = {"agent": "marketing-team", "messages": [{"role": "user", "content": "Plan our launch."}]}
    examples = [
        {"inputs": task, "outputs": {"skill": "marketing/launch-strategy", "should_use_skill": True},
         "metadata": {"skill": "launch-strategy", "kind": "task"}},
        {"inputs": task, "outputs": {"skill": "marketing/launch-strategy", "should_use_skill": False},
         "metadata": {"skill": "launch-strategy", "kind": "near_miss"}},
        {"inputs": {**task, "agent": None}, "outputs": {"skill": "design/brand"}, "metadata": {"skill": "brand"}},
        {"inputs": {**task, "agent": "quantlay-desk"}, "outputs": {"skill": "quantlay/odds", "should_use_skill": True},
         "metadata": {"skill": "odds"}},
        {"inputs": {**task, "agent": "slow-agent"}, "outputs": {"skill": "marketing/seo", "should_use_skill": True},
         "metadata": {"skill": "seo"}},
        {"inputs": {**task, "agent": "asks-agent"}, "outputs": {"skill": "marketing/ads", "should_use_skill": True},
         "metadata": {"skill": "ads"}},
        {"inputs": {**task, "agent": "flaky-agent"}, "outputs": {"skill": "marketing/email", "should_use_skill": True},
         "metadata": {"skill": "email"}}]
    store = InMemoryStore()
    knowledge = StoreBackend(store=store, namespace=lambda _runtime: ("t", "knowledge", "general"))
    knowledge.upload_files([("/skill-evals/marketing/evaluators/skill_used.py", SKILL_USED.encode()),
                            ("/skill-evals/marketing/evaluators/broken.py",
                             b"def perform_eval(run, example):\n    raise ValueError('nope')\n"),
                            ("/skill-evals/marketing/evaluators/helpers.py", b"X = 1\n"),
                            ("/skill-evals/marketing/evaluators/quality.prompt.json", b"{}")])
    backend = CompositeBackend(default=LocalShellBackend(root_dir=tmp_path, virtual_mode=False, inherit_env=True),
                               routes={"/knowledge/": knowledge})
    client, server = Experiments(examples), AgentServer()
    tools = {t.name: t for t in langsmith_tools(
        backend, {"LANGSMITH_API_KEY": KEY, "LANGSMITH_REVISION_ID": "abc123def4567890"}, client=client,
        agents=server, root=str(tmp_path))}
    run = tools["langsmith_run_experiment"]

    said = json.loads(call(run, dataset="Skills: marketing", evaluators="/knowledge/skill-evals/marketing/evaluators/"))
    experiment = client.projects["Skills: marketing @ abc123def456"]
    assert said["experiment"] == experiment.name and experiment.dataset == "ds-1"
    assert (said["examples"], said["ran_before"], said["ran_now"], said["left"], said["waiting_for_an_agent"]) == (
        7, 0, 4, 1, 1)
    # refused by the server: not again, and not left; lost on the way: left, for the next call
    [refused] = said["cannot_run"]
    assert (refused["skill"], refused["agent"]) == ("quantlay/odds", "quantlay-desk") and "404" in refused["why"]
    assert KEY not in json.dumps(said)
    assert said["not_run"] == [{"skill": "marketing/email", "agent": "flaky-agent", "why": "connection reset by peer"}]
    # each example ran as a run of its agent on its messages, marked so its own tools start no experiment
    assert sorted(agent for agent, _, _ in server.started) == ["asks-agent", "marketing-team", "marketing-team",
                                                                "slow-agent"]
    assert all(given == {"messages": task["messages"]} for _, given, _ in server.started)
    assert all(config == {"configurable": {"skill_eval": "Skills: marketing"}} for *_, config in server.started)
    assert len(server.cancelled) == 1   # the slow one, after RUN_SECONDS
    by_skill = {r["skill"] + "/" + str(r["kind"]): r for r in said["results"]}
    task_result = by_skill["marketing/launch-strategy/task"]
    assert task_result["status"] == "success" and task_result["answer"] == "Launch in three phases."
    assert task_result["skills_read"] == [SKILL] and task_result["scores"]["skill_used"] == 1.0
    assert by_skill["marketing/launch-strategy/near_miss"]["scores"]["skill_used"] == 0.0
    slow = by_skill["marketing/seo/None"]
    assert slow["status"] == "timeout" and "cancelled" in slow["error"]
    assert "paused for a person" in by_skill["marketing/ads/None"]["error"]
    assert said["scores"]["skill_used"] == {"mean": 0.25, "of": 4}
    assert all(r["scores"]["broken"] == "ValueError: nope" for r in said["results"])
    assert said["evaluator_problems"] == []   # helpers.py defines no perform_eval, and the judge files aren't code
    # the experiment's runs: one per example, against it, with what it returned and where it ran
    assert sorted(r["reference_example_id"] for r in client.runs) == ["ex-0", "ex-1", "ex-4", "ex-5"]
    first = next(r for r in client.runs if r["reference_example_id"] == "ex-0")
    assert first["project_name"] == experiment.name and first["revision_id"] == "abc123def4567890"
    assert set(first["outputs"]) == {"answer", "tool_calls", "skills_read", "errors"} and first["error"] is None
    assert server.agent_of[first["extra"]["metadata"]["agent_thread_id"]] == "marketing-team"
    kept = {(key, fields.get("score")) for run_id, key, fields in client.feedback if run_id == first["id"]}
    assert ("skill_used", 1.0) in kept and any(key == "broken" for key, _ in kept)
    assert next(f for r, k, f in client.feedback if k == "broken") == {
        "comment": "the evaluator failed: ValueError: nope"}

    again = json.loads(call(run, dataset="Skills: marketing"))   # the next call runs only what is left
    assert (again["ran_before"], again["ran_now"], again["left"]) == (4, 0, 1) and len(client.runs) == 4
    assert server.tried.count("quantlay-desk") == 1 and server.tried.count("flaky-agent") == 2
    assert again["cannot_run"][0]["agent"] == "quantlay-desk" and again["not_run"][0]["agent"] == "flaky-agent"
    only = json.loads(call(run, dataset="Skills: marketing", skills="seo, launch-strategy"))
    assert only["left"] == 0 and only["ran_now"] == 0
    # a fixed evaluator scores the runs the experiment has, and nothing runs again
    knowledge.upload_files([("/skill-evals/marketing/evaluators/broken.py",
                             b"def perform_eval(run, example):\n    return len(run.outputs.errors) == 0\n")])
    before = len(client.feedback)
    fixed = json.loads(call(run, dataset="Skills: marketing", evaluators="/knowledge/skill-evals/marketing/evaluators/",
                            rescore=True))
    assert (fixed["ran_now"], len(fixed["results"]), len(client.runs), len(server.started)) == (0, 4, 4, 4)
    assert fixed["scores"]["broken"] == {"mean": 1.0, "of": 4} and fixed["scores"]["skill_used"]["of"] == 4
    assert {k for _, k, f in client.feedback[before:] if "score" in f} == {"broken", "skill_used"}
    marked = asyncio.run(run.ainvoke({"dataset": "Skills: marketing"},
                                     config={"configurable": {"skill_eval": "Skills: marketing"}}))
    assert marked.startswith("Not run: this run is an example's run")


def test_without_an_agent_server_or_a_dataset_the_experiment_says_so():
    tools, _ = tools_over({})
    assert "no agent server" in call(tools["langsmith_run_experiment"], dataset="Skills: x")
    store = InMemoryStore()
    backend = StoreBackend(store=store, namespace=lambda _runtime: ("t", "knowledge", "general"))
    found = {t.name: t for t in langsmith_tools(backend, {"LANGSMITH_API_KEY": KEY}, client=LangSmithClient(),
                                                agents=AgentServer())}
    said = call(found["langsmith_run_experiment"], dataset="Skills: none")
    assert said.startswith("Not run:") and KEY not in said


def test_the_built_planner_runs_examples_on_its_builders_server_as_its_own_run(monkeypatch):
    import langgraph_sdk

    from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, LangSmith, Memory
    from agent_harness.context import FLEET
    reached, server = [], AgentServer()

    async def aclose():
        reached.append("closed")

    server.aclose = aclose
    monkeypatch.setattr(langgraph_sdk, "get_client",
                        lambda *, url, headers, api_key: reached.append((url, dict(headers), api_key)) or server)
    store = InMemoryStore()
    registry = AgentRegistry(store)
    registry.save(AgentVersion(agent_id="general-planner", kind="deep-agent", description="Writes the evaluations.",
                               model="nemotron-3-nano-omni", tools=("harness.langsmith",), memory=("knowledge",),
                               metadata={"knowledge_base": "general"}))
    client = Experiments([{"inputs": {"agent": "marketing-team", "messages": [{"role": "user", "content": "Hi"}]},
                           "outputs": {"skill": "marketing/launch-strategy"},
                           "metadata": {"skill": "launch-strategy"}}])
    builder = AgentBuilder(registry, FLEET, [Memory(store), LangSmith({"LANGSMITH_API_KEY": KEY}, client=client)],
                           store=store, server_url="http://agent-server:2026")
    run = builder.build("general-planner").nodes["tools"].bound.tools_by_name["langsmith_run_experiment"]
    said = json.loads(asyncio.run(run.ainvoke({"dataset": "Skills: marketing"},
                                              config={"configurable": {"aps_run_token": "aps1.the-runs-token",
                                                                       "effort": "high"}})))
    assert said["ran_now"] == 1 and said["results"][0]["answer"] == "Launch in three phases."
    # the run's token only: there is no effort, so the example runs as its agent's model card says
    assert reached == [("http://agent-server:2026", {"Authorization": "Bearer aps1.the-runs-token"}, None), "closed"]
    client.runs.clear()   # LangSmith hasn't listed the run yet: it still isn't run twice
    again = json.loads(asyncio.run(run.ainvoke({"dataset": "Skills: marketing"},
                                               config={"configurable": {"aps_run_token": "aps1.the-runs-token"}})))
    assert (again["ran_before"], again["ran_now"], again["left"]) == (1, 0, 0) and len(server.started) == 1
