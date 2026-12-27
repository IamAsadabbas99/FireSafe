"""algorithms.py - Algorithm Laboratory, comparison, capacity, complexity and benchmark."""
from __future__ import annotations

from flask import Blueprint, g, render_template

from algorithms import bfs, dijkstra
from algorithms.astar import HEURISTICS
from algorithms.common import SearchResult, walk_back
from algorithms.descriptions import ALGORITHM_INFO
from database.models import Floor, db, log_activity
from graph.graph_manager import COST_MODES
from services.analysis import (ALGORITHM_NAMES, record_execution, scenario_graphs, timed_flow, timed_search)
from services.benchmark import DEFAULT_SIZES, run_benchmark
from services.verification import verify
from simulation.capacity_analyzer import analyse_capacity, flow_by_floor

from .helpers import ApiError, body, choice, get_node, get_or_404, get_scenario, login_required, number, ok

bp = Blueprint("algorithms", __name__)


@bp.get("/lab")
@login_required
def lab():
    return render_template("algorithm_lab.html", info=ALGORITHM_INFO)


@bp.get("/comparison")
@login_required
def comparison():
    return render_template("comparison.html")


@bp.get("/capacity")
@login_required
def capacity():
    return render_template("capacity.html")


@bp.get("/complexity")
@login_required
def complexity():
    return render_template("complexity.html", info=ALGORITHM_INFO)


def read_search(data):
    """Scenario graph, start, destination set and options shared by run / compare / verify."""
    scenario = get_scenario(data)
    start = get_node(data, "start_id", "Starting location", scenario.building,
                     ("room", "corridor", "stair", "exit"))
    base, effect = scenario_graphs(scenario)
    if data.get("goal_id") in (None, "", "nearest"):
        goals = [n.id for n in effect.graph.of_type("exit") if n.id != start.id]
        goal_name = "Nearest exit"
        if not goals:
            raise ApiError("This building has no emergency exit. Add one in the floor-plan editor.")
    else:
        goal = get_node(data, "goal_id", "Destination", scenario.building, ("exit", "assembly"))
        if goal.id == start.id:
            raise ApiError("The starting location and the destination must be different.")
        goals, goal_name = [goal.id], goal.name
    options = {"mode": choice(data, "mode", "Cost mode", COST_MODES, "time"),
               "heuristic": choice(data, "heuristic", "Heuristic", HEURISTICS, "euclidean"),
               "accessible_only": bool(data.get("accessible_only"))}
    return scenario, base, effect, start, goals, goal_name, options


def search_row(result: SearchResult, timing: dict, graph) -> dict:
    row = result.to_dict(include_steps=False)
    row.update(name=ALGORITHM_NAMES[result.algorithm], timing=timing,
               goal_name=graph.nodes[result.goal].name if result.found else None,
               efficiency=round(100 * len(result.path) / result.nodes_visited, 1) if result.found else None)
    return row


@bp.post("/api/algorithms/run")
@login_required
def run():
    data = body()
    algorithm = choice(data, "algorithm", "Algorithm", ALGORITHM_NAMES)
    if algorithm == "edmonds_karp":
        return run_flow(data)
    scenario, _, effect, start, goals, goal_name, options = read_search(data)
    result, timing = timed_search(effect.graph, algorithm, start.id, goals, trace=True, **options)
    record_execution(g.user, scenario.building, scenario, effect.graph, algorithm, timing, start_name=start.name,
                     goal_name=goal_name, found=result.found, nodes_visited=result.nodes_visited,
                     edges_explored=result.edges_explored, path_length=result.distance, path_cost=result.cost)
    db.session.commit()
    return ok(result={**search_row(result, timing, effect.graph), "steps": result.steps},
              graph={"vertices": effect.graph.vertex_count, "edges": effect.graph.edge_count},
              heuristic_admissible=HEURISTICS[options["heuristic"]]["admissible"],
              heuristic_rate=round(effect.graph.heuristic_rate(options["mode"]), 4))


def run_flow(data):
    scenario = get_scenario(data)
    _, effect = scenario_graphs(scenario)
    graph = effect.graph
    if data.get("start_id") in (None, "", "all"):
        sources, start_name = [n.id for n in graph.of_type("room")], "All rooms"
        if not sources:
            raise ApiError("This building has no rooms yet.")
    else:
        node = get_node(data, "start_id", "Starting location", scenario.building, ("room", "corridor", "stair"))
        sources, start_name = [node.id], node.name
    if data.get("goal_id") in (None, "", "nearest"):
        sinks, goal_name = [n.id for n in graph.open_exits()], "All open exits"
    else:
        node = get_node(data, "goal_id", "Destination", scenario.building, ("exit",))
        sinks, goal_name = [node.id], node.name
    result, timing = timed_flow(graph, sources, sinks, accessible_only=bool(data.get("accessible_only")), trace=True)
    record_execution(g.user, scenario.building, scenario, graph, "edmonds_karp", timing, start_name=start_name,
                     goal_name=goal_name, found=result.max_flow > 0, nodes_visited=result.nodes_visited,
                     edges_explored=result.edges_explored, path_cost=result.max_flow)
    db.session.commit()
    return ok(result={**result.to_dict(), "name": ALGORITHM_NAMES["edmonds_karp"], "timing": timing},
              graph={"vertices": graph.vertex_count, "edges": graph.edge_count})


@bp.post("/api/algorithms/compare")
@login_required
def compare():
    scenario, _, effect, start, goals, goal_name, options = read_search(body())
    rows = []
    for algorithm in ("bfs", "dijkstra", "astar"):
        result, timing = timed_search(effect.graph, algorithm, start.id, goals, **options)
        rows.append(search_row(result, timing, effect.graph))
        record_execution(g.user, scenario.building, scenario, effect.graph, algorithm, timing, start_name=start.name,
                         goal_name=goal_name, found=result.found, nodes_visited=result.nodes_visited,
                         edges_explored=result.edges_explored, path_length=result.distance, path_cost=result.cost)
    log_activity(g.user, "algorithm", f"Compared BFS, Dijkstra and A* from {start.name}")
    db.session.commit()
    return ok(rows=rows, explanation=explain(rows, options),
              graph={"vertices": effect.graph.vertex_count, "edges": effect.graph.edge_count})


@bp.post("/api/algorithms/example")
@login_required
def example():
    """The room and exit of this scenario where BFS and Dijkstra disagree the most."""
    scenario = get_scenario(body())
    _, effect = scenario_graphs(scenario)
    graph, best = effect.graph, None
    exits = [e.id for e in graph.open_exits()]
    for room in graph.of_type("room"):
        hops, costs = bfs(graph, room.id), dijkstra(graph, room.id)
        for e in exits:
            if e in hops.parents:
                by_hops = sum(a.travel_time for a in walk_back(hops.parents, room.id, e))
                gap = by_hops - costs.costs[e]
                if best is None or gap > best["gap"]:
                    best = {"start_id": room.id, "goal_id": e, "gap": gap, "bfs": by_hops, "dijkstra": costs.costs[e]}
    return ok(example=best if best and best["gap"] > 0.01 else None)


def explain(rows, options) -> list[str]:
    """Plain-language reading of the measured rows. Every number comes from the rows."""
    hop, dij, ast = rows
    if not dij["found"]:
        return ["No open route exists, and all three algorithms agree. Each one stopped after exploring every "
                "node it could still reach."]
    unit = "m" if options["mode"] == "distance" else "s"
    lines = []
    if hop["cost"] - dij["cost"] > 0.005:
        lines.append(f"BFS chose a route with {hop['hops']} connections and a cost of {hop['cost']:.1f} {unit}. "
                     f"Dijkstra's route has {dij['hops']} and costs only {dij['cost']:.1f} {unit}. BFS counts "
                     "connections and ignores their weight, so a long gallery looks as good as a short corridor.")
    else:
        lines.append(f"BFS reached the same cost as Dijkstra here ({dij['cost']:.1f} {unit}) because the route with the "
                     "fewest connections is also the cheapest. That is a coincidence of this start and destination, "
                     "not a guarantee.")
    if HEURISTICS[options["heuristic"]]["admissible"]:
        saved = dij["nodes_visited"] - ast["nodes_visited"]
        text = (f"A* found the same minimum cost as Dijkstra while expanding {ast['nodes_visited']} nodes instead of "
                f"{dij['nodes_visited']}.") if saved > 0 else \
               (f"A* found the same minimum cost as Dijkstra and expanded {ast['nodes_visited']} nodes against "
                f"{dij['nodes_visited']}, so the heuristic gave no advantage on this query.")
        lines.append(text + " Its heuristic never overestimates, which is what guarantees the optimal route.")
    else:
        gap = ast["cost"] - dij["cost"]
        lines.append(f"The 2x heuristic is not admissible: A* expanded {ast['nodes_visited']} nodes and its route is "
                     + (f"{gap:.1f} {unit} more expensive than the optimum." if gap > 0.005 else
                        "still optimal here, but nothing guarantees that."))
    fastest = min(rows, key=lambda r: r["timing"]["mean_ms"])
    lines.append(f"{fastest['name']} was the fastest in this measurement ({fastest['timing']['mean_ms']:.4f} ms on average "
                 f"over {fastest['timing']['trials']} runs). On a graph this small the times are close: BFS has the "
                 "cheapest steps, Dijkstra pays for its heap, and A* pays for the heap and the heuristic.")
    return lines


@bp.post("/api/algorithms/verify")
@login_required
def cross_check():
    _, _, effect, start, goals, _, options = read_search(body())
    graph = effect.graph
    if len(goals) > 1:       # NetworkX needs one target: use the exit Dijkstra selects
        found = dijkstra(graph, start.id, goals, mode=options["mode"], accessible_only=options["accessible_only"])
        goals = [found.goal] if found.found else goals[:1]
    rows = verify(graph, start.id, goals[0], mode=options["mode"], accessible_only=options["accessible_only"])
    return ok(rows=rows, all_match=all(r["match"] for r in rows), goal=graph.nodes[goals[0]].name)


@bp.post("/api/algorithms/benchmark")
@login_required
def benchmark():
    data = body()
    sizes = data.get("sizes") or list(DEFAULT_SIZES)
    if not isinstance(sizes, list) or not 1 <= len(sizes) <= 8:
        raise ApiError("Choose between 1 and 8 graph sizes.")
    sizes = sorted({number({"n": s}, "n", "Graph size", minimum=10, maximum=2000, integer=True) for s in sizes})
    trials = number(data, "trials", "Trials", minimum=3, maximum=50, default=15, integer=True)
    rows = run_benchmark(sizes, trials)
    log_activity(g.user, "algorithm", f"Benchmarked graphs from {sizes[0]} to {sizes[-1]} nodes")
    db.session.commit()
    return ok(rows=rows)


@bp.post("/api/capacity")
@login_required
def capacity_analysis():
    data = body()
    scenario = get_scenario(data)
    base, effect = scenario_graphs(scenario)
    graph = effect.graph
    if not graph.of_type("room"):
        raise ApiError("This building has no rooms yet, so there is nobody to evacuate.")
    if not graph.of_type("exit"):
        raise ApiError("This building has no emergency exit yet. Add one in the floor-plan editor.")
    sources, source_name, occupants = [n.id for n in graph.of_type("room")], "All rooms", scenario.occupant_total
    if data.get("floor_id"):
        floor = get_or_404(Floor, number(data, "floor_id", "Floor", integer=True), "Floor")
        if floor.building_id != scenario.building_id:
            raise ApiError("The floor does not belong to this building.")
        sources, source_name = [n.id for n in graph.of_type("room") if n.floor_id == floor.id], floor.name
        occupants = sum(o.count for o in scenario.occupants if o.node.floor_id == floor.id)
        if not sources:
            raise ApiError(f"{floor.name} has no rooms.")
    report = analyse_capacity(graph, base, sources=sources, occupants=occupants)
    result, timing = timed_flow(graph, sources, [n.id for n in graph.open_exits()])
    record_execution(g.user, scenario.building, scenario, graph, "edmonds_karp", timing, start_name=source_name,
                     goal_name="All open exits", found=result.max_flow > 0, nodes_visited=result.nodes_visited,
                     edges_explored=result.edges_explored, path_cost=result.max_flow)
    db.session.commit()
    return ok(**report, timing=timing, source_name=source_name, by_floor=flow_by_floor(graph),
              graph={"vertices": graph.vertex_count, "edges": graph.edge_count})
