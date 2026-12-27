"""simulations.py - occupant simulation, stored results and their pages."""
from __future__ import annotations

from flask import Blueprint, g, render_template

from database.models import SimulationResult, User, db, iso, log_activity
from services.analysis import ALGORITHM_NAMES
from services.simulation_service import run_simulation
from simulation.occupant_simulator import MAX_OCCUPANTS, PROFILES, STRATEGIES

from .dashboard import result_row
from .helpers import (ApiError, body, choice, get_node, get_or_404, get_scenario, login_required, number, ok,
                      scenario_editor)

bp = Blueprint("simulations", __name__)


@bp.get("/simulation")
@login_required
def index():
    return render_template("simulation.html", profiles=PROFILES, strategies=STRATEGIES, max_occupants=MAX_OCCUPANTS)


@bp.get("/results")
@login_required
def results():
    return render_template("results.html", result=None)


@bp.get("/results/<int:result_id>")
@login_required
def result_detail(result_id):
    return render_template("results.html", result=get_or_404(SimulationResult, result_id, "Result"))


@bp.post("/api/simulations")
@scenario_editor
def create():
    data = body()
    scenario = get_scenario(data)
    focus_id = None
    if data.get("focus_id"):
        focus_id = get_node(data, "focus_id", "Room for the route report", scenario.building,
                            ("room", "corridor")).id
    try:
        row = run_simulation(
            g.user, scenario, focus_id=focus_id,
            algorithm=choice(data, "algorithm", "Algorithm", ("bfs", "dijkstra", "astar"), "dijkstra"),
            strategy=choice(data, "strategy", "Exit strategy", STRATEGIES, "balanced"),
            max_time=number(data, "max_time", "Time limit", minimum=60, maximum=7200, default=1800),
            delay_spread=number(data, "delay_spread", "Delay spread", minimum=0, maximum=600, default=20))
    except ValueError as error:
        db.session.rollback()
        raise ApiError(str(error)) from None
    db.session.commit()
    return ok(id=row.id, result=row.data), 201


@bp.get("/api/simulations")
@login_required
def list_results():
    rows = SimulationResult.query.order_by(SimulationResult.id.desc()).limit(200)
    return ok(results=[result_row(r) for r in rows])


@bp.get("/api/simulations/<int:result_id>")
@login_required
def show(result_id):
    row = get_or_404(SimulationResult, result_id, "Result")
    user = db.session.get(User, row.user_id) if row.user_id else None
    return ok(id=row.id, row={**result_row(row), "user": user.full_name if user else "System",
                              "algorithm_name": ALGORITHM_NAMES[row.algorithm],
                              "scenario_id": row.scenario_id, "created_at": iso(row.created_at)}, result=row.data)


@bp.delete("/api/simulations/<int:result_id>")
@scenario_editor
def delete(result_id):
    row = get_or_404(SimulationResult, result_id, "Result")
    log_activity(g.user, "simulation", f"Deleted simulation result {row.id}")
    db.session.delete(row)
    db.session.commit()
    return ok()
