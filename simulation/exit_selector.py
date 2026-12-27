"""
exit_selector.py - evaluates every exit from one starting point and explains the choice.

Each reachable exit gets an estimate in seconds, so the trade-off is easy to read:

    score = travel time                      (walking the route)
          + exposure penalty                 (extra weight for smoke / risk areas)
          + queueing allowance               (group size vs. the narrowest point)

    queueing allowance = (ceil(group / narrowest capacity) - 1) * interval

The nearest exit is therefore not automatically recommended.
"""
from __future__ import annotations

import math
from typing import Dict, List

from algorithms import astar, bfs, dijkstra
from algorithms.common import walk_back
from graph.graph_manager import SIM_INTERVAL_S, Graph


def evaluate_exits(graph: Graph, start, *, group_size: int = 1, accessible_only: bool = False,
                   algorithm: str = "dijkstra") -> Dict:
    """Rank all exits for `start`. One full search from the start covers every exit."""
    if start not in graph.nodes:
        raise ValueError("The starting location does not exist in this building graph.")
    group_size = max(1, int(group_size))
    exits = graph.of_type("exit")
    routes: Dict[object, List] = {}
    if algorithm == "astar":
        for e in exits:
            found = astar(graph, start, e.id, mode="safety", accessible_only=accessible_only)
            if found.found:
                routes[e.id] = walk_back(found.parents, start, e.id)
    else:
        search = bfs if algorithm == "bfs" else dijkstra
        tree = search(graph, start, None, mode="safety", accessible_only=accessible_only)
        for e in exits:
            if e.id in tree.parents:
                routes[e.id] = walk_back(tree.parents, start, e.id)

    options = []
    for e in exits:
        option = {"exit_id": e.id, "exit_name": e.name, "exit_code": e.code, "level": e.level,
                  "capacity": e.capacity, "blocked": e.blocked, "reachable": e.id in routes}
        if e.id not in routes:
            option["status"] = "Blocked" if e.blocked else "No open route"
            options.append(option)
            continue
        arcs = routes[e.id]
        distance = sum(a.distance for a in arcs)
        travel = sum(a.travel_time for a in arcs)
        penalty = sum(a.travel_time * a.exposure for a in arcs)
        narrowest = min([a.capacity for a in arcs] + [e.capacity or 1])
        queue = (math.ceil(group_size / narrowest) - 1) * SIM_INTERVAL_S
        option.update({
            "status": "Available", "path": [start] + [a.target for a in arcs],
            "path_edges": [a.edge_id for a in arcs], "hops": len(arcs),
            "distance": round(distance, 1), "travel_time": round(travel, 1),
            "exposure_penalty": round(penalty, 1), "narrowest_capacity": narrowest,
            "queue_time": round(queue, 1), "score": round(travel + penalty + queue, 1),
            "assembly": _assembly_after(graph, e.id)})
        options.append(option)

    available = sorted((o for o in options if o["reachable"]), key=lambda o: (o["score"], o["distance"]))
    for rank, option in enumerate(available, 1):
        option["rank"] = rank
    others = [o for o in options if not o["reachable"]]
    best = available[0] if available else None
    return {
        "start": start, "start_name": graph.nodes[start].name, "group_size": group_size,
        "algorithm": algorithm, "accessible_only": accessible_only,
        "recommended": best, "options": available + others,
        "explanation": _explain(graph, start, available, others, group_size, accessible_only),
        "found": best is not None,
    }


def _assembly_after(graph: Graph, exit_id):
    points = [(a.distance, graph.nodes[a.target].name) for a in graph.neighbours(exit_id)
              if graph.nodes[a.target].type == "assembly"]
    return min(points)[1] if points else None


def _explain(graph, start, available, others, group_size, accessible_only) -> List[str]:
    name = graph.nodes[start].name
    if not available:
        if accessible_only:
            return [f"There is no step-free route from {name} to any exit. A person who cannot use "
                    "stairs needs a refuge area and assistance here."]
        return [f"There is no open route from {name} to any exit in this scenario. "
                "FireSafe will not suggest a route that does not exist."]
    best = available[0]
    lines = [f"{best['exit_name']} is recommended: {best['travel_time']} s of walking over "
             f"{best['distance']} m" +
             (f", {best['exposure_penalty']} s exposure penalty" if best["exposure_penalty"] else "") +
             (f", {best['queue_time']} s queueing for {group_size} people" if best["queue_time"] else "") + "."]
    nearest = min(available, key=lambda o: o["distance"])
    if nearest is not best:
        reasons = []
        if nearest["exposure_penalty"] > best["exposure_penalty"]:
            reasons.append("its route passes through smoke or a risk area")
        if nearest["queue_time"] > best["queue_time"]:
            reasons.append(f"its narrowest point only passes {nearest['narrowest_capacity']} people per interval")
        if nearest["travel_time"] > best["travel_time"]:
            reasons.append("the walk takes longer although it is shorter")
        lines.append(f"{nearest['exit_name']} is closer ({nearest['distance']} m) but scores worse because "
                     + (" and ".join(reasons) or "its total estimate is higher") + ".")
    elif len(available) > 1:
        lines.append(f"The next best option is {available[1]['exit_name']}, "
                     f"{round(available[1]['score'] - best['score'], 1)} s slower in total.")
    if len(available) == 1:
        lines.append("It is the only exit that can still be reached, so there is no fallback.")
    closed = [o["exit_name"] for o in others]
    if closed:
        lines.append("Not usable from here: " + ", ".join(closed) + ".")
    return lines
