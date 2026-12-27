"""
graph_manager.py - the building graph used by every algorithm.

Representation: ADJACENCY LIST.

    adjacency = { node_id: [Arc, Arc, ...], ... }

One walkable connection in the floor plan is one *edge*. An undirected edge is
stored as two Arc objects (u -> v and v -> u) that share the same edge_id; a
directed edge (for example "exit -> assembly point") is stored as one Arc.

Storage is O(V + E): one list per vertex and at most two arcs per edge.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Set

# --------------------------------------------------------------------------
# Modelling assumptions (documented in the README, configurable here)
# --------------------------------------------------------------------------
SIM_INTERVAL_S = 5.0          # one simulation interval; every capacity is "occupants per interval"
REFERENCE_SPEED_MPS = 1.2     # walking speed used to turn a distance into a travel time
STAIR_SPEED_FACTOR = 0.5      # people are assumed to move at half speed on stairs
FLOOR_HEIGHT_M = 4.0          # vertical distance between two consecutive floors

NODE_TYPES = ("room", "corridor", "stair", "exit", "assembly")
COST_MODES = ("time", "distance", "safety")


class Node:
    """A vertex: a room, corridor, staircase landing, exit or assembly point."""

    __slots__ = ("id", "code", "name", "type", "floor_id", "level", "x", "y", "z",
                 "width", "height", "capacity", "accessible", "max_occupancy",
                 "blocked", "exposure")

    def __init__(self, id, name="", type="corridor", x=0.0, y=0.0, level=0, floor_id=None,
                 code=None, width=0.0, height=0.0, capacity=None, accessible=True,
                 max_occupancy=0):
        self.id = id
        self.code = code or str(id)
        self.name = name or str(id)
        self.type = type
        self.floor_id = floor_id
        self.level = level
        self.x = float(x)
        self.y = float(y)
        self.z = level * FLOOR_HEIGHT_M
        self.width = width
        self.height = height
        self.capacity = capacity          # only meaningful for exits
        self.accessible = accessible      # usable by a wheelchair user
        self.max_occupancy = max_occupancy
        self.blocked = False              # set by a scenario, never by the base building
        self.exposure = 0.0

    def clone(self) -> "Node":
        other = Node.__new__(Node)
        for slot in Node.__slots__:
            setattr(other, slot, getattr(self, slot))
        return other


class Arc:
    """A directed entry of the adjacency list."""

    __slots__ = ("edge_id", "source", "target", "distance", "travel_time", "capacity",
                 "accessible", "directed", "edge_type", "hazard", "exposure", "blocked")

    def __init__(self, edge_id, source, target, distance, travel_time, capacity,
                 accessible=True, directed=False, edge_type="corridor"):
        self.edge_id = edge_id
        self.source = source
        self.target = target
        self.distance = float(distance)
        self.travel_time = float(travel_time)
        self.capacity = capacity
        self.accessible = accessible
        self.directed = directed
        self.edge_type = edge_type
        self.hazard = None        # None, "risk_area", "smoke", "fire", "closed", "limited"
        self.exposure = 0.0       # 0 = clean air; used by the "safety" cost mode
        self.blocked = False

    def clone(self) -> "Arc":
        other = Arc.__new__(Arc)
        for slot in Arc.__slots__:
            setattr(other, slot, getattr(self, slot))
        return other


def cost_function(mode: str) -> Callable[[Arc], float]:
    """Edge-weight function w(u, v) used by Dijkstra and A*."""
    if mode == "distance":
        return lambda arc: arc.distance
    if mode == "safety":
        # travel time inflated by hazard exposure: a smoky corridor "costs" more
        return lambda arc: arc.travel_time * (1.0 + arc.exposure)
    if mode == "time":
        return lambda arc: arc.travel_time
    raise ValueError(f"Unknown cost mode '{mode}'. Use one of {COST_MODES}.")


def euclidean(a: Node, b: Node) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def manhattan(a: Node, b: Node) -> float:
    return abs(a.x - b.x) + abs(a.y - b.y) + abs(a.z - b.z)


METRICS = {"euclidean": euclidean, "manhattan": manhattan}


class Graph:
    def __init__(self):
        self.nodes: Dict[object, Node] = {}
        self.adjacency: Dict[object, List[Arc]] = {}
        self.edges: Dict[object, List[Arc]] = {}      # edge_id -> [forward] or [forward, backward]
        self._rate_cache: Dict[tuple, float] = {}

    # -- construction ------------------------------------------------------
    def add_node(self, node: Node) -> Node:
        if node.id in self.nodes:
            raise ValueError(f"Duplicate node id {node.id!r}")
        self.nodes[node.id] = node
        self.adjacency[node.id] = []
        return node

    def add_edge(self, edge_id, u, v, distance=None, travel_time=None, capacity=10,
                 accessible=True, directed=False, edge_type="corridor") -> None:
        if u not in self.nodes or v not in self.nodes:
            raise ValueError(f"Edge {edge_id!r} refers to a node that does not exist")
        if u == v:
            raise ValueError(f"Edge {edge_id!r} connects a node to itself")
        if edge_id in self.edges:
            raise ValueError(f"Duplicate edge id {edge_id!r}")
        if distance is None:
            distance = euclidean(self.nodes[u], self.nodes[v])
        if travel_time is None:
            travel_time = default_travel_time(distance, edge_type)
        if distance < 0 or travel_time < 0 or capacity < 0:
            raise ValueError(f"Edge {edge_id!r} has a negative weight or capacity")

        forward = Arc(edge_id, u, v, distance, travel_time, capacity, accessible, directed, edge_type)
        self.adjacency[u].append(forward)
        self.edges[edge_id] = [forward]
        if not directed:
            backward = Arc(edge_id, v, u, distance, travel_time, capacity, accessible, directed, edge_type)
            self.adjacency[v].append(backward)
            self.edges[edge_id].append(backward)
        self._rate_cache.clear()

    def copy(self) -> "Graph":
        """Deep copy in O(V + E). Hazards are applied to a copy, never to the original."""
        g = Graph()
        g.nodes = {nid: n.clone() for nid, n in self.nodes.items()}
        g.adjacency = {nid: [] for nid in self.nodes}
        for edge_id, arcs in self.edges.items():
            clones = [a.clone() for a in arcs]
            g.edges[edge_id] = clones
            for c in clones:
                g.adjacency[c.source].append(c)
        return g

    # -- queries -----------------------------------------------------------
    @property
    def vertex_count(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.edges)

    def is_open(self, arc: Arc, accessible_only: bool = False) -> bool:
        """Can this arc be walked right now?"""
        if arc.blocked or self.nodes[arc.target].blocked:
            return False
        if accessible_only and not (arc.accessible and self.nodes[arc.target].accessible):
            return False
        return True

    def neighbours(self, node_id, accessible_only: bool = False) -> Iterator[Arc]:
        for arc in self.adjacency[node_id]:
            if self.is_open(arc, accessible_only):
                yield arc

    def of_type(self, *types: str) -> List[Node]:
        return [n for n in self.nodes.values() if n.type in types]

    def open_exits(self) -> List[Node]:
        return [n for n in self.nodes.values() if n.type == "exit" and not n.blocked]

    def edge_is_blocked(self, edge_id) -> bool:
        return any(a.blocked or self.nodes[a.target].blocked for a in self.edges[edge_id])

    # -- A* support --------------------------------------------------------
    def heuristic_rate(self, mode: str, metric: str = "euclidean") -> float:
        """
        Smallest cost-per-metre over all open arcs:  r = min w(u,v) / d(u,v).

        Then h(n) = r * d(n, goal) can never overestimate. Every path n=v0..vk=goal
        satisfies  cost = sum w(vi,vi+1) >= r * sum d(vi,vi+1) >= r * d(n, goal)
        by the triangle inequality, in 3-D, so it also holds across floors and for
        edges whose length was typed in by hand. The same argument on one edge
        shows h is consistent. Computed once in O(E) and cached.
        """
        key = (mode, metric)
        if key not in self._rate_cache:
            cost, dist = cost_function(mode), METRICS[metric]
            rate = math.inf
            for arcs in self.edges.values():
                for arc in arcs:
                    if arc.blocked:
                        continue
                    straight = dist(self.nodes[arc.source], self.nodes[arc.target])
                    if straight > 0:
                        rate = min(rate, cost(arc) / straight)
            # tiny shrink protects admissibility from floating-point rounding
            self._rate_cache[key] = 0.0 if rate is math.inf else rate * (1 - 1e-12)
        return self._rate_cache[key]

    def invalidate_cache(self) -> None:
        self._rate_cache.clear()


def default_travel_time(distance: float, edge_type: str) -> float:
    """Travel time in seconds at the reference walking speed."""
    speed = REFERENCE_SPEED_MPS * (STAIR_SPEED_FACTOR if edge_type == "stair" else 1.0)
    return distance / speed


def nodes_that_reach(graph: Graph, goals: Iterable, accessible_only: bool = False) -> Set:
    """
    All nodes from which at least one goal can be reached.

    One BFS from the goals over reversed arcs: O(V + E), instead of one BFS per
    room which would be O(R * (V + E)).
    """
    reverse: Dict[object, List[object]] = {nid: [] for nid in graph.nodes}
    for arcs in graph.edges.values():
        for arc in arcs:
            if graph.is_open(arc, accessible_only):
                reverse[arc.target].append(arc.source)
    queue: List[object] = [g for g in goals if not graph.nodes[g].blocked]
    seen = set(queue)
    head = 0
    while head < len(queue):
        current = queue[head]
        head += 1
        for previous in reverse[current]:
            if previous not in seen:
                seen.add(previous)
                queue.append(previous)
    return seen
