"""Edmonds-Karp maximum flow, bottlenecks and capacity analysis."""
import networkx as nx
import pytest

from algorithms import edmonds_karp
from graph.graph_builder import synthetic_building
from graph.graph_manager import Graph, Node
from simulation.capacity_analyzer import analyse_capacity


@pytest.fixture
def clrs():
    """The well-known textbook network with maximum flow 23."""
    graph = Graph()
    for i, name in enumerate(["s", "v1", "v2", "v3", "v4", "t"]):
        graph.add_node(Node(name, name=name, type="exit" if name == "t" else "corridor", x=i, y=0, capacity=1000 if name == "t" else None))
    for i, (u, v, c) in enumerate([("s", "v1", 16), ("s", "v2", 13), ("v1", "v3", 12), ("v2", "v1", 4), ("v3", "v2", 9),
                                   ("v2", "v4", 14), ("v4", "v3", 7), ("v3", "t", 20), ("v4", "t", 4)]):
        graph.add_edge(i, u, v, 1, 1, c, directed=True)
    return graph


def test_known_maximum_flow(clrs):
    result = edmonds_karp(clrs, ["s"], ["t"])
    assert result.max_flow == 23 == result.cut_capacity


def test_flow_respects_capacity_and_is_conserved(clrs):
    result = edmonds_karp(clrs, ["s"], ["t"])
    assert all(0 <= f["flow"] <= f["capacity"] for f in result.edge_flows.values())
    for node in ("v1", "v2", "v3", "v4"):
        into = sum(result.edge_flows[e]["flow"] for e, arcs in clrs.edges.items() if arcs[0].target == node)
        out = sum(result.edge_flows[e]["flow"] for e, arcs in clrs.edges.items() if arcs[0].source == node)
        assert into == out


def test_limited_exit_capacity_is_the_bottleneck(two_exits):
    two_exits.nodes["W"].capacity = 2
    two_exits.nodes["E"].capacity = 2
    result = edmonds_karp(two_exits, ["R1", "R2"], ["W", "E"])
    assert result.max_flow == 4 and set(result.bottleneck_exits) == {"W", "E"}


def test_narrow_stairs_are_the_bottleneck(two_floors):
    result = edmonds_karp(two_floors, ["U"], ["X"])
    assert result.max_flow == 3 and result.bottleneck_edges == ["s"]


def test_all_exits_blocked_gives_zero(two_exits):
    for name in ("W", "E"):
        two_exits.nodes[name].blocked = True
    assert edmonds_karp(two_exits, ["R1", "R2"], ["W", "E"]).max_flow == 0


def test_capacity_analysis_reports_restrictions(two_exits):
    changed = two_exits.copy()
    for arc in changed.edges["w"]:
        arc.blocked = True
    report = analyse_capacity(changed, two_exits, occupants=40)
    assert report["max_flow"] == 4 and report["lower_bound_s"] == 50      # 10 intervals of 5 s
    assert [r["edge_id"] for r in report["restricted"]] == ["w"]


@pytest.mark.parametrize("size", [20, 200, 1000])
def test_matches_networkx(size):
    graph, start, exits = synthetic_building(size)
    g = nx.DiGraph()
    for arcs in graph.edges.values():
        for a in arcs:
            g.add_edge(a.source, a.target, capacity=a.capacity)
    for e in exits:
        g.add_edge(e, "T", capacity=graph.nodes[e].capacity)
    result = edmonds_karp(graph, [start], exits)
    assert result.max_flow == nx.maximum_flow_value(g, start, "T") == result.cut_capacity
