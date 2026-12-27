"""Shared graphs and fixtures, and the record of the last full test run used by the PDF report."""
import json
import sys
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from graph.graph_manager import Graph, Node  # noqa: E402

RECORD = Path(__file__).with_name("last_run.json")
_files = OrderedDict()
_started = time.time()


def make_graph(nodes, edges):
    """nodes: {id: (type, x, y, level)}; edges: [(id, u, v, travel_time, capacity, options)]"""
    graph = Graph()
    for node_id, (kind, x, y, level) in nodes.items():
        graph.add_node(Node(node_id, name=str(node_id), type=kind, x=x, y=y, level=level, floor_id=level + 1,
                            capacity=20 if kind == "exit" else None))
    for edge_id, u, v, travel_time, capacity, options in edges:
        graph.add_edge(edge_id, u, v, None, travel_time, capacity, **options)
    return graph


@pytest.fixture
def textbook():
    """
    Solved by hand. Cheapest route A-C-B-D-E-X = 2+1+5+2+3 = 13 (5 hops);
    the fewest hops are 3, and every 3-hop route costs at least 15.
    """
    nodes = {"A": ("room", 0, 0, 0), "B": ("corridor", 3, 1, 0), "C": ("corridor", 2, 0, 0),
             "D": ("corridor", 7, 2, 0), "E": ("corridor", 8, 1, 0), "X": ("exit", 10, 0, 0)}
    edges = [("AB", "A", "B", 4), ("AC", "A", "C", 2), ("BC", "B", "C", 1), ("BD", "B", "D", 5), ("CD", "C", "D", 8),
             ("CE", "C", "E", 10), ("DE", "D", "E", 2), ("DX", "D", "X", 6), ("EX", "E", "X", 3)]
    return make_graph(nodes, [(i, u, v, t, 10, {}) for i, u, v, t in edges])


@pytest.fixture
def two_exits():
    """Room R1 and R2 on a corridor C1-C2-C3 with exit W at one end and exit E at the other."""
    nodes = {"R1": ("room", 0, 5, 0), "R2": ("room", 40, 5, 0), "C1": ("corridor", 0, 0, 0),
             "C2": ("corridor", 20, 0, 0), "C3": ("corridor", 40, 0, 0), "W": ("exit", -10, 0, 0), "E": ("exit", 50, 0, 0)}
    edges = [("d1", "R1", "C1", 5, 10, {"edge_type": "door"}), ("d2", "R2", "C3", 5, 10, {"edge_type": "door"}),
             ("c12", "C1", "C2", 20, 10, {}), ("c23", "C2", "C3", 20, 10, {}),
             ("w", "C1", "W", 10, 4, {"edge_type": "exit"}), ("e", "C3", "E", 10, 4, {"edge_type": "exit"})]
    return make_graph(nodes, edges)


@pytest.fixture
def two_floors():
    """Upstairs room U, staircase S1-S0, exit X on the ground floor. The stairs are not step-free."""
    nodes = {"U": ("room", 0, 0, 1), "S1": ("stair", 10, 0, 1), "S0": ("stair", 10, 0, 0), "X": ("exit", 20, 0, 0)}
    return make_graph(nodes, [("u", "U", "S1", 8, 10, {}), ("s", "S1", "S0", 16, 3, {"edge_type": "stair", "accessible": False}),
                              ("x", "S0", "X", 8, 10, {})])


@pytest.fixture
def app():
    from app import create_app
    from config import TestConfig
    from routes import auth
    auth._failures.clear()
    application = create_app(TestConfig)
    with application.app_context():
        yield application


@pytest.fixture
def login(app):
    """login("viewer") returns a client that is signed in with that demo account."""
    from database.demo_data import DEMO_USERS
    passwords = {u[0]: u[4] for u in DEMO_USERS}

    def sign_in(username):
        client = app.test_client()
        response = client.post("/login", data={"username": username, "password": passwords[username]})
        assert response.status_code == 302
        return client
    return sign_in


# -- record of the last full run ---------------------------------------------------
def pytest_runtest_logreport(report):
    name = Path(report.nodeid.split("::")[0]).name
    row = _files.setdefault(name, {"file": name, "passed": 0, "failed": 0, "skipped": 0, "seconds": 0.0})
    row["seconds"] += report.duration
    if report.when == "call" or report.outcome != "passed":
        row[report.outcome] += 1


def pytest_sessionfinish(session):
    if {p.name for p in Path(__file__).parent.glob("test_*.py")} != set(_files) or session.config.getoption("keyword"):
        return                                   # only a full run is recorded
    total = {k: sum(f[k] for f in _files.values()) for k in ("passed", "failed", "skipped")}
    RECORD.write_text(json.dumps({"finished": datetime.now().strftime("%d %B %Y, %H:%M"), **total,
                                  "seconds": round(time.time() - _started, 2), "files": list(_files.values())}, indent=1),
                      encoding="utf-8")
