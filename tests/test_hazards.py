"""Hazards change a copy of the graph; exits are ranked on the changed copy."""
import pytest

from algorithms import dijkstra
from simulation.exit_selector import evaluate_exits
from simulation.hazard_manager import Hazard, apply_hazards


def test_no_hazards_changes_nothing(textbook):
    effect = apply_hazards(textbook, [])
    assert not effect.blocked_edges and not effect.slowed_edges and dijkstra(effect.graph, "A", "X").cost == 13


def test_original_graph_is_unchanged(textbook):
    apply_hazards(textbook, [Hazard("fire", node_id="D"), Hazard("smoke", edge_id="AC", severity=2)])
    assert dijkstra(textbook, "A", "X").cost == 13 and not textbook.nodes["D"].blocked


def test_one_blocked_corridor(textbook):
    graph = apply_hazards(textbook, [Hazard("blocked_corridor", edge_id="DE")]).graph
    assert dijkstra(graph, "A", "X").cost == 14


def test_multiple_blocked_corridors(textbook):
    graph = apply_hazards(textbook, [Hazard("blocked_corridor", edge_id=e) for e in ("DE", "BD", "CD")]).graph
    assert dijkstra(graph, "A", "X").path == ["A", "C", "E", "X"]


def test_fire_closes_a_node_but_people_can_leave_it(two_exits):
    graph = apply_hazards(two_exits, [Hazard("fire", node_id="R1")]).graph
    assert dijkstra(graph, "R1", "W").found and not dijkstra(graph, "C1", "R1").found


def test_smoke_slows_and_critical_smoke_blocks(two_exits):
    light = apply_hazards(two_exits, [Hazard("smoke", edge_id="w", severity=1)]).graph
    critical = apply_hazards(two_exits, [Hazard("smoke", edge_id="w", severity=4)]).graph
    assert dijkstra(light, "R1", "W").cost > dijkstra(two_exits, "R1", "W").cost
    assert not dijkstra(critical, "R1", "W").found


def test_zone_affects_only_its_floor_and_radius(two_floors):
    effect = apply_hazards(two_floors, [Hazard("fire", floor_id=2, x=5, y=0, radius=2)])
    assert effect.blocked_edges == {"u"}


def test_staircase_unavailable(two_floors):
    graph = apply_hazards(two_floors, [Hazard("stair_unavailable", node_id="S1")]).graph
    assert not dijkstra(graph, "U", "X").found


def test_capacity_limit(two_floors):
    effect = apply_hazards(two_floors, [Hazard("capacity_limit", edge_id="s", capacity=1)])
    assert effect.graph.edges["s"][0].capacity == 1 and dijkstra(effect.graph, "U", "X").found


def test_activation_time_and_switch(textbook):
    late, off = Hazard("fire", node_id="D", activation_time=60), Hazard("fire", node_id="E", is_active=False)
    assert not apply_hazards(textbook, [late, off], at_time=59).blocked_nodes
    assert apply_hazards(textbook, [late, off], at_time=60).blocked_nodes == {"D"}


def test_missing_target_gives_a_warning(textbook):
    assert apply_hazards(textbook, [Hazard("fire", node_id="gone")]).warnings


def test_unknown_type_is_rejected(textbook):
    with pytest.raises(ValueError):
        apply_hazards(textbook, [Hazard("earthquake", node_id="A")])


def test_recommends_the_other_exit_when_the_nearest_is_blocked(two_exits):
    assert evaluate_exits(two_exits, "R1")["recommended"]["exit_id"] == "W"
    graph = apply_hazards(two_exits, [Hazard("blocked_exit", node_id="W")]).graph
    assert evaluate_exits(graph, "R1")["recommended"]["exit_id"] == "E"


def test_queue_can_make_a_farther_exit_better(two_exits):
    for arc in two_exits.edges["w"]:
        arc.capacity = 1
    for arc in two_exits.edges["e"]:
        arc.capacity = 20
    assert evaluate_exits(two_exits, "R1", group_size=1)["recommended"]["exit_id"] == "W"
    assert evaluate_exits(two_exits, "R1", group_size=30)["recommended"]["exit_id"] == "E"


def test_all_exits_inaccessible(two_exits):
    graph = apply_hazards(two_exits, [Hazard("blocked_exit", node_id="W"), Hazard("blocked_exit", node_id="E")]).graph
    answer = evaluate_exits(graph, "R1")
    assert not answer["found"] and answer["recommended"] is None and answer["explanation"]
