"""Retrieval before the model (`middleware/retrieve_first.py`, plan 023): the visitor's question is searched in the
agent's libraries before the run, each library's passages that fit its budget follow the question on each model call as
the knowledge base's information for it, without ever entering the thread's saved history, and a library's archive of
earlier versions is left to `search_knowledge`."""

import asyncio
import json
import logging
import re
from importlib.resources import files
from uuid import uuid4

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import Field

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, Routes, standard
from agent_harness.agents.profiles import definitions
from agent_harness.backend.library import load
from agent_harness.context import FLEET, RunContext
from agent_harness.middleware.retrieve_first import Budget, RetrieveFirst, admit, question_of, render
from agent_harness.retrieval import rankers

KB = "Here is the information from the knowledge base for this question"
from agent_harness.settings import HarnessSettings

OMNI = "nemotron-3-nano-omni"
CONCEPTS = {"pressure": 0, "sacks": 0, "edge": 0, "budget": 1, "salary": 1, "cap": 1, "rain": 2, "snow": 2}
TRAILER = "\n\n(The visitor is looking at the harness.)"


def embed(texts):
    out = []
    for text in texts:
        vector = [0.0] * 3 + [0.05]
        for word in re.findall(r"[a-z]+", text.lower()):
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        out.append(vector)
    return out


def store():
    return InMemoryStore(index={"dims": 4, "embed": embed, "fields": ["text"]})


class Recording(GenericFakeChatModel):
    seen: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def agent(s, *, retrieve_first=("/library/resume/",), libraries=("resume", "resume-archive"), ranker=None, settings=None):
    registry = AgentRegistry(InMemoryStore())
    saved = registry.save(AgentVersion(
        agent_id="resume-ask", kind="deep-agent", description="Answers.", instructions="Answer briefly.", model=OMNI,
        memory=("library",), metadata={"libraries": list(libraries), "retrieve_first": list(retrieve_first),
                                       **({"retrieve_first_ranker": ranker} if ranker else {})}))
    model = Recording(messages=iter([AIMessage(content="ok"), AIMessage(content="ok")]))
    builder = AgentBuilder(registry, FLEET, standard(settings=settings or HarnessSettings()), store=s, checkpointer=InMemorySaver(),
                           model_for=lambda card: model)
    return builder.build(saved.ref), model


def ask(graph, content, tenant="acme"):
    args = ({"messages": [{"role": "user", "content": content}]}, {"configurable": {"thread_id": uuid4().hex}})
    return graph.invoke(*args, context=RunContext(tenant_id=tenant, team_id="r", acting_for="v/1"), durability="sync")["messages"]


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "corpus"
    (root / "harness").mkdir(parents=True)
    (root / "harness" / "case.md").write_text("# Harness case study\n\nEdge pressure produced four sacks.\n")
    (root / "harness" / "v0.md").write_text("# Harness notes, first version\n\nThe budget was the salary cap.\n")
    (root / "weather.md").write_text("Rain all afternoon and snow by night.\n")
    (root / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/v0.md]\n")
    s = store()
    load(s, "acme", "resume", [root])
    return s


def human_text(messages):
    last = next(m for m in reversed(messages) if isinstance(m, HumanMessage))
    return last.content if isinstance(last.content, str) else "".join(b.get("text", "") for b in last.content)


def test_the_question_is_searched_before_the_model_and_the_passages_follow_it(library):
    graph, model = agent(library)
    messages = ask(graph, "How did the edge pressure do?" + TRAILER)
    told = human_text(model.seen[0])
    assert told.startswith("How did the edge pressure do?") and TRAILER.strip() in told       # the question and its trailer, as sent
    assert KB in told and "From /library/resume/:" in told and "Harness case study (/library/resume/harness/case.md, lines" in told and "four sacks" in told
    assert told.index("four sacks") > told.index(TRAILER.strip())                              # the passages follow the question
    assert KB not in human_text(messages)                                                     # and the saved thread never holds them


def test_the_archive_of_earlier_versions_is_not_searched_unless_asked(library):
    graph, model = agent(library)
    ask(graph, "What was the salary cap budget?")
    assert "first version" not in human_text(model.seen[0]) and "harness/v0.md" not in human_text(model.seen[0])
    from agent_harness.backend import VectorBackend
    from agent_harness.backend.library import archive_of
    from agent_harness.backend.namespaces import library as namespace
    assert VectorBackend(library, namespace("acme", archive_of("resume"))).search("salary cap budget")["results"][0]["path"] == "/harness/v0.md"


def test_the_block_says_where_the_earlier_versions_are_when_the_agent_has_them(library):
    graph, model = agent(library)
    ask(graph, "How did the edge pressure do?")
    assert "search_knowledge, base library-resume-archive" in human_text(model.seen[0])
    graph, model = agent(library, libraries=("resume",))                                      # no archive mounted: nothing to point at
    ask(graph, "How did the edge pressure do?")
    assert "four sacks" in human_text(model.seen[0]) and "archive" not in human_text(model.seen[0])


def test_the_block_names_the_archive_only_when_it_holds_something(tmp_path):
    """Bug 2026-12-08: the deployed corpus has no `supersedes` entries, so `/library/resume-archive/` is mounted and empty,
    and the block still sent the model to it for "what changed": it searched, listed and grepped an empty archive."""
    root = tmp_path / "plain"
    (root / "harness").mkdir(parents=True)
    (root / "harness" / "case.md").write_text("# Harness case study\n\nEdge pressure produced four sacks.\n")
    s = store()
    load(s, "acme", "resume", [root])
    from agent_harness.backend import VectorBackend
    from agent_harness.backend.library import archive_of
    from agent_harness.backend.namespaces import library as namespace
    assert VectorBackend(s, namespace("acme", archive_of("resume"))).search("edge pressure")["results"] == []     # nothing archived
    graph, model = agent(s)                                                                    # the archive is mounted all the same
    ask(graph, "What changed about the edge pressure?")
    told = human_text(model.seen[0])
    assert "four sacks" in told and "archive" not in told and "earlier versions" not in told and "search_knowledge" not in told
    old = root.parent / "old"                                                                  # the next sync supersedes a note ...
    old.mkdir()
    (old / "v0.md").write_text("# Harness notes, first version\n\nThe edge pressure was two sacks.\n")
    (root / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/v0.md]\n")
    (root / "harness" / "v0.md").write_text((old / "v0.md").read_text())
    load(s, "acme", "resume", [root])
    graph, model = agent(s)                                                                    # ... and the same agent names the archive
    ask(graph, "What changed about the edge pressure?")
    assert "search_knowledge, base library-resume-archive" in human_text(model.seen[0])


def test_an_archive_that_is_empty_or_cannot_be_searched_is_not_named_and_never_fails_the_run(caplog):
    class Libraries:
        def __init__(self, archive):
            self.archive, self.asked = archive, []

        def search(self, query, path, limit):
            self.asked.append((path, limit))
            if not path.endswith("-archive/"):
                return {"results": [passage("/library/notes/a.md", "A note.", 1.0)], "error": None}
            if path != "/library/notes-archive/":
                return {"results": [], "error": None}                                          # any other archive: nothing in it
            if isinstance(self.archive, Exception):
                raise self.archive
            return self.archive

    def block(archive, archives=("library-notes-archive",)):
        backend = Libraries(archive)
        middleware = RetrieveFirst(backend, ["/library/notes/"], archives=archives)
        return middleware.before_agent({"messages": [HumanMessage("what changed?")]}, None)["retrieved"], backend

    held, backend = block({"results": [passage("/library/notes-archive/old.md", "Older.", 0.1)], "error": None})
    assert "A note." in held and "search_knowledge, base library-notes-archive." in held
    assert ("/library/notes-archive/", 1) in backend.asked                                       # one passage is all it takes to know
    empty, _ = block({"results": [], "error": None})
    assert "A note." in empty and "archive" not in empty and "earlier versions" not in empty
    with caplog.at_level(logging.WARNING, logger="agent_harness.middleware.retrieve_first"):
        unsearchable, _ = block({"results": [], "error": "search is unavailable (no index)"})
        down, _ = block(ConnectionError("the archive's store is down"))
    assert "A note." in unsearchable and "archive" not in unsearchable and "A note." in down and "archive" not in down
    assert "no index" in caplog.text and "the archive's store is down" in caplog.text
    none, backend = block({"results": [], "error": None}, archives=())                         # no archive mounted: nothing asked
    assert "archive" not in none and all(path == "/library/notes/" for path, _ in backend.asked)
    both, _ = block({"results": [passage("/library/notes-archive/old.md", "Older.", 0.1)], "error": None},
                    archives=("library-notes-archive", "library-docs-archive"))                 # a second archive that is empty
    assert "base library-notes-archive." in both and "docs-archive" not in both


def test_neither_the_prompt_nor_the_skill_names_the_archive_the_block_does_when_there_is_one():
    (record,) = [r for r in definitions(["resume"], tenant="resume-visitors") if r.agent_id == "resume-ask"]
    skill = files("agent_harness").joinpath("skills/resume/resume-evidence-answer/SKILL.md").read_text(encoding="utf-8")
    assert "archive" not in record.instructions and "library-resume-archive" not in skill      # an empty archive is not sent to
    assert "where the earlier versions are" in skill and "search_knowledge" in skill           # the skill follows the block's pointer


def docs_library(s, tmp_path):
    docs = tmp_path / "docs-corpus"                                                              # what live-resume's sync writes
    (docs / "quantlay").mkdir(parents=True)
    (docs / "quantlay" / "README.md").write_text("# Quantlay README\n\nThe session budget is the salary cap of a run: the roster page shows it.\n")
    (docs / "SOURCES.json").write_text("{}\n")
    (docs / "manifest.yaml").write_text('"/SOURCES.json":\n  public: false\n')
    load(s, "acme", "resume-docs", [docs])
    return s


def test_the_projects_docs_are_searched_first_when_named_and_follow_the_notes(library, tmp_path):
    docs_library(library, tmp_path)
    graph, model = agent(library, retrieve_first=("/library/resume/", "/library/resume-docs/"),
                         libraries=("resume", "resume-archive", "resume-docs"))
    ask(graph, "What is the salary cap budget of a run? And the edge pressure?")
    told = human_text(model.seen[0])
    assert KB in told and "roster page" in told and "Quantlay README (/library/resume-docs/quantlay/README.md, lines" in told
    assert told.index("From /library/resume/:") < told.index("four sacks") < told.index("From /library/resume-docs/:") < told.index("roster page")
    assert "SOURCES" not in told                                                                  # a private file is never a passage
    assert "search_knowledge, base library-resume-archive" in told                                 # the archive is still pointed to


def test_a_mounted_library_not_named_is_left_to_search_knowledge(library, tmp_path):
    docs_library(library, tmp_path)
    graph, model = agent(library, libraries=("resume", "resume-archive", "resume-docs"))
    ask(graph, "What is the salary cap budget of a run?")
    told = human_text(model.seen[0])
    assert "roster page" not in told and "resume-docs" not in told                                 # not searched first, not announced
    from agent_harness.backend import VectorBackend
    from agent_harness.backend.namespaces import library as namespace
    docs_hit = VectorBackend(library, namespace("acme", "resume-docs")).search("salary cap budget")["results"][0]
    assert docs_hit["path"] == "/quantlay/README.md" and docs_hit["meta"]["project"] == "quantlay"  # but it is there for search_knowledge


def passage(path, text, score):
    return {"path": path, "lines": [1, 1], "text": text, "score": score, "meta": {}}


def test_each_mount_has_its_own_budget_so_a_big_library_never_crowds_the_notes_out():
    class Two:
        def search(self, query, path, limit):
            if path == "/library/notes/":
                return {"results": [passage("/library/notes/a.md", "A note.", 0.2)], "error": None}
            return {"results": [passage(f"/library/docs/{i}.md", f"Doc {i}.", 0.9) for i in range(20)], "error": None}

    block = RetrieveFirst(Two(), ["/library/notes/", "/library/docs/"], budget=Budget(passages=3, documents=3)).before_agent(
        {"messages": [HumanMessage("q?")]}, None)["retrieved"]
    assert "A note." in block and block.index("A note.") < block.index("Doc 0.")             # lower scored, still in, and first
    assert block.count("Doc ") == 3                                                          # the docs fill their own budget only


def test_a_mount_whose_search_fails_drops_only_its_own_passages(caplog):
    class Half:
        def search(self, query, path, limit):
            if path == "/library/docs/":
                raise ConnectionError("the docs store is down")
            return {"results": [passage("/library/notes/a.md", "A note.", 1.0)], "error": None}

    middleware = RetrieveFirst(Half(), ["/library/notes/", "/library/docs/"])
    with caplog.at_level(logging.WARNING, logger="agent_harness.middleware.retrieve_first"):
        block = middleware.before_agent({"messages": [HumanMessage("q?")]}, None)["retrieved"]
    assert KB in block and "A note." in block and "From /library/docs/:" not in block
    assert "/library/docs/" in caplog.text and "the docs store is down" in caplog.text


def test_a_library_that_is_empty_for_the_tenant_leaves_the_question_alone():
    graph, model = agent(store())
    ask(graph, "How did the edge pressure do?" + TRAILER)
    assert human_text(model.seen[0]) == "How did the edge pressure do?" + TRAILER


def test_another_tenants_library_is_never_searched(library):
    graph, model = agent(library)
    ask(graph, "How did the edge pressure do?", tenant="other")
    assert "four sacks" not in human_text(model.seen[0])


def test_a_search_that_fails_adds_nothing_and_does_not_fail_the_run(caplog):
    class Down:
        def search(self, query, path, limit):
            raise ConnectionError("the store is down")

    middleware = RetrieveFirst(Down(), ["/library/resume/"])
    with caplog.at_level(logging.WARNING, logger="agent_harness.middleware.retrieve_first"):
        assert middleware.before_agent({"messages": [HumanMessage("anything?")]}, runtime=None) == {"retrieved": ""}
    assert "the store is down" in caplog.text
    assert middleware.before_agent({"messages": []}, runtime=None) == {"retrieved": ""}        # no question: nothing to search


def test_a_run_clears_the_previous_runs_passages():
    class Finds:
        def search(self, query, path, limit):
            return {"results": [{"path": "/a.md", "lines": [1, 1], "text": "A passage.", "score": 1.0, "meta": {}}] if query == "yes" else [],
                    "error": None}

    middleware = RetrieveFirst(Finds(), ["/library/x/"])
    assert "A passage." in middleware.before_agent({"messages": [HumanMessage("yes")]}, None)["retrieved"]
    assert middleware.before_agent({"messages": [HumanMessage("no")]}, None) == {"retrieved": ""}


def test_a_mount_the_agent_does_not_have_is_refused_when_it_is_built():
    with pytest.raises(ValueError, match=r"retrieve_first names \['/library/nowhere/'\], which are not searchable mounts"):
        agent(store(), retrieve_first=("/library/nowhere/",))


def test_the_resume_profile_mounts_its_library_archive_and_docs_and_retrieves_first_from_the_notes_then_the_docs():
    (record,) = [r for r in definitions(["resume"], tenant="resume-visitors") if r.agent_id == "resume-ask"]
    assert "library" in record.memory and record.libraries() == ("resume", "resume-archive", "resume-docs")
    assert record.metadata["retrieve_first"] == ["/library/resume/", "/library/resume-docs/"]  # the notes, then the projects' docs
    assert record.skill_sources == ("/skills/resume/",)                                       # the skill library is a different thing


def frontier_resume_ask(s):
    """The shipped `resume-ask` record on Claude Haiku through the Anthropic key (the frontier alone, on the `haiku`
    route), built over the store `s` with every capability, as the server builds it: (graph, the fleet cards its
    `model_for` was asked for)."""
    pytest.importorskip("langchain_nvidia_ai_endpoints")   # the builder makes the fleet's cards known to it
    env = {"HARNESS_FRONTIER": json.dumps({"model": "anthropic:claude-haiku-5-5", "window": 200000, "output": 16384,
                                           "modalities": ["text", "image"],
                                           "settings": {"output_config": {"effort": "low"}}}),
           "HARNESS_ROUTES": json.dumps({"routes": {"haiku": {"groups": {"main": ["frontier"]}}}})}
    (record,) = definitions(["resume"], tenant="acme", routes={"resume-ask": "haiku"})
    registry, asked = AgentRegistry(InMemoryStore()), []
    saved = registry.save(record)
    builder = AgentBuilder(registry, FLEET, standard(settings=HarnessSettings()), store=s,
                           checkpointer=InMemorySaver(), model_for=lambda card: asked.append(card.name),
                           routes=Routes.from_env(env), grader="nemotron-3-super")
    return builder.build(saved.ref), asked


def test_resume_ask_on_the_frontier_alone_searches_first_and_makes_no_fleet_model(library, anthropic_wire):
    """The résumé's Ask on Claude Haiku through the Anthropic key, with the shipped record and its library and
    memory mounts: the question is searched before the model, the passages reach Anthropic after it, and nothing is
    made or called on the fleet, though the deployment names a fleet grader."""
    graph, asked = frontier_resume_ask(library)
    thinking = {"type": "thinking", "thinking": "The passages say four sacks.", "signature": "ErUBCkYI"}
    anthropic_wire.reply(thinking, {"type": "text", "text": "Four sacks."})
    messages = ask(graph, "How did the edge pressure do?" + TRAILER)
    (request,) = anthropic_wire.requests
    told = json.dumps(request["messages"][-1])                                   # the question as Anthropic got it
    assert "four sacks" in told and "Harness case study (/library/resume/harness/case.md" in told
    assert told.index("four sacks") > told.index("The visitor is looking at")   # the passages follow the question
    assert KB not in human_text(messages)                                       # and the saved thread never holds them
    assert messages[-1].content == [thinking, {"type": "text", "text": "Four sacks."}]
    assert request["model"] == "claude-haiku-5-5" and "temperature" not in request and asked == []


def tool_use(n, name, **args):
    """A tool call as Anthropic's API returns it."""
    return {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": args}


def test_resume_ask_has_search_knowledge_from_its_first_call_because_its_prompt_and_block_send_it_there(library, tmp_path, anthropic_wire):
    """Bug 2026-12-08: the prompt, the résumé skill and the retrieve-first block tell the model to call `search_knowledge`,
    but it was a skill tool (shown only once the model had read `/skills/knowledge/SKILL.md`, which nothing told it to
    read), so Haiku's first call came back "search_knowledge is not a valid tool". An agent that retrieves first has the
    tool from its first model call; the skill is still there to read, and still lists it."""
    docs_library(library, tmp_path)
    graph, _ = frontier_resume_ask(library)
    anthropic_wire.reply(tool_use(0, "read_file", file_path="/skills/knowledge/SKILL.md", limit=1000),      # reading the skill adds nothing twice
                         tool_use(1, "search_knowledge", query="salary cap budget", base="library-resume-archive"),
                         tool_use(2, "search_knowledge", query="roster page budget", base="library-resume-docs"), stop_reason="tool_use")
    anthropic_wire.reply({"type": "text", "text": "From the archive."})
    messages = ask(graph, "How did the budget wording change?" + TRAILER)
    first, after = anthropic_wire.requests
    (tool,) = [t for t in first["tools"] if t["name"] == "search_knowledge"]                  # in the tool list the model was given
    assert "library-resume-archive: /library/resume-archive/: the earlier versions of resume's files" in tool["description"]
    assert "empty when nothing was superseded" in tool["description"] and "library-resume-docs: /library/resume-docs/" in tool["description"]
    searched = [m.text for m in messages if isinstance(m, ToolMessage) and m.name == "search_knowledge"]
    assert len(searched) == 2 and not any("not a valid tool" in text for text in searched)
    assert "The budget was the salary cap" in searched[0] and "/library/resume-archive/harness/v0.md" in searched[0]       # the archive's passage
    assert "roster page" in searched[1] and "/library/resume-docs/quantlay/README.md" in searched[1]                         # the projects' docs
    assert messages[-1].text == "From the archive." and [tool["name"] for tool in after["tools"]].count("search_knowledge") == 1


def test_an_agent_that_does_not_retrieve_first_still_has_search_knowledge_only_from_the_skill(library):
    """The knowledge tools are skill tools by design (a planner that delegates never carries their schemas): only an agent
    whose block names `search_knowledge` has it bound from the start."""
    bound = []

    class Bound(Recording):
        def bind_tools(self, tools, **kwargs):
            bound.append([getattr(t, "name", None) or t.get("name") for t in tools])
            return self

    for retrieves, expected in ((("/library/resume/",), True), ((), False)):
        bound.clear()
        registry = AgentRegistry(InMemoryStore())
        saved = registry.save(AgentVersion(
            agent_id="resume-ask", kind="deep-agent", description="Answers.", instructions="Answer briefly.", model=OMNI,
            memory=("library",), metadata={"libraries": ["resume", "resume-archive"], "retrieve_first": list(retrieves)}))
        model = Bound(messages=iter([AIMessage(content="ok")]))
        builder = AgentBuilder(registry, FLEET, standard(settings=HarnessSettings()), store=library, checkpointer=InMemorySaver(),
                               model_for=lambda card: model)
        ask(builder.build(saved.ref), "How did the edge pressure do?")
        assert ("search_knowledge" in bound[0]) is expected
        assert "ask_knowledge" not in bound[0]                                           # no base answers questions here


def test_a_profile_cannot_retrieve_from_a_corpus_it_does_not_mount(monkeypatch):
    from agent_harness.agents import profiles
    catalog = profiles.catalog()
    spec = catalog["resume"]["agents"][0]
    for corpora, retrieve, ok in ((["resume"], ["resume"], True), (["resume"], ["elsewhere"], False), ([], ["resume"], False)):
        bundle = {**catalog, "resume": {**catalog["resume"], "agents": [{**spec, "corpora": corpora, "retrieve_first": retrieve}]}}
        monkeypatch.setattr(profiles, "catalog", lambda bundle=bundle: bundle)
        if ok:
            (record,) = profiles.definitions(["resume"], tenant="resume-visitors")
            assert record.metadata["retrieve_first"] == ["/library/resume/"]
        else:
            with pytest.raises(ValueError, match="retrieve_first names corpora the agent doesn't mount"):
                profiles.definitions(["resume"], tenant="resume-visitors")


def test_what_fits_the_budget_is_admitted_best_first():
    def hit(path, text="x" * 400, score=1.0):
        return {"path": path, "lines": [1, 2], "text": text, "score": score, "meta": {}}

    results = [hit("/a.md"), hit("/a.md"), hit("/b.md"), hit("/c.md"), hit("/d.md"), hit("/e.md"), hit("/a.md")]
    kept = admit(results, Budget(passages=6, documents=4, tokens=6000))
    assert [r["path"] for r in kept] == ["/a.md", "/a.md", "/b.md", "/c.md", "/d.md", "/a.md"]   # a fifth document is passed over, not the end
    assert len(admit(results, Budget(passages=2))) == 2
    big = [hit("/a.md", "y" * 8000), hit("/b.md", "z" * 400)]
    assert [r["path"] for r in admit(big, Budget(tokens=1000))] == ["/b.md"]                        # too big: passed over, a smaller one still fits


def test_the_block_names_each_passage_and_the_question_loses_the_trailer():
    block = render([("/library/a/", [{"path": "/harness/case.md", "lines": [3, 9], "text": "Four sacks.", "meta": {"title": "Case", "as_of": "2026-10-13"}},
                                     {"path": "/loose.md", "lines": [1, 1], "text": "Plain.", "meta": {}}]),
                    ("/library/b/", [])])
    assert block.startswith(KB) and "From /library/a/:" in block and "From /library/b/:" not in block   # an empty mount has no section
    assert "[Case (/harness/case.md, lines 3-9, as of 2026-10-13)]\nFour sacks." in block and "[(/loose.md, lines 1-1)]\nPlain." in block
    assert render([]) == "" and render([("/library/a/", [])]) == ""
    assert "base library-a-archive or library-b-archive" in render([("/library/a/", [{"path": "/x.md", "lines": [1, 1], "text": "T.", "meta": {}}])],
                                                                  ("library-a-archive", "library-b-archive"))
    assert question_of([HumanMessage("First."), AIMessage("a"), HumanMessage("Second?" + TRAILER)]) == "Second?"
    assert question_of([HumanMessage([{"type": "text", "text": "Listed?"}, {"type": "image", "url": "x"}])]) == "Listed?"
    assert question_of([AIMessage("only me")]) is None and question_of([HumanMessage(TRAILER)]) is None


# ---- rankers: the order of a mount's candidates before the budget meets them ----

LINKED = {"x/a.md": "# Alpha notes\n\nPressure sacks edge, and [budget](b.md).\n",
          "x/b.md": "# Money\n\nPressure edge: budget salary cap.\n",
          "x/c.md": "# Weather\n\nPressure sacks edge, rain snow rain snow.\n"}
ASKED = "pressure sacks edge"            # cosine: a 0.95, c 0.60, b 0.56 (b is the one a links to)


class Embedded(HarnessSettings):
    """Settings whose embedding model is the test's concept counter, as `HARNESS_EMBED_URL` would name one."""

    def embeddings(self):
        return embed


class Mounted:
    """A library served at `/library/resume/`, as the mount table does: the passages' paths carry the mount."""

    def __init__(self, s):
        from agent_harness.backend import VectorBackend
        from agent_harness.backend.namespaces import library as namespace
        settings = HarnessSettings()
        self.vectors = VectorBackend(s, namespace("acme", "resume"), query_prefix=settings.query_prefix,
                                     passage_prefix=settings.passage_prefix)

    def search(self, query, path, limit):
        found = self.vectors.search(query, "/", limit)
        return {**found, "results": [{**r, "path": "/library/resume" + r["path"]} for r in found["results"]]}


@pytest.fixture
def linked(tmp_path):
    root = tmp_path / "linked"
    for name, text in LINKED.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    s = store()
    load(s, "acme", "resume", [root])
    return s


def first(s, ranker="cosine", settings=None, **more):
    return RetrieveFirst(Mounted(s), ["/library/resume/"], ranker=ranker, settings=settings or Embedded(), **more)


def block_of(middleware, question=ASKED):
    return middleware.before_agent({"messages": [HumanMessage(question)]}, None)["retrieved"]


def documents(block):
    """The documents of a block's passages, in the order it shows them."""
    return re.findall(r"^\[[^\n]*?\(/library/resume/([^,]+), lines \d+-\d+", block, re.M)


def passages_of(block):
    """Each passage of a block with its label, whatever the order."""
    return sorted(re.split(r"\n\n(?=\[)", block)[1:])


def rerank_by(scores):
    """A stand-in for the rerank server: each passage's score is the first of `scores`' words its text holds."""
    return lambda url, model, question, texts, **kw: [next(v for k, v in scores.items() if k in t) for t in texts]


def test_a_ranker_orders_a_mounts_candidates_and_the_block_keeps_its_format(linked, monkeypatch):
    cosine = block_of(first(linked))
    assert documents(cosine) == ["x/a.md", "x/c.md", "x/b.md"]                    # a links to b, which the weather passes
    euler = block_of(first(linked, "euler_frenet"))
    assert documents(euler) == ["x/a.md", "x/b.md", "x/c.md"]                     # the link lifts it
    assert euler.startswith(KB) and "From /library/resume/:" in euler
    assert re.search(r"^\[Alpha notes \(/library/resume/x/a\.md, lines 1-3, as of \d{4}-\d\d-\d\d\)\]\n# Alpha notes", euler, re.M)
    assert passages_of(euler) == passages_of(cosine) and len(passages_of(euler)) == 3        # the same passages, in another order
    monkeypatch.setattr(rankers, "rerank_scores", rerank_by({"Weather": 0.9, "Money": 0.5, "Alpha": 0.1}))
    reranked = block_of(first(linked, "rerank", HarnessSettings(rerank_url="http://rerank.test")))
    assert documents(reranked) == ["x/c.md", "x/b.md", "x/a.md"] and passages_of(reranked) == passages_of(cosine)


def test_the_budget_meets_the_rankers_order_so_the_ranker_decides_which_passages_fit(linked):
    tight = Budget(passages=2)
    assert documents(block_of(first(linked, budget=tight))) == ["x/a.md", "x/c.md"]
    assert documents(block_of(first(linked, "euler_frenet", budget=tight))) == ["x/a.md", "x/b.md"]
    one_document = Budget(documents=1)
    assert documents(block_of(first(linked, "euler_frenet", budget=one_document))) == ["x/a.md"]


def test_the_default_ranker_is_the_searchs_own_order_and_reads_no_settings(linked, monkeypatch):
    def refuses(*args, **kwargs):
        raise AssertionError("the cosine ranker is not asked")

    monkeypatch.setattr(rankers, "rank", refuses)
    monkeypatch.setattr(HarnessSettings, "from_env", classmethod(refuses))
    plain = RetrieveFirst(Mounted(linked), ["/library/resume/"])
    assert plain.ranker == "cosine" and plain.settings is None
    assert documents(block_of(plain)) == ["x/a.md", "x/c.md", "x/b.md"] and plain.settings is None
    with pytest.raises(ValueError, match="'bm25' is not a ranker"):
        RetrieveFirst(Mounted(linked), ["/library/resume/"], ranker="bm25")


def test_a_ranker_that_cannot_run_leaves_the_cosine_block_unless_strict(linked, caplog):
    none = HarnessSettings()                                            # no embedding model, no rerank server
    cosine = block_of(first(linked))
    for ranker in ("euler_frenet", "rerank"):
        with caplog.at_level(logging.WARNING, logger="agent_harness.retrieval.rankers"):
            assert block_of(first(linked, ranker, none)) == cosine
        assert f"the {ranker} ranker failed for /library/resume/" in caplog.text
        with pytest.raises(LookupError):
            first(linked, ranker, none, strict=True).ranked(ASKED, "/library/resume/")


def test_the_middleware_reads_the_environment_for_its_settings_once_when_it_is_given_none(linked, monkeypatch):
    seen = []
    monkeypatch.setattr(HarnessSettings, "from_env", classmethod(lambda cls, env=None: seen.append(env) or Embedded()))
    middleware = RetrieveFirst(Mounted(linked), ["/library/resume/"], ranker="euler_frenet")
    assert documents(block_of(middleware)) == ["x/a.md", "x/b.md", "x/c.md"] and documents(block_of(middleware)) == ["x/a.md", "x/b.md", "x/c.md"]
    assert seen == [None] and middleware.embed is embed


def test_the_ranker_applies_in_the_async_path_too(linked):
    state = {"messages": [HumanMessage(ASKED)]}
    found = asyncio.run(first(linked, "euler_frenet").abefore_agent(state, None))["retrieved"]
    assert documents(found) == ["x/a.md", "x/b.md", "x/c.md"]


def test_an_agents_ranker_is_in_its_metadata_and_orders_what_its_model_is_given(linked):
    graph, model = agent(linked)
    ask(graph, ASKED)
    assert documents(human_text(model.seen[0])) == ["x/a.md", "x/c.md", "x/b.md"]
    for ranker in (None, "cosine"):                                      # unset, or cosine by name: today's order
        graph, model = agent(linked, ranker=ranker)
        ask(graph, ASKED)
        assert documents(human_text(model.seen[0])) == ["x/a.md", "x/c.md", "x/b.md"]
    graph, model = agent(linked, ranker="euler_frenet", settings=Embedded())
    messages = ask(graph, ASKED)
    told = human_text(model.seen[0])
    assert documents(told) == ["x/a.md", "x/b.md", "x/c.md"] and KB in told and KB not in human_text(messages)


def test_an_agent_whose_ranker_cannot_run_still_answers_from_the_cosine_order(linked, caplog):
    with caplog.at_level(logging.WARNING, logger="agent_harness.retrieval.rankers"):
        graph, model = agent(linked, ranker="rerank")                    # no HARNESS_RERANK_URL in these settings
        ask(graph, ASKED)
    assert documents(human_text(model.seen[0])) == ["x/a.md", "x/c.md", "x/b.md"] and "HARNESS_RERANK_URL is not set" in caplog.text


def test_a_ranker_that_does_not_exist_is_refused_when_the_agent_is_built(linked):
    with pytest.raises(ValueError, match="resume-ask: retrieve_first_ranker 'bm25' is not a ranker: they are cosine, rerank, euler_frenet"):
        agent(linked, ranker="bm25")
