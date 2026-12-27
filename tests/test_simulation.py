"""Occupant simulation: nobody appears or disappears, capacities hold, speeds and hazards matter."""
import pytest

from graph.graph_builder import synthetic_building
from simulation.hazard_manager import Hazard
from simulation.occupant_simulator import Group, OccupantSimulator


def simulate(graph, groups, hazards=(), **options):
    options.setdefault("delay_spread", 0)
    return OccupantSimulator(graph, hazards, groups, **options).run()


def test_everyone_leaves_without_hazards(two_exits):
    result = simulate(two_exits, [Group("R1", count=10), Group("R2", count=10)])
    assert result["status"] == "complete" and result["evacuated"] == 20 and result["remaining"] == 0
    assert sum(e["count"] for e in result["exit_usage"]) == 20


def test_single_person_time_is_delay_plus_walk(two_exits):
    result = simulate(two_exits, [Group("R1", count=1, speed=1.2, delay=30)])
    assert 45 <= result["completion_time"] <= 55       # 30 s + 5 s + 10 s, plus at most two 5 s intervals


def test_people_are_conserved_in_every_interval(two_exits):
    result = simulate(two_exits, [Group("R1", count=40), Group("R2", "reduced", 10)])
    for h in result["history"]:
        assert h["preparing"] + h["moving"] + h["waiting"] + h["trapped"] + h["evacuated"] == 50
        assert h["evacuated"] + h["remaining"] == 50
    evacuated = [h["evacuated"] for h in result["history"]]
    assert evacuated == sorted(evacuated)


def test_exit_capacity_is_respected(two_exits):
    result = simulate(two_exits, [Group("R1", count=40)], strategy="shortest")
    counts = [0] + [h["exits"]["W"] for h in result["history"]]
    assert max(b - a for a, b in zip(counts, counts[1:])) <= 4 and result["peak_waiting"] > 0


def test_limited_capacity_takes_longer(two_exits):
    normal = simulate(two_exits, [Group("R1", count=30)])
    limited = simulate(two_exits, [Group("R1", count=30)], [Hazard("capacity_limit", edge_id="w", capacity=1)], strategy="shortest")
    assert limited["completion_time"] > normal["completion_time"]


def test_slower_people_take_longer(two_exits):
    fast = simulate(two_exits, [Group("R1", count=1, speed=1.5, delay=0)])
    slow = simulate(two_exits, [Group("R1", count=1, speed=0.5, delay=0)])
    assert slow["completion_time"] > fast["completion_time"]


def test_balanced_strategy_uses_both_exits(two_exits):
    groups = [Group("R1", count=60)]
    shortest = simulate(two_exits, groups, strategy="shortest")
    balanced = simulate(two_exits, groups, strategy="balanced")
    assert {e["name"]: e["count"] for e in shortest["exit_usage"]}["E"] == 0
    assert {e["name"]: e["count"] for e in balanced["exit_usage"]}["E"] > 0
    assert balanced["completion_time"] <= shortest["completion_time"]


def test_blocked_exits_leave_everyone_inside(two_exits):
    result = simulate(two_exits, [Group("R1", count=5)], [Hazard("blocked_exit", node_id="W"), Hazard("blocked_exit", node_id="E")])
    assert result["evacuated"] == 0 and result["remaining"] == 5 and result["status"] != "complete" and result["stranded"]


def test_hazard_during_the_run_changes_routes(two_exits):
    result = simulate(two_exits, [Group("R1", count=5, delay=30)], [Hazard("blocked_exit", node_id="W", activation_time=20)])
    usage = {e["name"]: e["count"] for e in result["exit_usage"]}
    assert result["replans"] == 1 and usage == {"W": 0, "E": 5}


def test_wheelchair_user_does_not_take_stairs(two_floors):
    result = simulate(two_floors, [Group("U", "wheelchair", 1), Group("U", "standard", 3)])
    assert result["evacuated"] == 3 and result["stranded"][0]["count"] == 1


def test_same_input_gives_same_result(two_exits):
    groups = [Group("R1", count=20), Group("R2", "assisted", 5)]
    assert simulate(two_exits, groups, delay_spread=30) == simulate(two_exits, groups, delay_spread=30)


@pytest.mark.parametrize("algorithm", ["bfs", "dijkstra", "astar"])
def test_large_building_with_every_algorithm(algorithm):
    graph, start, _ = synthetic_building(200)
    result = simulate(graph, [Group(start, count=20), Group(start - 40, count=20)], algorithm=algorithm)
    assert result["evacuated"] == 40


def test_never_faster_than_the_flow_bound(two_exits):
    from simulation.capacity_analyzer import analyse_capacity
    bound = analyse_capacity(two_exits, two_exits, occupants=60)["lower_bound_s"]
    assert simulate(two_exits, [Group("R1", count=30), Group("R2", count=30)])["completion_time"] >= bound


@pytest.mark.parametrize("group", [Group("nowhere"), Group("R1", "runner"), Group("R1", count=-1), Group("R1", speed=0), Group("R1", count=1001)])
def test_invalid_occupants_are_rejected(two_exits, group):
    with pytest.raises(ValueError):
        simulate(two_exits, [group])
