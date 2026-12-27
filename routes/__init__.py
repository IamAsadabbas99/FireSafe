"""Flask blueprints: HTML pages and the JSON REST API."""
from .algorithms import bp as algorithms_bp
from .auth import bp as auth_bp
from .buildings import bp as buildings_bp
from .dashboard import bp as dashboard_bp
from .reports import bp as reports_bp
from .scenarios import bp as scenarios_bp
from .simulations import bp as simulations_bp

BLUEPRINTS = (auth_bp, dashboard_bp, buildings_bp, scenarios_bp, algorithms_bp, simulations_bp, reports_bp)
