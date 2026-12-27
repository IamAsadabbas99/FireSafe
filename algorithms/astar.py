"""
astar.py - A* search: minimum-cost route guided by a heuristic.

    f(n) = g(n) + h(n)
        g(n)  actual cost from the start to n
        h(n)  estimated cost from n to the destination
        f(n)  estimated cost of the best route through n

    A-STAR(G, w, h, s, goals)
        g[s] <- 0;  OPEN <- min-heap containing (h(s), s);  CLOSED <- {}
        while OPEN is not empty
            u <- node with the smallest f in OPEN
            if u in CLOSED: continue
            add u to CLOSED
            if u is a goal: return path from parent[]
            for each open arc (u, v), v not in CLOSED
                if g[u] + w(u, v) < g[v]
                    g[v] <- g[u] + w(u, v);  parent[v] <- u
                    INSERT(OPEN, (g[v] + h(v), v))
        return NO PATH

Heuristic: h(n) = r * d(n, goal), where d is the straight-line distance in 3-D and
r is the smallest cost-per-metre of any open connection (Graph.heuristic_rate).
It never overestimates, on one floor or across several, so A* returns the same
cost as Dijkstra. It is also consistent, so a closed node never has to be reopened.

Heuristic options
    euclidean   straight-line distance               admissible
    manhattan   |dx| + |dy| + |dz| with its own r    admissible
    zero        h = 0, A* behaves exactly like Dijkstra
    weighted    2 x euclidean: NOT admissible. Shown for comparison only; it can
                explore fewer nodes but the route may not be optimal.

Time:  exponential in the worst case of a general (implicit) search space, O(b^d).
       On an explicit building graph with a consistent heuristic every node is
       closed at most once, so it is bounded by O((V + E) log V) heap work.
Space: O(V + E) including the graph.
"""
from __future__ import annotations

import math
import time

from graph.graph_manager import Graph, METRICS, cost_function

from .common import SearchResult, as_goal_set, check_endpoints, finish, no_path
from .heap import MinHeap

HEURISTICS = {
    "euclidean": {"metric": "euclidean", "factor": 1.0, "admissible": True},
    "manhattan": {"metric": "manhattan", "factor": 1.0, "admissible": True},
    "zero": {"metric": "euclidean", "factor": 0.0, "admissible": True},
    "weighted": {"metric": "euclidean", "factor": 2.0, "admissible": False},
}


def make_heuristic(graph: Graph, goals: set, mode: str, name: str):
    """Build h(n). With several destinations h is the minimum over them."""
    if name not in HEURISTICS:
        raise ValueError(f"Unknown heuristic '{name}'. Use one of {tuple(HEURISTICS)}.")
    spec = HEURISTICS[name]
    if spec["factor"] == 0.0 or not goals:
        return lambda node_id: 0.0
    metric = METRICS[spec["metric"]]
    rate = graph.heuristic_rate(mode, spec["metric"]) * spec["factor"]
    nodes = graph.nodes
    targets = [nodes[g] for g in goals]
    if len(targets) == 1:
        target = targets[0]
        return lambda node_id: rate * metric(nodes[node_id], target)
    return lambda node_id: rate * min(metric(nodes[node_id], t) for t in targets)


def astar(graph: Graph, start, goals, *, mode: str = "time", heuristic: str = "euclidean",
          accessible_only: bool = False, trace: bool = False, **_ignored) -> SearchResult:
    goals = as_goal_set(goals)
    check_endpoints(graph, start, goals)
    if not goals:
        raise ValueError("A* needs at least one destination to estimate the remaining cost.")
    weight = cost_function(mode)
    h = make_heuristic(graph, goals, mode, heuristic)
    result = SearchResult("astar", start=start)
    steps = result.steps
    begin = time.perf_counter()

    g = {start: 0.0}
    h_cache = {start: h(start)}
    parent = {start: None}
    closed = set()
    open_heap = MinHeap()
    open_heap.push((h_cache[start], 0, start))
    counter = 1
    order = result.visit_order
    edges_explored, operations = 0, 1
    goal_reached = None

    def frontier():
        best = {}
        for f, _, n in open_heap.items:
            if n not in closed and (n not in best or f < best[n]):
                best[n] = f
        return [[n, round(f, 2)] for n, f in sorted(best.items(), key=lambda item: item[1])]

    if trace:
        steps.append({"op": "init", "node": start, "g": 0, "h": round(h_cache[start], 2),
                      "f": round(h_cache[start], 2), "frontier": frontier()})

    while open_heap:
        f, _, u = open_heap.pop()
        operations += 1
        if u in closed:
            continue
        closed.add(u)
        order.append(u)
        if trace:
            steps.append({"op": "pop", "node": u, "g": round(g[u], 2), "h": round(h_cache[u], 2),
                          "f": round(f, 2), "frontier": frontier()})
        if u in goals:
            goal_reached = u
            if trace:
                steps.append({"op": "goal", "node": u, "g": round(g[u], 2)})
            break
        for arc in graph.adjacency[u]:
            edges_explored += 1
            if not graph.is_open(arc, accessible_only):
                if trace:
                    steps.append({"op": "blocked", "node": u, "to": arc.target, "edge": arc.edge_id})
                continue
            v = arc.target
            if v in closed:
                continue
            candidate = g[u] + weight(arc)
            if candidate < g.get(v, math.inf):
                improved = v in g
                g[v] = candidate
                parent[v] = arc
                if v not in h_cache:
                    h_cache[v] = h(v)
                open_heap.push((candidate + h_cache[v], counter, v))
                counter += 1
                operations += 1
                if trace:
                    steps.append({"op": "relax" if improved else "push", "node": u, "to": v,
                                  "edge": arc.edge_id, "g": round(candidate, 2),
                                  "h": round(h_cache[v], 2),
                                  "f": round(candidate + h_cache[v], 2), "frontier": frontier()})

    result.elapsed_ms = (time.perf_counter() - begin) * 1000.0
    result.nodes_visited = len(order)
    result.edges_explored = edges_explored
    result.operations = operations
    result.costs = g
    result.parents = parent
    if goal_reached is None:
        return no_path(result)
    return finish(result, parent, start, goal_reached, mode)
