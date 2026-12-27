"""
graph_builder.py - turns a floor-plan layout into a Graph, and validates layouts.

A layout is plain data, so the same code serves the database, the editor and the
unit tests:

    floors: [{id, level, name, width, height}]
    nodes:  [{id, floor_id, code, name, type, x, y, width, height, capacity,
              accessible, max_occupancy}]
    edges:  [{id, source_id, target_id, edge_type, distance, travel_time,
              capacity, accessible, directed}]

"hazard_area" items are drawn on the plan but are not vertices: nobody walks to
them. A connection that crosses one gets an exposure penalty instead.
"""
from __future__ import annotations

import math
import random
from typing import Dict, List

from .graph_manager import Graph, Node, NODE_TYPES, default_travel_time, nodes_that_reach

LAYOUT_TYPES = NODE_TYPES + ("hazard_area",)
EDGE_TYPES = ("corridor", "door", "stair", "exit")
RISK_AREA_EXPOSURE = 0.5


def segment_hits_rect(x1, y1, x2, y2, left, top, right, bottom) -> bool:
    """Liang-Barsky test: does the segment touch the axis-aligned rectangle?"""
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - left), (dx, right - x1), (-dy, y1 - top), (dy, bottom - y1)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def segment_point_distance(x1, y1, x2, y2, px, py) -> float:
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def build_graph(layout: Dict) -> Graph:
    """Layout -> adjacency-list graph. O(V + E * R), R = number of risk areas."""
    levels = {f["id"]: f["level"] for f in layout["floors"]}
    graph = Graph()
    risk_areas = []
    for n in layout["nodes"]:
        if n["type"] == "hazard_area":
            risk_areas.append(n)
            continue
        graph.add_node(Node(
            n["id"], name=n["name"], type=n["type"], x=n["x"], y=n["y"],
            level=levels[n["floor_id"]], floor_id=n["floor_id"], code=n.get("code"),
            width=n.get("width") or 0, height=n.get("height") or 0,
            capacity=n.get("capacity"), accessible=n.get("accessible", True),
            max_occupancy=n.get("max_occupancy") or 0))
    for e in layout["edges"]:
        graph.add_edge(e["id"], e["source_id"], e["target_id"], e.get("distance"),
                       e.get("travel_time"), e.get("capacity", 10), e.get("accessible", True),
                       e.get("directed", False), e.get("edge_type", "corridor"))

    for area in risk_areas:
        half_w, half_h = (area.get("width") or 0) / 2, (area.get("height") or 0) / 2
        for arcs in graph.edges.values():
            a, b = graph.nodes[arcs[0].source], graph.nodes[arcs[0].target]
            if a.floor_id != area["floor_id"] or b.floor_id != area["floor_id"]:
                continue
            if segment_hits_rect(a.x, a.y, b.x, b.y, area["x"] - half_w, area["y"] - half_h,
                                 area["x"] + half_w, area["y"] + half_h):
                for arc in arcs:
                    arc.hazard = "risk_area"
                    arc.exposure += RISK_AREA_EXPOSURE
    graph.invalidate_cache()
    return graph


def straight_line(a: Dict, b: Dict, levels: Dict) -> float:
    from .graph_manager import FLOOR_HEIGHT_M
    dz = (levels[a["floor_id"]] - levels[b["floor_id"]]) * FLOOR_HEIGHT_M
    return math.sqrt((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 + dz * dz)


def _number(value, label, errors, minimum=None, maximum=None, integer=False, allow_none=False):
    if value is None or value == "":
        if allow_none:
            return None
        errors.append(f"{label} is required.")
        return None
    try:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
    except (TypeError, ValueError):
        errors.append(f"{label} must be a number.")
        return None
    if integer:
        if number != int(number):
            errors.append(f"{label} must be a whole number.")
            return None
        number = int(number)
    if minimum is not None and number < minimum:
        errors.append(f"{label} must be at least {minimum}.")
        return None
    if maximum is not None and number > maximum:
        errors.append(f"{label} must be at most {maximum}.")
        return None
    return number


def validate_layout(floors: List[Dict], nodes: List[Dict], edges: List[Dict]):
    """
    Check an edited layout before it is stored.

    Returns (clean_nodes, clean_edges, errors, warnings). Errors stop the save;
    warnings (isolated nodes, rooms without a route to an exit) are shown to the
    user, because a half-finished drawing is a normal state while editing.
    """
    errors: List[str] = []
    warnings: List[str] = []
    floor_by_id = {f["id"]: f for f in floors}
    levels = {f["id"]: f["level"] for f in floors}
    clean_nodes, clean_edges = [], []
    by_id: Dict = {}
    codes = set()

    for raw in nodes:
        if not isinstance(raw, dict):
            errors.append("A component is malformed.")
            continue
        name = str(raw.get("name") or "").strip()[:80]
        label = f"Component '{name or raw.get('id')}'"
        kind = raw.get("type")
        if raw.get("id") is None or raw["id"] in by_id:
            errors.append(f"{label}: missing or duplicate identifier.")
            continue
        if not name:
            errors.append(f"{label}: a name is required.")
        if kind not in LAYOUT_TYPES:
            errors.append(f"{label}: unknown type '{kind}'.")
            continue
        floor = floor_by_id.get(raw.get("floor_id"))
        if floor is None:
            errors.append(f"{label}: is on a floor that does not belong to this building.")
            continue
        code = str(raw.get("code") or "").strip()[:30]
        if not code:
            errors.append(f"{label}: a unique ID is required.")
        elif code.lower() in codes:
            errors.append(f"{label}: the ID '{code}' is used twice.")
        codes.add(code.lower())
        node = {
            "id": raw["id"], "floor_id": raw["floor_id"], "code": code, "name": name, "type": kind,
            "x": _number(raw.get("x"), f"{label}: X", errors, 0, floor["width"]),
            "y": _number(raw.get("y"), f"{label}: Y", errors, 0, floor["height"]),
            "width": _number(raw.get("width"), f"{label}: width", errors, 0.5, floor["width"]),
            "height": _number(raw.get("height"), f"{label}: height", errors, 0.5, floor["height"]),
            "accessible": bool(raw.get("accessible", True)),
            "max_occupancy": _number(raw.get("max_occupancy") or 0, f"{label}: occupancy", errors, 0, 5000, True),
            "capacity": None,
        }
        if kind == "exit":
            node["capacity"] = _number(raw.get("capacity"), f"{label}: exit capacity", errors, 1, 1000, True)
        by_id[node["id"]] = node
        clean_nodes.append(node)

    seen_ids, seen_pairs = set(), set()
    for raw in edges:
        if not isinstance(raw, dict):
            errors.append("A connection is malformed.")
            continue
        a, b = by_id.get(raw.get("source_id")), by_id.get(raw.get("target_id"))
        if a is None or b is None:
            errors.append("A connection refers to a component that no longer exists.")
            continue
        label = f"Connection {a['name']} - {b['name']}"
        if raw.get("id") is None or raw["id"] in seen_ids:
            errors.append(f"{label}: missing or duplicate identifier.")
            continue
        seen_ids.add(raw["id"])
        if a is b:
            errors.append(f"{label}: a component cannot be connected to itself.")
            continue
        if "hazard_area" in (a["type"], b["type"]):
            errors.append(f"{label}: hazard areas cannot be connected; they are not walkable.")
            continue
        pair = frozenset((a["id"], b["id"]))
        if pair in seen_pairs:
            errors.append(f"{label}: these components are already connected.")
            continue
        seen_pairs.add(pair)
        edge_type = raw.get("edge_type")
        if a["floor_id"] != b["floor_id"]:
            if a["type"] != "stair" or b["type"] != "stair":
                errors.append(f"{label}: only staircases can connect two floors.")
                continue
            if abs(levels[a["floor_id"]] - levels[b["floor_id"]]) != 1:
                errors.append(f"{label}: a staircase connection must join neighbouring floors.")
                continue
            edge_type = "stair"
        elif edge_type not in EDGE_TYPES or edge_type == "stair":
            edge_type = "corridor"
        distance = _number(raw.get("distance"), f"{label}: distance", errors, 0.1, 5000, allow_none=True)
        travel = _number(raw.get("travel_time"), f"{label}: travel time", errors, 0.1, 36000, allow_none=True)
        if distance is None and a["x"] is not None and b["x"] is not None \
                and a["y"] is not None and b["y"] is not None:
            distance = max(0.1, round(straight_line(a, b, levels), 2))
        if travel is None and distance is not None:
            travel = max(0.1, round(default_travel_time(distance, edge_type), 2))
        accessible = bool(raw.get("accessible", True)) and edge_type != "stair"
        clean_edges.append({
            "id": raw["id"], "source_id": a["id"], "target_id": b["id"], "edge_type": edge_type,
            "distance": distance, "travel_time": travel,
            "capacity": _number(raw.get("capacity"), f"{label}: capacity", errors, 1, 1000, True),
            "accessible": accessible, "directed": bool(raw.get("directed", False)),
        })

    if not errors:
        warnings = layout_warnings({"floors": floors, "nodes": clean_nodes, "edges": clean_edges})
    return clean_nodes, clean_edges, errors, warnings


def layout_warnings(layout: Dict) -> List[str]:
    """Disconnected or incomplete parts of a layout, in plain words."""
    warnings = []
    graph = build_graph(layout)
    exits = graph.open_exits()
    if not exits:
        warnings.append("This building has no emergency exit yet, so no route can be calculated.")
    touched = set()
    for arcs in graph.edges.values():
        touched.update((arcs[0].source, arcs[0].target))
    isolated = [n.name for n in graph.nodes.values() if n.id not in touched]
    if isolated:
        warnings.append(f"Not connected to anything: {_shorten(isolated)}.")
    if exits:
        safe = nodes_that_reach(graph, [e.id for e in exits])
        cut_off = [n.name for n in graph.of_type("room", "corridor", "stair")
                   if n.id not in safe and n.id in touched]
        if cut_off:
            warnings.append(f"No route to any exit from: {_shorten(cut_off)}.")
    return warnings


def _shorten(names, limit=6):
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def synthetic_building(node_count: int, seed: int = 7) -> tuple:
    """
    Random but reproducible building-like graph for performance tests.

    Floors are grids of up to 100 nodes, 6 m apart, joined by two staircases.
    Every connection has a random detour factor, so shortest-hop and
    lowest-cost routes differ. Returns (graph, start, [exits]).
    """
    if node_count < 4:
        raise ValueError("At least 4 nodes are needed.")
    rng = random.Random(seed)
    graph = Graph()
    per_floor = min(100, node_count)
    columns = max(2, int(math.sqrt(per_floor)))
    position = {}
    for i in range(node_count):
        level, index = divmod(i, per_floor)
        row, col = divmod(index, columns)
        position[(level, row, col)] = i
        graph.add_node(Node(i, type="corridor", x=col * 6 + rng.uniform(-1, 1),
                            y=row * 6 + rng.uniform(-1, 1), level=level, name=f"N{i}"))
    edge_id = 0

    def connect(u, v, kind="corridor"):
        nonlocal edge_id
        a, b = graph.nodes[u], graph.nodes[v]
        length = math.dist((a.x, a.y, a.z), (b.x, b.y, b.z)) * rng.uniform(1.0, 1.7)
        graph.add_edge(edge_id, u, v, length, None, rng.randint(4, 14), edge_type=kind)
        edge_id += 1

    for (level, row, col), i in position.items():
        right, below = position.get((level, row, col + 1)), position.get((level, row + 1, col))
        diagonal = position.get((level, row + 1, col + 1))
        if right is not None:
            connect(i, right)
        if below is not None:
            connect(i, below)
        if diagonal is not None and rng.random() < 0.15:
            connect(i, diagonal)
        for corner in ((0, 0), (0, columns - 1)):
            above = position.get((level + 1, row, col))
            if (row, col) == corner and above is not None:
                connect(i, above, "stair")
    # the two exits sit on the ground floor, the start is the last node created
    exits = [0, min(per_floor, node_count) - 2]
    for e in exits:
        graph.nodes[e].type = "exit"
        graph.nodes[e].capacity = 20
    return graph, node_count - 1, exits
