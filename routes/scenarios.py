"""scenarios.py - emergency scenarios, hazards, occupants and the route planner."""
from __future__ import annotations

from flask import Blueprint, g, render_template

from database.models import (SCENARIO_TYPES, Building, Edge, EmergencyScenario, Floor, OccupantGroup,
                             ScenarioHazard, db, iso, log_activity, utcnow)
from services.analysis import hazard_target, scenario_graphs, scenario_view
from simulation.exit_selector import evaluate_exits
from simulation.hazard_manager import HAZARD_TYPES, SEVERITY
from simulation.occupant_simulator import MAX_OCCUPANTS, PROFILES

from .buildings import ensure_active_scenario
from .helpers import (ApiError, body, choice, get_node, get_or_404, get_scenario, login_required, number, ok,
                      scenario_editor, text)

bp = Blueprint("scenarios", __name__)


@bp.get("/scenarios")
@login_required
def index():
    return render_template("scenarios.html", scenario_types=SCENARIO_TYPES, hazard_types=HAZARD_TYPES,
                           severities=SEVERITY, profiles=PROFILES)


@bp.get("/planner")
@login_required
def planner():
    return render_template("planner.html")


def scenario_row(s: EmergencyScenario) -> dict:
    return {"id": s.id, "name": s.name, "type": s.scenario_type, "type_label": s.type_label,
            "description": s.description, "building_id": s.building_id, "building": s.building.name,
            "floor_id": s.floor_id, "hazards": len(s.hazards), "occupants": s.occupant_total,
            "runs": len(s.results), "is_active": s.is_active, "updated_at": iso(s.updated_at)}


@bp.get("/api/scenarios")
@login_required
def list_scenarios():
    return ok(scenarios=[scenario_row(s) for s in EmergencyScenario.query.order_by(
        EmergencyScenario.building_id, EmergencyScenario.id)])


def read_scenario(data, building) -> dict:
    floor_id = data.get("floor_id") or None
    if floor_id is not None:
        floor = get_or_404(Floor, number(data, "floor_id", "Floor", integer=True), "Floor")
        if floor.building_id != building.id:
            raise ApiError("The floor does not belong to this building.")
        floor_id = floor.id
    return {"name": text(data, "name", "Scenario name"), "floor_id": floor_id,
            "scenario_type": choice(data, "type", "Scenario type", SCENARIO_TYPES, "fire"),
            "description": text(data, "description", "Description", required=False, maximum=1000)}


@bp.post("/api/scenarios")
@scenario_editor
def create():
    data = body()
    building = get_or_404(Building, number(data, "building_id", "Building", integer=True), "Building")
    scenario = EmergencyScenario(building_id=building.id, created_by=g.user.id, **read_scenario(data, building))
    db.session.add(scenario)
    log_activity(g.user, "scenario", f"Created scenario '{scenario.name}'")
    db.session.commit()
    ensure_active_scenario()
    return ok(scenario=scenario_row(scenario)), 201


@bp.get("/api/scenarios/<int:scenario_id>")
@login_required
def show(scenario_id):
    return ok(**scenario_view(get_or_404(EmergencyScenario, scenario_id, "Scenario")))


@bp.put("/api/scenarios/<int:scenario_id>")
@scenario_editor
def update(scenario_id):
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    for key, value in read_scenario(body(), scenario.building).items():
        setattr(scenario, key, value)
    log_activity(g.user, "scenario", f"Edited scenario '{scenario.name}'")
    db.session.commit()
    return ok(scenario=scenario_row(scenario))


@bp.delete("/api/scenarios/<int:scenario_id>")
@scenario_editor
def delete(scenario_id):
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    log_activity(g.user, "scenario", f"Deleted scenario '{scenario.name}'")
    db.session.delete(scenario)
    db.session.commit()
    ensure_active_scenario()
    return ok()


@bp.post("/api/scenarios/<int:scenario_id>/activate")
@scenario_editor
def activate(scenario_id):
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    EmergencyScenario.query.update({"is_active": False})
    scenario.is_active = True
    log_activity(g.user, "scenario", f"Made '{scenario.name}' the active scenario")
    db.session.commit()
    return ok()


@bp.post("/api/scenarios/<int:scenario_id>/reset")
@scenario_editor
def reset(scenario_id):
    """Remove all hazards: the building is fully available again."""
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    scenario.hazards = []
    scenario.updated_at = utcnow()
    log_activity(g.user, "scenario", f"Cleared all hazards of '{scenario.name}'")
    db.session.commit()
    return ok(**scenario_view(scenario))


@bp.get("/api/scenarios/<int:scenario_id>/impact")
@login_required
def impact(scenario_id):
    """Which rooms get a different exit, a slower route or no route because of the hazards?"""
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    base, effect = scenario_graphs(scenario)
    rows, unchanged = [], 0
    for room in base.of_type("room"):
        before = evaluate_exits(base, room.id)["recommended"]
        after = evaluate_exits(effect.graph, room.id)["recommended"]
        if before and after and before["exit_id"] == after["exit_id"] and before["score"] == after["score"]:
            unchanged += 1
            continue
        if not before and not after:
            continue
        rows.append({"room_id": room.id, "room": room.name, "level": room.level,
                     "before": {"exit": before["exit_name"], "time": before["score"]} if before else None,
                     "after": {"exit": after["exit_name"], "time": after["score"]} if after else None})
    rows.sort(key=lambda r: (r["after"] is not None, -(r["after"] or r["before"])["time"]))
    return ok(changed=rows, unchanged=unchanged, open_exits=len(effect.graph.open_exits()),
              exits=len(base.of_type("exit")))


# -- hazards ----------------------------------------------------------------
def read_hazard(data, scenario) -> dict:
    """Validate a hazard and make sure its target fits its type."""
    building = scenario.building
    kind = choice(data, "type", "Hazard type", HAZARD_TYPES)
    values = {
        "hazard_type": kind, "node_id": None, "edge_id": None, "floor_id": None, "x": None, "y": None,
        "severity": number(data, "severity", "Severity", minimum=1, maximum=4, default=3, integer=True),
        "activation_time": number(data, "activation_time", "Activation time", minimum=0, maximum=3600, default=0),
        "radius": number(data, "radius", "Radius", minimum=0, maximum=100, default=0),
        "is_active": bool(data.get("is_active", True)), "capacity_limit": None}
    if data.get("edge_id") is not None:
        edge = get_or_404(Edge, number(data, "edge_id", "Connection", integer=True), "Connection")
        if edge.building_id != building.id:
            raise ApiError("The connection does not belong to this building.")
        if kind in ("blocked_exit", "stair_unavailable"):
            raise ApiError(f"'{HAZARD_TYPES[kind]}' must be placed on "
                           f"{'an exit' if kind == 'blocked_exit' else 'a staircase'}, not on a connection.")
        values["edge_id"], values["radius"] = edge.id, 0
    elif data.get("node_id") is not None:
        allowed = {"blocked_corridor": ("corridor",), "blocked_exit": ("exit",), "stair_unavailable": ("stair",),
                   "capacity_limit": ("exit", "stair", "corridor", "room"),
                   }.get(kind, ("room", "corridor", "stair", "exit"))
        node = get_node(data, "node_id", "Hazard location", building, allowed)
        values["node_id"] = node.id
        if kind not in ("fire", "smoke"):
            values["radius"] = 0
    else:
        if kind not in ("fire", "smoke"):
            raise ApiError("Select the component on the plan that this hazard affects.")
        floor = get_or_404(Floor, number(data, "floor_id", "Floor", integer=True), "Floor")
        if floor.building_id != building.id:
            raise ApiError("The floor does not belong to this building.")
        values.update(floor_id=floor.id, x=number(data, "x", "X", minimum=0, maximum=floor.width),
                      y=number(data, "y", "Y", minimum=0, maximum=floor.height))
        if values["radius"] <= 0:
            raise ApiError("A zone needs a radius larger than 0.")
    if kind == "capacity_limit":
        values["capacity_limit"] = number(data, "capacity", "Capacity limit", minimum=1, maximum=1000, integer=True)
    return values


@bp.post("/api/scenarios/<int:scenario_id>/hazards")
@scenario_editor
def add_hazard(scenario_id):
    scenario = get_or_404(EmergencyScenario, scenario_id, "Scenario")
    if len(scenario.hazards) >= 100:
        raise ApiError("A scenario can have at most 100 hazards.")
    hazard = ScenarioHazard(**read_hazard(body(), scenario))
    scenario.hazards.append(hazard)
    scenario.updated_at = utcnow()
    db.session.flush()
    log_activity(g.user, "hazard", f"{HAZARD_TYPES[hazard.hazard_type]} at {hazard_target(hazard)}")
    db.session.commit()
    return ok(hazard_id=hazard.id, **scenario_view(scenario)), 201


@bp.put("/api/hazards/<int:hazard_id>")
@scenario_editor
def update_hazard(hazard_id):
    hazard = get_or_404(ScenarioHazard, hazard_id, "Hazard")
    for key, value in read_hazard(body(), hazard.scenario).items():
        setattr(hazard, key, value)
    hazard.scenario.updated_at = utcnow()
    db.session.commit()
    return ok(**scenario_view(hazard.scenario))


@bp.post("/api/hazards/<int:hazard_id>/toggle")
@scenario_editor
def toggle_hazard(hazard_id):
    hazard = get_or_404(ScenarioHazard, hazard_id, "Hazard")
    hazard.is_active = not hazard.is_active
    hazard.scenario.updated_at = utcnow()
    log_activity(g.user, "hazard", f"{'Activated' if hazard.is_active else 'Deactivated'} "
                                   f"{HAZARD_TYPES[hazard.hazard_type].lower()} at {hazard_target(hazard)}")
    db.session.commit()
    return ok(**scenario_view(hazard.scenario))


@bp.delete("/api/hazards/<int:hazard_id>")
@scenario_editor
def delete_hazard(hazard_id):
    hazard = get_or_404(ScenarioHazard, hazard_id, "Hazard")
    scenario = hazard.scenario
    log_activity(g.user, "hazard", f"Removed {HAZARD_TYPES[hazard.hazard_type].lower()} at {hazard_target(hazard)}")
    scenario.hazards.remove(hazard)
    scenario.updated_at = utcnow()
    db.session.commit()
    return ok(**scenario_view(scenario))


# -- occupants ----------------------------------------------------------------
def store_groups(scenario, groups: list[dict]) -> None:
    total = sum(x["count"] for x in groups)
    if total > MAX_OCCUPANTS:
        raise ApiError(f"The simulation is limited to {MAX_OCCUPANTS} occupants (you entered {total}).")
    scenario.occupants = []
    db.session.flush()
    scenario.occupants = [OccupantGroup(**x) for x in groups]
    scenario.updated_at = utcnow()
    db.session.commit()


@bp.put("/api/scenarios/<int:scenario_id>/occupants")
@scenario_editor
def save_occupants(scenario_id):
    scenario, data = get_or_404(EmergencyScenario, scenario_id, "Scenario"), body()
    rows = data.get("groups")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ApiError("Send the occupants as a list of groups.")
    merged = {}
    for row in rows:
        node = get_node(row, "node_id", "Room", scenario.building, ("room", "corridor"))
        profile = choice(row, "profile", "Occupant profile", PROFILES)
        if (node.id, profile) in merged:
            raise ApiError(f"{node.name} already has a '{PROFILES[profile]['label']}' group. Change its count instead.")
        merged[(node.id, profile)] = {
            "node_id": node.id, "profile": profile,
            "count": number(row, "count", f"Count for {node.name}", minimum=1, maximum=MAX_OCCUPANTS, integer=True),
            "walking_speed": number(row, "speed", "Walking speed", minimum=0.1, maximum=5,
                                    default=PROFILES[profile]["speed"]),
            "pre_movement_delay": number(row, "delay", "Pre-movement delay", minimum=0, maximum=1800,
                                         default=PROFILES[profile]["delay"])}
    store_groups(scenario, list(merged.values()))
    return ok(**scenario_view(scenario))


def share_out(total: int, weights: list[float]) -> list[int]:
    """Largest-remainder apportionment: whole numbers that add up to exactly `total`."""
    whole = sum(weights)
    exact = [total * w / whole for w in weights]
    counts = [int(x) for x in exact]
    by_remainder = sorted(range(len(weights)), key=lambda i: exact[i] - counts[i], reverse=True)
    for i in by_remainder[:total - sum(counts)]:
        counts[i] += 1
    return counts


@bp.post("/api/scenarios/<int:scenario_id>/occupants/distribute")
@scenario_editor
def distribute(scenario_id):
    """Spread a total over all rooms in proportion to their capacity and a profile mix in percent."""
    scenario, data = get_or_404(EmergencyScenario, scenario_id, "Scenario"), body()
    total = number(data, "total", "Total occupants", minimum=1, maximum=MAX_OCCUPANTS, integer=True)
    mix = data.get("mix") if isinstance(data.get("mix"), dict) else {}
    percent = {p: number(mix, p, PROFILES[p]["label"], minimum=0, maximum=100, default=0) for p in PROFILES}
    if abs(sum(percent.values()) - 100) > 0.01:
        raise ApiError("The profile percentages must add up to 100.")
    rooms = [n for n in scenario.building.nodes if n.type == "room"]
    if not rooms:
        raise ApiError("This building has no rooms to place occupants in.")
    per_room = share_out(total, [r.max_occupancy or 1 for r in rooms])
    remaining = dict(zip(PROFILES, share_out(total, [percent[p] or 0 for p in PROFILES])))
    # walk through the rooms and hand out profiles evenly over the whole building
    sequence, placed = [], {p: 0 for p in PROFILES}
    for i in range(total):
        p = max(remaining, key=lambda q: remaining[q] * (i + 1) / total - placed[q])
        placed[p] += 1
        sequence.append(p)
    groups, cursor = [], 0
    for room, count in zip(rooms, per_room):
        part = sequence[cursor:cursor + count]
        cursor += count
        for p in PROFILES:
            if part.count(p):
                groups.append({"node_id": room.id, "profile": p, "count": part.count(p),
                               "walking_speed": PROFILES[p]["speed"], "pre_movement_delay": PROFILES[p]["delay"]})
    store_groups(scenario, groups)
    return ok(**scenario_view(scenario))


# -- multi-exit selection -------------------------------------------------------
@bp.post("/api/routes/recommend")
@login_required
def recommend():
    data = body()
    scenario = get_scenario(data)
    start = get_node(data, "start_id", "Starting location", scenario.building, ("room", "corridor", "stair"))
    _, effect = scenario_graphs(scenario)
    return ok(**evaluate_exits(
        effect.graph, start.id, accessible_only=bool(data.get("accessible_only")),
        group_size=number(data, "group_size", "Group size", minimum=1, maximum=MAX_OCCUPANTS, default=1, integer=True),
        algorithm=choice(data, "algorithm", "Algorithm", ("bfs", "dijkstra", "astar"), "dijkstra")))
