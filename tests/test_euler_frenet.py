"""The Euler-Frenet kernel (`retrieval/euler_frenet.py`), restored unchanged from the removed kernel: what its ranking does on
its own, with no embedding model and no store. How the harness builds its nodes and edges is `test_rankers.py`."""

import math
from dataclasses import asdict

import pytest

pytest.importorskip("langchain_core")     # `agent_harness.retrieval` imports LangChain

from agent_harness.errors import InvalidRequest
from agent_harness.retrieval.euler_frenet import EvidenceEdge, EvidenceNode, coordinate, rank_evidence, replay_ranking

SPACE = "test.v1"
SCALE = 16.0          # the harness's scale (`rankers.SCALE`): six steps of 0.25 never reach the query from a candidate this far


def at(degrees, scale=SCALE):
    """The point `degrees` from the query's direction on a circle of radius `scale`; the query is at 0 degrees."""
    return (scale * math.cos(math.radians(degrees)), scale * math.sin(math.radians(degrees)))


QUERY = at(0)


def nodes_at(*degrees, **kinds):
    return {name: EvidenceNode(at(d), SPACE, **kinds.get(name, {})) for name, d in zip("abcdefgh", degrees, strict=False)}


def order(nodes, edges=(), query=QUERY):
    return [r["artifact_id"] for r in rank_evidence(nodes, list(edges), query, space=SPACE)]


def test_a_straight_path_with_no_edges_and_no_weights_orders_by_cosine():
    nodes = nodes_at(70, 5, 100, 40, 20)                      # a..e: cosine order is b, e, d, a, c
    ranking = rank_evidence(nodes, [], QUERY, space=SPACE)
    assert [r["artifact_id"] for r in ranking] == ["b", "e", "d", "a", "c"]
    assert all(r["metrics"]["curvature"] < 1e-9 for r in ranking)          # straight: the walk never turns
    assert [r["score"] for r in ranking] == sorted((r["score"] for r in ranking), reverse=True)


def test_a_candidate_nearer_the_query_than_the_walk_is_long_overshoots_it_and_pays_for_it():
    """Why the harness declares its coordinates at `SCALE`: at unit length the six steps of 0.25 cross the query, the path
    turns back, and the curvature cost reorders candidates that no edge touches."""
    def unit_order(*degrees):
        found = rank_evidence({f"n{d}": EvidenceNode(at(d, 1.0), SPACE) for d in degrees}, [], at(0, 1.0), space=SPACE)
        return [r["artifact_id"] for r in found], {r["artifact_id"]: r["metrics"]["curvature"] for r in found}

    names, curvature = unit_order(10, 40)
    assert names == ["n40", "n10"] and curvature["n10"] > 0                  # the nearer is the one that turns, and it loses
    assert order(nodes_at(10, 40)) == ["a", "b"]                              # at `SCALE` the cosine order stands


def test_a_supports_edge_lifts_a_lower_cosine_candidate_and_its_source():
    nodes = nodes_at(10, 30, 35, 60)
    assert order(nodes) == ["a", "b", "c", "d"]
    assert order(nodes, [EvidenceEdge("b", "c", "supports", 0.5)]) == ["b", "c", "a", "d"]       # b names c's document


def test_a_correction_lifts_a_candidate_and_a_corrects_edge_lifts_the_newer_one():
    nodes = nodes_at(10, 30)
    assert order(nodes) == ["a", "b"]
    assert order(nodes_at(10, 30, b={"correction": True})) == ["b", "a"]
    assert order(nodes, [EvidenceEdge("b", "a", "corrects", 1.0)])[0] == "b"          # the newer corrects the older: it leads


def test_a_contradicted_candidate_sinks_below_the_others():
    nodes = nodes_at(5, 25, 45, 65, a={"contradicted": True})
    ranking = rank_evidence(nodes, [], QUERY, space=SPACE)
    assert [r["artifact_id"] for r in ranking][-1] == "a"                      # the best cosine, now last
    assert ranking[-1]["metrics"]["destructive_overlap"] == 1.0


def test_stale_duplicate_and_less_authoritative_evidence_costs_its_weight():
    base = order(nodes_at(10, 30))
    assert base == ["a", "b"]
    for weights in ({"staleness": 1.0}, {"duplicate": True}, {"authority": 0.0}, {"cost": 1.0}):
        assert order(nodes_at(10, 30, a=weights)) == ["b", "a"], weights


def test_negative_scores_are_kept_in_the_order():
    nodes = nodes_at(10, 30, 50, a={"contradicted": True, "staleness": 1.0, "duplicate": True, "cost": 1.0})
    ranking = rank_evidence(nodes, [], QUERY, space=SPACE)
    assert [r["artifact_id"] for r in ranking] == ["b", "c", "a"] and ranking[-1]["score"] < 0


def test_ties_break_on_the_artifact_id():
    nodes = {k: EvidenceNode(at(20), SPACE) for k in ("b", "a", "c")}
    assert order(nodes) == ["a", "b", "c"]


def test_the_trace_is_the_position_after_each_step_and_changes_nothing_else():
    nodes = nodes_at(20, 60)
    plain = rank_evidence(nodes, [], QUERY, space=SPACE, steps=4)
    traced = rank_evidence(nodes, [], QUERY, space=SPACE, steps=4, trace=True)
    assert [len(r["path"]) for r in traced] == [4, 4] and "path" not in plain[0]
    assert [(r["artifact_id"], r["score"]) for r in traced] == [(r["artifact_id"], r["score"]) for r in plain]


def test_a_ranking_replays_from_its_captured_snapshot():
    nodes = nodes_at(10, 30, 35)
    edges = [EvidenceEdge("b", "c", "supports", 0.5), EvidenceEdge("a", "b", "proximity", 0.8)]
    snapshot = {"space": SPACE, "query_coordinate": QUERY, "nodes": {k: asdict(v) for k, v in nodes.items()},
                "edges": [asdict(e) for e in edges]}
    assert replay_ranking(snapshot) == rank_evidence(nodes, edges, QUERY, space=SPACE)


@pytest.mark.parametrize("values", [(float("nan"),), (float("inf"),), (), (True,), (1e12,), tuple(range(4097))])
def test_nonfinite_or_unbounded_geometry_is_refused(values):
    with pytest.raises(InvalidRequest):
        EvidenceNode(values, SPACE)
    with pytest.raises(InvalidRequest):
        coordinate(values)


@pytest.mark.parametrize("weights", [{"authority": 2}, {"staleness": -0.1}, {"cost": float("nan")}, {"salience": True},
                                     {"duplicate": 1}, {"correction": "yes"}])
def test_weights_and_flags_outside_their_range_are_refused(weights):
    with pytest.raises(InvalidRequest):
        EvidenceNode((1.0, 0.0), SPACE, **weights)


def test_edges_connect_distinct_known_nodes_with_a_weight_in_zero_to_one():
    for args in (("a", "a", "supports", 0.5), ("a", "b", "wishes", 0.5), ("a", "b", "supports", 0), ("a", "b", "supports", 1.5),
                 ("a", "b", "supports", float("nan"))):
        with pytest.raises(InvalidRequest):
            EvidenceEdge(*args)
    nodes = nodes_at(10, 30)
    with pytest.raises(InvalidRequest, match="authorized candidate set"):
        rank_evidence(nodes, [EvidenceEdge("a", "z", "supports", 0.5)], QUERY, space=SPACE)


def test_a_ranking_stays_in_one_space_and_inside_its_bounds():
    nodes = nodes_at(10, 30)
    for query, space in (((1.0,), SPACE), (QUERY, "other.v1")):
        with pytest.raises(InvalidRequest):
            rank_evidence(nodes, [], query, space=space)
    big = {f"n{i}": EvidenceNode(at(i % 90), SPACE) for i in range(129)}
    with pytest.raises(InvalidRequest, match="bounded configuration"):
        rank_evidence(big, [], QUERY, space=SPACE)
    assert len(rank_evidence(dict(list(big.items())[:128]), [], QUERY, space=SPACE)) == 128
    for bad in ({"steps": 0}, {"steps": 17}, {"step_size": 0}, {"step_size": 1.5}):
        with pytest.raises(InvalidRequest):
            rank_evidence(nodes, [], QUERY, space=SPACE, **bad)
