"""helpers.py - access control and input validation shared by all routes."""
from __future__ import annotations

import math
from functools import wraps

from flask import abort, g, jsonify, redirect, request, url_for

from database.models import Building, EmergencyScenario, Node, db


class ApiError(ValueError):
    """Raised for invalid input; turned into a JSON error by app.py."""

    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.status = status
        self.details = details or []


def wants_json() -> bool:
    return request.path.startswith("/api/")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if wants_json():
                raise ApiError("Your session has ended. Sign in again.", 401)
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    """Allow only the listed roles. Everyone else gets 403, on pages and API alike."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user.role not in roles:
                if wants_json():
                    raise ApiError(f"Your role ({g.user.role_label}) is not allowed to do this.", 403)
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


building_editor = roles_required("system_admin", "building_admin")
scenario_editor = roles_required("system_admin", "building_admin", "safety_officer")
system_admin = roles_required("system_admin")


def body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("The request must contain a JSON object.")
    return data


def text(data, key, label, *, required=True, maximum=100) -> str:
    value = data.get(key)
    value = "" if value is None else str(value).strip()
    if required and not value:
        raise ApiError(f"{label} is required.")
    if len(value) > maximum:
        raise ApiError(f"{label} must be at most {maximum} characters.")
    return value


def number(data, key, label, *, minimum=None, maximum=None, default=None, integer=False):
    value = data.get(key)
    if value is None or value == "":
        if default is not None:
            return default
        raise ApiError(f"{label} is required.")
    try:
        if isinstance(value, bool):
            raise ValueError
        value = float(value)
        if not math.isfinite(value) or (integer and value != int(value)):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ApiError(f"{label} must be a {'whole ' if integer else ''}number.") from None
    if minimum is not None and value < minimum:
        raise ApiError(f"{label} must be at least {minimum:g}.")
    if maximum is not None and value > maximum:
        raise ApiError(f"{label} must be at most {maximum:g}.")
    return int(value) if integer else value


def choice(data, key, label, options, default=None):
    value = data.get(key) or default
    if value not in options:
        raise ApiError(f"{label} is not valid.")
    return value


def get_or_404(model, item_id, label):
    item = db.session.get(model, item_id) if isinstance(item_id, int) else None
    if item is None:
        if wants_json():
            raise ApiError(f"{label} was not found.", 404)
        abort(404)
    return item


def get_scenario(data) -> EmergencyScenario:
    return get_or_404(EmergencyScenario, number(data, "scenario_id", "Scenario", integer=True), "Scenario")


def get_node(data, key, label, building: Building, types=None) -> Node:
    node = get_or_404(Node, number(data, key, label, integer=True), label)
    if node.building_id != building.id:
        raise ApiError(f"{label} does not belong to this building.")
    if types and node.type not in types:
        raise ApiError(f"{label} must be one of: {', '.join(types)}.")
    return node


def ok(**payload):
    return jsonify({"ok": True, **payload})
