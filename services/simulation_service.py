"""simulation_service.py - runs a full scenario study and stores it as one result."""
from __future__ import annotations

import json
import time

from database.models import EmergencyScenario, SimulationResult, db, log_activity
from graph.graph_manager import REFERENCE_SPEED_MPS
from services.analysis import (ALGORITHM_NAMES, hazard_dict, record_execution, scenario_graphs, scenario_hazards,
                               timed_flow, timed_search)
from simulation.capacity_analyzer import analyse_capacity, flow_by_floor
from simulation.exit_selector import evaluate_exits
from simulation.occupant_simulator import PROFILES, Group, OccupantSimulator


def run_simulation(user, scenario: EmergencyScenario, *, algorithm="dijkstra", strategy="balanced",
                   focus_id=None, max_time=1800.0, delay_spread=20.0) -> SimulationResult:
    """
    1. simulate all occupants
    2. rank the exits for one room (`focus`), run the three searches on the same query
    3. analyse the network capacity
    Everything is stored together, so the results page and the PDF show what was
    really calculated at that moment, even if the building is edited later.
    """
    if not scenario.occupants:
        raise ValueError("This scenario has no occupants yet. Add some before running the simulation.")
    base, effect = scenario_graphs(scenario)
    if not base.of_type("exit"):
        raise ValueError("This building has no emergency exit yet. Add one in the floor-plan editor.")
    groups = [Group(o.node_id, o.profile, o.count, o.walking_speed, o.pre_movement_delay) for o in scenario.occupants]

    begin = time.perf_counter()
    simulator = OccupantSimulator(base, scenario_hazards(scenario), groups, algorithm=algorithm, strategy=strategy,
                                  max_time=max_time, delay_spread=delay_spread)
    outcome = simulator.run()
    compute_ms = (time.perf_counter() - begin) * 1000

    totals: dict = {}
    for o in scenario.occupants:
        totals[o.node_id] = totals.get(o.node_id, 0) + o.count
    if focus_id is None:
        # default: the fullest room on the scenario's floor, otherwise the fullest room overall
        on_floor = [n for n in totals if base.nodes[n].floor_id == scenario.floor_id]
        focus_id = max(on_floor or totals, key=lambda n: (totals[n], -n))
    graph = effect.graph
    exits = evaluate_exits(graph, focus_id, group_size=max(1, totals.get(focus_id, 1)), algorithm=algorithm)
    comparison = []
    goal = exits["recommended"]["exit_id"] if exits["found"] else graph.of_type("exit")[0].id
    for name in ("bfs", "dijkstra", "astar"):
        found, timing = timed_search(graph, name, focus_id, [goal], mode="safety")
        record_execution(user, scenario.building, scenario, graph, name, timing,
                         start_name=graph.nodes[focus_id].name, goal_name=graph.nodes[goal].name, found=found.found,
                         nodes_visited=found.nodes_visited, edges_explored=found.edges_explored,
                         path_length=found.distance, path_cost=found.cost)
        comparison.append({
            "algorithm": name, "name": ALGORITHM_NAMES[name], "found": found.found, "mean_ms": timing["mean_ms"],
            "trials": timing["trials"], "nodes_visited": found.nodes_visited, "edges_explored": found.edges_explored,
            "hops": found.hops, "distance": round(found.distance, 1), "cost": round(found.cost, 2),
            "path": found.path, "path_names": [graph.nodes[n].name for n in found.path]})
    capacity = analyse_capacity(graph, base, occupants=outcome["total"])
    flow, flow_timing = timed_flow(graph, [n.id for n in graph.of_type("room")],
                                   [n.id for n in graph.open_exits()])
    record_execution(user, scenario.building, scenario, graph, "edmonds_karp", flow_timing, start_name="All rooms",
                     goal_name="All open exits", found=flow.max_flow > 0, nodes_visited=flow.nodes_visited,
                     edges_explored=flow.edges_explored, path_cost=flow.max_flow)
    for option in exits["options"]:
        if option["reachable"]:
            option["path_names"] = [graph.nodes[n].name for n in option["path"]]

    layout = scenario.building.layout()
    outcome.update({
        "layout": layout,
        "effect": effect.summary(),
        "initial_effect": scenario_graphs(scenario, at_time=0.0)[1].summary(),
        "hazards": [hazard_dict(h) for h in scenario.hazards],
        "scenario": {"name": scenario.name, "type_label": scenario.type_label, "description": scenario.description},
        "groups": [o.to_dict() for o in scenario.occupants],
        "assumptions": {"interval_s": simulator.interval, "reference_speed": REFERENCE_SPEED_MPS,
                        "delay_spread": delay_spread, "profiles": PROFILES},
        "graph": {"vertices": graph.vertex_count, "edges": graph.edge_count,
                  "adjacency_sample": [
                      {"node": graph.nodes[n].name,
                       "arcs": [{"to": graph.nodes[a.target].name, "time": round(a.travel_time, 1),
                                 "capacity": a.capacity, "open": graph.is_open(a)} for a in graph.adjacency[n]]}
                      for n in list(dict.fromkeys(
                          (exits["recommended"]["path"] if exits["found"] else [focus_id])))[:6]]},
        "exits": exits, "comparison": comparison,
        "capacity": {**{k: v for k, v in capacity.items() if k not in ("flow", "edges")},
                     "edges": capacity["edges"][:12], "mean_ms": flow_timing["mean_ms"],
                     "augmentations": flow.augmentations, "by_floor": flow_by_floor(graph)},
        "compute_ms": round(compute_ms, 2),
    })
    row = SimulationResult(
        scenario_id=scenario.id, user_id=user.id if user else None, algorithm=algorithm, strategy=strategy,
        status=outcome["status"], total_occupants=outcome["total"], evacuated=outcome["evacuated"],
        remaining=outcome["remaining"], completion_time=outcome["completion_time"],
        average_time=outcome["average_time"], max_flow=capacity["max_flow"], compute_ms=compute_ms,
        result_json=json.dumps(outcome, separators=(",", ":")))
    db.session.add(row)
    log_activity(user, "simulation", f"Simulated '{scenario.name}': {outcome['evacuated']} of {outcome['total']} evacuated")
    db.session.flush()
    return row
