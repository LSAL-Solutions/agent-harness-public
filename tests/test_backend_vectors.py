import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StateBackend, StoreBackend
from langgraph.store.memory import InMemoryStore

from agent_harness.backend import HarnessBackend, Mount, MountTable, VectorBackend, namespace
from agent_harness.backend.vectors import passages
from agent_harness.retrieval import BackendRetriever, HarnessRetrieval, KnowledgeBase

# Words that mean the same thing land on the same axis, as a real embedding model would put them close.
CONCEPTS = {"pass": 0, "rush": 0, "edge": 0, "pressure": 0, "sacks": 0, "quarterback": 1, "passer": 1,
            "salary": 2, "cap": 2, "budget": 2, "weather": 3, "rain": 3, "snow": 3}


def embed(texts):
    vectors = []
    for text in texts:
        vector = [0.0] * 4 + [0.05]
        for word in text.lower().replace(".", " ").replace(",", " ").split():
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        vectors.append(vector)
    return vectors


def indexed_store(embedder=embed):
    return InMemoryStore(index={"dims": 5, "embed": embedder, "fields": ["text"]})


GAME = "\n".join([
    "Week 9 notes.", "Rain all afternoon and snow by the fourth quarter.", "",
    "The defense won with edge pressure: four sacks off the left side.", "",
    "The salary cap leaves room for one more signing."])


def test_passages_are_runs_of_whole_lines():
    found = passages(GAME, size=70)
    assert [(first, last) for first, last, _ in found] == [(1, 2), (4, 4), (6, 6)]
    assert found[0][2] == "Week 9 notes.\nRain all afternoon and snow by the fourth quarter."
    assert [(first, last) for first, last, _ in passages(GAME, size=500)] == [(1, 6)] and "\n\nThe defense" in passages(GAME, size=500)[0][2]
    assert all(text.strip() for _, _, text in found)
    assert passages("\n\n") == []


def test_a_line_longer_than_a_passage_is_cut_within_itself():
    words = "word " * 2400                                   # one 12,000-character line, like minified or pasted text
    found = passages(words.strip(), size=1200)
    assert len(found) >= 10 and all(len(text) <= 1200 for _, _, text in found)
    assert {(first, last) for first, last, _ in found} == {(1, 1)}                 # the pieces keep their line
    assert "".join(text.replace("\n", " ") for _, _, text in found).split() == words.split()   # nothing lost, cut at spaces
    solid = passages("x" * 5000, size=1200)                    # no space to cut at: cut at the size
    assert [len(text) for _, _, text in solid] == [1200, 1200, 1200, 1200, 200]
    mixed = passages("short heading\n" + "y" * 3000 + "\ntail", size=1200)
    assert mixed[0][2].startswith("short heading") and (mixed[-1][1], mixed[-1][2].splitlines()[-1]) == (3, "tail")
    assert all(len(text) <= 1200 for _, _, text in mixed)


def test_a_cut_at_a_space_never_makes_a_piece_longer_than_the_size():
    for line in ("xxxxx yyyyy zzzzz", "xxxx yyyyy zzzzz", "xxxxxx yyyyy", "a" * 5 + " " + "b" * 40):         # a space at index `size`, and near it
        found = passages(line, size=5)
        assert all(len(text) <= 5 for _, _, text in found), line
        assert "".join(text for _, _, text in found).replace(" ", "") == line.replace(" ", "")


def test_a_file_is_found_by_meaning_passage_by_passage():
    store = indexed_store()
    knowledge = VectorBackend(store, ("t", "knowledge", "research"), passage_chars=70)
    assert knowledge.write("/eagles.md", GAME).error is None
    top = knowledge.search("pass rush")["results"][0]
    assert top["path"] == "/eagles.md" and top["lines"] == [4, 4] and "edge pressure" in top["text"]
    assert knowledge.search("budget")["results"][0]["lines"] == [6, 6]
    assert knowledge.read("/eagles.md").file_data["content"] == GAME
    assert all(i.score is None for i in store.search(("t", "knowledge", "research", "files"), query="pass rush"))


def test_edits_and_deletes_keep_the_passages_in_step():
    store = indexed_store()
    knowledge = VectorBackend(store, ("t", "knowledge", "research"), passage_chars=70)
    knowledge.write("/eagles.md", GAME)
    assert knowledge.edit("/eagles.md", "edge pressure: four sacks off the left side", "a quiet day").occurrences == 1
    assert all("edge pressure" not in r["text"] for r in knowledge.search("pass rush")["results"])
    assert sorted(knowledge._held("/eagles.md")) == ["/eagles.md#0", "/eagles.md#1", "/eagles.md#2"]
    knowledge.write("/short.md", "Snow.")
    assert knowledge.delete("/eagles.md").error is None
    assert knowledge._held("/eagles.md") == [] and {r["path"] for r in knowledge.search("weather")["results"]} == {"/short.md"}


def test_only_queries_carry_the_instruction():
    seen = []
    def recording(texts):
        seen.extend(texts)
        return embed(texts)
    knowledge = VectorBackend(indexed_store(recording), ("t", "knowledge", "research"), passage_chars=70,
                              query_prefix="Instruct: find it\nQuery:")
    knowledge.write("/eagles.md", GAME)
    assert seen and not any(text.startswith("Instruct:") for text in seen)
    seen.clear()
    assert knowledge.search("pass rush")["results"][0]["lines"] == [4, 4]
    assert seen == ["Instruct: find it\nQuery:pass rush"]


def test_passages_and_queries_carry_the_models_prompts():
    seen = []
    def recording(texts):
        seen.extend(texts)
        return embed(texts)
    knowledge = VectorBackend(indexed_store(recording), ("t", "knowledge", "research"), passage_chars=70,
                              query_prefix="query: ", passage_prefix="passage: ")
    knowledge.write("/eagles.md", GAME)
    assert seen and all(text.startswith("passage: ") for text in seen)
    seen.clear()
    hit = knowledge.search("pass rush")["results"][0]
    assert seen == ["query: pass rush"]
    assert hit["lines"] == [4, 4] and not hit["text"].startswith("passage: ")
    assert knowledge.download_files(["/eagles.md"])[0].content == GAME.encode()


def test_a_file_that_cannot_be_indexed_is_not_saved():
    def down(texts):
        raise ConnectionError("embedding model unreachable")
    knowledge = VectorBackend(indexed_store(down), ("t", "knowledge", "research"))
    result = knowledge.write("/eagles.md", GAME)
    assert "was not saved" in result.error and "unreachable" in result.error
    assert knowledge.read("/eagles.md").error and "was not saved" in knowledge.upload_files([("/u.md", b"rain")])[0].error
    assert "search is unavailable" in knowledge.search("rain")["error"]


def test_binary_uploads_are_kept_but_not_searchable():
    knowledge = VectorBackend(indexed_store(), ("t", "knowledge", "research"))
    assert knowledge.upload_files([("/logo.png", b"\x89PNG\r\n\x1a\n\xff")])[0].error is None
    assert knowledge.download_files(["/logo.png"])[0].content == b"\x89PNG\r\n\x1a\n\xff"
    assert knowledge._held("/logo.png") == []


def harness(store, **kwargs):
    library = VectorBackend(store, ("t", "library"), passage_chars=70)
    library.write("/scouting.md", "Their passer holds the ball too long.\nHe struggles against pressure.")
    return HarnessBackend(MountTable(StateBackend(), {
        "/knowledge/": VectorBackend(store, ("t", "knowledge", "research"), passage_chars=70),
        "/library/": Mount(library, writable=False),
        "/memories/": VectorBackend(store, ("t", "team", "research")),
        "/artifacts/": StoreBackend(store=store, namespace=namespace("t", "attempt", "a1")),
    }), **kwargs)


def test_harness_search_covers_every_searchable_mount_and_checks_like_a_read():
    store = indexed_store()
    backend = harness(store)
    assert backend.write("/knowledge/eagles.md", GAME).error is None
    assert backend.write("/memories/lesson.md", "Watch the weather before kickoff.").error is None
    assert "read-only" in backend.write("/library/new.md", "x").error
    everywhere = backend.search("rain")
    assert {r["path"] for r in everywhere["results"][:2]} == {"/memories/lesson.md", "/knowledge/eagles.md"}
    assert [r["score"] for r in everywhere["results"]] == sorted((r["score"] for r in everywhere["results"]), reverse=True)
    assert {r["path"] for r in backend.search("quarterback", "/library/")["results"]} == {"/library/scouting.md"}
    assert "can't be searched" in backend.search("rain", "/artifacts/")["error"]
    assert "can't be searched" in backend.search("rain", "/scratch/")["error"]
    assert "is not an absolute path" in backend.search("rain", "library/")["error"]


def test_a_deep_agent_finds_a_passage_by_meaning_and_reads_its_file():
    from deepagents import create_deep_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, ToolMessage

    class Scripted(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    def call(name, call_id, **args):
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])

    store = indexed_store()
    backend = harness(store)
    backend.write("/knowledge/eagles.md", GAME)
    model = Scripted(messages=iter([
        call("search_knowledge", "s1", query="how did the pass rush do", base="knowledge"),
        call("read_file", "r1", file_path="/knowledge/eagles.md"),
        AIMessage(content="Four sacks off the left side.")]))
    retrieval = HarnessRetrieval([KnowledgeBase("knowledge", "The team's notes.",
                                                BackendRetriever(backend=backend, path="/knowledge/"))])
    agent = create_deep_agent(model=model, backend=backend, tools=retrieval.tools())
    messages = agent.invoke({"messages": [{"role": "user", "content": "How was the pass rush?"}]})["messages"]
    results = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert results[0].startswith("[knowledge] /knowledge/eagles.md (lines 4-4)") and "edge pressure" in results[0]
    assert "four sacks" in results[1]


def test_a_files_facts_are_kept_on_its_passages_and_come_back_with_a_search():
    store = indexed_store()
    backend = VectorBackend(store, namespace("t", "library", "resume"),
                            meta=lambda path: {"project": "harness", "title": "Notes"} if path.startswith("/harness/") else None)
    backend.write("/harness/notes.md", "The salary cap leaves room for one more signing.")
    backend.write("/loose.md", "Rain all afternoon.")
    found = backend.search("budget")["results"]
    assert found[0]["path"] == "/harness/notes.md" and found[0]["meta"] == {"project": "harness", "title": "Notes"}
    assert backend.search("rain")["results"][0]["meta"] == {}                        # no facts: an empty dict, not a missing key
    assert all("meta" not in item.value for item in store.search(("t", "library", "resume", "passages"), filter={"path": "/loose.md"}))
