"""
app.py - FireSafe entry point.

    python app.py            start on http://127.0.0.1:5000
    python app.py --init-db  create the database and demo data, then stop
    python app.py --reset-db delete the local database, then create it again
"""
from __future__ import annotations

import mimetypes
import os
import sys
import time
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from config import INSTANCE_DIR, Config, load_secret_key
from database.demo_data import create_demo_building, seed_users
from database.models import Building, EmergencyScenario, User, db
from routes import BLUEPRINTS
from routes.helpers import ApiError, wants_json

csrf = CSRFProtect()

# On some Windows PCs the registry maps .js to text/plain, which browsers refuse to run.
for extension, kind in ((".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml"),
                        (".woff2", "font/woff2")):
    mimetypes.add_type(kind, extension)


def create_app(config=Config, seed_runs: bool = True) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key()
    INSTANCE_DIR.mkdir(exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    for blueprint in BLUEPRINTS:
        app.register_blueprint(blueprint)
    register_errors(app)
    register_security(app)

    @app.context_processor
    def shared_values():
        return {"user": getattr(g, "user", None), "asset_version": asset_version}

    asset_version = int(max(p.stat().st_mtime for p in Path(app.static_folder).rglob("*") if p.is_file()))
    with app.app_context():
        initialise_database(app, seed_runs and not app.config.get("TESTING"))
    return app


def initialise_database(app: Flask, seed_runs: bool) -> None:
    """Create missing tables. On a brand-new database also add the demo content."""
    db.create_all()
    if User.query.first() is not None or not app.config["SEED_DEMO"]:
        return
    seed_users()
    admin = User.query.filter_by(username="admin").first()
    if Building.query.first() is None:
        create_demo_building(admin)
    db.session.commit()
    if seed_runs:
        # fill the dashboard by really running each sample scenario once
        from services.simulation_service import run_simulation
        print("First start: running the sample scenarios once ...", flush=True)
        for scenario in EmergencyScenario.query.order_by(EmergencyScenario.id):
            run_simulation(admin, scenario)
        db.session.commit()


def register_errors(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def api_error(error):
        db.session.rollback()
        return jsonify({"ok": False, "error": str(error), "details": error.details}), error.status

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        message = "This form has expired. Reload the page and try again."
        if wants_json():
            return jsonify({"ok": False, "error": message}), 400
        return render_template("error.html", code=400, title="Form expired", message=message), 400

    @app.errorhandler(IntegrityError)
    def integrity_error(error):
        db.session.rollback()
        app.logger.warning("Integrity error: %s", error.orig)
        message = "This change conflicts with existing data and was not saved."
        if wants_json():
            return jsonify({"ok": False, "error": message}), 409
        return render_template("error.html", code=409, title="Not saved", message=message), 409

    messages = {
        403: ("No access", "Your role does not include this page. Ask a system administrator to change it."),
        404: ("Page not found", "This page does not exist, or the item was deleted."),
        405: ("Not allowed", "This action is not available here."),
        413: ("Too large", "The data you sent is too large."),
    }

    @app.errorhandler(HTTPException)
    def http_error(error):
        title, message = messages.get(error.code, (error.name, error.description))
        if wants_json():
            return jsonify({"ok": False, "error": message}), error.code
        return render_template("error.html", code=error.code, title=title, message=message), error.code

    @app.errorhandler(Exception)
    def unexpected(error):
        db.session.rollback()
        app.logger.exception("Unexpected error on %s", request.path)
        message = "Something went wrong on the server. The details are in the terminal window."
        if wants_json():
            return jsonify({"ok": False, "error": message}), 500
        return render_template("error.html", code=500, title="Server error", message=message), 500


def register_security(app: Flask) -> None:
    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def main() -> None:
    if "--reset-db" in sys.argv:
        database = INSTANCE_DIR / "firesafe.db"
        if database.exists():
            backup = INSTANCE_DIR / f"firesafe-{time.strftime('%Y%m%d-%H%M%S')}.bak"
            database.rename(backup)
            print(f"Old database kept as {backup.name}")
    app = create_app()
    if "--reset-db" in sys.argv or "--init-db" in sys.argv:
        print("Database ready: instance/firesafe.db")
        return
    port = int(os.environ.get("PORT", "5000"))
    print(f"\n  FireSafe is running at http://127.0.0.1:{port}   (press Ctrl+C to stop)\n", flush=True)
    app.run(host="127.0.0.1", port=port, debug=os.environ.get("FIRESAFE_DEBUG") == "1", threaded=True)


if __name__ == "__main__":
    main()
