"""buildings.py - building CRUD, duplication, demo data and the floor-plan editor API."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, url_for

from database.demo_data import DEMO_BUILDING_NAME, create_demo_building
from database.models import Building, Edge, EmergencyScenario, Floor, Node, db, iso, log_activity, utcnow
from graph.graph_builder import build_graph, layout_warnings, validate_layout

from .helpers import ApiError, body, building_editor, choice, get_or_404, login_required, number, ok, text

bp = Blueprint("buildings", __name__)

BUILDING_TYPES = ("University", "School", "Hospital", "Office", "Residential", "Shopping centre", "Other")


def building_row(b: Building) -> dict:
    kinds = [n.type for n in b.nodes]
    return {"id": b.id, "name": b.name, "address": b.address, "building_type": b.building_type,
            "description": b.description, "floors": len(b.floors), "rooms": kinds.count("room"),
            "exits": kinds.count("exit"), "stairs": kinds.count("stair"), "nodes": len(b.nodes) - kinds.count("hazard_area"),
            "edges": len(b.edges), "scenarios": len(b.scenarios), "updated_at": iso(b.updated_at)}


@bp.get("/buildings")
@login_required
def index():
    return render_template("buildings.html", building_types=BUILDING_TYPES)


@bp.get("/buildings/<int:building_id>/editor")
@login_required
def editor(building_id):
    building = get_or_404(Building, building_id, "Building")
    return render_template("building_editor.html", building=building, can_edit=g.user.can_edit_buildings)


@bp.get("/api/buildings")
@login_required
def list_buildings():
    return ok(buildings=[building_row(b) for b in Building.query.order_by(Building.name)])


def read_details(data) -> dict:
    return {"name": text(data, "name", "Building name"),
            "address": text(data, "address", "Address", required=False, maximum=200),
            "building_type": choice(data, "building_type", "Building type", BUILDING_TYPES, "University"),
            "description": text(data, "description", "Description", required=False, maximum=1000)}


def read_floor(data) -> dict:
    return {"name": text(data, "name", "Floor name", maximum=60),
            "width": number(data, "width", "Floor width", minimum=10, maximum=300),
            "height": number(data, "height", "Floor depth", minimum=10, maximum=300)}


@bp.post("/api/buildings")
@building_editor
def create():
    data = body()
    building = Building(owner_id=g.user.id, **read_details(data))
    count = number(data, "floor_count", "Number of floors", minimum=1, maximum=20, default=1, integer=True)
    width = number(data, "width", "Floor width", minimum=10, maximum=300, default=60)
    height = number(data, "height", "Floor depth", minimum=10, maximum=300, default=36)
    building.floors = [Floor(level=i, name="Ground Floor" if i == 0 else f"Floor {i}", width=width, height=height)
                       for i in range(count)]
    db.session.add(building)
    log_activity(g.user, "building", f"Created building '{building.name}'")
    db.session.commit()
    return ok(building=building_row(building)), 201


@bp.put("/api/buildings/<int:building_id>")
@building_editor
def update(building_id):
    building = get_or_404(Building, building_id, "Building")
    for key, value in read_details(body()).items():
        setattr(building, key, value)
    log_activity(g.user, "building", f"Edited details of '{building.name}'")
    db.session.commit()
    return ok(building=building_row(building))


@bp.delete("/api/buildings/<int:building_id>")
@building_editor
def delete(building_id):
    building = get_or_404(Building, building_id, "Building")
    log_activity(g.user, "building", f"Deleted building '{building.name}'")
    db.session.delete(building)
    db.session.commit()
    ensure_active_scenario()
    return ok()


def ensure_active_scenario() -> None:
    """The dashboard needs one active scenario; pick the oldest if none is left."""
    if EmergencyScenario.query.filter_by(is_active=True).first() is None:
        first = EmergencyScenario.query.order_by(EmergencyScenario.id).first()
        if first:
            first.is_active = True
            db.session.commit()


@bp.post("/api/buildings/<int:building_id>/duplicate")
@building_editor
def duplicate(building_id):
    """Copy floors, nodes and edges. Scenarios stay with the original."""
    source = get_or_404(Building, building_id, "Building")
    copy = Building(name=f"{source.name[:90]} (copy)", address=source.address, building_type=source.building_type,
                    description=source.description, owner_id=g.user.id)
    db.session.add(copy)
    db.session.flush()
    floors, nodes = {}, {}
    for f in source.floors:
        floors[f.id] = Floor(building_id=copy.id, level=f.level, name=f.name, width=f.width, height=f.height)
        db.session.add(floors[f.id])
    db.session.flush()
    for n in source.nodes:
        values = n.to_dict()
        old_id, floor_id = values.pop("id"), values.pop("floor_id")
        nodes[old_id] = Node(building_id=copy.id, floor_id=floors[floor_id].id, **values)
        db.session.add(nodes[old_id])
    db.session.flush()
    for e in source.edges:
        values = e.to_dict()
        values.pop("id")
        values["source_id"], values["target_id"] = nodes[e.source_id].id, nodes[e.target_id].id
        db.session.add(Edge(building_id=copy.id, **values))
    log_activity(g.user, "building", f"Duplicated '{source.name}'")
    db.session.commit()
    db.session.refresh(copy)
    return ok(building=building_row(copy)), 201


@bp.post("/api/buildings/demo")
@building_editor
def load_demo():
    names = {b.name for b in Building.query.filter(Building.name.like(f"{DEMO_BUILDING_NAME}%"))}
    name, n = DEMO_BUILDING_NAME, 2
    while name in names:
        name, n = f"{DEMO_BUILDING_NAME} ({n})", n + 1
    building = create_demo_building(g.user, name)
    db.session.commit()
    return ok(building=building_row(building)), 201


@bp.get("/api/buildings/<int:building_id>/layout")
@login_required
def layout(building_id):
    data = get_or_404(Building, building_id, "Building").layout()
    return ok(**data, warnings=layout_warnings(data))


@bp.put("/api/buildings/<int:building_id>/layout")
@building_editor
def save_layout(building_id):
    """
    Store an edited layout. Existing rows are updated in place, so hazards and
    occupants keep pointing at the right components; new items use negative ids.
    """
    building, data = get_or_404(Building, building_id, "Building"), body()
    raw_nodes, raw_edges = data.get("nodes"), data.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ApiError("The layout must contain a list of components and a list of connections.")
    if len(raw_nodes) > 2000 or len(raw_edges) > 6000:
        raise ApiError("This layout is too large (limit: 2000 components, 6000 connections).")
    if any(not isinstance(i, dict) or not isinstance(i.get("id"), int) or isinstance(i.get("id"), bool)
           for i in raw_nodes + raw_edges):
        raise ApiError("Every component and connection needs a numeric identifier.")

    nodes, edges, errors, warnings = validate_layout([f.to_dict() for f in building.floors], raw_nodes, raw_edges)
    if errors:
        raise ApiError(errors[0], details=errors[:20])

    old_nodes, old_edges = {n.id: n for n in building.nodes}, {e.id: e for e in building.edges}
    keep_nodes, keep_edges = {n["id"] for n in nodes}, {e["id"] for e in edges}
    if any(i > 0 and i not in old_nodes for i in keep_nodes) or any(i > 0 and i not in old_edges for i in keep_edges):
        raise ApiError("This layout was changed somewhere else. Reload the editor and try again.", 409)

    with db.session.no_autoflush:
        for edge_id, edge in old_edges.items():
            if edge_id not in keep_edges:
                building.edges.remove(edge)
        db.session.flush()
        for node_id, node in old_nodes.items():
            if node_id not in keep_nodes:
                building.nodes.remove(node)
        db.session.flush()
        # two-step rename so that swapping the codes of two nodes cannot collide
        for n in nodes:
            if n["id"] > 0 and old_nodes[n["id"]].code != n["code"]:
                old_nodes[n["id"]].code = f"~{n['id']}"
        db.session.flush()
        ids = {}
        for n in nodes:
            values = {k: v for k, v in n.items() if k != "id"}
            row = old_nodes.get(n["id"]) if n["id"] > 0 else Node(building_id=building.id)
            for key, value in values.items():
                setattr(row, key, value)
            if n["id"] < 0:
                building.nodes.append(row)
            ids[n["id"]] = row
        db.session.flush()
        # drop re-routed edges first: (source, target) is unique
        for e in edges:
            values = {k: v for k, v in e.items() if k != "id"}
            values["source_id"], values["target_id"] = ids[e["source_id"]].id, ids[e["target_id"]].id
            row = old_edges.get(e["id"]) if e["id"] > 0 else Edge(building_id=building.id)
            for key, value in values.items():
                setattr(row, key, value)
            if e["id"] < 0:
                building.edges.append(row)
        building.updated_at = utcnow()
        log_activity(g.user, "building", f"Saved the layout of '{building.name}'")
        db.session.commit()
    db.session.expire_all()
    saved = get_or_404(Building, building_id, "Building").layout()
    graph = build_graph(saved)
    return ok(**saved, warnings=warnings, graph={"vertices": graph.vertex_count, "edges": graph.edge_count})


# -- floors ----------------------------------------------------------------
@bp.post("/api/buildings/<int:building_id>/floors")
@building_editor
def add_floor(building_id):
    building = get_or_404(Building, building_id, "Building")
    if len(building.floors) >= 20:
        raise ApiError("A building can have at most 20 floors.")
    level = max((f.level for f in building.floors), default=-1) + 1
    floor = Floor(building_id=building.id, level=level, **read_floor(body()))
    db.session.add(floor)
    building.updated_at = utcnow()
    log_activity(g.user, "building", f"Added '{floor.name}' to '{building.name}'")
    db.session.commit()
    return ok(floor=floor.to_dict()), 201


@bp.put("/api/floors/<int:floor_id>")
@building_editor
def update_floor(floor_id):
    floor, values = get_or_404(Floor, floor_id, "Floor"), read_floor(body())
    outside = Node.query.filter(Node.floor_id == floor.id,
                                (Node.x > values["width"]) | (Node.y > values["height"])).count()
    if outside:
        raise ApiError(f"{outside} component(s) would fall outside the new floor size. Move them first.")
    for key, value in values.items():
        setattr(floor, key, value)
    floor.building.updated_at = utcnow()
    db.session.commit()
    return ok(floor=floor.to_dict())


@bp.delete("/api/floors/<int:floor_id>")
@building_editor
def delete_floor(floor_id):
    floor = get_or_404(Floor, floor_id, "Floor")
    building = floor.building
    if len(building.floors) == 1:
        raise ApiError("A building needs at least one floor.")
    if floor.level != max(f.level for f in building.floors):
        raise ApiError("Only the top floor can be deleted, so the remaining floors stay connected.")
    log_activity(g.user, "building", f"Deleted '{floor.name}' from '{building.name}'")
    db.session.delete(floor)
    building.updated_at = utcnow()
    db.session.commit()
    return ok()


@bp.get("/buildings/<int:building_id>")
@login_required
def show(building_id):
    return redirect(url_for("buildings.editor", building_id=building_id))
