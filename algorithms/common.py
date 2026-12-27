"""common.py - result object, path reconstruction and timing shared by the searches."""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from graph.graph_manager import Arc, Graph, cost_function


@dataclass
class SearchResult:
    algorithm: str
    found: bool = False
    message: str = ""
    start: object = None
    goal: object = None
    path: List = field(default_factory=list)          # node ids, start .. goal
    path_edges: List = field(default_factory=list)    # edge ids along the path
    hops: int = 0
    distance: float = 0.0        # metres
    travel_time: float = 0.0     # seconds at the reference walking speed
    cost: float = 0.0            # sum of the weights in the selected cost mode
    nodes_visited: int = 0       # nodes taken out of the queue / heap and expanded
    edges_explored: int = 0      # arcs inspected
    operations: int = 0          # queue or heap pushes + pops
    elapsed_ms: float = 0.0      # one run, time.perf_counter()
    visit_order: List = field(default_factory=list)
    steps: List[Dict] = field(default_factory=list)   # only filled when trace=True
    costs: Dict = field(default_factory=dict)         # final g-values of all reached nodes
    parents: Dict = field(default_factory=dict)       # node -> Arc used to reach it

    def to_dict(self, include_steps: bool = True) -> Dict:
        data = {k: getattr(self, k) for k in (
            "algorithm", "found", "message", "start", "goal", "path", "path_edges", "hops",
            "nodes_visited", "edges_explored", "operations", "visit_order")}
        data["distance"] = round(self.distance, 2)
        data["travel_time"] = round(self.travel_time, 2)
        data["cost"] = round(self.cost, 3)
        data["elapsed_ms"] = round(self.elapsed_ms, 5)
        if include_steps:
            data["steps"] = self.steps
        return data


def as_goal_set(goals) -> set:
    if goals is None:
        return set()
    if isinstance(goals, (set, frozenset, list, tuple)):
        return set(goals)
    return {goals}


def walk_back(parents: Dict[object, Optional[Arc]], start, goal) -> List[Arc]:
    """Follow parent arcs from the goal back to the start, then reverse. O(path length)."""
    arcs: List[Arc] = []
    current = goal
    while current != start:
        arc = parents[current]
        arcs.append(arc)
        current = arc.source
    arcs.reverse()
    return arcs


def finish(result: SearchResult, parents, start, goal, mode: str) -> SearchResult:
    """Fill the path fields of a successful search."""
    weight = cost_function(mode)
    arcs = walk_back(parents, start, goal)
    result.found = True
    result.goal = goal
    result.path = [start] + [a.target for a in arcs]
    result.path_edges = [a.edge_id for a in arcs]
    result.hops = len(arcs)
    result.distance = sum(a.distance for a in arcs)
    result.travel_time = sum(a.travel_time for a in arcs)
    result.cost = sum(weight(a) for a in arcs)
    result.message = f"Route found with {len(arcs)} connection(s)."
    return result


def no_path(result: SearchResult) -> SearchResult:
    result.found = False
    result.message = "No open route exists from this location to the selected destination."
    return result


def check_endpoints(graph: Graph, start, goals: Iterable) -> None:
    if start not in graph.nodes:
        raise ValueError("The starting location does not exist in this building graph.")
    for goal in goals:
        if goal not in graph.nodes:
            raise ValueError("The destination does not exist in this building graph.")


def measure(func, trials: int = 30, warmup: int = 2) -> Dict[str, float]:
    """
    Time func() with time.perf_counter() over several trials, in milliseconds.
    Warm-up runs are discarded so one-off interpreter costs do not distort the mean.
    """
    for _ in range(warmup):
        func()
    samples = []
    for _ in range(trials):
        begin = time.perf_counter()
        func()
        samples.append((time.perf_counter() - begin) * 1000.0)
    return {
        "trials": trials,
        "mean_ms": statistics.fmean(samples),
        "median_ms": statistics.median(samples),
        "min_ms": min(samples),
        "max_ms": max(samples),
        "stdev_ms": statistics.stdev(samples) if trials > 1 else 0.0,
    }
