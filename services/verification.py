"""
verification.py - independent correctness check with NetworkX.

NetworkX is used here and in the tests ONLY to confirm our own results. No route,
flow or time shown elsewhere in FireSafe comes from it.
"""
from __future__ import annotations

from typing import Dict, List

import networkx as nx

from algorithms import astar, bfs, dijkstra, edmonds_karp
from graph.graph_manager import Graph, cost_function


def to_networkx(graph: Graph, mode: str = "time", accessible_only: bool = False) -> nx.DiGraph:
    weight = cost_function(mode)
    g = nx.DiGraph()
    g.add_nodes_from(graph.nodes)
    for arcs in graph.edges.values():
        for arc in arcs:
            if graph.is_open(arc, accessible_only):
                g.add_edge(arc.source, arc.target, weight=weight(arc), capacity=arc.capacity)
    return g


def verify(graph: Graph, start, goal, *, mode: str = "time", accessible_only: bool = False) -> List[Dict]:
    """Compare the four algorithms with NetworkX on this exact graph."""
    g = to_networkx(graph, mode, accessible_only)
    reachable = nx.has_path(g, start, goal)
    hops = nx.shortest_path_length(g, start, goal) if reachable else None
    cost = nx.dijkstra_path_length(g, start, goal) if reachable else None

    def row(name, quantity, ours, reference):
        same = (ours is None) == (reference is None) and (ours is None or abs(ours - reference) < 1e-6)
        fmt = lambda v: "no route" if v is None else round(v, 3)
        return {"algorithm": name, "quantity": quantity, "firesafe": fmt(ours), "networkx": fmt(reference),
                "match": same}

    options = dict(mode=mode, accessible_only=accessible_only)
    b, d, a = (f(graph, start, goal, **options) for f in (bfs, dijkstra, astar))
    rows = [row("BFS", "Fewest hops", b.hops if b.found else None, hops),
            row("Dijkstra", "Minimum cost", d.cost if d.found else None, cost),
            row("A*", "Minimum cost", a.cost if a.found else None, cost)]

    rooms = [n.id for n in graph.of_type("room")] or [start]
    exits = [n.id for n in graph.open_exits() if n.id not in rooms]
    ours = edmonds_karp(graph, rooms, exits, accessible_only=accessible_only).max_flow
    for r in rooms:
        g.add_edge("S", r)                         # no capacity attribute = unlimited
    g.add_node("T")
    for e in exits:
        g.add_edge(e, "T", capacity=graph.nodes[e].capacity)
    rows.append(row("Edmonds-Karp", "Maximum flow", ours, nx.maximum_flow_value(g, "S", "T") if exits else 0))
    return rows
