"""
dijkstra.py - Dijkstra's algorithm with a binary heap: the minimum-cost route.

    DIJKSTRA(G, w, s, goals)
        dist[v] <- infinity for all v;  dist[s] <- 0
        H <- min-heap containing (0, s)
        while H is not empty
            (d, u) <- EXTRACT-MIN(H)
            if u is settled: continue            # outdated heap entry
            mark u as settled
            if u is a goal: return path from parent[]
            for each open arc (u, v)
                if dist[u] + w(u, v) < dist[v]   # relaxation
                    dist[v] <- dist[u] + w(u, v);  parent[v] <- u
                    INSERT(H, (dist[v], v))
        return NO PATH

Why it is correct: weights are never negative, so when a node is extracted no
later (more expensive) entry can lead to a cheaper route to it.

Time:  O((V + E) log V)  at most E insertions, each O(log E) = O(log V).
Space: O(V + E)          graph storage plus dist, parent and the heap.
"""
from __future__ import annotations

import math
import time

from graph.graph_manager import Graph, cost_function

from .common import SearchResult, as_goal_set, check_endpoints, finish, no_path
from .heap import MinHeap


def dijkstra(graph: Graph, start, goals=None, *, mode: str = "time",
             accessible_only: bool = False, trace: bool = False, **_ignored) -> SearchResult:
    """With no goals, computes the cheapest cost from start to every reachable node."""
    goals = as_goal_set(goals)
    check_endpoints(graph, start, goals)
    weight = cost_function(mode)
    result = SearchResult("dijkstra", start=start)
    steps = result.steps
    begin = time.perf_counter()

    dist = {start: 0.0}
    parent = {start: None}
    settled = set()
    heap = MinHeap()
    heap.push((0.0, 0, start))
    counter = 1                       # tie-breaker: equal costs leave in insertion order
    order = result.visit_order
    edges_explored, operations = 0, 1
    goal_reached = None

    def frontier():
        best = {}
        for cost, _, n in heap.items:
            if n not in settled and (n not in best or cost < best[n]):
                best[n] = cost
        return [[n, round(c, 2)] for n, c in sorted(best.items(), key=lambda item: item[1])]

    if trace:
        steps.append({"op": "init", "node": start, "frontier": frontier()})

    while heap:
        d, _, u = heap.pop()
        operations += 1
        if u in settled:
            continue
        settled.add(u)
        order.append(u)
        if trace:
            steps.append({"op": "pop", "node": u, "g": round(d, 2), "frontier": frontier()})
        if u in goals:
            goal_reached = u
            if trace:
                steps.append({"op": "goal", "node": u, "g": round(d, 2)})
            break
        for arc in graph.adjacency[u]:
            edges_explored += 1
            if not graph.is_open(arc, accessible_only):
                if trace:
                    steps.append({"op": "blocked", "node": u, "to": arc.target, "edge": arc.edge_id})
                continue
            v = arc.target
            if v in settled:
                continue
            candidate = d + weight(arc)
            if candidate < dist.get(v, math.inf):
                improved = v in dist
                dist[v] = candidate
                parent[v] = arc
                heap.push((candidate, counter, v))
                counter += 1
                operations += 1
                if trace:
                    steps.append({"op": "relax" if improved else "push", "node": u, "to": v,
                                  "edge": arc.edge_id, "g": round(candidate, 2),
                                  "frontier": frontier()})

    result.elapsed_ms = (time.perf_counter() - begin) * 1000.0
    result.nodes_visited = len(order)
    result.edges_explored = edges_explored
    result.operations = operations
    result.costs = dist
    result.parents = parent
    if goal_reached is None:
        if goals:
            return no_path(result)
        result.message = f"Explored {len(order)} reachable node(s)."
        return result
    return finish(result, parent, start, goal_reached, mode)
