"""
occupant_simulator.py - discrete-time simulation of many occupants evacuating.

Time advances in fixed intervals (5 s by default). In every interval:

    1. activate hazards whose time has come and re-plan affected routes
    2. take the occupants that are ready to move, in order of arrival (FIFO)
    3. look at the next connection on their route and check that it is open
    4. let them enter only if capacity is left in this interval, else they queue
    5. count people through each exit, limited by the exit's capacity
    6. record progress, queues and exit usage

Simplifications (this is an academic model, not a validated pedestrian model):
    * walking speeds and delays are configurable assumptions
    * crowd density does not change walking speed, only capacity causes waiting
    * a connection's capacity is shared by both directions
    * people know the plan and follow it
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from algorithms import SEARCH_ALGORITHMS
from algorithms.common import walk_back
from algorithms.heap import MinHeap
from graph.graph_manager import REFERENCE_SPEED_MPS, SIM_INTERVAL_S, Arc, Graph

from .hazard_manager import Hazard, apply_hazards

PROFILES = {
    "standard": {"label": "Standard walking speed", "speed": 1.2, "delay": 30, "accessible": False},
    "reduced": {"label": "Reduced walking speed", "speed": 0.7, "delay": 45, "accessible": False},
    "wheelchair": {"label": "Wheelchair user (step-free route)", "speed": 0.8, "delay": 45, "accessible": True},
    "assisted": {"label": "Assistance required", "speed": 0.6, "delay": 90, "accessible": False},
}
STRATEGIES = {
    "balanced": "Spread people over exits, taking queues into account",
    "shortest": "Everybody takes their own cheapest route",
}
MAX_OCCUPANTS = 1000


@dataclass
class Group:
    """`count` occupants with the same profile who start in the same place."""
    node_id: object
    profile: str = "standard"
    count: int = 1
    speed: Optional[float] = None
    delay: Optional[float] = None


@dataclass
class Occupant:
    id: int
    profile: str
    start: object
    speed: float
    accessible: bool
    node: object                       # where they are, or the node they are walking to
    ready_at: float                    # when they can take their next decision
    state: str = "preparing"           # preparing, moving, waiting, trapped, evacuated
    waiting_since: float = 0.0
    waited: float = 0.0
    route: List[Arc] = field(default_factory=list)
    route_index: int = 0
    current: Optional[Arc] = None      # connection being walked
    entered_at: float = 0.0
    segments: List[List] = field(default_factory=list)   # [t0, t1, from, to, fraction0, fraction1]
    evacuated_at: Optional[float] = None
    exit_id: object = None


class OccupantSimulator:
    def __init__(self, base: Graph, hazards: Iterable[Hazard], groups: Iterable[Group], *,
                 algorithm: str = "dijkstra", strategy: str = "balanced",
                 interval: float = SIM_INTERVAL_S, max_time: float = 3600.0,
                 delay_spread: float = 20.0, seed: int = 42):
        if algorithm not in SEARCH_ALGORITHMS:
            raise ValueError(f"Unknown algorithm '{algorithm}'.")
        if strategy not in STRATEGIES:
            raise ValueError(f"Unknown exit strategy '{strategy}'.")
        if interval <= 0 or max_time <= 0:
            raise ValueError("The interval and time limit must be positive.")
        self.base = base
        self.hazards = [h for h in hazards if h.is_active]
        self.algorithm = algorithm
        self.strategy = strategy
        self.interval = interval
        self.max_time = max_time
        self.time = 0.0
        self.replans = 0
        self.history: List[Dict] = []
        self.events: List[Dict] = []
        self.exit_usage: Dict[object, int] = {e.id: 0 for e in base.of_type("exit")}
        self.edge_stats: Dict[object, Dict] = {}
        self._route_cache: Dict[tuple, Dict] = {}

        rng = random.Random(seed)            # fixed seed: the same input gives the same run
        self.occupants: List[Occupant] = []
        for group in groups:
            if group.profile not in PROFILES:
                raise ValueError(f"Unknown occupant profile '{group.profile}'.")
            if group.node_id not in base.nodes:
                raise ValueError("Occupants were placed in a location that does not exist.")
            if group.count < 0:
                raise ValueError("Occupant counts cannot be negative.")
            profile = PROFILES[group.profile]
            speed = profile["speed"] if group.speed is None else group.speed
            delay = profile["delay"] if group.delay is None else group.delay
            if speed <= 0 or delay < 0:
                raise ValueError("Walking speed must be positive and the delay cannot be negative.")
            for _ in range(group.count):
                self.occupants.append(Occupant(
                    len(self.occupants), group.profile, group.node_id, speed, profile["accessible"],
                    group.node_id, delay + rng.uniform(0, delay_spread)))
        if len(self.occupants) > MAX_OCCUPANTS:
            raise ValueError(f"The simulation is limited to {MAX_OCCUPANTS} occupants.")

        self._pending_activations = sorted({h.activation_time for h in self.hazards if h.activation_time > 0})
        self.effect = apply_hazards(base, self.hazards, at_time=0.0)
        self.graph = self.effect.graph
        self._plan_all()

    # -- route planning ----------------------------------------------------
    def _routes_from(self, node, accessible: bool) -> Dict[object, tuple]:
        """exit_id -> (cost, arcs) for every exit reachable from node. Cached per graph state."""
        key = (node, accessible)
        if key in self._route_cache:
            return self._route_cache[key]
        search = SEARCH_ALGORITHMS[self.algorithm]
        weight = lambda a: a.travel_time * (1.0 + a.exposure)
        routes = {}
        exits = self.graph.open_exits()
        if self.algorithm == "astar":
            for e in exits:
                found = search(self.graph, node, e.id, mode="safety", accessible_only=accessible)
                if found.found:
                    arcs = walk_back(found.parents, node, e.id)
                    routes[e.id] = (sum(map(weight, arcs)), arcs)
        else:
            tree = search(self.graph, node, None, mode="safety", accessible_only=accessible)
            for e in exits:
                if e.id in tree.parents:
                    arcs = walk_back(tree.parents, node, e.id)
                    routes[e.id] = (sum(map(weight, arcs)), arcs)
        self._route_cache[key] = routes
        return routes

    def _plan_all(self) -> None:
        """
        Give every remaining occupant a route. With the balanced strategy people are
        assigned one by one, nearest first, to the exit with the smallest
        walking cost + expected queue at the busiest point of the route.
        """
        load: Dict[object, int] = {}
        active = [o for o in self.occupants if o.state != "evacuated"]
        choices = {o.id: self._routes_from(o.node, o.accessible) for o in active}

        def base_cost(o):
            routes = choices[o.id]
            return (min(c for c, _ in routes.values()) if routes else float("inf"), o.id)

        for o in sorted(active, key=base_cost):
            routes = choices[o.id]
            if not routes:
                o.route, o.route_index, o.exit_id = [], 0, None
                if o.state != "moving":
                    o.state = "trapped"
                continue
            if o.state == "trapped":
                o.state = "waiting"
                o.ready_at = max(o.ready_at, self.time)
                o.waiting_since = self.time

            def score(item):
                exit_id, (cost, arcs) = item
                if self.strategy == "shortest":
                    return (cost, str(exit_id))
                queue = load.get(("exit", exit_id), 0) / (self.graph.nodes[exit_id].capacity or 1)
                for a in arcs:
                    queue = max(queue, load.get(a.edge_id, 0) / a.capacity)
                return (cost + queue * self.interval, str(exit_id))

            exit_id, (_, arcs) = min(routes.items(), key=score)
            for a in arcs:
                load[a.edge_id] = load.get(a.edge_id, 0) + 1
            load[("exit", exit_id)] = load.get(("exit", exit_id), 0) + 1
            o.route, o.route_index, o.exit_id = arcs, 0, exit_id

    def _activate_hazards(self) -> None:
        due = [t for t in self._pending_activations if t <= self.time]
        if not due:
            return
        self._pending_activations = [t for t in self._pending_activations if t > self.time]
        before = set(self.effect.blocked_edges) | set(self.effect.blocked_nodes)
        self.effect = apply_hazards(self.base, self.hazards, at_time=self.time)
        self.graph = self.effect.graph
        self._route_cache.clear()
        self.replans += 1
        newly = (set(self.effect.blocked_edges) | set(self.effect.blocked_nodes)) - before
        self.events.append({"time": self.time, "type": "hazard", "blocked": len(newly),
                            "blocked_nodes": sorted(self.effect.blocked_nodes),
                            "blocked_edges": sorted(self.effect.blocked_edges),
                            "slowed_edges": sorted(self.effect.slowed_edges)})
        # people walking on a connection that has just closed turn back
        for o in self.occupants:
            if o.state == "moving" and o.current is not None:
                arc = next(a for a in self.graph.edges[o.current.edge_id] if a.source == o.current.source)
                if not self.graph.is_open(arc):
                    done = (self.time - o.entered_at) / (o.ready_at - o.entered_at)
                    o.segments[-1][1] = self.time
                    o.segments[-1][5] = round(done, 3)
                    back = self.time + (self.time - o.entered_at)
                    o.segments.append([self.time, back, o.current.source, o.current.target, round(done, 3), 0])
                    o.node, o.ready_at, o.entered_at = o.current.source, back, self.time
                    o.current = None
        self._plan_all()

    # -- one interval ------------------------------------------------------
    def step(self) -> Dict:
        self._activate_hazards()
        end = self.time + self.interval
        used: Dict[object, int] = {}
        used_exit: Dict[object, int] = {}

        ready = MinHeap()
        for o in self.occupants:
            if o.state in ("preparing", "moving", "waiting") and o.ready_at < end:
                since = o.waiting_since if o.state == "waiting" else o.ready_at
                ready.push((o.ready_at, since, o.id))

        while ready:
            now, since, oid = ready.pop()
            o = self.occupants[oid]
            o.current = None
            if o.state != "waiting":
                o.waiting_since = now

            if o.exit_id is not None and o.node == o.exit_id:
                capacity = self.graph.nodes[o.node].capacity or 1
                if used_exit.get(o.node, 0) < capacity:
                    used_exit[o.node] = used_exit.get(o.node, 0) + 1
                    o.waited += now - o.waiting_since
                    o.state, o.evacuated_at = "evacuated", now
                    self.exit_usage[o.node] += 1
                else:
                    self._wait(o, end)
                continue
            if o.route_index >= len(o.route):       # no route left (cut off while walking)
                o.state = "trapped"
                continue

            arc = o.route[o.route_index]
            stats = self.edge_stats.setdefault(arc.edge_id, {"passed": 0, "max_queue": 0, "queued_s": 0.0})
            if used.get(arc.edge_id, 0) >= arc.capacity:
                self._wait(o, end)
                continue
            used[arc.edge_id] = used.get(arc.edge_id, 0) + 1
            stats["passed"] += 1
            o.waited += now - o.waiting_since
            arrival = now + arc.travel_time * REFERENCE_SPEED_MPS / o.speed
            o.segments.append([round(now, 2), round(arrival, 2), arc.source, arc.target, 0, 1])
            o.state, o.current, o.entered_at = "moving", arc, now
            o.node, o.ready_at = arc.target, arrival
            o.route_index += 1
            if arrival < end:
                ready.push((arrival, arrival, o.id))

        self.time = end
        return self._record(used)

    @staticmethod
    def _wait(o: Occupant, until: float) -> None:
        if o.state != "waiting":
            o.state = "waiting"
        o.ready_at = until

    def _record(self, used: Dict) -> Dict:
        counts = {s: 0 for s in ("preparing", "moving", "waiting", "trapped", "evacuated")}
        queues: Dict[object, int] = {}
        for o in self.occupants:
            counts[o.state] += 1
            if o.state == "waiting":
                queues[o.node] = queues.get(o.node, 0) + 1
                if o.route_index < len(o.route):
                    stats = self.edge_stats.setdefault(
                        o.route[o.route_index].edge_id, {"passed": 0, "max_queue": 0, "queued_s": 0.0})
                    stats["now"] = stats.get("now", 0) + 1
                    stats["queued_s"] += self.interval
        for stats in self.edge_stats.values():
            stats["max_queue"] = max(stats["max_queue"], stats.pop("now", 0))
        frame = {"time": self.time, **counts,
                 "remaining": len(self.occupants) - counts["evacuated"],
                 "exits": dict(self.exit_usage), "queues": queues, "load": used}
        self.history.append(frame)
        return frame

    # -- full run ----------------------------------------------------------
    def finished(self) -> bool:
        return not any(o.state in ("preparing", "moving", "waiting") for o in self.occupants)

    def run(self) -> Dict:
        while not self.finished() and self.time < self.max_time:
            self.step()
        return self.result()

    def result(self) -> Dict:
        done = [o for o in self.occupants if o.state == "evacuated"]
        trapped = [o for o in self.occupants if o.state == "trapped"]
        total = len(self.occupants)
        times = sorted(o.evacuated_at for o in done)
        if total == 0:
            status = "empty"
        elif len(done) == total:
            status = "complete"
        elif self.finished():
            status = "incomplete"
        else:
            status = "time_limit"
        congestion = sorted(
            ({"edge_id": e, "name": self._edge_name(e), **s} for e, s in self.edge_stats.items() if s["max_queue"]),
            key=lambda c: (-c["max_queue"], -c["queued_s"]))
        stranded: Dict[tuple, int] = {}
        for o in trapped:
            stranded[(o.node, o.accessible)] = stranded.get((o.node, o.accessible), 0) + 1
        return {
            "status": status, "interval": self.interval, "algorithm": self.algorithm, "strategy": self.strategy,
            "total": total, "evacuated": len(done), "remaining": total - len(done),
            "completion_time": round(times[-1], 1) if times else None,
            "average_time": round(sum(times) / len(times), 1) if times else None,
            "median_time": round(times[len(times) // 2], 1) if times else None,
            "average_wait": round(sum(o.waited for o in done) / len(done), 1) if done else None,
            "peak_waiting": max((f["waiting"] for f in self.history), default=0),
            "exit_usage": [{"node_id": e, "name": self.base.nodes[e].name, "count": c}
                           for e, c in self.exit_usage.items()],
            "congestion": congestion[:10], "replans": self.replans, "events": self.events,
            "stranded": [{"node_id": n, "name": self.base.nodes[n].name, "count": c,
                          "reason": "No step-free route to an exit" if acc else "No open route to an exit"}
                         for (n, acc), c in stranded.items()],
            "history": self.history,
            "tracks": [{"id": o.id, "profile": o.profile, "start": o.start, "segments": o.segments,
                        "out": round(o.evacuated_at, 2) if o.evacuated_at is not None else None,
                        "state": o.state} for o in self.occupants],
        }

    def _edge_name(self, edge_id) -> str:
        arc = self.base.edges[edge_id][0]
        return f"{self.base.nodes[arc.source].name} \u2013 {self.base.nodes[arc.target].name}"
