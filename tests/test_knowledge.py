"""A served agent's knowledge: `/knowledge/` and `/library/` are `VectorBackend` mounts on its `HarnessBackend`,
scoped to the run's tenant, found by meaning with `search_knowledge`, and the documents people attach are kept
there. Built with every capability (`standard()`), as agent-protocol serves it."""

import asyncio
import base64
import io
from uuid import uuid4

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import Field

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion, standard
from agent_harness.agents.profiles import definitions
from agent_harness.backend import HarnessBackend
from agent_harness.backend.documents import part_names, pieces, text_of
from agent_harness.backend.library import load
from agent_harness.backend.store import server_index
from agent_harness.context import FLEET, RunContext
from agent_harness.settings import HarnessSettings

OMNI = "nemotron-3-nano-omni"
CONCEPTS = {"pass": 0, "rush": 0, "edge": 0, "pressure": 0, "sacks": 0, "salary": 1, "cap": 1, "budget": 1,
            "weather": 2, "rain": 2, "snow": 2, "holding": 3, "penalty": 3, "flag": 3}
GAME = ("Week 9 notes.\nRain all afternoon.\n\nThe defense won with edge pressure: four sacks off the left side.\n\n"
        "The salary cap leaves room for one more signing.\n")


def embed(texts):
    """Words that mean the same thing share an axis, as a real embedding model puts them close."""
    vectors = []
    for text in texts:
        vector = [0.0] * 4 + [0.05]
        for word in text.lower().replace(".", " ").replace(",", " ").replace(":", " ").split():
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        vectors.append(vector)
    return vectors


def indexed():
    return InMemoryStore(index={"dims": 5, "embed": embed, "fields": ["text"]})


def pdf(text):
    """A one-page PDF whose text layer says `text`."""
    stream = f"BT /F1 12 Tf 72 712 Td ({text}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for n, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % n + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


class Scripted(GenericFakeChatModel):
    prompts: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages[0].text if messages and messages[0].type == "system" else "")
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"id": "call-" + uuid4().hex, "name": name, "args": args}])


def searching(query):
    return [call("read_file", file_path="/skills/knowledge/SKILL.md"), call("search_knowledge", query=query)]


def build(store, turns, *, memory=("knowledge",), metadata=None, settings=None):
    registry = AgentRegistry(InMemoryStore())
    agent = registry.save(AgentVersion(agent_id="researcher", kind="deep-agent", description="Finds things.",
                                       instructions="Help.", model=OMNI, memory=memory,
                                       metadata={"knowledge_base": "research", **(metadata or {})}))
    model = Scripted(messages=iter([*turns, AIMessage(content="done")]))
    builder = AgentBuilder(registry, FLEET, standard(settings=settings or HarnessSettings()), store=store,
                           checkpointer=InMemorySaver(), model_for=lambda card: model)
    return builder.build(agent.ref)


def run(graph, content="Go.", *, person="alice@acme.test", tenant="acme", async_run=False):
    args = ({"messages": [{"role": "user", "content": content}]}, {"configurable": {"thread_id": uuid4().hex}})
    context = RunContext(tenant_id=tenant, team_id="research", acting_for=person)
    if async_run:
        return asyncio.run(graph.ainvoke(*args, context=context))["messages"]
    return graph.invoke(*args, context=context, durability="sync")["messages"]  # LangGraph 1.2.14: see test_memory


def answers(messages, name):
    return [m.text for m in messages if isinstance(m, ToolMessage) and m.name == name]


def kept(store, *namespace):
    return sorted(item.key for item in store.search(namespace, limit=100))


@pytest.mark.parametrize("async_run", [False, True])
def test_what_one_person_writes_down_the_tenant_finds_by_meaning(async_run):
    store = indexed()
    run(build(store, [call("write_file", file_path="/knowledge/eagles.md", content=GAME)]), async_run=async_run)
    assert kept(store, "acme", "knowledge", "research", "files") == ["/eagles.md"]

    found = answers(run(build(store, searching("how did the pass rush do?")), person="bob@acme.test",
                        async_run=async_run), "search_knowledge")
    assert "four sacks" in found[0] and "/knowledge/eagles.md" in found[0]
    elsewhere = answers(run(build(store, searching("how did the pass rush do?")), person="oscar@other.test",
                            tenant="other", async_run=async_run), "search_knowledge")
    assert "four sacks" not in elsewhere[0]


@pytest.mark.parametrize("async_run", [False, True])
def test_attached_documents_are_kept_in_the_knowledge_base_and_found(async_run):
    store = indexed()
    notes = "Holding penalty on the left tackle, flagged twice.\n"
    image = {"type": "image", "base64": base64.b64encode(b"\x89PNG\r\n").decode(), "mime_type": "image/png"}
    content = [{"type": "text", "text": "Keep these."},
               {"type": "file", "base64": base64.b64encode(notes.encode()).decode(), "mime_type": "text/markdown",
                "extras": {"filename": "notes.md"}},
               {"type": "file", "source_type": "base64", "mime_type": "application/pdf",
                "filename": "Week 9 report.pdf",
                "data": base64.b64encode(pdf("Edge pressure: four sacks off the left side")).decode()},
               image]
    messages = run(build(store, searching("pass rush")), content, async_run=async_run)
    assert kept(store, "acme", "knowledge", "research", "files") == ["/uploads/Week-9-report.pdf.txt",
                                                                     "/uploads/notes.md"]
    sent = messages[0].content
    assert sent[0] == {"type": "text", "text": "Keep these."} and sent[3] == image
    assert "kept at /knowledge/uploads/notes.md" in sent[1]["text"]
    assert "kept at /knowledge/uploads/Week-9-report.pdf.txt" in sent[2]["text"]
    assert "base64" not in str(sent[1:3])
    assert "four sacks" in answers(messages, "search_knowledge")[0]


def test_a_long_attachment_is_kept_in_parts_within_the_file_limit():
    store = indexed()
    long = "\n\n".join(f"Paragraph {n}: the edge pressure held all game." for n in range(120))
    attached = {"type": "file", "base64": base64.b64encode(long.encode()).decode(), "mime_type": "text/plain",
                "extras": {"filename": "game.txt"}}
    settings = HarnessSettings(max_file_bytes=2048)
    messages = run(build(store, [], settings=settings), [attached])
    parts = kept(store, "acme", "knowledge", "research", "files")
    assert len(parts) == 3 and parts[0] == "/uploads/game.part-01.txt"
    assert all(len(store.get(("acme", "knowledge", "research", "files"), p).value["content"].encode()) <= 2048
               for p in parts)
    assert "/knowledge/uploads/game.part-03.txt" in messages[0].content[0]["text"]


def test_without_a_vector_index_nothing_is_kept_unsearchable_and_the_agent_is_told():
    store = InMemoryStore()
    attached = {"type": "file", "base64": base64.b64encode(b"Snow all day.").decode(), "mime_type": "text/plain"}
    messages = run(build(store, [call("write_file", file_path="/knowledge/x.md", content="Snow.")]), [attached])
    assert "no vector index" in answers(messages, "write_file")[0]
    assert messages[0].content[0] == attached and "no vector index" in messages[0].content[1]["text"]
    assert kept(store, "acme", "knowledge", "research", "files") == []


def test_a_library_is_loaded_outside_runs_and_read_only_to_agents(tmp_path):
    store = indexed()
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "penalties.md").write_text("Holding: a ten-yard penalty, and the flag stands.\n")
    (tmp_path / "rules" / "weather.pdf").write_bytes(pdf("Games go on in rain and snow."))
    (tmp_path / "rules" / "scan.bin").write_bytes(b"\x00\xff\x00")
    assert load(store, "acme", "nfl-rules", [tmp_path / "rules"]) == {
        "/penalties.md": None, "/scan.bin": None, "/weather.pdf.txt": None}
    graph = build(store, [*searching("what about a holding flag?"),
                          call("write_file", file_path="/library/nfl-rules/new.md", content="Anything goes.")],
                  memory=("library",), metadata={"libraries": ["nfl-rules"]})
    messages = run(graph)
    assert "ten-yard penalty" in answers(messages, "search_knowledge")[0]
    assert answers(messages, "write_file") == ["/library/nfl-rules/ is read-only"]
    assert "/new.md" not in kept(store, "acme", "library", "nfl-rules", "files")


def test_a_second_library_is_its_own_knowledge_base_beside_the_first(tmp_path):
    store = indexed()
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "harness.md").write_text("# The harness\n\nEdge pressure produced four sacks.\n")
    (tmp_path / "docs-corpus" / "quantlay").mkdir(parents=True)
    (tmp_path / "docs-corpus" / "quantlay" / "README.md").write_text("# Quantlay\n\nThe salary cap view is on the roster page.\n")
    (tmp_path / "docs-corpus" / "SOURCES.json").write_text("{}\n")
    (tmp_path / "docs-corpus" / "manifest.yaml").write_text('"/SOURCES.json":\n  public: false\n')
    load(store, "acme", "resume", [tmp_path / "notes"])
    load(store, "acme", "resume-docs", [tmp_path / "docs-corpus"])
    libraries = {"libraries": ["resume", "resume-archive", "resume-docs"]}

    def search(query, base):
        turns = [call("read_file", file_path="/skills/knowledge/SKILL.md"), call("search_knowledge", query=query, base=base)]
        return answers(run(build(store, turns, memory=("library",), metadata=libraries)), "search_knowledge")[0]

    docs = search("salary cap", "library-resume-docs")
    assert "/library/resume-docs/quantlay/README.md" in docs and "roster page" in docs and "four sacks" not in docs
    notes = search("edge pressure sacks", "library-resume")
    assert "/library/resume/harness.md" in notes and "roster page" not in notes
    assert "SOURCES.json" not in search("sources", "library-resume-docs")                              # the sync's report is not a document


def library_agent(store, agent_id, turns, *, memory, skill_sources=()):
    registry = AgentRegistry(InMemoryStore())
    agent = registry.save(AgentVersion(agent_id=agent_id, kind="deep-agent", description="Works.", instructions="Help.",
                                       model=OMNI, memory=memory, skill_sources=skill_sources,
                                       metadata={"knowledge_base": "general"}))
    model = Scripted(messages=iter([*turns, AIMessage(content="done")]))
    builder = AgentBuilder(registry, FLEET, standard(settings=HarnessSettings()), store=store,
                           checkpointer=InMemorySaver(), model_for=lambda card: model)
    return builder.build(agent.ref)


def test_the_planner_reads_libraries_but_writes_evaluations_to_knowledge():
    store = indexed()
    entry = "Expected outcome and checks for the design skill evaluation."
    planner = library_agent(store, "general-planner", [
        call("write_file", file_path="/library/design/x.md", content="Must not be stored in the library."),
        call("write_file", file_path="/knowledge/skill-evals/design/x.md", content=entry),
        call("ls", path="/library/")], memory=("knowledge", "libraries"))
    messages = run(planner)
    assert answers(messages, "write_file")[0] == "/library/design/ is read-only"
    assert "/library/design/x.md" not in kept(store, "acme", "library", "design", "files")
    assert kept(store, "acme", "knowledge", "general", "files") == ["/skill-evals/design/x.md"]
    assert store.get(("acme", "knowledge", "general", "files"), "/skill-evals/design/x.md").value["content"] == entry
    assert "/library/design/" in answers(messages, "ls")[0]


def test_a_deployed_profile_works_on_its_knowledge_with_every_capability():
    store = indexed()
    [record] = definitions(["estate"], tenant="acme")
    assert "knowledge" in record.memory and record.metadata["knowledge_base"] == "estate"
    registry = AgentRegistry(InMemoryStore())
    registry.save(record)
    model = Scripted(messages=iter([call("write_file", file_path="/knowledge/disk.md",
                                         content="Node spark2 runs out of disk under heavy pass rush traffic."),
                                    *searching("pass rush"), AIMessage(content="done")]))
    builder = AgentBuilder(registry, FLEET, standard(settings=HarnessSettings()), store=store,
                           checkpointer=InMemorySaver(), model_for=lambda card: model,
                           server_url="http://agent-server:2026")    # harness.agents reaches the others there
    graph = builder.build(record.agent_id)
    messages = run(graph)
    assert "spark2" in answers(messages, "search_knowledge")[0]
    assert kept(store, "acme", "knowledge", "estate", "files") == ["/disk.md"]
    # One skill catalog: the profile's own libraries, authoring, and the knowledge skill beside them.
    assert all(name in model.prompts[0] for name in ("estate-operations", "context-packet", "skill-authoring",
                                                    "knowledge"))


def test_records_name_their_knowledge_base_and_library():
    with pytest.raises(ValueError, match="knowledge memory needs metadata.knowledge_base"):
        AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI, memory=("knowledge",))
    with pytest.raises(ValueError, match="library memory reads the libraries metadata.libraries names"):
        AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI, memory=("library",))
    with pytest.raises(ValueError, match="metadata.libraries is a list of library ids"):
        AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI, memory=("library",),
                     metadata={"libraries": "rules"})
    sourced = AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI, memory=("library",),
                           skill_sources=("/skills/shared/", "/skills/nvidia/skills/", "/skills/shared/"))
    assert sourced.libraries() == ("shared", "nvidia")
    graph_agent = build(indexed(), [])
    assert graph_agent is not None
    from agent_harness.agents.capabilities import Build, Memory
    agent = AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI,
                         memory=("knowledge", "library"), metadata={"knowledge_base": "kb", "libraries": ["rules"]})
    backend = Memory(settings=HarnessSettings()).contribute(Build(agent, FLEET[OMNI], None)).backend
    assert isinstance(backend, HarnessBackend)
    assert backend.mounts.mount("/knowledge/").writable and not backend.mounts.mount("/library/rules/").writable


def test_documents_become_text_in_pieces_that_fit():
    assert text_of("application/json", b'{"a": 1}') == '{"a": 1}'
    assert text_of("text/markdown; charset=utf-8", "é".encode()) == "é"
    assert text_of("application/pdf", pdf("Four sacks")) == "Four sacks"
    assert text_of("application/pdf", b"%PDF-1.4 broken") is None and text_of("image/png", b"\x89PNG") is None
    text = "one\n\ntwo two\n\n" + "é" * 30
    split = pieces(text, 16)
    assert "".join(split) == text and all(len(p.encode()) <= 16 for p in split)
    assert split[0] == "one\n\ntwo two\n\n" and pieces("short", 16) == ["short"]
    assert part_names("report.txt", 2) == ["report.part-01.txt", "report.part-02.txt"]
    assert part_names("README", 1) == ["README"] and part_names("README", 2)[1] == "README.part-02"


def test_the_server_store_is_indexed_with_the_fleets_embedding_model():
    assert server_index({}) is None
    index = server_index({"HARNESS_EMBED_URL": "http://vllm-embed:8604/v1", "HARNESS_EMBED_DIMS": "1024"})
    assert index["dims"] == 1024 and index["fields"] == ["text"] and index["embed"].model == "nemotron-3-embed-1b"
