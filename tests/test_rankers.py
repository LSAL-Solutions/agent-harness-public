"""The rankers for retrieve-first (`retrieval/rankers.py`): the rerank client against a fake server, each rule of the
Euler-Frenet evidence graph, and a ranking end to end on a fake embedding model. No network and no model."""

import json
import logging
import math

import httpx
import pytest

pytest.importorskip("langchain_core")     # `agent_harness.retrieval` imports LangChain

from agent_harness.errors import InvalidRequest
from agent_harness.retrieval import rankers
from agent_harness.retrieval.euler_frenet import rank_evidence
from agent_harness.settings import HarnessSettings

MOUNT = "/library/notes/"
SETTINGS = HarnessSettings(query_prefix="query: ", passage_prefix="passage: ", rerank_url="http://rerank.test/v1",
                           rerank_model="reranker")


def cand(doc, lines, text="Some text.", score=0.5, **meta):
    """A candidate as `RetrieveFirst.find` returns it: the document's path in the mount, its lines, text, score and meta."""
    return {"path": f"{MOUNT}{doc.lstrip('/')}", "lines": list(lines), "text": text, "score": score, "meta": meta}


def apart(n, dims=None):
    """`n` unit vectors at right angles to each other: no candidate is near another, so no proximity or duplicate."""
    return [[1.0 if j == i else 0.0 for j in range(dims or n)] for i in range(n)]


def graph(candidates, vectors=None, **kwargs):
    nodes, edges = rankers.evidence_graph(candidates, vectors or apart(len(candidates)), mount=MOUNT, space="test", **kwargs)
    return nodes, edges


def kinds(edges, *only):
    """`{(source index, target index, kind)}` of the edges (`only`: those kinds)."""
    return {(int(e.source[1:]), int(e.target[1:]), e.kind) for e in edges if not only or e.kind in only}


# ---- the rerank client ----

def server(scores, seen=None, status=200):
    """A rerank server on `httpx.MockTransport`: answers `scores` as `{"results": [...]}` as given, and keeps each request."""
    def handler(request):
        if seen is not None:
            seen.append(request)
        body = {"results": scores} if isinstance(scores, list) else scores
        return httpx.Response(status, content=json.dumps(body), headers={"content-type": "application/json"})   # NaN too
    return httpx.MockTransport(handler)


def result(index, score, key="relevance_score"):
    return {"index": index, key: score, "document": {"text": "..."}}


def texts(candidates):
    return [c["text"] for c in candidates]


def test_the_rerank_client_posts_the_query_and_the_texts_and_orders_by_score_not_by_position():
    seen = []
    found = [cand(f"d{i}.md", (1, 1), f"Passage {i}.") for i in range(4)]
    transport = server([result(0, 0.1), result(3, 0.2), result(1, 0.9), result(2, 0.5)], seen)      # ascending: not sorted as vLLM's
    ordered = rankers.rank("rerank", "What?", found, settings=SETTINGS, mount=MOUNT, transport=transport, strict=True)
    assert [c["text"] for c in ordered] == ["Passage 1.", "Passage 2.", "Passage 3.", "Passage 0."]
    (request,) = seen
    assert request.method == "POST" and str(request.url) == "http://rerank.test/v1/rerank"
    assert json.loads(request.content) == {"model": "reranker", "query": "What?", "documents": texts(found)}
    assert request.extensions["timeout"]["read"] == SETTINGS.rerank_timeout_seconds == 10


def test_the_rerank_client_reads_the_answer_tolerantly():
    found = [cand(f"d{i}.md", (1, 1), f"P{i}") for i in range(5)]
    answer = [result(2, 0.9), result(2, 0.99),               # a repeated index: the first stands
              result(9, 5.0), result(-1, 5.0), result("1", 5.0), {"index": 1},       # no such candidate, no score
              result(1, True), result(4, "high"), result(3, float("nan")),            # not scores
              {"index": 0, "score": 0.4}, "garbage", None]                         # another name for the score; not results
    ordered = rankers.rank("rerank", "q", found, settings=SETTINGS, mount=MOUNT, transport=server(answer), strict=True)
    assert [c["text"] for c in ordered] == ["P2", "P0", "P1", "P3", "P4"]         # scored first, the rest as the search had them
    assert rankers.rank("rerank", "q", found, settings=SETTINGS, mount=MOUNT, strict=True,
                        transport=server({"results": [result(1, 0.5)], "id": "x", "usage": {}})) [0]["text"] == "P1"


@pytest.mark.parametrize("transport, why", [
    (server([], status=500), "500"),
    (server({"results": []}), "no usable results"),
    (server({"results": [{"index": 7, "relevance_score": 1.0}]}), "no usable results"),
    (server({"detail": "no"}), "no usable results"),
    (server([1, 2]), "no usable results"),
    (httpx.MockTransport(lambda request: httpx.Response(200, text="not json")), "Expecting value"),
    (httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request))), "slow"),
    (httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused", request=request))), "refused"),
])
def test_a_rerank_that_fails_keeps_the_cosine_order_and_says_so(transport, why, caplog):
    found = [cand(f"d{i}.md", (1, 1), f"P{i}") for i in range(3)]
    with caplog.at_level(logging.WARNING, logger="agent_harness.retrieval.rankers"):
        assert rankers.rank("rerank", "q", found, settings=SETTINGS, mount=MOUNT, transport=transport) == found
    assert "the rerank ranker failed for /library/notes/" in caplog.text and why in caplog.text
    with pytest.raises(Exception, match=why if why != "500" else "500"):       # an eval would rather know
        rankers.rank("rerank", "q", found, settings=SETTINGS, mount=MOUNT, transport=transport, strict=True)


def test_rerank_without_a_server_keeps_the_cosine_order(caplog):
    found = [cand(f"d{i}.md", (1, 1)) for i in range(3)]
    unset = HarnessSettings()
    with caplog.at_level(logging.WARNING, logger="agent_harness.retrieval.rankers"):
        assert rankers.rank("rerank", "q", found, settings=unset, mount=MOUNT) == found
    assert "HARNESS_RERANK_URL is not set" in caplog.text
    with pytest.raises(LookupError, match="HARNESS_RERANK_URL"):
        rankers.rank("rerank", "q", found, settings=unset, mount=MOUNT, strict=True)


def test_the_rerank_url_may_end_in_a_slash_and_a_single_candidate_is_not_sent():
    seen = []
    found = [cand("a.md", (1, 1)), cand("b.md", (1, 1))]
    rankers.rank("rerank", "q", found, mount=MOUNT, transport=server([result(0, 1.0)], seen),
                 settings=HarnessSettings(rerank_url="http://rerank.test/"))
    assert str(seen[0].url) == "http://rerank.test/rerank"
    rankers.rank("rerank", "q", found[:1], settings=SETTINGS, mount=MOUNT, transport=server([result(0, 1.0)], seen))
    rankers.rank("rerank", "q", [], settings=SETTINGS, mount=MOUNT, transport=server([result(0, 1.0)], seen))
    assert len(seen) == 1                                            # nothing to order: no request


def test_cosine_is_the_identity_and_never_reads_the_settings():
    found = [cand(f"d{i}.md", (1, 1)) for i in range(3)]
    assert rankers.rank("cosine", "q", found, settings=None, mount=MOUNT) == found
    assert rankers.rank("cosine", "q", found, settings=None, mount=MOUNT) is not found      # a new list: the caller may sort it


def test_a_name_that_is_not_a_ranker_is_refused_whatever_the_mode():
    assert rankers.NAMES == ("cosine", "rerank", "euler_frenet")
    for strict in (False, True):
        with pytest.raises(ValueError, match="'bm25' is not a ranker: they are cosine, rerank, euler_frenet"):
            rankers.rank("bm25", "q", [cand("a.md", (1, 1))], settings=SETTINGS, mount=MOUNT, strict=strict)
    assert rankers.check("euler_frenet") == "euler_frenet"


# ---- the evidence graph: nodes ----

def test_each_node_is_a_candidate_in_the_order_of_the_search_with_the_declared_scale():
    candidates = [cand("a.md", (1, 1)), cand("b.md", (1, 1))]
    nodes, edges = graph(candidates, [[1.0, 0.0], [0.0, 1.0]])
    assert list(nodes) == ["c0000", "c0001"] and edges == []
    assert nodes["c0000"].coordinate == (rankers.SCALE, 0.0) and nodes["c0001"].coordinate == (0.0, rankers.SCALE)
    assert {n.space for n in nodes.values()} == {"test"} and all(n.authority == 1.0 for n in nodes.values())
    assert all(not (n.duplicate or n.contradicted or n.correction) and n.staleness == 0 for n in nodes.values())


def test_staleness_is_the_days_behind_the_newest_candidate_over_stale_days_and_unknown_is_none():
    candidates = [cand("new.md", (1, 1), as_of="2026-12-01"), cand("year.md", (1, 1), as_of="2025-12-01"),
                  cand("old.md", (1, 1), as_of="1990-01-01"), cand("unknown.md", (1, 1)), cand("odd.md", (1, 1), as_of="soon")]
    nodes, _ = graph(candidates)
    assert [n.staleness for n in nodes.values()] == [0.0, pytest.approx(365 / rankers.STALE_DAYS), 1.0, 0.0, 0.0]
    again = graph(candidates)[0]
    assert [n.staleness for n in again.values()] == [n.staleness for n in nodes.values()]          # no clock: the same twice
    assert all(n.staleness == 0 for n in graph([cand("x.md", (1, 1), as_of="2020-01-01")])[0].values())    # alone: the newest


def test_a_document_that_something_superseded_is_as_stale_as_can_be():
    archived = cand("old.md", (1, 1), as_of="2026-12-01", superseded_by="/new.md")
    assert graph([archived, cand("other.md", (1, 1), as_of="2026-12-01")])[0]["c0000"].staleness == 1.0


def test_authority_is_the_mounts_and_one_by_default():
    nodes, _ = graph([cand("a.md", (1, 1)), cand("b.md", (1, 1))], authority=0.4)
    assert {n.authority for n in nodes.values()} == {0.4}
    settings = HarnessSettings(ranker_authority={MOUNT: 0.5, "/library/docs/": 0.2})
    assert settings.ranker_authority[MOUNT] == 0.5 and HarnessSettings().ranker_authority == {}


def test_a_passage_is_a_duplicate_of_a_better_ranked_one_above_cosine_97():
    a, b = [1.0, 0.0], rankers.unit([1.0, 0.2])                     # cosine 0.98
    c = rankers.unit([0.3, 1.0])                                    # cosine 0.29 with a
    nodes, _ = graph([cand("a.md", (1, 1)), cand("b.md", (1, 1)), cand("c.md", (1, 1))], [a, b, c])
    assert [n.duplicate for n in nodes.values()] == [False, True, False]          # b repeats a; a repeats nothing before it
    assert rankers.similarity(a, b) > rankers.DUPLICATE_ABOVE > rankers.similarity(a, c)


def test_a_node_is_contradicted_only_by_explicit_metadata():
    nodes, _ = graph([cand("a.md", (1, 1), contradicted=True), cand("b.md", (1, 1), contradicted="yes"),
                      cand("c.md", (1, 1), title="Contradicted"), cand("d.md", (1, 1))])
    assert [n.contradicted for n in nodes.values()] == [True, False, False, False]


# ---- the evidence graph: edges ----

def test_lineage_joins_passages_of_one_document_that_follow_each_other_both_ways():
    candidates = [cand("a.md", (1, 5)), cand("a.md", (7, 10)), cand("a.md", (30, 40)), cand("a.md", (11, 12)),
                  cand("b.md", (13, 14))]
    _, edges = graph(candidates)
    assert kinds(edges, "lineage") == {(0, 1, "lineage"), (1, 0, "lineage"), (1, 3, "lineage"), (3, 1, "lineage")}
    assert {e.weight for e in edges} == {rankers.LINEAGE_WEIGHT}
    far = kinds(graph([cand("a.md", (1, 5)), cand("a.md", (9, 10))])[1], "lineage")            # a gap of 4 lines is not next to it
    assert far == set()
    assert kinds(graph([cand("a.md", (1, 5)), cand("a.md", (5, 9))])[1], "lineage") == {(0, 1, "lineage"), (1, 0, "lineage")}   # one long line, cut


def test_supports_follows_a_markdown_link_resolved_from_the_passages_own_folder():
    docs = [cand("harness/case.md", (1, 3), "The limit is in [the decision](decision.md) and [the sandbox](../sandbox/limits.md)."),
            cand("harness/decision.md", (1, 1), "Decided."), cand("sandbox/limits.md", (1, 1), "512 MiB."),
            cand("elsewhere/decision.md", (1, 1), "Another decision.")]
    _, edges = graph(docs)
    assert kinds(edges, "supports") == {(0, 1, "supports"), (0, 2, "supports")}        # not the other folder's decision.md
    absolute = [cand("a/x.md", (1, 1), "See [limits](/sandbox/limits.md#memory \"the limits\")."), docs[2]]
    assert kinds(graph(absolute)[1], "supports") == {(0, 1, "supports")}
    external = [cand("a/x.md", (1, 1), "See [limits](https://example.com/sandbox/limits.md) and [top](#top)."), docs[2]]
    assert kinds(graph(external)[1], "supports") == set()


def test_supports_follows_a_path_a_file_name_or_a_title_in_the_text():
    target = cand("sandbox/limits.md", (1, 1), "512 MiB.", title="Sandbox limits and quotas")
    for text, named in (("see sandbox/limits.md for it", True), ("see /sandbox/limits.md for it", True),
                        ("see /library/notes/sandbox/limits.md for it", True), ("the file limits.md says", True),
                        ("Sandbox Limits\nand quotas are in the other note", True),
                        ("see sandbox/limits.mdx", False), ("see mylimits.md", False), ("see ../sandbox/limits.md.bak", False),
                        ("the sandbox limits", False)):                               # the title needs all of it
        found = kinds(graph([cand("harness/case.md", (1, 1), text), target])[1], "supports")
        assert found == ({(0, 1, "supports")} if named else set()), text


def test_a_file_name_or_title_two_candidate_documents_share_names_neither_and_a_document_does_not_name_itself():
    twins = [cand("a/README.md", (1, 1), "Read the README.md here, and Shared notes title."),
             cand("b/README.md", (1, 1), "Another.", title="Shared notes title"),
             cand("c/other.md", (1, 1), "Yet another.", title="Shared notes title")]
    assert kinds(graph(twins)[1], "supports") == set()
    assert kinds(graph([cand("a/self.md", (1, 1), "self.md names itself", title="Self titled document")])[1], "supports") == set()
    short = [cand("a/x.md", (1, 1), "The notes explain it."), cand("a/notes.md", (1, 1), "Words.", title="Notes")]
    assert kinds(graph(short)[1], "supports") == set()                                   # a short title is a common word


def test_a_passage_names_at_most_named_max_documents_the_best_ranked_first():
    docs = [cand(f"d{i}.md", (1, 1), f"d{i} text") for i in range(5)]
    names = cand("hub.md", (1, 1), "d4.md d3.md d2.md d1.md d0.md")
    _, edges = graph([names, *docs])
    assert kinds(edges, "supports") == {(0, i, "supports") for i in range(1, 1 + rankers.NAMED_MAX)}


def test_supports_draws_to_the_named_documents_best_candidate_passage():
    found = [cand("a.md", (1, 1), "See b.md."), cand("c.md", (1, 1), "Elsewhere."), cand("b.md", (20, 30), "Second b."),
             cand("b.md", (1, 5), "First b.")]
    assert kinds(graph(found)[1], "supports") == {(0, 2, "supports")}               # b.md's best-ranked passage, index 2


def test_corrects_joins_two_documents_of_one_project_and_title_at_different_dates_the_newer_correcting():
    base = {"project": "harness", "title": "Sandbox limits"}
    found = [cand("harness/old.md", (1, 1), as_of="2026-01-01", **base), cand("harness/new.md", (1, 1), as_of="2026-12-01", **base)]
    nodes, edges = graph(found)
    assert kinds(edges, "corrects") == {(1, 0, "corrects")} and not any(n.correction for n in nodes.values())
    same_day = [{**f, "meta": {**f["meta"], "as_of": "2026-01-01"}} for f in found]
    other_project = [found[0], {**found[1], "meta": {**found[1]["meta"], "project": "estate"}}]
    retitled = [found[0], {**found[1], "meta": {**found[1]["meta"], "title": "Something else"}}]
    spaced = [found[0], {**found[1], "meta": {**found[1]["meta"], "title": "  sandbox   LIMITS "}}]
    for none in (same_day, other_project, retitled, [found[0]], [cand("a.md", (1, 1)), cand("b.md", (1, 1))]):
        assert kinds(graph(none)[1], "corrects") == set()
    assert kinds(graph(spaced)[1], "corrects") == {(1, 0, "corrects")}


def test_corrects_follows_explicit_supersession_and_marks_the_superseding_passage_a_correction():
    new = cand("harness/new.md", (1, 1), supersedes=["/harness/old.md", "/not/here.md"])
    old = cand("harness/old.md", (1, 1))
    nodes, edges = graph([old, new])
    assert kinds(edges, "corrects") == {(1, 0, "corrects")}
    assert [n.correction for n in nodes.values()] == [False, True]
    again, edges = graph([cand("harness/old.md", (1, 1), superseded_by="/harness/new.md"), cand("harness/new.md", (1, 1))])
    assert kinds(edges, "corrects") == {(1, 0, "corrects")} and [n.correction for n in again.values()] == [False, True]
    assert kinds(graph([cand("harness/old.md", (1, 1), supersedes=["/harness/old.md"])])[1], "corrects") == set()


def test_proximity_joins_each_candidate_to_its_two_nearest_when_they_are_near_enough():
    vectors = [rankers.unit(v) for v in ([1.0, 0.0, 0.0], [1.0, 0.8, 0.0], [1.0, 0.0, 0.9], [1.0, 0.3, 0.3], [0.0, 0.0, 1.0],
                                          [0.0, 0.0, -1.0])]
    candidates = [cand(f"d{i}.md", (1, 1)) for i in range(len(vectors))]
    nodes, edges = graph(candidates, vectors)
    near = [e for e in edges if e.kind == "proximity"]
    assert all(e.weight == pytest.approx(rankers.similarity(vectors[int(e.source[1:])], vectors[int(e.target[1:])])) for e in near)
    assert all(e.weight >= rankers.PROXIMITY_MIN for e in near)
    for i in range(len(vectors)):
        mine = {int(e.target[1:]) for e in near if e.source == f"c{i:04d}"}
        ranked = sorted((j for j in range(len(vectors)) if j != i), key=lambda j: (-rankers.similarity(vectors[i], vectors[j]), j))
        assert mine == {j for j in ranked[:2] if rankers.similarity(vectors[i], vectors[j]) >= rankers.PROXIMITY_MIN}
    assert not [e for e in near if e.source == "c0005"]                 # nothing is near the one that points away from the rest


def test_the_graph_stays_inside_the_kernels_bounds():
    docs = [cand(f"d{i}.md", (1, 1), " ".join(f"d{j}.md" for j in range(128))) for i in range(128)]
    nodes, edges = graph(docs, apart(128, dims=130))
    assert len(nodes) == 128 and len(edges) <= rankers.MAX_EDGES
    rank_evidence(nodes, edges, tuple(rankers.SCALE * v for v in apart(1, dims=130)[0]), space="test")          # the kernel takes it


# ---- coordinates ----

def test_a_vector_is_cut_to_the_kernels_dimensions_and_made_unit_length():
    assert rankers.unit([3, 4]) == [0.6, 0.8]
    long = rankers.unit([1.0] * (rankers.MAX_DIMS + 10))
    assert len(long) == rankers.MAX_DIMS and math.isclose(math.sumprod(long, long), 1.0)
    for bad in ([], [0.0, 0.0], [1.0, float("nan")], [float("inf"), 1.0]):
        with pytest.raises(InvalidRequest):
            rankers.unit(bad)


def test_the_embedding_model_is_asked_with_its_own_prompts_for_the_question_and_the_passages():
    asked = []

    def function(texts):
        asked.append(list(texts))
        return [[1.0, 0.0]] * len(texts)

    class Model:
        def embed_query(self, text):
            asked.append(("query", text))
            return [1.0, 0.0]

        def embed_documents(self, texts):
            asked.append(("documents", list(texts)))
            return [[0.0, 1.0]] * len(texts)

    assert rankers.embed_texts(function, SETTINGS, "What?", ["One.", "Two."]) == ([1.0, 0.0], [[1.0, 0.0], [1.0, 0.0]])
    assert rankers.embed_texts(Model(), SETTINGS, "What?", ["One."]) == ([1.0, 0.0], [[0.0, 1.0]])
    assert asked == [["query: What?", "passage: One.", "passage: Two."], ("query", "query: What?"), ("documents", ["passage: One."])]


# ---- the ranker, end to end on a fake embedding model ----

QUESTION = "what limit?"
VECTORS = {QUESTION: [1.0, 0.0, 0.0, 0.0],
           "The sandbox limit is 512 MiB. See [the decision](decision.md).": [0.92, 0.35, 0.10, 0.10],     # cosine 0.925
           "Weather notes.": [0.80, 0.10, 0.55, 0.20],                                                        # 0.803
           "Leo decided it after the review.": [0.78, 0.05, 0.10, 0.62],                                      # 0.778
           "Another note.": [0.55, 0.30, 0.20, 0.75]}                                                          # 0.551


def embed(texts):
    return [VECTORS[t.removeprefix("query: ").removeprefix("passage: ")] for t in texts]


CHAIN = [cand("harness/limits.md", (1, 3), "The sandbox limit is 512 MiB. See [the decision](decision.md).", 0.925, title="Sandbox limits"),
         cand("misc/weather.md", (1, 1), "Weather notes.", 0.803, title="Weather"),
         cand("harness/decision.md", (1, 2), "Leo decided it after the review.", 0.778, title="Decision"),
         cand("misc/other.md", (1, 1), "Another note.", 0.551, title="Other")]


def names(found):
    return [c["path"].rsplit("/", 1)[1] for c in found]


def test_a_link_between_documents_lifts_the_document_it_names_over_a_nearer_distractor():
    ordered = rankers.rank("euler_frenet", QUESTION, CHAIN, settings=SETTINGS, mount=MOUNT, embed=embed, strict=True)
    assert names(CHAIN) == ["limits.md", "weather.md", "decision.md", "other.md"]           # cosine: the decision is third
    assert names(ordered) == ["limits.md", "decision.md", "weather.md", "other.md"]          # the link: second
    assert sorted(names(ordered)) == sorted(names(CHAIN)) and all(c in CHAIN for c in ordered)     # the same candidates, none dropped


def lookup(vectors):
    return lambda texts: [vectors[t.removeprefix("query: ").removeprefix("passage: ")] for t in texts]


def test_without_links_dates_or_duplicates_the_order_is_the_cosine_order():
    unlinked = "The sandbox limit is 512 MiB."
    vectors = {**VECTORS, unlinked: VECTORS["The sandbox limit is 512 MiB. See [the decision](decision.md)."]}
    plain = [{**c, "meta": {}} for c in CHAIN]
    plain[0]["text"] = unlinked                                       # the same passage with the link taken out
    ordered = rankers.rank("euler_frenet", QUESTION, plain, settings=SETTINGS, mount=MOUNT, strict=True, embed=lookup(vectors))
    assert ordered == plain


def test_the_ranker_orders_the_whole_list_and_keeps_what_the_kernel_cannot_take():
    many = [cand(f"d{i}.md", (1, 1), f"p{i}", 1 - i / 200) for i in range(130)]
    vectors = {QUESTION: [1.0, 0.0]} | {f"p{i}": [math.cos(i / 90), math.sin(i / 90)] for i in range(130)}
    ordered = rankers.rank("euler_frenet", QUESTION, many, settings=SETTINGS, mount=MOUNT, strict=True, embed=lookup(vectors))
    assert len(ordered) == 130 and ordered[128:] == many[128:]                             # the kernel's 128 nodes, then the rest
    assert {id(c) for c in ordered} == {id(c) for c in many}


def test_a_single_candidate_and_no_candidates_need_no_embedding_model():
    def refuses(texts):
        raise AssertionError("not asked")

    one = [cand("a.md", (1, 1))]
    assert rankers.rank("euler_frenet", "q", one, settings=SETTINGS, mount=MOUNT, embed=refuses) == one
    assert rankers.rank("euler_frenet", "q", [], settings=SETTINGS, mount=MOUNT, embed=refuses) == []


def test_a_ranker_that_cannot_run_keeps_the_cosine_order_and_says_so(caplog):
    unset = HarnessSettings()                                                     # no HARNESS_EMBED_URL: no embedding model
    broken = {"short": lambda texts: [[1.0, 0.0]], "empty": lambda texts: [[0.0, 0.0]] * len(texts),
              "ragged": lambda texts: [[1.0, 0.0]] + [[1.0, 0.0, 0.0]] * (len(texts) - 1),
              "down": lambda texts: (_ for _ in ()).throw(ConnectionError("the embedder is down"))}
    with caplog.at_level(logging.WARNING, logger="agent_harness.retrieval.rankers"):
        assert rankers.rank("euler_frenet", QUESTION, CHAIN, settings=unset, mount=MOUNT) == CHAIN
        assert "HARNESS_EMBED_URL is not set" in caplog.text
        for name, model in broken.items():
            assert rankers.rank("euler_frenet", QUESTION, CHAIN, settings=SETTINGS, mount=MOUNT, embed=model) == CHAIN, name
    assert "the embedder is down" in caplog.text and caplog.text.count("the euler_frenet ranker failed for /library/notes/") == 5
    for name, model in broken.items():
        with pytest.raises(Exception):                                                  # noqa: B017 - which one is the model's
            rankers.rank("euler_frenet", QUESTION, CHAIN, settings=SETTINGS, mount=MOUNT, embed=model, strict=True)
    with pytest.raises(LookupError, match="HARNESS_EMBED_URL"):
        rankers.rank("euler_frenet", QUESTION, CHAIN, settings=unset, mount=MOUNT, strict=True)


def test_the_embedding_model_comes_from_the_settings_when_none_is_given(monkeypatch):
    class Embedded(HarnessSettings):
        def embeddings(self):
            return embed

    ordered = rankers.rank("euler_frenet", QUESTION, CHAIN, settings=Embedded(query_prefix="query: ", passage_prefix="passage: "),
                           mount=MOUNT, strict=True)
    assert names(ordered)[:2] == ["limits.md", "decision.md"]
