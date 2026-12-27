"""
hazard_manager.py - applies a scenario's hazards to a COPY of the building graph.

The base graph is never modified, so any number of scenarios can share a building.
All hazards are placed by hand. Nothing here predicts how fire or smoke spreads.

Hazard types
    fire               target is impassable (a node, a connection, or a circular zone)
    smoke              severity 1-3 slows people down and adds exposure; 4 is impassable
    blocked_corridor   a connection or corridor is closed
    blocked_exit       an exit cannot be used
    stair_unavailable  every flight of that staircase is closed
    capacity_limit     a connection, staircase or exit carries fewer people per interval

A blocked node cannot be ENTERED, but somebody who is already inside may still
leave it. That is why only the arcs leading into it are closed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

from graph.graph_builder import segment_point_distance
from graph.graph_manager import Graph

HAZARD_TYPES = {
    "fire": "Fire",
    "smoke": "Smoke",
    "blocked_corridor": "Blocked corridor",
    "blocked_exit": "Blocked exit",
    "stair_unavailable": "Staircase unavailable",
    "capacity_limit": "Reduced capacity",
}
SEVERITY = {1: "Low", 2: "Moderate", 3: "High", 4: "Critical"}
SMOKE_SLOWDOWN = {1: 1.2, 2: 1.5, 3: 2.0}     # travel-time multiplier (configurable assumption)
SMOKE_EXPOSURE = {1: 0.5, 2: 1.0, 3: 2.0}     # extra weight in the "safety" cost mode


@dataclass
class Hazard:
    type: str
    id: object = None
    node_id: object = None
    edge_id: object = None
    floor_id: object = None
    x: Optional[float] = None
    y: Optional[float] = None
    radius: float = 0.0
    severity: int = 3
    activation_time: float = 0.0
    capacity: Optional[int] = None
    is_active: bool = True


@dataclass
class HazardEffect:
    graph: Graph
    blocked_nodes: Set = field(default_factory=set)
    blocked_edges: Set = field(default_factory=set)
    slowed_edges: Set = field(default_factory=set)
    limited_edges: Set = field(default_factory=set)
    limited_nodes: Set = field(default_factory=set)
    applied: List = field(default_factory=list)      # ids of the hazards in force
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> Dict:
        return {
            "blocked_nodes": sorted(self.blocked_nodes), "blocked_edges": sorted(self.blocked_edges),
            "slowed_edges": sorted(self.slowed_edges), "limited_edges": sorted(self.limited_edges),
            "limited_nodes": sorted(self.limited_nodes), "applied": self.applied,
            "warnings": self.warnings,
        }


def staircase_edges(graph: Graph, node_id) -> Set:
    """All flights of the staircase that contains node_id (follows stair arcs only)."""
    found, seen, stack = set(), {node_id}, [node_id]
    while stack:
        for arc in graph.adjacency[stack.pop()]:
            if arc.edge_type == "stair":
                found.add(arc.edge_id)
                if arc.target not in seen:
                    seen.add(arc.target)
                    stack.append(arc.target)
    return found


def _zone(graph: Graph, hazard: Hazard):
    """Nodes inside a circular hazard zone, and connections that only pass through it."""
    if hazard.node_id is not None:
        centre = graph.nodes[hazard.node_id]
        floor_id, cx, cy = centre.floor_id, centre.x, centre.y
    else:
        floor_id, cx, cy = hazard.floor_id, hazard.x, hazard.y
    inside = {n.id for n in graph.nodes.values()
              if n.floor_id == floor_id and math.hypot(n.x - cx, n.y - cy) <= hazard.radius}
    crossing = set()
    for edge_id, arcs in graph.edges.items():
        a, b = graph.nodes[arcs[0].source], graph.nodes[arcs[0].target]
        if a.floor_id != floor_id or b.floor_id != floor_id or a.id in inside or b.id in inside:
            continue
        if segment_point_distance(a.x, a.y, b.x, b.y, cx, cy) < hazard.radius:
            crossing.add(edge_id)
    return inside, crossing


def apply_hazards(base: Graph, hazards: Iterable[Hazard], at_time: Optional[float] = None) -> HazardEffect:
    """
    Return a modified copy of base. at_time=None applies every enabled hazard
    (the planning view); a number applies only those already activated by then.
    Cost: O(V + E) for the copy plus O(V + E) per hazard.
    """
    graph = base.copy()
    effect = HazardEffect(graph)

    for hazard in hazards:
        if not hazard.is_active or (at_time is not None and hazard.activation_time > at_time):
            continue
        if hazard.type not in HAZARD_TYPES:
            raise ValueError(f"Unknown hazard type '{hazard.type}'.")
        if (hazard.node_id is not None and hazard.node_id not in graph.nodes) or \
           (hazard.edge_id is not None and hazard.edge_id not in graph.edges):
            effect.warnings.append("A hazard points at a component that was removed from the building.")
            continue
        effect.applied.append(hazard.id)

        # 1. identify the affected nodes and edges
        nodes, edges = set(), set()
        if hazard.edge_id is not None:
            edges.add(hazard.edge_id)
        elif hazard.type == "stair_unavailable":
            edges |= staircase_edges(graph, hazard.node_id)
        elif hazard.type in ("fire", "smoke") and (hazard.radius or hazard.node_id is None):
            nodes, edges = _zone(graph, hazard)
            if hazard.node_id is not None:
                nodes.add(hazard.node_id)
        elif hazard.node_id is not None:
            nodes.add(hazard.node_id)

        # 2. change their availability in the copy
        if hazard.type == "capacity_limit":
            limit = max(1, int(hazard.capacity or 1))
            for n in nodes:
                if graph.nodes[n].type == "exit":
                    graph.nodes[n].capacity = min(graph.nodes[n].capacity or limit, limit)
                    effect.limited_nodes.add(n)
                elif graph.nodes[n].type == "stair":
                    edges |= staircase_edges(graph, n)
                else:
                    edges |= {a.edge_id for a in graph.adjacency[n]}
            for e in edges:
                for arc in graph.edges[e]:
                    arc.capacity = min(arc.capacity, limit)
                    arc.hazard = arc.hazard or "limited"
            effect.limited_edges |= edges
        elif hazard.type == "smoke" and hazard.severity < 4:
            affected = set(edges)
            for n in nodes:
                graph.nodes[n].exposure += SMOKE_EXPOSURE[hazard.severity]
            for edge_id, arcs in graph.edges.items():
                if arcs[0].source in nodes or arcs[0].target in nodes:
                    affected.add(edge_id)
            for e in affected:
                for arc in graph.edges[e]:
                    arc.travel_time *= SMOKE_SLOWDOWN[hazard.severity]
                    arc.exposure += SMOKE_EXPOSURE[hazard.severity]
                    if arc.hazard not in ("fire", "closed"):
                        arc.hazard = "smoke"
            effect.slowed_edges |= affected
        else:
            reason = "fire" if hazard.type == "fire" else "smoke" if hazard.type == "smoke" else "closed"
            for n in nodes:
                graph.nodes[n].blocked = True
            for e in edges:
                for arc in graph.edges[e]:
                    arc.blocked = True
                    arc.hazard = reason

    for n in graph.nodes.values():
        if n.blocked:
            effect.blocked_nodes.add(n.id)
    for edge_id in graph.edges:
        if graph.edge_is_blocked(edge_id):
            effect.blocked_edges.add(edge_id)
    effect.slowed_edges -= effect.blocked_edges
    graph.invalidate_cache()
    return effect
