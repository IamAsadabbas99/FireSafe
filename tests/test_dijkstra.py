"""Dijkstra's algorithm and the binary heap it uses."""
import random

import networkx as nx
import pytest

from algorithms import dijkstra
from algorithms.heap import MinHeap
from graph.graph_builder import synthetic_building
from services.verification import to_networkx


def test_heap_returns_items_in_order():
    rng, heap = random.Random(1), MinHeap()
    values = [rng.randint(0, 50) for _ in range(300)]
    for v in values:
        heap.push((v,))
    assert [heap.pop()[0] for _ in values] == sorted(values) and len(heap) == 0


def test_hand_solved_route(textbook):
    result = dijkstra(textbook, "A", "X")
    assert result.path == ["A", "C", "B", "D", "E", "X"]
    assert result.cost == 13 and result.hops == 5


def test_costs_of_all_nodes(textbook):
    assert dijkstra(textbook, "A").costs == {"A": 0, "C": 2, "B": 3, "D": 8, "E": 10, "X": 13}


def test_nodes_leave_the_heap_by_increasing_cost(textbook):
    result = dijkstra(textbook, "A")
    settled = [result.costs[n] for n in result.visit_order]
    assert settled == sorted(settled)


def test_reroutes_around_a_blocked_connection(textbook):
    for arc in textbook.edges["DE"]:
        arc.blocked = True
    assert dijkstra(textbook, "A", "X").cost == 14        # A-C-B-D-X


def test_no_route(textbook):
    for edge in ("DX", "EX"):
        for arc in textbook.edges[edge]:
            arc.blocked = True
    assert not dijkstra(textbook, "A", "X").found


def test_distance_and_time_modes_differ():
    from tests.conftest import make_graph
    graph = make_graph({"A": ("room", 0, 0, 0), "M": ("corridor", 5, 0, 0), "N": ("corridor", 5, 9, 0), "X": ("exit", 10, 0, 0)},
                       [(1, "A", "M", 50, 5, {}), (2, "M", "X", 50, 5, {}), (3, "A", "N", 10, 5, {}), (4, "N", "X", 10, 5, {})])
    assert dijkstra(graph, "A", "X", mode="distance").path == ["A", "M", "X"]
    assert dijkstra(graph, "A", "X", mode="time").path == ["A", "N", "X"]


def test_nearest_of_several_exits(two_exits):
    assert dijkstra(two_exits, "R1", ["W", "E"]).goal == "W"
    assert dijkstra(two_exits, "R2", ["W", "E"]).goal == "E"


@pytest.mark.parametrize("size", [20, 200, 1000])
def test_all_costs_match_networkx(size):
    graph, start, _ = synthetic_building(size)
    reference = nx.single_source_dijkstra_path_length(to_networkx(graph), start)
    ours = dijkstra(graph, start).costs
    assert set(ours) == set(reference) and all(abs(ours[n] - reference[n]) < 1e-6 for n in ours)
