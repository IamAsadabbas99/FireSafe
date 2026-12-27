"""dashboard.py - overview page and its live figures."""
from __future__ import annotations

from flask import Blueprint, render_template
from sqlalchemy import func

from database.models import (ActivityLog, AlgorithmExecution, Building, EmergencyScenario, Floor, Node,
                             SimulationResult, db, iso)
from services.analysis import ALGORITHM_NAMES, scenario_graphs

from .helpers import login_required, ok

bp = Blueprint("dashboard", __name__)


@bp.get("/")
@login_required
def index():
    return render_template("dashboard.html")


@bp.get("/api/dashboard")
@login_required
def summary():
    count = lambda model, *where: db.session.query(func.count(model.id)).filter(*where).scalar()
    totals = db.session.query(func.coalesce(func.sum(SimulationResult.total_occupants), 0),
                              func.coalesce(func.sum(SimulationResult.evacuated), 0),
                              func.coalesce(func.sum(SimulationResult.remaining), 0),
                              func.avg(SimulationResult.average_time)).one()
    active = EmergencyScenario.query.filter_by(is_active=True).first()
    active_info = None
    if active:
        _, effect = scenario_graphs(active)
        latest = (SimulationResult.query.filter_by(scenario_id=active.id)
                  .order_by(SimulationResult.id.desc()).first())
        active_info = {
            "id": active.id, "name": active.name, "building": active.building.name, "building_id": active.building_id,
            "type_label": active.type_label, "description": active.description,
            "blocked_corridors": len(effect.blocked_edges), "hazards": len(effect.applied),
            "open_exits": len(effect.graph.open_exits()), "exits": len(effect.graph.of_type("exit")),
            "occupants": active.occupant_total, "latest": result_row(latest) if latest else None}

    performance = [
        {"algorithm": a, "name": ALGORITHM_NAMES[a], "runs": runs, "mean_ms": ms, "nodes": nodes}
        for a, runs, ms, nodes in db.session.query(
            AlgorithmExecution.algorithm, func.count(AlgorithmExecution.id),
            func.avg(AlgorithmExecution.execution_ms), func.avg(AlgorithmExecution.nodes_visited))
        .group_by(AlgorithmExecution.algorithm)]
    order = list(ALGORITHM_NAMES)
    performance.sort(key=lambda r: order.index(r["algorithm"]))

    return ok(
        totals={
            "buildings": count(Building), "floors": count(Floor), "rooms": count(Node, Node.type == "room"),
            "exits": count(Node, Node.type == "exit"), "scenarios": count(EmergencyScenario),
            "simulations": count(SimulationResult), "executions": count(AlgorithmExecution),
            "blocked_corridors": active_info["blocked_corridors"] if active_info else 0,
            "occupants": totals[0], "evacuated": totals[1], "remaining": totals[2],
            "average_time": round(totals[3], 1) if totals[3] is not None else None},
        active=active_info, performance=performance,
        simulations=[result_row(r) for r in SimulationResult.query.order_by(SimulationResult.id.desc()).limit(6)],
        buildings=[{"id": b.id, "name": b.name, "floors": len(b.floors),
                    "rooms": sum(n.type == "room" for n in b.nodes), "updated_at": iso(b.updated_at)}
                   for b in Building.query.order_by(Building.updated_at.desc()).limit(4)],
        scenarios=[{"id": s.id, "name": s.name, "type_label": s.type_label, "building": s.building.name,
                    "hazards": len(s.hazards), "is_active": s.is_active}
                   for s in EmergencyScenario.query.order_by(EmergencyScenario.updated_at.desc(),
                                                             EmergencyScenario.id).limit(5)],
        activity=[{"category": a.category, "message": a.message, "created_at": iso(a.created_at),
                   "user": a.user.full_name if a.user else "System"}
                  for a in ActivityLog.query.order_by(ActivityLog.id.desc()).limit(8)])


def result_row(r: SimulationResult) -> dict:
    return {"id": r.id, "scenario": r.scenario.name, "building": r.scenario.building.name,
            "algorithm": ALGORITHM_NAMES[r.algorithm], "status": r.status, "total": r.total_occupants,
            "evacuated": r.evacuated, "remaining": r.remaining, "completion_time": r.completion_time,
            "average_time": r.average_time, "max_flow": r.max_flow, "created_at": iso(r.created_at)}
