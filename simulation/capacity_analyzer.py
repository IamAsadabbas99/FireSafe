"""
capacity_analyzer.py - theoretical throughput of the building in a scenario.

Runs Edmonds-Karp from all rooms to all open exits and turns the result into
utilization figures, bottlenecks and a list of cut-off areas.

Max flow is a RATE (occupants per interval) that assumes everybody is already
spread perfectly over the network. It does not say how long people need to walk,
so it can only give a lower bound for the evacuation time. The occupant simulator
is the module that estimates time.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, Optional

from algorithms.max_flow import edmonds_karp
from graph.graph_manager import SIM_INTERVAL_S, Graph, nodes_that_reach


def analyse_capacity(graph: Graph, base: Graph, *, sources: Optional[Iterable] = None,
                     sinks: Optional[Iterable] = None, occupants: int = 0,
                     accessible_only: bool = False, trace: bool = False) -> Dict:
    rooms = graph.of_type("room")
    source_ids = list(sources) if sources else [r.id for r in rooms]
    sink_ids = list(sinks) if sinks else [e.id for e in graph.open_exits()]
    flow = edmonds_karp(graph, source_ids, sink_ids, accessible_only=accessible_only, trace=trace)

    def edge_row(edge_id):
        arcs = graph.edges[edge_id]
        a, b = graph.nodes[arcs[0].source], graph.nodes[arcs[0].target]
        used = flow.edge_flows.get(edge_id, {"flow": 0, "capacity": arcs[0].capacity, "utilization": 0.0})
        original = base.edges[edge_id][0].capacity
        blocked = graph.edge_is_blocked(edge_id)
        return {
            "edge_id": edge_id, "name": f"{a.name} \u2013 {b.name}", "type": arcs[0].edge_type,
            "level": a.level, "capacity": 0 if blocked else arcs[0].capacity,
            "original_capacity": original, "flow": used["flow"], "utilization": used["utilization"],
            "blocked": blocked, "hazard": arcs[0].hazard,
            "bottleneck": edge_id in flow.bottleneck_edges,
        }

    edges = sorted((edge_row(e) for e in graph.edges if arcs_matter(graph, e)),
                   key=lambda r: (-r["bottleneck"], -r["utilization"], r["name"]))
    exits = []
    for e in graph.of_type("exit"):
        used = flow.exit_flows.get(e.id, {"flow": 0, "utilization": 0.0})
        exits.append({
            "node_id": e.id, "name": e.name, "capacity": 0 if e.blocked else e.capacity,
            "original_capacity": base.nodes[e.id].capacity, "blocked": e.blocked,
            "flow": used["flow"], "utilization": used["utilization"],
            "bottleneck": e.id in flow.bottleneck_exits})

    safe = nodes_that_reach(graph, [e.id for e in graph.open_exits()], accessible_only)
    unreachable = [{"node_id": n.id, "name": n.name, "type": n.type, "level": n.level}
                   for n in graph.of_type("room", "corridor", "stair") if n.id not in safe]
    lower_bound = None
    if occupants and flow.max_flow:
        lower_bound = math.ceil(occupants / flow.max_flow) * SIM_INTERVAL_S
    return {
        "max_flow": flow.max_flow, "interval_s": SIM_INTERVAL_S,
        "per_minute": round(flow.max_flow * 60 / SIM_INTERVAL_S),
        "exit_capacity_total": sum(x["capacity"] for x in exits),
        "occupants": occupants, "lower_bound_s": lower_bound,
        "edges": edges, "exits": exits,
        "bottlenecks": [r["name"] for r in edges if r["bottleneck"]] +
                       [x["name"] + " (exit capacity)" for x in exits if x["bottleneck"]],
        "restricted": [r for r in edges if r["blocked"] or r["capacity"] < r["original_capacity"]],
        "unreachable": unreachable, "flow": flow.to_dict(include_steps=trace),
    }


def flow_by_floor(graph: Graph) -> list:
    """Maximum flow when only one floor has to be evacuated: shows the staircase limit."""
    exits = [e.id for e in graph.open_exits()]
    rows = []
    for level in sorted({n.level for n in graph.of_type("room")}):
        rooms = [n.id for n in graph.of_type("room") if n.level == level]
        flow = edmonds_karp(graph, rooms, exits)
        names = [f"{graph.nodes[graph.edges[e][0].source].name} \u2013 {graph.nodes[graph.edges[e][0].target].name}"
                 for e in flow.bottleneck_edges] + [graph.nodes[x].name for x in flow.bottleneck_exits]
        rows.append({"level": level, "rooms": len(rooms), "max_flow": flow.max_flow, "limited_by": names})
    return rows


def arcs_matter(graph: Graph, edge_id) -> bool:
    """The walk from an exit to an assembly point is outside the building."""
    arc = graph.edges[edge_id][0]
    return "assembly" not in (graph.nodes[arc.source].type, graph.nodes[arc.target].type)
