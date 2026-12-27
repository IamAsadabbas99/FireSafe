"""A* search: optimal with admissible heuristics, and honest about the one that is not."""
import pytest

from algorithms import astar, dijkstra
from algorithms.astar import make_heuristic
from graph.graph_builder import synthetic_building


def test_same_route_as_dijkstra(textbook):
    result = astar(textbook, "A", "X")
    assert result.cost == 13 and result.path == ["A", "C", "B", "D", "E", "X"]


@pytest.mark.parametrize("size", [20, 200, 1000])
@pytest.mark.parametrize("heuristic", ["euclidean", "manhattan", "zero"])
def test_optimal_with_admissible_heuristics(size, heuristic):
    graph, start, exits = synthetic_building(size)
    for goal in exits:
        assert abs(astar(graph, start, goal, heuristic=heuristic).cost - dijkstra(graph, start, goal).cost) < 1e-6


@pytest.mark.parametrize("heuristic", ["euclidean", "manhattan"])
@pytest.mark.parametrize("mode", ["time", "distance", "safety"])
def test_heuristic_never_overestimates(mode, heuristic):
    graph, _, exits = synthetic_building(200)
    h = make_heuristic(graph, {exits[0]}, mode, heuristic)
    true_cost = dijkstra(graph, exits[0], mode=mode).costs      # all connections are two-way here
    assert all(h(n) <= cost + 1e-6 for n, cost in true_cost.items())


def test_zero_heuristic_behaves_like_dijkstra():
    graph, start, exits = synthetic_building(200)
    assert astar(graph, start, exits[0], heuristic="zero").nodes_visited == dijkstra(graph, start, exits[0]).nodes_visited


def test_expands_fewer_nodes_on_a_large_graph():
    graph, start, exits = synthetic_building(1000)
    assert astar(graph, start, exits[0]).nodes_visited < dijkstra(graph, start, exits[0]).nodes_visited


def test_weighted_heuristic_is_never_better_than_optimal():
    graph, start, exits = synthetic_building(1000)
    assert astar(graph, start, exits[0], heuristic="weighted").cost >= dijkstra(graph, start, exits[0]).cost - 1e-6


def test_route_across_floors(two_floors):
    result = astar(two_floors, "U", "X")
    assert result.path == ["U", "S1", "S0", "X"] and result.cost == 32


def test_no_route(textbook):
    textbook.nodes["X"].blocked = True
    assert not astar(textbook, "A", "X").found


def test_unknown_heuristic_is_rejected(textbook):
    with pytest.raises(ValueError):
        astar(textbook, "A", "X", heuristic="guess")
