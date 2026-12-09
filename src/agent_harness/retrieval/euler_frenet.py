# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Small independent port of StateBlock's optional trajectory retriever.

Coordinates are supplied observations in one declared space, never authority.
No model, embedding service, runtime import, digest chain or memory manager is
created here. Required context is protected by ContextService, outside ranking.

Restored unchanged from the harness's removed kernel (`kernel/euler_frenet.py`, before 1b67be2). The harness calls it
from `retrieval/rankers.py`, which builds the nodes and edges from one mount's retrieve-first candidates.
"""

from dataclasses import dataclass
import math

from agent_harness.errors import InvalidRequest
from agent_harness.typed.contract import identifier


def coordinate(value):
    if (not isinstance(value, (tuple, list)) or not 1 <= len(value) <= 4096
            or any(type(v) not in {int, float} or not math.isfinite(v) or abs(v) > 1e6 for v in value)):
        raise InvalidRequest("evidence coordinates must be finite bounded vectors")
    return tuple(float(v) for v in value)


@dataclass(frozen=True)
class EvidenceNode:
    coordinate: tuple[float, ...]
    space: str
    authority: float = 1.0
    staleness: float = 0.0
    cost: float = 0.0
    salience: float = 0.0
    correction: bool = False
    duplicate: bool = False
    contradicted: bool = False

    def __post_init__(self):
        object.__setattr__(self, "coordinate", coordinate(self.coordinate))
        identifier(self.space, "evidence coordinate space")
        for name in ("authority", "staleness", "cost", "salience"):
            value = getattr(self, name)
            if type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 1:
                raise InvalidRequest("evidence weights must lie in [0, 1]")
        if any(type(getattr(self, name)) is not bool for name in ("correction", "duplicate", "contradicted")):
            raise InvalidRequest("evidence flags must be booleans")


@dataclass(frozen=True)
class EvidenceEdge:
    source: str
    target: str
    kind: str = "proximity"
    weight: float = 1.0

    def __post_init__(self):
        identifier(self.source, "evidence source")
        identifier(self.target, "evidence target")
        if self.source == self.target or self.kind not in {"proximity", "supports", "corrects", "lineage", "contradicts"}:
            raise InvalidRequest("evidence edge must connect distinct nodes with a known observation kind")
        if type(self.weight) not in {int, float} or not math.isfinite(self.weight) or not 0 < self.weight <= 1:
            raise InvalidRequest("evidence edge weight must lie in (0, 1]")


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def _scale(a, scale):
    return tuple(x * scale for x in a)


def _sub(a, b):
    return _add(a, _scale(b, -1))


def _norm(a):
    return math.hypot(*a)


def _unit(a):
    length = _norm(a)
    return _scale(a, 1 / length) if length > 1e-12 else tuple(0.0 for _ in a)


def _cosine(a, b):
    if _norm(a) <= 1e-12 or _norm(b) <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, sum(x * y for x, y in zip(_unit(a), _unit(b), strict=True))))


def rank_evidence(nodes, edges, query, *, space, steps=6, step_size=0.25, trace=False):
    """Euler steps plus the incumbent curvature/basin/reward-cost diagnostics.

    The returned order includes negative scores so callers can record cold
    evidence. The normal is the incumbent query-direction proxy, not a claim
    of an orthonormal Frenet frame or learned/manifold transport. With
    ``trace``, each entry also carries ``path``: the position after each step.
    """
    query = coordinate(query)
    identifier(space, "query coordinate space")
    if (type(nodes) is not dict or not 1 <= len(nodes) <= 128
            or not isinstance(edges, (tuple, list)) or len(edges) > 1024
            or type(steps) is not int or not 1 <= steps <= 16
            or type(step_size) not in {int, float} or not math.isfinite(step_size) or not 0 < step_size <= 1):
        raise InvalidRequest("trajectory ranking exceeds its bounded configuration")
    for artifact_id, node in nodes.items():
        identifier(artifact_id, "evidence artifact")
        if not isinstance(node, EvidenceNode) or node.space != space or len(node.coordinate) != len(query):
            raise InvalidRequest("evidence coordinates must share the query's space and dimension")
    if any(not isinstance(e, EvidenceEdge) or e.source not in nodes or e.target not in nodes for e in edges):
        raise InvalidRequest("trajectory edges must stay inside the authorized candidate set")
    ranked = []
    for artifact_id, node in nodes.items():
        field = tuple(0.0 for _ in query)
        reward_edges = cost_edges = 0.0
        for edge in edges:
            if edge.source == artifact_id:
                sign = -1 if edge.kind == "contradicts" else 1
                field = _add(field, _scale(_sub(nodes[edge.target].coordinate, node.coordinate), sign * edge.weight))
            if artifact_id in {edge.source, edge.target}:
                outgoing = edge.source == artifact_id
                if edge.kind == "supports": reward_edges += edge.weight * (0.50 if outgoing else 0.35)
                elif edge.kind == "corrects": reward_edges += edge.weight * (0.45 if outgoing else 0.12)
                elif edge.kind == "lineage": reward_edges += edge.weight * 0.18
                elif edge.kind == "contradicts": cost_edges += edge.weight * 0.65
        pos = node.coordinate
        attraction = _add(_sub(query, pos), _scale(field, 0.35))
        if node.correction:
            attraction = _add(attraction, _scale(query, 0.45))
        previous = tuple(0.0 for _ in query)
        curvature = 0.0
        path = []
        for step in range(steps):
            tangent = _unit(attraction)
            if step: curvature += _norm(_sub(tangent, previous))
            pos = _add(pos, _scale(tangent, step_size))
            path.append(pos)
            attraction = _add(_sub(query, pos), _scale(field, 0.5))
            previous = tangent
        agreement = (_cosine(node.coordinate, query) + 1) * 0.5
        basin = _norm(_sub(query, pos))
        coherence = max(0.0, min(1.0, 1 - basin / (_norm(query) + 1)))
        curvature /= steps
        reward = agreement + 0.35 * node.correction + 0.05 * node.salience + reward_edges + 0.10 * coherence
        cost = (0.75 * node.staleness + 0.25 * node.duplicate + 0.35 * (1 - node.authority)
                + 1.25 * node.cost + 0.90 * node.contradicted + 0.20 * curvature
                + 0.20 * (1 - agreement) + cost_edges)
        tangent = _unit(_sub(pos, node.coordinate))
        metrics = {"tangent": tangent, "normal": _sub(_unit(query), tangent), "curvature": curvature,
            "basin_energy": basin, "destructive_overlap": 1.0 if node.contradicted else max(0.0, -_cosine(query, field)),
            "route_coherence": coherence, "agreement": agreement, "action_reward": reward, "action_cost": cost}
        ranked.append({"artifact_id": artifact_id, "score": reward - cost, "metrics": metrics,
                       **({"path": tuple(path)} if trace else {})})
    return tuple(sorted(ranked, key=lambda r: (-r["score"], r["artifact_id"])))


def replay_ranking(parameters):
    """Rerun only selection from a captured JSON snapshot; performs no effects."""
    nodes = {k: EvidenceNode(**v) for k, v in parameters["nodes"].items()}
    edges = tuple(EvidenceEdge(**e) for e in parameters["edges"])
    return rank_evidence(nodes, edges, parameters["query_coordinate"], space=parameters["space"])
