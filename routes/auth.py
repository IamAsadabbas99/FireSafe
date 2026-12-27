"""auth.py - registration, login, logout and user management."""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

from flask import (Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for)

from database.demo_data import DEMO_USERS
from database.models import ROLES, User, db, log_activity, utcnow

from .helpers import ApiError, body, get_or_404, ok, system_admin

bp = Blueprint("auth", __name__)

MAX_FAILURES, LOCK_SECONDS = 5, 300
_failures: dict[str, list[float]] = {}         # username -> times of recent failed logins (in memory)


@bp.before_app_request
def load_user():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    g.user = user if user and user.is_active else None
    if user_id and g.user is None:
        session.clear()


def safe_next(target):
    """Only follow redirects that stay on this site."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    parts = urlsplit(target)
    return target if not parts.netloc and not parts.scheme else None


def start_session(user):
    session.clear()                            # new session on login prevents fixation
    session["user_id"] = user.id
    session.permanent = True
    user.last_login = utcnow()


def demo_accounts():
    if not current_app.config["SEED_DEMO"]:
        return []
    names = [u[0] for u in DEMO_USERS]
    present = {u.username for u in User.query.filter(User.username.in_(names), User.is_active.is_(True))}
    return [{"username": u[0], "role": ROLES[u[3]], "password": u[4]} for u in DEMO_USERS if u[0] in present]


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard.index"))
    error, username = None, ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        key = username.lower()[:120]
        recent = [t for t in _failures.get(key, []) if time.time() - t < LOCK_SECONDS]
        if not username or not password:
            error = "Enter your username and password."
        elif len(recent) >= MAX_FAILURES:
            error = "Too many failed attempts. Wait five minutes and try again."
        else:
            user = User.query.filter((User.username == key) | (User.email == key)).first()
            if user and user.check_password(password) and user.is_active:
                _failures.pop(key, None)
                start_session(user)
                log_activity(user, "account", f"{user.full_name} signed in")
                db.session.commit()
                return redirect(safe_next(request.form.get("next")) or url_for("dashboard.index"))
            _failures[key] = recent + [time.time()]
            error = "The username or password is incorrect."
    return render_template("login.html", error=error, username=username, demo_accounts=demo_accounts(),
                           next=safe_next(request.values.get("next")) or ""), (400 if error else 200)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard.index"))
    form = {k: request.form.get(k, "").strip() for k in ("full_name", "username", "email")}
    errors = {}
    if request.method == "POST":
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        form["username"], form["email"] = form["username"].lower(), form["email"].lower()
        if not 2 <= len(form["full_name"]) <= 80:
            errors["full_name"] = "Enter your full name (2 to 80 characters)."
        if not re.fullmatch(r"[a-z0-9_.]{3,40}", form["username"]):
            errors["username"] = "Use 3 to 40 letters, digits, dots or underscores."
        elif User.query.filter_by(username=form["username"]).first():
            errors["username"] = "This username is taken."
        if len(form["email"]) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", form["email"]):
            errors["email"] = "Enter a valid email address."
        elif User.query.filter_by(email=form["email"]).first():
            errors["email"] = "An account with this email already exists."
        if len(password) < 8 or len(password) > 128 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            errors["password"] = "Use at least 8 characters with a letter and a digit."
        elif password != confirm:
            errors["confirm"] = "The passwords do not match."
        if not errors:
            # self-registration never grants editing rights: an administrator assigns the role
            user = User(role="viewer", **form)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            log_activity(user, "account", f"{user.full_name} registered as a Viewer")
            start_session(user)
            db.session.commit()
            flash("Your account is ready. You have Viewer access until an administrator changes your role.", "success")
            return redirect(url_for("dashboard.index"))
    return render_template("register.html", form=form, errors=errors), (400 if errors else 200)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/users")
@system_admin
def users():
    return render_template("users.html", users=User.query.order_by(User.id).all(), roles=ROLES)


@bp.patch("/api/users/<int:user_id>")
@system_admin
def update_user(user_id):
    user, data = get_or_404(User, user_id, "User"), body()
    if user.id == g.user.id:
        raise ApiError("You cannot change your own role or access.")
    if "role" in data:
        if data["role"] not in ROLES:
            raise ApiError("Role is not valid.")
        user.role = data["role"]
        log_activity(g.user, "account", f"Changed {user.full_name} to {user.role_label}")
    if "is_active" in data:
        user.is_active = bool(data["is_active"])
        log_activity(g.user, "account", f"{'Enabled' if user.is_active else 'Disabled'} the account of {user.full_name}")
    db.session.commit()
    return ok(role=user.role, is_active=user.is_active)
