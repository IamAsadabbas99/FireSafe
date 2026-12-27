"""
benchmark.py - measures the algorithms on growing graphs with time.perf_counter().

Nothing is estimated: each figure is the average of real runs on a generated,
building-like graph (graph_builder.synthetic_building) with a fixed seed.
"""
from __future__ import annotations

import tracemalloc
from typing import Dict, Iterable, List

from algorithms import astar, bfs, dijkstra, edmonds_karp
from algorithms.common import measure
from graph.graph_builder import synthetic_building

DEFAULT_SIZES = (20, 50, 100, 200, 500, 1000)
SIZE_LABELS = {20: "Small", 200: "Medium", 1000: "Large"}


def peak_memory(func) -> float:
    """Extra memory in KB allocated while func() runs, measured in its own untimed run."""
    tracemalloc.start()
    func()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return round(peak / 1024, 1)


def run_benchmark(sizes: Iterable[int] = DEFAULT_SIZES, trials: int = 20, seed: int = 7) -> List[Dict]:
    rows = []
    for size in sizes:
        graph, start, exits = synthetic_building(size, seed)
        goal = exits[0]
        graph.heuristic_rate("time")             # O(E) once per graph, shared by every A* run
        row = {"nodes": graph.vertex_count, "edges": graph.edge_count, "trials": trials,
               "label": SIZE_LABELS.get(size, "")}
        for name, search in (("bfs", bfs), ("dijkstra", dijkstra), ("astar", astar)):
            result = search(graph, start, goal)
            timing = measure(lambda: search(graph, start, goal), trials)
            row[name] = {"mean_ms": timing["mean_ms"], "min_ms": timing["min_ms"], "stdev_ms": timing["stdev_ms"],
                         "nodes_visited": result.nodes_visited, "edges_explored": result.edges_explored,
                         "operations": result.operations, "peak_kb": peak_memory(lambda: search(graph, start, goal)),
                         "cost": round(result.cost, 2), "hops": result.hops}
        # Worst case: no destination, so every reachable node is expanded. This is what the
        # O(V + E) and O((V + E) log V) bounds describe; the runs above stop at the exit.
        for name, search in (("bfs", bfs), ("dijkstra", dijkstra)):
            full = measure(lambda: search(graph, start), max(trials, 2000 // size), warmup=5)
            row[name]["full_mean_ms"] = full["mean_ms"]
            row[name]["full_median_ms"] = full["median_ms"]
        flow = edmonds_karp(graph, [start], exits)
        timing = measure(lambda: edmonds_karp(graph, [start], exits), max(3, trials // 4), warmup=1)
        row["edmonds_karp"] = {"mean_ms": timing["mean_ms"], "min_ms": timing["min_ms"],
                               "stdev_ms": timing["stdev_ms"], "nodes_visited": flow.nodes_visited,
                               "edges_explored": flow.edges_explored,
                               "peak_kb": peak_memory(lambda: edmonds_karp(graph, [start], exits)), "augmentations": flow.augmentations,
                               "max_flow": flow.max_flow}
        rows.append(row)
    return rows
