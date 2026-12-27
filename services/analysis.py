"""analysis.py - loads a building or scenario as graphs and records algorithm runs."""
from __future__ import annotations

from typing import Dict, Optional

from flask import current_app

from algorithms import SEARCH_ALGORITHMS, edmonds_karp
from algorithms.common import measure
from database.models import AlgorithmExecution, Building, EmergencyScenario, Node, db
from graph.graph_builder import build_graph
from graph.graph_manager import Graph
from simulation.hazard_manager import HAZARD_TYPES, SEVERITY, Hazard, HazardEffect, apply_hazards

ALGORITHM_NAMES = {"bfs": "BFS", "dijkstra": "Dijkstra", "astar": "A*", "edmonds_karp": "Edmonds-Karp"}


def scenario_hazards(scenario: EmergencyScenario) -> list:
    return [Hazard(type=h.hazard_type, id=h.id, node_id=h.node_id, edge_id=h.edge_id, floor_id=h.floor_id,
                   x=h.x, y=h.y, radius=h.radius, severity=h.severity, activation_time=h.activation_time,
                   capacity=h.capacity_limit, is_active=h.is_active) for h in scenario.hazards]


def scenario_graphs(scenario: EmergencyScenario, at_time: Optional[float] = None) -> tuple[Graph, HazardEffect]:
    """(untouched base graph, effect with the hazard-adjusted copy)"""
    base = build_graph(scenario.building.layout())
    return base, apply_hazards(base, scenario_hazards(scenario), at_time)


def hazard_target(h) -> str:
    if h.edge_id and h.edge:
        source, target = db.session.get(Node, h.edge.source_id), db.session.get(Node, h.edge.target_id)
        return f"{source.name} \u2013 {target.name}"
    if h.node_id and h.node:
        return h.node.name
    if h.floor:
        return f"Zone at ({h.x:g}, {h.y:g}) on {h.floor.name}"
    return "Unknown"


def hazard_dict(h) -> Dict:
    return {"id": h.id, "type": h.hazard_type, "type_label": HAZARD_TYPES[h.hazard_type],
            "node_id": h.node_id, "edge_id": h.edge_id, "floor_id": h.floor_id, "x": h.x, "y": h.y,
            "radius": h.radius, "severity": h.severity, "severity_label": SEVERITY[h.severity],
            "activation_time": h.activation_time, "capacity": h.capacity_limit, "is_active": h.is_active,
            "target": hazard_target(h)}


def scenario_view(scenario: EmergencyScenario) -> Dict:
    """Everything the browser needs to draw a scenario: layout + hazard overlay."""
    base, effect = scenario_graphs(scenario)
    layout = scenario.building.layout()
    for e in layout["edges"]:
        arc = effect.graph.edges[e["id"]][0]
        e.update(current_capacity=arc.capacity, current_travel_time=round(arc.travel_time, 2),
                 hazard=arc.hazard, blocked=effect.graph.edge_is_blocked(e["id"]))
    for n in layout["nodes"]:
        if n["id"] in effect.graph.nodes:
            node = effect.graph.nodes[n["id"]]
            n.update(blocked=node.blocked, current_capacity=node.capacity)
    layout["scenario"] = {
        "id": scenario.id, "name": scenario.name, "type": scenario.scenario_type, "type_label": scenario.type_label,
        "description": scenario.description, "floor_id": scenario.floor_id, "is_active": scenario.is_active,
        "hazards": [hazard_dict(h) for h in scenario.hazards],
        "occupants": [o.to_dict() for o in scenario.occupants], "occupant_total": scenario.occupant_total}
    layout["effect"] = effect.summary()
    layout["graph"] = {"vertices": base.vertex_count, "edges": base.edge_count}
    return layout


def timed_search(graph: Graph, algorithm: str, start, goals, *, mode="time", heuristic="euclidean",
                 accessible_only=False, trace=False):
    """
    Run a search once for its result (optionally with the step trace), then time it
    separately WITHOUT tracing, so recording the animation never inflates the time.
    """
    search = SEARCH_ALGORITHMS[algorithm]
    options = dict(mode=mode, heuristic=heuristic, accessible_only=accessible_only)
    result = search(graph, start, goals, trace=trace, **options)
    timing = measure(lambda: search(graph, start, goals, **options), current_app.config["TIMING_TRIALS"])
    return result, timing


def timed_flow(graph: Graph, sources, sinks, *, accessible_only=False, trace=False):
    result = edmonds_karp(graph, sources, sinks, accessible_only=accessible_only, trace=trace)
    timing = measure(lambda: edmonds_karp(graph, sources, sinks, accessible_only=accessible_only),
                     max(2, current_app.config["TIMING_TRIALS"] // 3))
    return result, timing


def record_execution(user, building: Building, scenario, graph: Graph, algorithm: str, timing: Dict, *,
                     start_name="", goal_name="", found=True, nodes_visited=0, edges_explored=0,
                     path_length=0.0, path_cost=0.0) -> AlgorithmExecution:
    row = AlgorithmExecution(
        building_id=building.id if building else None, scenario_id=scenario.id if scenario else None,
        user_id=user.id if user else None, algorithm=algorithm, start_name=start_name[:80], goal_name=goal_name[:80],
        vertices=graph.vertex_count, edges=graph.edge_count, found=found, execution_ms=timing["mean_ms"],
        trials=timing["trials"], nodes_visited=nodes_visited, edges_explored=edges_explored,
        path_length=path_length, path_cost=path_cost)
    db.session.add(row)
    return row
