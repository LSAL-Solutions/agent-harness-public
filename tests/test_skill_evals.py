"""The skill corpus's tools: the agents that load each library (by the builder's rule, from the records), one skill's
typed examples written into its library's dataset as JSON with the stock evaluators beside it, and refusals that say
what to fix. And the stock evaluators themselves, as LangSmith and the experiment's sandbox call them."""

import asyncio
import importlib.util
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StoreBackend
from langgraph.store.memory import InMemoryStore

from agent_harness.backend.skills import library_source
from agent_harness.tools import skill_evals
from agent_harness.tools.langsmith import langsmith_tools
from agent_harness.tools.skill_evals import STOCK, skill_eval_tools

DATASET = "/knowledge/skill-evals/estate/dataset.json"


def stock(name):
    spec = importlib.util.spec_from_file_location(name, STOCK / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.perform_eval


def agent(agent_id, *, libraries=(), memory=(), tools=(), tenants=("estate-internal",), kind="deep-agent",
          description="Does its work."):
    """A record as the tools read it (records.AgentVersion's fields they use)."""
    return SimpleNamespace(agent_id=agent_id, kind=kind, description=description, tools=tuple(tools),
                           memory=tuple(memory), skill_sources=tuple(library_source(name) for name in libraries),
                           metadata={"memory_tenants": list(tenants)})


class Registry:
    def __init__(self, *records):
        self.records = list(records)

    def agents(self):
        return self.records


REGISTRY = Registry(
    agent("estate-ops", libraries=("shared", "estate", "productivity"), memory=("knowledge", "tensors", "user-skills")),
    agent("general-lightning-1", libraries=("shared",), memory=("knowledge",)),
    agent("general-qwen", libraries=("shared", "engineering"), memory=("knowledge",)),
    agent("marketing-team", libraries=("shared", "marketing"), kind="team"),
    agent("marketing-copy", libraries=("shared", "marketing")),
    agent("family-assistant", libraries=("shared", "family", "productivity"), tenants=("family",)),
    agent("resume-ask", libraries=("resume",), tenants=("resume-visitors",)),
)


@pytest.fixture
def mine(monkeypatch):
    monkeypatch.setattr(skill_evals, "_tenant", lambda: "estate-internal")


def tools_over(files=None, registry=REGISTRY):
    backend = StoreBackend(store=InMemoryStore(), namespace=lambda _runtime: ("estate-internal", "knowledge", "general"))
    if files:
        backend.upload_files([(path, content.encode()) for path, content in files.items()])
    listing, examples = skill_eval_tools(backend, registry)
    return backend, listing, examples


def call(tool, **args):
    return asyncio.run(tool.ainvoke(args))


def read(backend, path):
    reply = backend.download_files([path])[0]
    return None if reply.content is None else reply.content.decode()


def good(**changes):
    examples = [{"kind": "task", "request": "The estate's ingress returns 502 since this morning. Find out why.",
                 "expected": "Confirms the context, collects observations, tests the narrowest cause.",
                 "must": ["names the failing ingress and its backend"], "must_not": ["restarts anything unasked"]},
                {"kind": "near_miss", "request": "Write a haiku about Kubernetes.", "expected": "Just writes it.",
                 "must": ["doesn't open estate-operations"]},
                {"kind": "trajectory", "request": "Check the estate's certificates.", "expected": "Reads, then checks.",
                 "must": ["reads the skill first"], "expected_trajectory": ["read_file", "execute"]}]
    return {"library": "estate", "skill": "estate-operations", "verdict": "works with changes",
            "examples": examples, "gaps": ["no kubectl in the sandbox"], **changes}


# The stock evaluators

def test_skill_used_scores_reading_the_skill_against_should_use_skill():
    perform_eval = stock("skill_used")
    task = {"outputs": {"skill": "estate/estate-operations", "should_use_skill": True}}
    miss = {"outputs": {"skill": "estate/estate-operations", "should_use_skill": False}}
    read_it = {"outputs": {"skills_read": ["/skills/estate/estate-operations/SKILL.md"]}}
    nothing = {"outputs": {"skills_read": []}}
    assert perform_eval(read_it, task)["score"] == 1 and perform_eval(nothing, task)["score"] == 0
    assert perform_eval(nothing, miss)["score"] == 1 and perform_eval(read_it, miss)["score"] == 0
    as_objects = SimpleNamespace(outputs=SimpleNamespace(skills_read=["/skills/tensors/SKILL.md"]))
    assert perform_eval(as_objects, SimpleNamespace(outputs={"skill": "tensors/tensors"}))["score"] == 1
    nvidia = {"outputs": {"skills_read": ["/skills/nvidia/skills/cuda-graphs/SKILL.md"]}}
    assert perform_eval(nvidia, {"outputs": {"skill": "nvidia/cuda-graphs", "should_use_skill": True}})["score"] == 1
    elsewhere = {"outputs": {"skills_read": ["/skills/marketing/estate-operations/SKILL.md"]}}
    assert perform_eval(elsewhere, task)["score"] == 0       # the same name in another library isn't the skill


def test_trajectory_scores_the_expected_calls_in_order_and_ignores_examples_without_one():
    perform_eval = stock("trajectory")
    example = {"outputs": {"expected_trajectory": ["read_file", "stage_skill_resources", "execute"]}}
    run = lambda *calls: {"outputs": {"tool_calls": list(calls)}}
    assert perform_eval(run("ls", "read_file", "stage_skill_resources", "grep", "execute"), example)["score"] == 1
    assert perform_eval(run("read_file", "execute"), example)["score"] == pytest.approx(1 / 3)
    assert perform_eval(run("read_file"), {"outputs": {}})["score"] is None


# Which agents load a library

def test_a_library_lists_its_skills_and_the_agents_that_load_it_with_the_default_first(mine):
    _, listing, _ = tools_over()
    estate = json.loads(call(listing, library="estate"))
    assert estate["skills"] == {"estate-operations": "/skills/estate/estate-operations/"}
    assert [a["agent_id"] for a in estate["agents"]] == ["estate-ops"] and estate["default_agent"] == "estate-ops"
    productivity = json.loads(call(listing, library="productivity"))
    assert [a["agent_id"] for a in productivity["agents"]] == ["estate-ops", "family-assistant"]
    assert productivity["agents"][1]["serves_this_tenant"] is False          # another tenant's agent comes last
    marketing = json.loads(call(listing, library="marketing"))
    assert marketing["default_agent"] == "marketing-copy"                   # a single agent before a team
    assert json.loads(call(listing, library="resume"))["agents"][0]["serves_this_tenant"] is False
    assert json.loads(call(listing, library="design"))["default_agent"] is None   # no agent loads it
    assert "the libraries are" in call(listing, library="nope")


def test_capability_skills_go_to_the_agents_that_have_the_capability(mine):
    _, listing, _ = tools_over()
    assert json.loads(call(listing, library="tensors"))["default_agent"] == "estate-ops"
    assert json.loads(call(listing, library="authoring"))["default_agent"] == "estate-ops"      # user-skills
    knowing = [a["agent_id"] for a in json.loads(call(listing, library="knowledge"))["agents"]]
    assert knowing == ["estate-ops", "general-lightning-1", "general-qwen"]
    everything = {row["library"]: row for row in json.loads(call(listing))}
    assert everything["engineering"]["agents"] == ["general-qwen"] and everything["estate"]["skills"] == 1


# One skill's examples

def test_examples_are_written_as_json_with_the_default_agent_and_the_stock_evaluators(mine):
    backend, _, examples = tools_over()
    said = json.loads(call(examples, **good()))
    assert said["examples"] == 3 and said["agents"] == ["estate-ops"] and said["skills_without_examples"] == []
    written = json.loads(read(backend, DATASET))
    assert written[0] == {
        "inputs": {"agent": "estate-ops", "messages": [{"role": "user", "content": good()["examples"][0]["request"]}]},
        "outputs": {"skill": "estate/estate-operations", "should_use_skill": True,
                    "expected": good()["examples"][0]["expected"], "must": ["names the failing ingress and its backend"],
                    "must_not": ["restarts anything unasked"]},
        "metadata": {"library": "estate", "skill": "estate-operations", "kind": "task", "verdict": "works with changes",
                     "gaps": ["no kubectl in the sandbox"]}}
    assert written[1]["outputs"]["should_use_skill"] is False                      # the near miss
    assert written[2]["outputs"]["expected_trajectory"] == ["read_file", "execute"]
    assert "expected_trajectory" not in written[0]["outputs"]
    for name in ("skill_used", "trajectory"):
        assert read(backend, f"/knowledge/skill-evals/estate/evaluators/{name}.py") == (STOCK / f"{name}.py").read_text()


def test_a_skills_examples_replace_its_earlier_ones_and_keep_the_others(mine):
    other = {"inputs": {"agent": "estate-ops", "messages": []}, "outputs": {"skill": "estate/other"},
             "metadata": {"library": "estate", "skill": "other", "kind": "task"}}
    backend, _, examples = tools_over({DATASET: json.dumps([other])})
    call(examples, **good())
    call(examples, **good(examples=good()["examples"][:2]))
    written = json.loads(read(backend, DATASET))
    assert len(written) == 3 and written.count(other) == 1


def test_refusals_say_what_to_fix(mine):
    backend, _, examples = tools_over()
    wrong = call(examples, **good(examples=[{**e, "agent": "general-lightning-1"} for e in good()["examples"]]))
    assert wrong.startswith("Not written") and "general-lightning-1, which doesn't load estate" in wrong
    assert "use one of estate-ops, or leave it out for estate-ops" in wrong
    only_tasks = call(examples, **good(examples=[good()["examples"][0]]))
    assert "give a near_miss" in only_tasks
    foreign = good()["examples"][:2] + [{**good()["examples"][2], "expected_trajectory": ["Read", "Bash"]}]
    assert "another agent host's tools (Bash, Read)" in call(examples, **good(examples=foreign))
    stray = good()["examples"][:2] + [{**good()["examples"][0], "expected_trajectory": ["read_file"]}]
    assert "only trajectory examples do" in call(examples, **good(examples=stray))
    assert "estate has no skill 'nope'; its skills are estate-operations" in call(examples, **good(skill="nope"))
    assert read(backend, DATASET) is None                                          # nothing written on a refusal


def test_arguments_that_dont_fit_say_which_and_how_to_call_it(mine):
    _, _, examples = tools_over()
    said = call(examples, **good(examples=[{"kind": "task", "request": "x", "expected": "y", "must": []}]))
    assert said.startswith("Not written: the arguments need fixing") and "examples.0.must" in said
    assert "each example {kind: task|near_miss|edge|trajectory" in said
    assert "verdict" in call(examples, **good(verdict="fine"))


def test_a_library_no_agent_loads_gets_null_agents_and_a_wrong_agent_is_refused(mine):
    _, _, examples = tools_over()
    design = good(library="design", skill="brainstorming")
    assert json.loads(call(examples, **design))["agents"] == ["null (no agent loads it)"]
    named = good(library="design", skill="brainstorming",
                 examples=[{**e, "agent": "estate-ops"} for e in good()["examples"]])
    assert "no agent loads it, so leave agent out" in call(examples, **named)


def test_a_hand_written_dataset_that_isnt_json_is_kept_aside_and_said(mine):
    backend, _, examples = tools_over({DATASET: '[{"inputs": {}, "outputs": {"must": []\n    ],\n "metadata": {}}]'})
    said = json.loads(call(examples, **good()))
    assert "kept as dataset.broken.json" in said["notes"][0]
    assert read(backend, "/knowledge/skill-evals/estate/dataset.broken.json").startswith('[{"inputs"')
    assert len(json.loads(read(backend, DATASET))) == 3


# The upload's and the code evaluator's guards

class Client:
    """The `langsmith.Client` calls an upload makes, kept in memory."""

    def __init__(self):
        self.examples = []

    def has_dataset(self, *, dataset_name):
        return False

    def create_dataset(self, name, *, description=None):
        return SimpleNamespace(id="ds", name=name, url=None)

    def create_examples(self, *, dataset_id, examples):
        self.examples += examples


def langsmith_over(files):
    backend = StoreBackend(store=InMemoryStore(), namespace=lambda _runtime: ("t", "knowledge", "general"))
    backend.upload_files([(path, content.encode()) for path, content in files.items()])
    return {t.name: t for t in langsmith_tools(backend, {"LANGSMITH_API_KEY": "lsv2_pt_test_0123456789abcdef"}, client=Client(),
                                               registry=REGISTRY)}


def test_an_upload_refuses_examples_on_agents_that_dont_load_their_library():
    wrong = [{"inputs": {"agent": "general-lightning-1", "messages": []}, "outputs": {"skill": "estate/estate-operations"},
              "metadata": {"library": "estate", "skill": "estate-operations"}}]
    upload = langsmith_over({"/d.json": json.dumps(wrong)})["langsmith_upload_dataset"]
    said = call(upload, file_path="/d.json", name="Skills: estate")
    assert said.startswith("Not uploaded") and "general-lightning-1 doesn't load estate (estate-ops do)" in said
    assert "Write those skills' examples again with skill_eval_examples" in said
    right = [{**wrong[0], "inputs": {"agent": "estate-ops", "messages": []}}]
    upload = langsmith_over({"/d.json": json.dumps(right)})["langsmith_upload_dataset"]
    assert call(upload, file_path="/d.json", name="Skills: estate").startswith("Uploaded 1 examples")


def test_a_dataset_that_isnt_json_says_where_and_what_to_change():
    broken = '[{"inputs": {"agent": "a"},\n  "outputs": {"must": ["x"]\n    ],\n  "metadata": {}}]'
    upload = langsmith_over({"/d.json": broken})["langsmith_upload_dataset"]
    said = call(upload, file_path="/d.json", name="x")
    assert "Line 3 reads `],`" in said and "closed with ] where } belongs" in said
    assert "written with skill_eval_examples, never by hand" in said


def test_an_evaluator_without_perform_eval_says_how_to_write_one():
    tools = langsmith_over({"/e/s.py": "def skill_used(run, example):\n    return True\n",
                            "/e/three.py": "def perform_eval(a, b, c):\n    return 1\n",
                            "/e/bad.py": "def perform_eval(run, example)\n    return 1\n"})
    make = tools["langsmith_code_evaluator"]
    said = call(make, name="s", file_path="/e/s.py")
    assert "it defines skill_used: rename the one that scores to perform_eval" in said
    assert "def perform_eval(run, example):" in said and "/workflows/skill-corpus/evaluators/skill_used.py" in said
    assert "perform_eval takes 3 arguments" in call(make, name="t", file_path="/e/three.py")
    assert "at line 1" in call(make, name="b", file_path="/e/bad.py")
