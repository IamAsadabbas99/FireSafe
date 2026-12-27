"""Graph structure, graph generation from a floor plan, and layout validation."""
import copy

import pytest

from algorithms import dijkstra
from graph.graph_builder import build_graph, synthetic_building, validate_layout
from graph.graph_manager import nodes_that_reach


@pytest.fixture
def layout():
    node = lambda i, kind, x, floor=1, **more: {"id": i, "floor_id": floor, "code": f"N{i}", "name": f"Node {i}", "type": kind, "x": x, "y": 10,  # noqa: E731
                                                "width": 4, "height": 4, "capacity": 10 if kind == "exit" else None, "max_occupancy": 0, "accessible": True, **more}
    edge = lambda i, a, b, kind="corridor", **more: {"id": i, "source_id": a, "target_id": b, "edge_type": kind, "distance": None,  # noqa: E731
                                                     "travel_time": None, "capacity": 8, "accessible": True, "directed": False, **more}
    return {"building": {"id": 1, "name": "Test"},
            "floors": [{"id": 1, "level": 0, "name": "G", "width": 60, "height": 30}, {"id": 2, "level": 1, "name": "1", "width": 60, "height": 30}],
            "nodes": [node(1, "room", 10), node(2, "corridor", 22), node(3, "exit", 34), node(4, "stair", 30), node(5, "stair", 30, 2),
                      node(6, "assembly", 50), node(7, "hazard_area", 16)],
            "edges": [edge(1, 1, 2, "door"), edge(2, 2, 3, "exit"), edge(3, 2, 4), edge(4, 4, 5, "stair"), edge(5, 3, 6, directed=True)]}


def clean(layout):
    nodes, edges, errors, _ = validate_layout(layout["floors"], layout["nodes"], layout["edges"])
    return {**layout, "nodes": nodes, "edges": edges}, errors


def test_plan_becomes_a_graph(layout):
    data, errors = clean(layout)
    graph = build_graph(data)
    assert not errors and graph.vertex_count == 6 and graph.edge_count == 5       # the hazard area is not a vertex
    assert graph.edges[1][0].distance == 12 and graph.edges[1][0].travel_time == 10    # 12 m at 1.2 m/s


def test_undirected_and_directed_edges(layout):
    graph = build_graph(clean(layout)[0])
    assert len(graph.edges[1]) == 2 and len(graph.edges[5]) == 1
    assert any(a.target == 1 for a in graph.adjacency[2])
    assert not any(a.target == 3 for a in graph.adjacency[6])


def test_multiple_floors_are_connected(layout):
    graph = build_graph(clean(layout)[0])
    assert dijkstra(graph, 5, 3).path == [5, 4, 2, 3]


def test_stairs_are_never_step_free(layout):
    graph = build_graph(clean(layout)[0])
    assert not dijkstra(graph, 5, 3, accessible_only=True).found and dijkstra(graph, 1, 3, accessible_only=True).found


def test_copy_is_independent(layout):
    graph = build_graph(clean(layout)[0])
    other = graph.copy()
    other.nodes[3].blocked = True
    other.edges[1][0].blocked = True
    assert not graph.nodes[3].blocked and not graph.edges[1][0].blocked and dijkstra(graph, 1, 3).found


def test_duplicate_and_dangling_edges_raise(textbook):
    with pytest.raises((ValueError, KeyError)):
        textbook.add_edge("bad", "A", "missing", 1, 1, 1)
    with pytest.raises(ValueError):
        textbook.add_node(textbook.nodes["A"])


@pytest.mark.parametrize("change, words", [
    (lambda d: d["edges"][0].update(target_id=99), "no longer exists"),
    (lambda d: d["edges"][0].update(target_id=1), "connected to itself"),
    (lambda d: d["edges"].append({**d["edges"][0], "id": 50}), "already connected"),
    (lambda d: d["edges"][0].update(target_id=7), "not walkable"),
    (lambda d: d["edges"][0].update(target_id=5), "only staircases"),
    (lambda d: d["nodes"][1].update(code="n1"), "used twice"),
    (lambda d: d["nodes"][0].update(x=500), "X"),
    (lambda d: d["nodes"][0].update(name=" "), "name is required"),
    (lambda d: d["nodes"][0].update(floor_id=9), "does not belong"),
    (lambda d: d["edges"][0].update(capacity=0), "capacity"),
    (lambda d: d["nodes"][0].update(type="lift"), "unknown type"),
])
def test_invalid_layouts_are_rejected(layout, change, words):
    broken = copy.deepcopy(layout)
    change(broken)
    assert any(words in e for e in clean(broken)[1])


def test_disconnected_node_gives_a_warning(layout):
    layout["edges"] = layout["edges"][1:]
    _, _, errors, warnings = validate_layout(layout["floors"], layout["nodes"], layout["edges"])
    assert not errors and any("Node 1" in w for w in warnings)


def test_reverse_reachability(textbook):
    assert nodes_that_reach(textbook, ["X"]) == set(textbook.nodes)
    for edge in ("AB", "AC"):
        for arc in textbook.edges[edge]:
            arc.blocked = True
    assert "A" not in nodes_that_reach(textbook, ["X"])


@pytest.mark.parametrize("size", [20, 200, 1000])
def test_generated_graphs_are_repeatable(size):
    first, second = synthetic_building(size)[0], synthetic_building(size)[0]
    assert first.vertex_count == size and first.edge_count == second.edge_count
    assert all(first.edges[e][0].distance == second.edges[e][0].distance for e in first.edges)
