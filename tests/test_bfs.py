"""Breadth-First Search: fewest hops, blocked parts, and NetworkX as an independent check."""
import networkx as nx
import pytest

from algorithms import bfs, dijkstra
from graph.graph_builder import synthetic_building
from services.verification import to_networkx


def test_finds_fewest_hops(textbook):
    result = bfs(textbook, "A", "X")
    assert result.found and result.hops == 3 and len(result.path) == 4
    assert result.path[0] == "A" and result.path[-1] == "X"


def test_ignores_weights_and_can_cost_more_than_dijkstra(textbook):
    assert bfs(textbook, "A", "X").cost == 15 > dijkstra(textbook, "A", "X").cost == 13


def test_visits_level_by_level(textbook):
    result = bfs(textbook, "A")
    assert result.visit_order[0] == "A" and set(result.visit_order[1:3]) == {"B", "C"}
    assert set(result.visit_order[3:5]) == {"D", "E"} and result.visit_order[5] == "X"


def test_avoids_blocked_connection(textbook):
    for arc in textbook.edges["BD"] + textbook.edges["CD"]:
        arc.blocked = True
    assert bfs(textbook, "A", "X").path == ["A", "C", "E", "X"]


def test_reports_no_route(textbook):
    textbook.nodes["X"].blocked = True
    result = bfs(textbook, "A", "X")
    assert not result.found and result.path == [] and "No open route" in result.message


def test_start_equals_destination(textbook):
    result = bfs(textbook, "A", "A")
    assert result.found and result.hops == 0 and result.cost == 0


def test_unknown_node_is_rejected(textbook):
    with pytest.raises(ValueError):
        bfs(textbook, "A", "missing")


def test_trace_does_not_change_the_result(textbook):
    traced = bfs(textbook, "A", "X", trace=True)
    assert traced.path == bfs(textbook, "A", "X").path and traced.steps


@pytest.mark.parametrize("size", [20, 200, 1000])
def test_matches_networkx(size):
    graph, start, exits = synthetic_building(size)
    assert bfs(graph, start, exits[0]).hops == nx.shortest_path_length(to_networkx(graph), start, exits[0])
