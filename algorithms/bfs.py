"""
bfs.py - Breadth-First Search: the route with the fewest connections (hops).

    BFS(G, s, goals)
        visited <- {s};  parent[s] <- nil;  Q <- [s]
        while Q is not empty
            u <- DEQUEUE(Q)
            if u is a goal: return path from parent[]
            for each open arc (u, v)
                if v not in visited
                    visited <- visited + {v};  parent[v] <- u
                    ENQUEUE(Q, v)
        return NO PATH

Why it is correct: the FIFO queue releases nodes in non-decreasing hop count, so
the first time a goal is dequeued no route with fewer hops can exist.

Time:  O(V + E)  each vertex is enqueued at most once and each adjacency list is
                 scanned once.
Space: O(V)      for the queue, visited set and parent map.
"""
from __future__ import annotations

import time
from collections import deque

from graph.graph_manager import Graph

from .common import SearchResult, as_goal_set, check_endpoints, finish, no_path


def bfs(graph: Graph, start, goals=None, *, mode: str = "time",
        accessible_only: bool = False, trace: bool = False, **_ignored) -> SearchResult:
    """
    goals: one node id or a collection (stop at the first one reached). With no
    goals the whole reachable part of the graph is explored.
    mode only affects how the cost of the found route is reported, not the search.
    """
    goals = as_goal_set(goals)
    check_endpoints(graph, start, goals)
    result = SearchResult("bfs", start=start)
    steps = result.steps
    begin = time.perf_counter()

    queue = deque([start])
    visited = {start}
    parent = {start: None}
    level = {start: 0}
    order = result.visit_order
    edges_explored, operations = 0, 1
    goal_reached = None
    if trace:
        steps.append({"op": "init", "node": start, "frontier": [[start, 0]]})

    while queue:
        u = queue.popleft()
        operations += 1
        order.append(u)
        if trace:
            steps.append({"op": "pop", "node": u, "g": level[u],
                          "frontier": [[n, level[n]] for n in queue]})
        if u in goals:
            goal_reached = u
            if trace:
                steps.append({"op": "goal", "node": u, "g": level[u]})
            break
        for arc in graph.adjacency[u]:
            edges_explored += 1
            if not graph.is_open(arc, accessible_only):
                if trace:
                    steps.append({"op": "blocked", "node": u, "to": arc.target, "edge": arc.edge_id})
                continue
            v = arc.target
            if v not in visited:
                visited.add(v)
                parent[v] = arc
                level[v] = level[u] + 1
                queue.append(v)
                operations += 1
                if trace:
                    steps.append({"op": "push", "node": u, "to": v, "edge": arc.edge_id,
                                  "g": level[v], "frontier": [[n, level[n]] for n in queue]})

    result.elapsed_ms = (time.perf_counter() - begin) * 1000.0
    result.nodes_visited = len(order)
    result.edges_explored = edges_explored
    result.operations = operations
    result.costs = level
    result.parents = parent
    if goal_reached is None:
        if goals:
            return no_path(result)
        result.message = f"Explored {len(order)} reachable node(s)."
        return result
    return finish(result, parent, start, goal_reached, mode)
