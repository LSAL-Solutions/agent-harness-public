"""Workflows: the shipped ones parse and their agents mount them read-only at /workflows/; a run that names one starts
with its steps as the to-do list and its rubric as the run's; and the grader reads the files the run wrote before
it sends the answer back or lets it through."""

from dataclasses import replace

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import Field
from test_agents import researcher

from agent_harness.agents import (
    AgentBuilder, AgentRegistry, AgentVersion, Build, Memory, Options, Planning, ToolErrors, Workflows,
)
from agent_harness.agents.profiles import catalog, definitions
from agent_harness.backend.workflows import load, parse, shipped
from agent_harness.context import FLEET, RunContext
from agent_harness.middleware.workflows import FollowWorkflow

OMNI, LIGHTNING = "nemotron-3-nano-omni", "nemotron-3.5-lightning"


class Recording(BaseChatModel):
    """Answers from its script and keeps what it was sent."""

    script: list = Field(default_factory=list)
    seen: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "recording"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        message = self.script.pop(0) if self.script else AIMessage(content=f"done by {self.name}")
        return ChatResult(generations=[ChatGeneration(message=message)])


def calls(*specs):
    return AIMessage(content="", tool_calls=[{"id": i, "name": n, "args": a} for i, n, a in specs])


def verdict(call_id, passed, explanation):
    criterion = {"name": "Each fact cites its source", "passed": passed}
    if not passed:
        criterion["gap"] = "The fact in /memories/team/corpus.md has no source."
    return calls((call_id, "GraderResponse", {"result": "satisfied" if passed else "needs_revision",
                                             "explanation": explanation, "criteria": [criterion]}))


def follower(**changes):
    return AgentVersion(**{"agent_id": "follower", "kind": "deep-agent", "description": "Follows workflows.",
                           "instructions": "Follow the workflow.", "model": OMNI, "memory": ("team", "workflows"),
                           "metadata": {"memory_team": "research"}, **changes})


def test_a_run_is_told_to_read_every_page_of_a_workflow_longer_than_the_readers_page():
    """quantlay-game-report, 2026-10-15: the lead read lines 1-100 of 216 three times and never saw the delivery
    contract at the end, so the datastore turned its report away."""
    from agent_harness.middleware.workflows import PAGE

    follow = FollowWorkflow()
    long = load("quantlay-game-report")
    assert long.lines > PAGE
    told = follow._pages(long)
    assert f"{long.lines} lines" in told and f"offset {PAGE}" in told and "to the end" in told
    # a short workflow gets no such note
    short = parse("tiny", "---\nname: tiny\ndescription: A short one.\nagent: follower\ntodos:\n  - Do it\n---\nDo it.\n")
    assert short.lines <= PAGE and follow._pages(short) == ""


def test_the_shipped_workflows_parse_and_their_agents_mount_them():
    assert shipped() == ["quantlay-game-report", "skill-corpus"]
    agents = {a.agent_id: a for a in definitions(list(catalog()), tenant="acme")}
    for name in shipped():
        flow = load(name)
        assert flow.path == f"/workflows/{name}/WORKFLOW.md" and flow.description and flow.instructions
        assert len(flow.todos) >= 3 and (flow.rubric is None or flow.rubric.startswith("- "))
        assert "workflows" in agents[flow.agent].memory
    corpus = load("skill-corpus")
    assert "/memories/team/skill-evals/INDEX.md" in corpus.instructions and "read_documents" in corpus.instructions
    assert "/knowledge/corpus" not in corpus.instructions + corpus.rubric


@pytest.mark.parametrize("text, words", [
    ("no frontmatter here", "starts with YAML frontmatter"),
    ("---\n- a list\n---\n", "is a mapping"),
    ("---\nname: other\ndescription: d\nagent: a\ntodos: [x]\n---\n", "its name is its directory's"),
    ("---\nname: w\ndescription: d\ntodos: [x]\n---\n", "agent is text"),
    ("---\nname: w\ndescription: d\nagent: a\ntodos: []\n---\n", "todos is a list"),
    ("---\nname: w\ndescription: d\nagent: a\ntodos: [x]\nsteps: 2\n---\n", "steps isn't one of"),
    ("---\nname: w\ndescription: d\nagent: a\ntodos: [x]\nrubric: 3\n---\n", "rubric is text"),
])
def test_a_workflow_file_is_checked(text, words):
    with pytest.raises(ValueError, match=words):
        parse("w", text)


def test_an_unknown_workflow_names_the_shipped_ones():
    for name in ("ghost", "../skills", None):
        with pytest.raises(LookupError, match="skill-corpus"):
            load(name)


def test_a_workflows_rubric_replaces_the_records_but_not_the_runs():
    flow = load("skill-corpus")
    follow = FollowWorkflow("The record's rubric.")
    started = follow.before_agent({"messages": [], "workflow": "skill-corpus"}, None)
    assert started["workflow"] is None and started["_workflow"] == "skill-corpus"
    assert [t["content"] for t in started["todos"]] == list(flow.todos)
    assert {t["status"] for t in started["todos"]} == {"pending"}
    assert started["rubric"] == started["_workflow_rubric"] == flow.rubric
    record = follow.before_agent({"messages": [], "workflow": "skill-corpus", "rubric": "The record's rubric."}, None)
    assert record["rubric"] == flow.rubric
    assert "rubric" not in follow.before_agent({"messages": [], "workflow": "skill-corpus",
                                                "rubric": "The run's own."}, None)
    again = {"messages": [], "workflow": "skill-corpus", "rubric": flow.rubric, "_workflow_rubric": flow.rubric}
    assert follow.before_agent(again, None)["rubric"] == flow.rubric
    # A follow-up on the thread names no workflow: its to-do list and rubric stay where the last run left them.
    assert follow.before_agent({"messages": [], "workflow": None, "_workflow": "skill-corpus"}, None) is None


def test_an_agent_that_runs_workflows_gets_a_to_do_list_and_a_grader_that_reads_files():
    model = Recording(name="own")
    build = Build(follower(), FLEET[OMNI], model, cards=FLEET, model_for=lambda card: model)
    follow, rubric = Workflows().contribute(build).middleware
    assert (follow.name, rubric.name) == ("FollowWorkflow", "TeamGrader")
    assert [t.name for t in rubric._tools] == ["ls", "read_file", "glob", "grep"]
    graded = replace(build, agent=follower(middleware={"rubric": {"rubric": "Cites a source."}}))
    assert [m.name for m in Workflows().contribute(graded).middleware] == ["FollowWorkflow"]
    record, grader = Options().contribute(graded).middleware
    assert record.name == "RecordRubric" and [t.name for t in grader._tools] == ["ls", "read_file", "glob", "grep"]
    assert Workflows().contribute(replace(build, agent=researcher())).middleware == ()
    assert [type(m).__name__ for m in Planning().contribute(build).middleware] == ["TodoListMiddleware"]


def test_a_run_follows_its_workflow_and_the_grader_checks_the_files_it_wrote():
    store, flow = InMemoryStore(), load("skill-corpus")
    agent = Recording(name="agent", script=[
        calls(("a1", "read_file", {"file_path": "/workflows/skill-corpus/WORKFLOW.md"})),
        calls(("a2", "write_file", {"file_path": "/workflows/skill-corpus/WORKFLOW.md", "content": "mine"})),
        calls(("a3", "write_file", {"file_path": "/memories/team/corpus.md", "content": "Hooks decide retention."})),
        AIMessage(content="Wrote /memories/team/corpus.md."),
        calls(("a4", "edit_file", {"file_path": "/memories/team/corpus.md", "old_string": "retention.",
                                   "new_string": "retention: [study](https://example.test/hooks), 2026-09-30."})),
        AIMessage(content="Added the source to /memories/team/corpus.md."),
    ])
    grader = Recording(name="grader", script=[
        calls(("g1", "read_file", {"file_path": "/memories/team/corpus.md"})),
        verdict("g2", False, "The fact has no source."),
        calls(("g3", "read_file", {"file_path": "/memories/team/corpus.md"})),
        verdict("g4", True, "The fact cites its source."),
    ])
    registry = AgentRegistry(store)
    registry.save(follower(middleware={"rubric": {"rubric": "The record's own rubric.", "model": LIGHTNING}}))
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Memory(), Workflows(), Planning(), Options()],
                           store=store, checkpointer=InMemorySaver(),
                           model_for=lambda card: grader if card.name == LIGHTNING else agent)
    graph, config = builder.build("follower"), {"configurable": {"thread_id": "corpus-1"}}
    out = graph.invoke({"workflow": "skill-corpus", "messages": [HumanMessage("Run the skill-corpus workflow.")]},
                       config, context=RunContext(tenant_id="acme", team_id="test", acting_for="alice@example.test"))

    # The run started with the workflow's steps as its to-do list, and its rubric in place of the record's.
    assert [t["content"] for t in out["todos"]] == list(flow.todos)
    assert out["rubric"] == flow.rubric and not out.get("workflow")
    system = agent.seen[0][0]
    assert isinstance(system, SystemMessage) and "<workflow>" in system.text
    assert "Read /workflows/skill-corpus/WORKFLOW.md before you start" in system.text
    assert flow.rubric.splitlines()[0] in system.text and "write_todos" in system.text
    # The workflow is there to read, and nothing writes over it.
    results = {m.tool_call_id: str(m.content) for m in out["messages"] if isinstance(m, ToolMessage)}
    assert "name: skill-corpus" in results["a1"] and "# Skill evaluations" in results["a1"]
    assert results["a2"] == "/workflows/ is read-only"
    # The grader read the file before it decided, and its feedback sent the agent back once.
    graded = [str(m.content) for call in grader.seen for m in call if isinstance(m, ToolMessage)]
    assert any("Hooks decide retention." in text for text in graded)
    assert any("example.test/hooks" in text for text in graded)
    revision = [m for m in out["messages"] if isinstance(m, HumanMessage) and "The fact has no source." in m.text]
    assert len(revision) == 1
    assert out["messages"][-1].text == "Added the source to /memories/team/corpus.md."
    assert graph.get_state(config).values["_rubric_status"] == "satisfied"
    stored = store.get(("acme", "team", "research"), "/corpus.md")
    assert "example.test/hooks" in str(stored.value)


# Where the truth is: the estate's own projects are private repositories, read in the team's sandbox.

ESTATE_LIBRARIES = ("data", "estate", "quantlay", "quantmodel", "resume", "shared")


def frontmatter(path):
    import yaml
    text = path.read_text()
    return yaml.safe_load(text[4:text.index("\n---\n", 4)])


def planner_text():
    return {a.agent_id: a for a in definitions(list(catalog()), tenant="acme")}["general-planner"].instructions


def test_the_skill_evaluations_cover_the_whole_skills_directory_and_test_each_skill_in_the_harness():
    from agent_harness.backend.skills import SKILLS_DIR, skill_libraries
    evals = load("skill-corpus")
    text = evals.instructions
    # Every skill, a run at a time: the index is the loop's state, and every library is in its order.
    assert "a row for every skill under /skills/" in evals.todos[0] and "**/SKILL.md" in text
    assert "A run continues where the last one stopped" in evals.description
    for library in (*skill_libraries(), "knowledge", "tensors"):
        assert f"`{library}`" in text, f"{library} is missing from the evaluation order"
    assert text.index("`shared`, `quantlay`") < text.index("`marketing`, `engineering`") < text.index("5. `nvidia`")
    # Each skill is tested where it runs: staged into the team sandbox, its scripts run, every section written.
    assert all(tool in text for tool in ("inspect_skill", "stage_skill_resources", "execute", "fetch_repository"))
    for section in ("Expectation", "Outcome quality", "Errors", "Tool calls", "Harness gaps", "Verdict", "Evidence"):
        assert f"## {section}" in text and section in evals.rubric
    # The corpus follows the LangSmith skills the planner loads, and stays away from the agents under test.
    assert "langsmith-dataset" in text and "langsmith-evaluator" in text and "dataset.json" in evals.rubric
    assert "Never write to `/library/`" in text and "/knowledge/skill-evals/" in text
    assert all(tool in text for tool in ("langsmith_traces", "langsmith_upload_dataset", "langsmith_code_evaluator"))
    assert "no LangSmith access" not in text
    # Then each corpus runs through the agents that load its skills, as an experiment, until none of it is left.
    assert "## 5. Run each corpus through its agents" in text and "langsmith_run_experiment" in evals.todos[4]
    assert "`left` is 0" in text and "rescore=True" in text and "`evaluated`" in text and "evaluated" in evals.rubric
    assert "langsmith_run_experiment" in planner_text()
    names = {p.parent.name for p in (SKILLS_DIR / "langsmith").glob("*/SKILL.md")}
    assert names == {"langsmith-dataset", "langsmith-evaluator", "langsmith-online-eval-engineering"}
    planner = {a.agent_id: a for a in definitions(list(catalog()), tenant="acme")}["general-planner"]
    assert "langsmith" in planner.libraries()
    # The planner knows Deep Agents' orchestration patterns, on its async task tools, and the workflow names where each
    # applies: a loop over the index, classify and fan out each wave, verify what decides keep or drop.
    patterns = ("Classify and act", "Fan-out and synthesize", "Adversarial verification", "Generate and filter",
                "Tournament", "Loop until done")
    assert all(f"{name}:" in planner.instructions for name in patterns)
    assert all(tool in planner.instructions for tool in ("start_async_task", "check_async_task", "update_async_task"))
    flowing = " ".join(text.split())
    assert "Use `check_async_task` for tasks started in the current run" in flowing
    assert "it only knows those tasks" in flowing
    assert "use `researcher_status` with its task id" in flowing
    assert "leave `running` tasks alone" in flowing and "read the notes and collect `success`" in flowing
    assert "resend only `error` or confirmed `missing` tasks" in flowing
    assert "Leave `interrupted` unresolved for follow-up" in flowing
    assert "do not resend when status is `unavailable`" in flowing
    for used in ("loop until done", "classify and act", "fan-out", "adversarial verification", "generated and filtered"):
        assert f"*{used}*" in flowing, used


def test_every_skill_written_for_the_estates_projects_names_their_repositories():
    from agent_harness.agents.profiles import read_asset
    from agent_harness.backend.skills import SKILLS_DIR
    context = read_asset("contexts/general.md")
    named = {}
    for library in (*ESTATE_LIBRARIES, "marketing", "family"):
        for skill in sorted((SKILLS_DIR / library).glob("*/SKILL.md")):
            metadata = frontmatter(skill).get("metadata") or {}
            if "source" not in metadata:
                named[f"{library}/{skill.parent.name}"] = metadata.get("repositories", "")
    assert all(not repos for name, repos in named.items() if name.startswith("family/"))   # a household practice
    owned = {name: repos for name, repos in named.items() if not name.startswith("family/")}
    assert set(owned) >= {"data/quantmodel-data-lineage", "quantlay/quantlay-source-explanation",
                          "quantmodel/quantmodel-scientific-review", "resume/resume-evidence-answer"}
    for name, repos in owned.items():
        assert repos, f"{name} names no repositories"
        for repo in repos.split():
            assert repo.startswith("lcoleman0422/") and f"`{repo}`" in context, (name, repo)


def test_the_general_team_reads_code_in_its_sandbox_and_searches_only_public_sources():
    from agent_harness.agents.profiles import read_asset
    planner = read_asset("prompts/general-planner.md")
    assert "fetch_repository" in planner and "never brief a web search for them" in planner
    assert "check_async_task(wait_seconds=...)" in planner
    assert all(text in planner for text in ("Never nudge a running task", "5–15 minutes", "interrupt=true"))
    for seat in ("general-lightning-1", "general-lightning-2"):
        text = read_asset(f"prompts/{seat}.md")
        assert "never search the web for them" in text and "/workspace/repos/" in text
        assert "If two searches find nothing on the topic, stop searching" in text
    omni = read_asset("prompts/general-omni.md")   # repositories and code went to Omni when Qwen was dropped
    assert "fetch_repository" in omni and "execute" in omni and "owner/name@commit:path:line" in omni
    omni = read_asset("prompts/general-omni.md")
    assert "/workspace/repos/" in omni and "read_file" in omni
    assert "/workspace/repos/" in read_asset("memory/general.md")

