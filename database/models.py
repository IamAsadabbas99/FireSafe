"""
models.py - the normalized SQLite schema (SQLAlchemy ORM).

users 1-n buildings 1-n floors 1-n nodes, buildings 1-n edges,
buildings 1-n emergency_scenarios 1-n scenario_hazards / occupants / simulation_results.
algorithm_executions stores one row per algorithm run, with the measured time.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import current_app
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, Index, UniqueConstraint, event
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def enable_foreign_keys(connection, _record):
    """SQLite ignores foreign keys unless each connection switches them on."""
    if type(connection).__module__.startswith("sqlite3"):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value):
    return value.isoformat(timespec="seconds") + "Z" if value else None


ROLES = {
    "system_admin": "System Administrator",
    "building_admin": "Building Administrator",
    "safety_officer": "Safety Officer",
    "viewer": "Viewer",
}


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), nullable=False, unique=True, index=True)
    email = db.Column(db.String(120), nullable=False, unique=True)
    full_name = db.Column(db.String(80), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="viewer")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login = db.Column(db.DateTime)
    __table_args__ = (CheckConstraint(
        "role IN ('system_admin','building_admin','safety_officer','viewer')", name="ck_users_role"),)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password, method=current_app.config["PASSWORD_HASH"])

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def role_label(self) -> str:
        return ROLES[self.role]

    @property
    def can_edit_buildings(self) -> bool:
        return self.role in ("system_admin", "building_admin")

    @property
    def can_edit_scenarios(self) -> bool:
        return self.role in ("system_admin", "building_admin", "safety_officer")


class Building(db.Model):
    __tablename__ = "buildings"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    address = db.Column(db.String(200), nullable=False, default="")
    building_type = db.Column(db.String(40), nullable=False, default="University")
    description = db.Column(db.Text, nullable=False, default="")
    owner_id = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User")
    floors = db.relationship("Floor", back_populates="building", order_by="Floor.level",
                             cascade="all, delete-orphan", passive_deletes=True)
    nodes = db.relationship("Node", back_populates="building", order_by="Node.id",
                            cascade="all, delete-orphan", passive_deletes=True)
    edges = db.relationship("Edge", back_populates="building", order_by="Edge.id",
                            cascade="all, delete-orphan", passive_deletes=True)
    scenarios = db.relationship("EmergencyScenario", back_populates="building", order_by="EmergencyScenario.id",
                                cascade="all, delete-orphan", passive_deletes=True)

    def layout(self) -> dict:
        """The plain-data form used by the graph builder and the browser."""
        return {
            "building": {"id": self.id, "name": self.name, "address": self.address,
                         "building_type": self.building_type, "description": self.description},
            "floors": [f.to_dict() for f in self.floors],
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
        }


class Floor(db.Model):
    __tablename__ = "floors"
    id = db.Column(db.Integer, primary_key=True)
    building_id = db.Column(db.ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    level = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(60), nullable=False)
    width = db.Column(db.Float, nullable=False, default=60)
    height = db.Column(db.Float, nullable=False, default=36)
    building = db.relationship("Building", back_populates="floors")
    __table_args__ = (UniqueConstraint("building_id", "level", name="uq_floor_level"),
                      CheckConstraint("width > 0 AND height > 0", name="ck_floor_size"))

    def to_dict(self):
        return {"id": self.id, "level": self.level, "name": self.name, "width": self.width, "height": self.height}


class Node(db.Model):
    __tablename__ = "nodes"
    id = db.Column(db.Integer, primary_key=True)
    building_id = db.Column(db.ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    floor_id = db.Column(db.ForeignKey("floors.id", ondelete="CASCADE"), nullable=False, index=True)
    code = db.Column(db.String(30), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    type = db.Column(db.String(20), nullable=False)
    x = db.Column(db.Float, nullable=False)
    y = db.Column(db.Float, nullable=False)
    width = db.Column(db.Float, nullable=False, default=4)
    height = db.Column(db.Float, nullable=False, default=4)
    capacity = db.Column(db.Integer)                 # exits only: occupants per interval
    max_occupancy = db.Column(db.Integer, nullable=False, default=0)
    accessible = db.Column(db.Boolean, nullable=False, default=True)
    building = db.relationship("Building", back_populates="nodes")
    floor = db.relationship("Floor")
    __table_args__ = (
        UniqueConstraint("building_id", "code", name="uq_node_code"),
        CheckConstraint("type IN ('room','corridor','stair','exit','assembly','hazard_area')", name="ck_node_type"),
    )

    def to_dict(self):
        return {k: getattr(self, k) for k in ("id", "floor_id", "code", "name", "type", "x", "y", "width",
                                              "height", "capacity", "max_occupancy", "accessible")}


class Edge(db.Model):
    __tablename__ = "edges"
    id = db.Column(db.Integer, primary_key=True)
    building_id = db.Column(db.ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id = db.Column(db.ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id = db.Column(db.ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    edge_type = db.Column(db.String(20), nullable=False, default="corridor")
    distance = db.Column(db.Float, nullable=False)
    travel_time = db.Column(db.Float, nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=10)
    accessible = db.Column(db.Boolean, nullable=False, default=True)
    directed = db.Column(db.Boolean, nullable=False, default=False)
    building = db.relationship("Building", back_populates="edges")
    __table_args__ = (
        UniqueConstraint("source_id", "target_id", name="uq_edge_pair"),
        CheckConstraint("source_id <> target_id", name="ck_edge_no_loop"),
        CheckConstraint("distance >= 0 AND travel_time >= 0 AND capacity > 0", name="ck_edge_weights"),
    )

    def to_dict(self):
        return {k: getattr(self, k) for k in ("id", "source_id", "target_id", "edge_type", "distance",
                                              "travel_time", "capacity", "accessible", "directed")}


SCENARIO_TYPES = {
    "normal": "No emergency (baseline)",
    "fire": "Fire emergency",
    "smoke": "Smoke emergency",
    "blocked_corridor": "Blocked corridor",
    "blocked_exits": "Multiple blocked exits",
    "stair_unavailable": "Staircase unavailable",
    "limited_capacity": "Limited capacity",
}


class EmergencyScenario(db.Model):
    __tablename__ = "emergency_scenarios"
    id = db.Column(db.Integer, primary_key=True)
    building_id = db.Column(db.ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    floor_id = db.Column(db.ForeignKey("floors.id", ondelete="SET NULL"))
    created_by = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"))
    name = db.Column(db.String(100), nullable=False)
    scenario_type = db.Column(db.String(30), nullable=False, default="fire")
    description = db.Column(db.Text, nullable=False, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=False)      # the scenario shown on the dashboard
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    building = db.relationship("Building", back_populates="scenarios")
    floor = db.relationship("Floor")
    hazards = db.relationship("ScenarioHazard", back_populates="scenario", order_by="ScenarioHazard.id",
                              cascade="all, delete-orphan", passive_deletes=True)
    occupants = db.relationship("OccupantGroup", back_populates="scenario", order_by="OccupantGroup.id",
                                cascade="all, delete-orphan", passive_deletes=True)
    results = db.relationship("SimulationResult", back_populates="scenario",
                              cascade="all, delete-orphan", passive_deletes=True)

    @property
    def type_label(self):
        return SCENARIO_TYPES.get(self.scenario_type, self.scenario_type)

    @property
    def occupant_total(self):
        return sum(o.count for o in self.occupants)


class ScenarioHazard(db.Model):
    __tablename__ = "scenario_hazards"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.ForeignKey("emergency_scenarios.id", ondelete="CASCADE"), nullable=False, index=True)
    hazard_type = db.Column(db.String(30), nullable=False)
    node_id = db.Column(db.ForeignKey("nodes.id", ondelete="CASCADE"))
    edge_id = db.Column(db.ForeignKey("edges.id", ondelete="CASCADE"))
    floor_id = db.Column(db.ForeignKey("floors.id", ondelete="CASCADE"))
    x = db.Column(db.Float)
    y = db.Column(db.Float)
    radius = db.Column(db.Float, nullable=False, default=0)
    severity = db.Column(db.Integer, nullable=False, default=3)
    activation_time = db.Column(db.Float, nullable=False, default=0)      # seconds after the alarm
    capacity_limit = db.Column(db.Integer)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    scenario = db.relationship("EmergencyScenario", back_populates="hazards")
    node = db.relationship("Node")
    edge = db.relationship("Edge")
    floor = db.relationship("Floor")
    __table_args__ = (CheckConstraint("severity BETWEEN 1 AND 4", name="ck_hazard_severity"),
                      CheckConstraint("activation_time >= 0 AND radius >= 0", name="ck_hazard_numbers"))


class OccupantGroup(db.Model):
    """`count` people with the same profile who start in the same room."""
    __tablename__ = "occupants"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.ForeignKey("emergency_scenarios.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id = db.Column(db.ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False)
    profile = db.Column(db.String(20), nullable=False, default="standard")
    count = db.Column(db.Integer, nullable=False)
    walking_speed = db.Column(db.Float, nullable=False)
    pre_movement_delay = db.Column(db.Float, nullable=False)
    scenario = db.relationship("EmergencyScenario", back_populates="occupants")
    node = db.relationship("Node")
    __table_args__ = (UniqueConstraint("scenario_id", "node_id", "profile", name="uq_occupant_group"),
                      CheckConstraint("count > 0 AND walking_speed > 0 AND pre_movement_delay >= 0",
                                      name="ck_occupant_numbers"))

    def to_dict(self):
        return {"id": self.id, "node_id": self.node_id, "node_name": self.node.name, "profile": self.profile,
                "count": self.count, "speed": self.walking_speed, "delay": self.pre_movement_delay}


class SimulationResult(db.Model):
    __tablename__ = "simulation_results"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.ForeignKey("emergency_scenarios.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"))
    algorithm = db.Column(db.String(20), nullable=False)
    strategy = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    total_occupants = db.Column(db.Integer, nullable=False)
    evacuated = db.Column(db.Integer, nullable=False)
    remaining = db.Column(db.Integer, nullable=False)
    completion_time = db.Column(db.Float)
    average_time = db.Column(db.Float)
    max_flow = db.Column(db.Integer, nullable=False, default=0)
    compute_ms = db.Column(db.Float, nullable=False, default=0)
    result_json = db.Column(db.Text, nullable=False)       # history, tracks, routes and hazards at run time
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    scenario = db.relationship("EmergencyScenario", back_populates="results")
    user = db.relationship("User")

    @property
    def data(self) -> dict:
        return json.loads(self.result_json)


class AlgorithmExecution(db.Model):
    __tablename__ = "algorithm_executions"
    id = db.Column(db.Integer, primary_key=True)
    building_id = db.Column(db.ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    scenario_id = db.Column(db.ForeignKey("emergency_scenarios.id", ondelete="SET NULL"), index=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"))
    algorithm = db.Column(db.String(20), nullable=False)
    start_name = db.Column(db.String(80), nullable=False, default="")
    goal_name = db.Column(db.String(80), nullable=False, default="")
    vertices = db.Column(db.Integer, nullable=False)
    edges = db.Column(db.Integer, nullable=False)
    found = db.Column(db.Boolean, nullable=False)
    execution_ms = db.Column(db.Float, nullable=False)     # mean of `trials` timed runs
    trials = db.Column(db.Integer, nullable=False)
    nodes_visited = db.Column(db.Integer, nullable=False)
    edges_explored = db.Column(db.Integer, nullable=False)
    path_length = db.Column(db.Float, nullable=False, default=0)
    path_cost = db.Column(db.Float, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (Index("ix_execution_algorithm_time", "algorithm", "created_at"),)


class ActivityLog(db.Model):
    __tablename__ = "activity_log"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"))
    category = db.Column(db.String(20), nullable=False)
    message = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    user = db.relationship("User")


class GeneratedReport(db.Model):
    __tablename__ = "generated_reports"
    id = db.Column(db.Integer, primary_key=True)
    result_id = db.Column(db.ForeignKey("simulation_results.id", ondelete="SET NULL"))
    user_id = db.Column(db.ForeignKey("users.id", ondelete="SET NULL"))
    title = db.Column(db.String(200), nullable=False)
    filename = db.Column(db.String(80), nullable=False, unique=True)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    user = db.relationship("User")


def log_activity(user, category: str, message: str) -> None:
    db.session.add(ActivityLog(user_id=user.id if user else None, category=category, message=message[:200]))
