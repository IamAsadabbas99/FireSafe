"""reports.py - PDF report generation, listing and download."""
from __future__ import annotations

import secrets
from pathlib import Path

from flask import Blueprint, current_app, g, render_template, send_from_directory

from database.models import GeneratedReport, SimulationResult, db, iso, log_activity
from services.pdf_report import build_report

from .helpers import (ApiError, body, get_or_404, login_required, number, ok, scenario_editor)

bp = Blueprint("reports", __name__)


@bp.get("/reports")
@login_required
def index():
    return render_template("reports.html")


def report_row(r: GeneratedReport) -> dict:
    return {"id": r.id, "title": r.title, "size_kb": round(r.size_bytes / 1024), "created_at": iso(r.created_at),
            "user": r.user.full_name if r.user else "System", "result_id": r.result_id,
            "available": (Path(current_app.config["REPORT_DIR"]) / r.filename).is_file()}


@bp.get("/api/reports")
@login_required
def list_reports():
    return ok(reports=[report_row(r) for r in GeneratedReport.query.order_by(GeneratedReport.id.desc()).limit(200)])


@bp.post("/api/reports")
@login_required
def create():
    result = get_or_404(SimulationResult, number(body(), "result_id", "Simulation result", integer=True), "Result")
    folder = Path(current_app.config["REPORT_DIR"])
    folder.mkdir(exist_ok=True)
    # the name is generated here and never taken from user input
    filename = f"firesafe_report_{result.id}_{secrets.token_hex(4)}.pdf"
    try:
        build_report(result, folder / filename)
    except OSError as error:
        raise ApiError(f"The report could not be written to disk: {error.strerror}.", 500) from None
    report = GeneratedReport(result_id=result.id, user_id=g.user.id, filename=filename,
                             title=f"{result.scenario.building.name} \u2013 {result.scenario.name}"[:200],
                             size_bytes=(folder / filename).stat().st_size)
    db.session.add(report)
    log_activity(g.user, "report", f"Generated a PDF report for '{result.scenario.name}'")
    db.session.commit()
    return ok(report=report_row(report)), 201


@bp.get("/reports/<int:report_id>/download")
@login_required
def download(report_id):
    report = get_or_404(GeneratedReport, report_id, "Report")
    return send_from_directory(current_app.config["REPORT_DIR"], report.filename, as_attachment=True,
                               download_name=f"FireSafe report {report.id}.pdf", mimetype="application/pdf")


@bp.delete("/api/reports/<int:report_id>")
@scenario_editor
def delete(report_id):
    report = get_or_404(GeneratedReport, report_id, "Report")
    (Path(current_app.config["REPORT_DIR"]) / report.filename).unlink(missing_ok=True)
    db.session.delete(report)
    db.session.commit()
    return ok()
