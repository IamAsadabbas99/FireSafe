"""
demo_data.py - demo accounts, the sample university building and five scenarios.

The building: 3 floors, 33 rooms, 2 staircases, 4 emergency exits, 2 assembly points.
Each floor has a main corridor and a longer service gallery on the north side, so
there are always two ways round and "fewest hops" differs from "least time".

        GW ------------- (GM) ------------- GE        north gallery
        |   N1  N2   N3    N4   N5  N6       |
        CW - C1 - C2 - C3 - C4 - C5 - C6 - CE         main corridor
        |   S1  S2   S3    S4   S5  S6       |
        Stair A                         Stair B
"""
from __future__ import annotations

from graph.graph_builder import straight_line
from graph.graph_manager import default_travel_time

from simulation.occupant_simulator import PROFILES

from .models import (Building, Edge, EmergencyScenario, Floor, Node, OccupantGroup,
                     ScenarioHazard, User, db, log_activity)

DEMO_BUILDING_NAME = "Academic Block A"

# Local demonstration accounts. Change or remove them before any shared use.
DEMO_USERS = [
    ("admin", "admin@firesafe.example", "Demo System Admin", "system_admin", "Admin@123"),
    ("building", "building@firesafe.example", "Demo Building Admin", "building_admin", "Building@123"),
    ("officer", "officer@firesafe.example", "Demo Safety Officer", "safety_officer", "Officer@123"),
    ("viewer", "viewer@firesafe.example", "Demo Viewer", "viewer", "Viewer@123"),
]

WIDTH, HEIGHT = 80, 44
SPINE_Y, GALLERY_Y = 20, 6
SLOT_X = [15, 25, 35, 45, 55, 65]
STAIR_RUN_M = 10.0                     # walking distance of one flight (4 m rise)

FLOORS = [(0, "Ground Floor", "G"), (1, "First Floor", "1"), (2, "Second Floor", "2")]

# (slot, slots wide, name, occupancy)
NORTH = {
    0: [(0, 1, "Reception", 12), (1, 1, "Admin Office", 14), (2, 2, "Cafeteria", 90),
        (4, 1, "Bookshop", 15), (5, 1, "Medical Room", 8)],
    1: [(0, 1, "Lecture Hall 101", 60), (1, 1, "Lecture Hall 102", 60), (2, 1, "Classroom 103", 40),
        (3, 1, "Classroom 104", 40), (4, 1, "Classroom 105", 40), (5, 1, "Seminar Room", 30)],
    2: [(0, 1, "AI Lab", 35), (1, 1, "Networks Lab", 35), (2, 1, "Classroom 203", 40),
        (3, 1, "Classroom 204", 40), (4, 1, "Project Room", 20), (5, 1, "Faculty Lounge", 18)],
}
SOUTH = {
    0: [(0, 1, "Computer Lab 1", 40), (1, 1, "Computer Lab 2", 40),
        (4, 1, "Examination Office", 12), (5, 1, "Store Room", 4)],
    1: [(0, 1, "Library", 70), (1, 1, "Reading Room", 40), (2, 1, "Classroom 106", 40),
        (3, 1, "Classroom 107", 40), (4, 1, "Physics Lab", 30), (5, 1, "Electronics Lab", 30)],
    2: [(0, 1, "Faculty Office 201", 10), (1, 1, "Faculty Office 202", 10), (2, 1, "Classroom 205", 40),
        (3, 1, "Classroom 206", 40), (4, 1, "Chemistry Lab", 30), (5, 1, "Research Lab", 20)],
}

CAP_CORRIDOR, CAP_DOOR, CAP_WIDE_DOOR, CAP_STAIR, CAP_GALLERY = 14, 6, 12, 8, 8


def seed_users() -> None:
    for username, email, name, role, password in DEMO_USERS:
        if not User.query.filter_by(username=username).first():
            user = User(username=username, email=email, full_name=name, role=role)
            user.set_password(password)
            db.session.add(user)
    db.session.flush()


def create_demo_building(owner=None, name: str = DEMO_BUILDING_NAME) -> Building:
    """Create the sample building with its scenarios. The caller commits."""
    building = Building(
        name=name, address="Main Campus, Faculty of Computing", building_type="University",
        description="Sample three-storey teaching block with laboratories, classrooms, a library and a cafeteria.",
        owner_id=owner.id if owner else None)
    db.session.add(building)
    db.session.flush()

    nodes, edges, levels = {}, {}, {}

    def node(floor, code, label, kind, x, y, w, h, **extra):
        n = Node(building_id=building.id, floor_id=floor.id, code=code, name=label, type=kind,
                 x=x, y=y, width=w, height=h, **extra)
        db.session.add(n)
        nodes[code] = n
        return n

    def link(a, b, kind="corridor", capacity=CAP_CORRIDOR, distance=None, accessible=True, directed=False):
        u, v = nodes[a], nodes[b]
        db.session.flush()
        if distance is None:
            distance = straight_line({"floor_id": u.floor_id, "x": u.x, "y": u.y},
                                     {"floor_id": v.floor_id, "x": v.x, "y": v.y}, levels)
        e = Edge(building_id=building.id, source_id=u.id, target_id=v.id, edge_type=kind,
                 distance=round(distance, 2), travel_time=round(default_travel_time(distance, kind), 2),
                 capacity=capacity, accessible=accessible, directed=directed)
        db.session.add(e)
        edges[(a, b)] = e

    for level, floor_name, p in FLOORS:
        floor = Floor(building_id=building.id, level=level, name=floor_name, width=WIDTH, height=HEIGHT)
        db.session.add(floor)
        db.session.flush()
        levels[floor.id] = level

        for i, x in enumerate(SLOT_X, 1):
            node(floor, f"{p}-C{i}", f"Corridor {p}{i}", "corridor", x, SPINE_Y, 10, 4)
        node(floor, f"{p}-CW", f"West Junction {p}", "corridor", 8, SPINE_Y, 4, 4)
        node(floor, f"{p}-CE", f"East Junction {p}", "corridor", 72, SPINE_Y, 4, 4)
        node(floor, f"{p}-GW", f"Gallery West {p}", "corridor", 8, GALLERY_Y, 4, 4)
        node(floor, f"{p}-GE", f"Gallery East {p}", "corridor", 72, GALLERY_Y, 4, 4)
        node(floor, f"{p}-SA", f"Staircase A ({floor_name})", "stair", 8, 26, 4, 8, accessible=False)
        node(floor, f"{p}-SB", f"Staircase B ({floor_name})", "stair", 72, 26, 4, 8, accessible=False)

        spine = [f"{p}-CW"] + [f"{p}-C{i}" for i in range(1, 7)] + [f"{p}-CE"]
        for a, b in zip(spine, spine[1:]):
            link(a, b)
        link(f"{p}-CW", f"{p}-GW", capacity=CAP_GALLERY)
        link(f"{p}-CE", f"{p}-GE", capacity=CAP_GALLERY)
        link(f"{p}-CW", f"{p}-SA", "door", CAP_STAIR)
        link(f"{p}-CE", f"{p}-SB", "door", CAP_STAIR)

        for side, rooms, y, h in (("N", NORTH[level], 13, 10), ("S", SOUTH[level], 28, 12)):
            for slot, span, label, people in rooms:
                code = f"{p}-{side}{slot + 1}"
                x = sum(SLOT_X[slot:slot + span]) / span
                node(floor, code, label, "room", x, y, 10 * span, h, max_occupancy=people)
                capacity = CAP_WIDE_DOOR if people >= 60 else CAP_DOOR
                for s in range(slot, slot + span):
                    link(code, f"{p}-C{s + 1}", "door", capacity)

        if level == 0:
            node(floor, "G-GM", "Gallery Centre G", "corridor", 40, GALLERY_Y, 6, 4)
            link("G-GW", "G-GM", capacity=CAP_GALLERY)
            link("G-GM", "G-GE", capacity=CAP_GALLERY)
            link("G-N3", "G-GM", "door", CAP_DOOR)
            node(floor, "G-LB", "Main Lobby", "corridor", 40, 28, 20, 12)
            link("G-LB", "G-C3")
            link("G-LB", "G-C4")
            node(floor, "EXIT-M", "Main Exit", "exit", 40, 35, 5, 2, capacity=16)
            node(floor, "EXIT-W", "West Exit", "exit", 5, SPINE_Y, 2, 3, capacity=8)
            node(floor, "EXIT-E", "East Exit", "exit", 75, SPINE_Y, 2, 3, capacity=8)
            node(floor, "EXIT-N", "Rear Exit", "exit", 40, 3, 4, 2, capacity=6)
            link("G-LB", "EXIT-M", "exit", 16)
            link("G-CW", "EXIT-W", "exit", 8)
            link("G-CE", "EXIT-E", "exit", 8)
            link("G-GM", "EXIT-N", "exit", 6)
            node(floor, "ASM-1", "Assembly Point 1 (South Lawn)", "assembly", 24, 40.5, 12, 4)
            node(floor, "ASM-2", "Assembly Point 2 (Parking)", "assembly", 66, 40.5, 12, 4)
            # one-way: nobody is routed back into the building
            for a, b, d in (("EXIT-M", "ASM-1", 20), ("EXIT-M", "ASM-2", 29), ("EXIT-W", "ASM-1", 34),
                            ("EXIT-E", "ASM-2", 26), ("EXIT-N", "ASM-2", 62)):
                link(a, b, "corridor", 30, distance=d, directed=True)
        else:
            link(f"{p}-GW", f"{p}-GE", capacity=CAP_GALLERY)

        if level == 2:
            # drawn on the plan as a permanent risk, not a vertex of the graph
            node(floor, "2-RISK", "Chemical Storage", "hazard_area", 55, 24.5, 5, 3, accessible=False)

    for lower, upper in (("G", "1"), ("1", "2")):
        for stair in ("SA", "SB"):
            link(f"{lower}-{stair}", f"{upper}-{stair}", "stair", CAP_STAIR, STAIR_RUN_M, accessible=False)
    db.session.flush()
    _create_scenarios(building, nodes, edges, owner)
    db.session.flush()
    log_activity(owner, "building", f"Loaded sample building '{building.name}'")
    return building


# room code -> (standard, reduced, wheelchair, assisted)
OCCUPANTS = {
    "G-N1": (4, 0, 0, 0), "G-N2": (6, 1, 0, 0), "G-N3": (30, 2, 1, 0), "G-N6": (2, 1, 0, 1),
    "G-S1": (18, 0, 0, 0), "G-S2": (16, 0, 1, 0), "1-N1": (24, 1, 0, 0), "1-N2": (22, 0, 0, 0),
    "1-N4": (14, 0, 0, 0), "1-S1": (20, 2, 0, 1), "1-S3": (16, 0, 0, 0), "1-S5": (12, 0, 0, 0),
    "2-N1": (12, 0, 0, 0), "2-N3": (16, 0, 0, 0), "2-N5": (8, 0, 0, 0), "2-S2": (4, 1, 0, 0),
    "2-S4": (16, 0, 0, 1), "2-S6": (8, 0, 0, 0),
}
PROFILE_ORDER = ("standard", "reduced", "wheelchair", "assisted")


def _create_scenarios(building, nodes, edges, owner) -> None:
    def scenario(name, kind, description, floor_code=None, hazards=(), active=False, extra=None):
        s = EmergencyScenario(building_id=building.id, created_by=owner.id if owner else None, name=name,
                              scenario_type=kind, description=description, is_active=active,
                              floor_id=nodes[floor_code].floor_id if floor_code else None)
        s.hazards = [ScenarioHazard(**h) for h in hazards]
        people = dict(OCCUPANTS)
        people.update(extra or {})
        for code, counts in people.items():
            for profile, count in zip(PROFILE_ORDER, counts):
                if count:
                    s.occupants.append(OccupantGroup(
                        node_id=nodes[code].id, profile=profile, count=count,
                        walking_speed=PROFILES[profile]["speed"],
                        pre_movement_delay=PROFILES[profile]["delay"]))
        db.session.add(s)

    make_active = EmergencyScenario.query.filter_by(is_active=True).first() is None

    scenario("Scenario 1: No fire", "normal",
             "Baseline drill. Every corridor, staircase and exit is available.")
    scenario("Scenario 2: Fire blocks one corridor", "fire",
             "Fire on the first floor closes the main corridor between sections 13 and 14. "
             "Smoke slows people down around it.", "1-C3",
             [dict(hazard_type="fire", edge_id=edges[("1-C3", "1-C4")].id, severity=4),
              dict(hazard_type="smoke", floor_id=nodes["1-C3"].floor_id, x=40, y=20, radius=6, severity=2)],
             active=make_active)
    scenario("Scenario 3: Two corridors inaccessible", "blocked_corridor",
             "The west side of the first floor and the centre of the second floor are closed. One wheelchair "
             "user is upstairs, which shows what happens when no step-free route exists.", "2-C3",
             [dict(hazard_type="blocked_corridor", edge_id=edges[("1-C1", "1-C2")].id, severity=3),
              dict(hazard_type="fire", edge_id=edges[("2-C3", "2-C4")].id, severity=4, activation_time=40)],
             extra={"1-S3": (16, 0, 1, 0)})
    scenario("Scenario 4: One exit unavailable", "blocked_exits",
             "The Main Exit is blocked, so the remaining three exits share all occupants.", "EXIT-M",
             [dict(hazard_type="blocked_exit", node_id=nodes["EXIT-M"].id, severity=3)])
    scenario("Scenario 5: Limited staircase capacity", "limited_capacity",
             "Staircase A passes only 2 people per interval, for example because of repair work.", "G-SA",
             [dict(hazard_type="capacity_limit", node_id=nodes["G-SA"].id, severity=2, capacity_limit=2)])
