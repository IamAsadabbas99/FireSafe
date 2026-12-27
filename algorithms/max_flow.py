"""
max_flow.py - Edmonds-Karp maximum flow: how many occupants per interval can the
network carry from the rooms to the exits?

    EDMONDS-KARP(G, S, T)
        flow <- 0;  residual capacity r(u,v) <- c(u,v) for every arc
        while BFS finds a shortest path P from S to T with r > 0 on every arc
            b <- min r(u,v) over P                    # bottleneck of this path
            for each arc (u,v) on P
                r(u,v) <- r(u,v) - b                  # use forward capacity
                r(v,u) <- r(v,u) + b                  # allow it to be undone later
            flow <- flow + b
        return flow

Network: a super-source S feeds every starting node, every exit drains into a
super-sink T through an arc whose capacity is the exit's own capacity.

Bottlenecks: when no augmenting path is left, the nodes still reachable from S in
the residual graph form one side of a MINIMUM CUT. The arcs crossing it are the
connections that limit the evacuation (max-flow min-cut theorem).

Time:  O(V E^2)  each BFS is O(E) and there are O(V E) augmentations.
Space: O(V + E)  for the residual network.

This is a steady-state throughput, NOT an evacuation time.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from graph.graph_manager import Graph

SOURCE, SINK = "__S__", "__T__"


@dataclass
class FlowResult:
    max_flow: int = 0
    edge_flows: Dict = field(default_factory=dict)   # edge_id -> flow, capacity, direction, utilization
    exit_flows: Dict = field(default_factory=dict)   # exit node id -> flow, capacity, utilization
    bottleneck_edges: List = field(default_factory=list)
    bottleneck_exits: List = field(default_factory=list)
    cut_capacity: int = 0
    augmentations: int = 0
    bfs_runs: int = 0
    nodes_visited: int = 0
    edges_explored: int = 0
    elapsed_ms: float = 0.0
    steps: List[Dict] = field(default_factory=list)
    message: str = ""

    def to_dict(self, include_steps: bool = True) -> Dict:
        data = {k: getattr(self, k) for k in (
            "max_flow", "edge_flows", "exit_flows", "bottleneck_edges", "bottleneck_exits",
            "cut_capacity", "augmentations", "bfs_runs", "nodes_visited", "edges_explored", "message")}
        data["algorithm"] = "edmonds_karp"
        data["elapsed_ms"] = round(self.elapsed_ms, 5)
        if include_steps:
            data["steps"] = self.steps
        return data


class ResidualNetwork:
    """
    Arcs are kept in flat lists; arc i and its partner i ^ 1 are each other's
    reverse, so "update the reverse capacity" is a single index operation.
    """

    def __init__(self):
        self.head: List[object] = []        # target node of arc i
        self.residual: List[float] = []     # remaining capacity of arc i
        self.label: List[Optional[tuple]] = []
        self.out: Dict[object, List[int]] = {}

    def add_pair(self, u, v, cap_uv, cap_vu=0, label=None) -> int:
        self.out.setdefault(u, [])
        self.out.setdefault(v, [])
        index = len(self.head)
        self.head += [v, u]
        self.residual += [cap_uv, cap_vu]
        self.label += [label, label]
        self.out[u].append(index)
        self.out[v].append(index + 1)
        return index


def edmonds_karp(graph: Graph, sources, sinks, *, accessible_only: bool = False,
                 trace: bool = False) -> FlowResult:
    sources, sinks = list(dict.fromkeys(sources)), set(sinks)
    for n in list(sources) + list(sinks):
        if n not in graph.nodes:
            raise ValueError("The flow network refers to a node that does not exist.")
    if sinks & set(sources):
        raise ValueError("A location cannot be both a source and a destination.")

    result = FlowResult()
    begin = time.perf_counter()

    # ---- build the residual network, O(V + E) ------------------------------
    infinity = 1 + sum(a.capacity for arcs in graph.edges.values() for a in arcs) \
        + sum((graph.nodes[t].capacity or 0) for t in sinks)
    net = ResidualNetwork()
    net.out = {SOURCE: [], SINK: []}
    edge_arc: Dict[object, tuple] = {}
    for edge_id, arcs in graph.edges.items():
        forward = arcs[0]
        cap_f = forward.capacity if graph.is_open(forward, accessible_only) else 0
        cap_b = 0
        if len(arcs) == 2 and graph.is_open(arcs[1], accessible_only):
            cap_b = arcs[1].capacity
        if cap_f or cap_b:
            # an undirected corridor is one pair with capacity in both directions
            index = net.add_pair(forward.source, forward.target, cap_f, cap_b, ("edge", edge_id))
            edge_arc[edge_id] = (index, forward.source, forward.target, cap_f, cap_b)
    for s in sources:
        net.add_pair(SOURCE, s, infinity, 0, ("source", s))
    exit_arc: Dict[object, tuple] = {}
    for t in sinks:
        if graph.nodes[t].blocked:
            continue
        cap = graph.nodes[t].capacity
        cap = infinity if cap is None else cap
        exit_arc[t] = (net.add_pair(t, SINK, cap, 0, ("exit", t)), cap)

    head, residual, out = net.head, net.residual, net.out

    # ---- augment along shortest paths until none is left --------------------
    while True:
        result.bfs_runs += 1
        via = {SOURCE: -1}
        queue = deque([SOURCE])
        while queue and SINK not in via:
            u = queue.popleft()
            result.nodes_visited += 1
            for i in out[u]:
                result.edges_explored += 1
                v = head[i]
                if residual[i] > 0 and v not in via:
                    via[v] = i
                    queue.append(v)
        if SINK not in via:
            break
        # bottleneck of this path
        path, v = [], SINK
        while v != SOURCE:
            path.append(via[v])
            v = head[via[v] ^ 1]
        path.reverse()
        bottleneck = min(residual[i] for i in path)
        for i in path:
            residual[i] -= bottleneck
            residual[i ^ 1] += bottleneck
        result.max_flow += bottleneck
        result.augmentations += 1
        if trace:
            nodes = [head[i] for i in path if head[i] != SINK]
            result.steps.append({
                "op": "augment", "path": nodes,
                "edges": [net.label[i][1] for i in path if net.label[i][0] == "edge"],
                "bottleneck": bottleneck, "total": result.max_flow,
                "limit": [list(net.label[i]) for i in path if residual[i] == 0],
            })

    # `via` now holds every node reachable from S in the final residual graph
    s_side = set(via)
    for edge_id, (index, u, v, cap_f, cap_b) in edge_arc.items():
        net_flow = cap_f - residual[index]          # > 0 means u -> v, < 0 means v -> u
        a, b, capacity = (u, v, cap_f) if net_flow >= 0 else (v, u, cap_b)
        flow = abs(net_flow)
        result.edge_flows[edge_id] = {
            "from": a, "to": b, "flow": flow, "capacity": capacity or max(cap_f, cap_b),
            "utilization": round(flow / capacity, 4) if capacity else 0.0}
        crosses = (u in s_side and v not in s_side and cap_f > 0) or \
                  (v in s_side and u not in s_side and cap_b > 0)
        if crosses:
            result.bottleneck_edges.append(edge_id)
            result.cut_capacity += cap_f if u in s_side else cap_b
    for t, (index, cap) in exit_arc.items():
        flow = residual[index ^ 1]
        result.exit_flows[t] = {"flow": flow, "capacity": cap,
                                "utilization": round(flow / cap, 4) if cap else 0.0}
        if t in s_side:
            result.bottleneck_exits.append(t)
            result.cut_capacity += cap

    result.elapsed_ms = (time.perf_counter() - begin) * 1000.0
    if result.max_flow == 0:
        result.message = "No flow is possible: no open route connects the starting locations to an exit."
    else:
        result.message = (f"Up to {result.max_flow} occupants per interval, found with "
                          f"{result.augmentations} augmenting path(s).")
    return result
