"""Pages, API, roles, validation, persistence and reports."""
import copy

import pytest

from app import create_app
from config import TestConfig
from database.models import Building, EmergencyScenario, GeneratedReport, Node, SimulationResult, User, db
from database.schema import SCHEMA_FILE, schema_sql

PAGES = ["/", "/buildings", "/buildings/1/editor", "/scenarios", "/planner", "/lab", "/comparison", "/capacity", "/complexity",
         "/simulation", "/results", "/reports"]


def test_demo_building_meets_the_brief(app):
    building = Building.query.one()
    kinds = [n.type for n in Node.query.filter_by(building_id=building.id)]
    assert len(building.floors) == 3 and kinds.count("room") >= 20 and kinds.count("exit") == 4 and kinds.count("assembly") == 2
    assert kinds.count("stair") == 6 and EmergencyScenario.query.count() == 5        # two staircases on three floors
    assert sum(o.count for o in EmergencyScenario.query.first().occupants) > 100


@pytest.mark.parametrize("path", PAGES)
def test_pages_open_for_a_viewer(login, path):
    assert login("viewer").get(path).status_code == 200


def test_pages_need_a_login(app):
    client = app.test_client()
    assert all(client.get(p).status_code == 302 for p in PAGES)
    assert client.get("/api/buildings").status_code == 401


def test_register_login_logout(app):
    client = app.test_client()
    form = {"full_name": "New Person", "username": "newperson", "email": "new@example.com", "password": "Longenough1", "confirm": "Longenough1"}
    assert client.post("/register", data={**form, "confirm": "other"}).status_code == 400
    assert client.post("/register", data=form).status_code == 302
    user = User.query.filter_by(username="newperson").one()
    assert user.role == "viewer" and "Longenough1" not in user.password_hash
    client.post("/logout")
    assert client.get("/").status_code == 302
    assert client.post("/login", data={"username": "newperson", "password": "wrong"}).status_code == 400
    assert client.post("/login", data={"username": "new@example.com", "password": "Longenough1"}).status_code == 302
    assert app.test_client().post("/register", data=form).status_code == 400       # the name is taken


def test_login_never_redirects_to_another_site(app):
    from database.demo_data import DEMO_USERS
    name, password = DEMO_USERS[0][0], DEMO_USERS[0][4]
    for target in ("https://example.com", "//example.com", "/\\example.com"):
        response = app.test_client().post("/login", data={"username": name, "password": password, "next": target})
        assert "example.com" not in response.headers["Location"]


def test_repeated_failures_are_locked(app):
    client = app.test_client()
    texts = [client.post("/login", data={"username": "admin", "password": "x"}).get_data(as_text=True) for _ in range(12)]
    assert "Too many failed attempts" in texts[-1]


@pytest.mark.parametrize("role, building, scenario, users", [
    ("viewer", 403, 403, 403), ("officer", 403, 201, 403), ("building", 201, 201, 403), ("admin", 201, 201, 200)])
def test_roles(login, role, building, scenario, users):
    client = login(role)
    assert client.post("/api/buildings", json={"name": "B", "building_type": "Office", "floor_count": 1, "width": 40, "height": 30}).status_code == building
    assert client.post("/api/scenarios", json={"name": "S", "building_id": 1, "type": "fire"}).status_code == scenario
    assert client.get("/users").status_code == users


def test_csrf_is_enforced():
    class Protected(TestConfig):
        WTF_CSRF_ENABLED = True
    app = create_app(Protected)
    assert app.test_client().post("/login", data={"username": "admin", "password": "x"}).status_code == 400


def test_security_headers(login):
    headers = login("viewer").get("/").headers
    assert "script-src 'self'" in headers["Content-Security-Policy"] and headers["X-Content-Type-Options"] == "nosniff"


def test_layout_is_saved_and_reloaded(login):
    client = login("building")
    layout = client.get("/api/buildings/1/layout").get_json()
    nodes, edges = copy.deepcopy(layout["nodes"]), copy.deepcopy(layout["edges"])
    room = next(n for n in nodes if n["type"] == "room")
    room["name"] = "Renamed Room"
    nodes.append({**room, "id": -1, "code": "NEW-1", "name": "Extra Room"})
    edges.append({"id": -2, "source_id": -1, "target_id": room["id"], "edge_type": "door", "distance": 5, "travel_time": 5, "capacity": 4, "accessible": True, "directed": False})
    saved = client.put("/api/buildings/1/layout", json={"nodes": nodes, "edges": edges})
    assert saved.status_code == 200
    again = client.get("/api/buildings/1/layout").get_json()
    assert {"Renamed Room", "Extra Room"} <= {n["name"] for n in again["nodes"]} and len(again["edges"]) == len(layout["edges"]) + 1


def test_bad_layout_is_not_saved(login):
    client = login("building")
    layout = client.get("/api/buildings/1/layout").get_json()
    layout["edges"][0]["target_id"] = 99999
    assert client.put("/api/buildings/1/layout", json={"nodes": layout["nodes"], "edges": layout["edges"]}).status_code == 400
    assert client.put("/api/buildings/1/layout", json={"nodes": "x"}).status_code == 400
    assert client.put("/api/buildings/1/layout", data="not json").status_code == 400
    assert len(client.get("/api/buildings/1/layout").get_json()["edges"]) == len(layout["edges"])


def test_duplicate_and_delete_building(login):
    client = login("building")
    assert client.post("/api/buildings/1/duplicate").status_code == 201
    a, b = (client.get(f"/api/buildings/{i}/layout").get_json() for i in (1, 2))
    assert len(a["nodes"]) == len(b["nodes"]) and not {n["id"] for n in a["nodes"]} & {n["id"] for n in b["nodes"]}
    assert client.delete("/api/buildings/2").status_code == 200 and Building.query.count() == 1
    assert Node.query.filter_by(building_id=2).count() == 0


def test_load_demo_building(login):
    assert login("building").post("/api/buildings/demo").status_code == 201
    assert Building.query.count() == 2 and EmergencyScenario.query.count() == 10


def test_hazard_life_cycle(login):
    client = login("officer")
    view = client.get("/api/scenarios/1").get_json()
    exit_id = next(n["id"] for n in view["nodes"] if n["type"] == "exit")
    view = client.post("/api/scenarios/1/hazards", json={"type": "blocked_exit", "node_id": exit_id, "severity": 3}).get_json()
    hazard = view["scenario"]["hazards"][0]["id"]
    assert view["effect"]["blocked_nodes"] == [exit_id]
    assert client.post(f"/api/hazards/{hazard}/toggle").get_json()["effect"]["blocked_nodes"] == []
    assert client.post("/api/scenarios/1/hazards", json={"type": "blocked_exit", "node_id": 99999, "severity": 3}).status_code in (400, 404)
    assert client.post("/api/scenarios/1/hazards", json={"type": "volcano", "node_id": exit_id}).status_code == 400
    assert client.post("/api/scenarios/1/reset").get_json()["scenario"]["hazards"] == []


def test_algorithm_api(login):
    client = login("viewer")
    view = client.get("/api/scenarios/2").get_json()
    room = next(n["id"] for n in view["nodes"] if n["type"] == "room")
    for name in ("bfs", "dijkstra", "astar", "edmonds_karp"):
        response = client.post("/api/algorithms/run", json={"algorithm": name, "scenario_id": 2, "start_id": room, "goal_id": "nearest"})
        assert response.status_code == 200, response.get_json()
    query = {"scenario_id": 2, "start_id": room, "goal_id": "nearest"}
    rows = client.post("/api/algorithms/compare", json=query).get_json()["rows"]
    assert [r["algorithm"] for r in rows] == ["bfs", "dijkstra", "astar"] and rows[1]["cost"] == rows[2]["cost"]
    assert client.post("/api/algorithms/verify", json=query).get_json()["all_match"]
    assert client.post("/api/algorithms/run", json={"algorithm": "magic", "scenario_id": 2, "start_id": room}).status_code == 400
    assert client.post("/api/capacity", json={"scenario_id": 2}).get_json()["max_flow"] > 0
    assert client.post("/api/algorithms/example", json={"scenario_id": 2}).get_json()["example"]["gap"] > 0


@pytest.mark.parametrize("scenario_id", [1, 2, 3, 4, 5])
def test_all_searches_match_networkx_in_every_demo_scenario(app, scenario_id):
    from services.analysis import scenario_graphs
    from services.verification import verify
    graph = scenario_graphs(db.session.get(EmergencyScenario, scenario_id))[1].graph
    for room in graph.of_type("room"):
        for e in graph.open_exits()[:2]:
            assert all(r["match"] for r in verify(graph, room.id, e.id, mode="safety"))


def test_occupants_validation(login):
    client = login("officer")
    room = next(n["id"] for n in client.get("/api/scenarios/1").get_json()["nodes"] if n["type"] == "room")
    good = {"node_id": room, "profile": "standard", "count": 5, "speed": 1.2, "delay": 10}
    assert client.put("/api/scenarios/1/occupants", json={"groups": [good]}).get_json()["scenario"]["occupant_total"] == 5
    for bad in ({"count": 0}, {"count": 1.5}, {"speed": -1}, {"delay": -5}, {"profile": "bird"}, {"node_id": 99999}, {"count": 5000}, {"speed": "NaN"}):
        assert client.put("/api/scenarios/1/occupants", json={"groups": [{**good, **bad}]}).status_code in (400, 404), bad
    assert client.post("/api/scenarios/1/occupants/distribute", json={"total": 90, "mix": {"standard": 80, "reduced": 20}}).get_json()["scenario"]["occupant_total"] == 90


def test_simulation_is_stored_and_reported(login, app, tmp_path):
    app.config["REPORT_DIR"] = str(tmp_path)
    client = login("officer")
    created = client.post("/api/simulations", json={"scenario_id": 3, "algorithm": "astar", "strategy": "balanced", "max_time": 1800, "delay_spread": 20})
    assert created.status_code == 201
    result = created.get_json()
    assert result["result"]["remaining"] == 1 and result["result"]["stranded"]
    assert client.get(f"/results/{result['id']}").status_code == 200 and SimulationResult.query.count() == 1
    report = client.post("/api/reports", json={"result_id": result["id"]}).get_json()["report"]
    download = client.get(f"/reports/{report['id']}/download")
    assert download.data.startswith(b"%PDF") and len(download.data) > 10000
    download.close()
    assert login("viewer").delete(f"/api/reports/{report['id']}").status_code == 403
    assert client.delete(f"/api/reports/{report['id']}").status_code == 200
    assert not list(tmp_path.iterdir()) and GeneratedReport.query.count() == 0


@pytest.mark.parametrize("change", ["no hazards", "all exits blocked", "names with other alphabets"])
def test_report_handles_unusual_results(login, app, tmp_path, change):
    app.config["REPORT_DIR"] = str(tmp_path)
    client = login("officer")
    if change == "all exits blocked":
        for n in client.get("/api/scenarios/1").get_json()["nodes"]:
            if n["type"] == "exit":
                client.post("/api/scenarios/1/hazards", json={"type": "blocked_exit", "node_id": n["id"], "severity": 4})
    if change == "names with other alphabets":
        client.put("/api/scenarios/1", json={"name": "\u0622\u06af <b>& \u2192", "building_id": 1, "type": "fire", "description": "<script>"})
    result = client.post("/api/simulations", json={"scenario_id": 1, "algorithm": "dijkstra", "strategy": "shortest"}).get_json()
    assert client.post("/api/reports", json={"result_id": result["id"]}).status_code == 201


def test_errors_are_clear(login):
    client = login("viewer")
    assert client.get("/nothing").status_code == 404 and b"Page not found" in client.get("/nothing").data
    assert client.get("/api/scenarios/999").get_json()["ok"] is False
    assert client.post("/api/algorithms/run", json=[]).status_code == 400


def test_only_administrators_change_roles(login):
    viewer = User.query.filter_by(username="viewer").one()
    assert login("officer").patch(f"/api/users/{viewer.id}", json={"role": "system_admin"}).status_code == 403
    admin = login("admin")
    assert admin.patch(f"/api/users/{viewer.id}", json={"role": "safety_officer"}).status_code == 200
    own = User.query.filter_by(username="admin").one().id
    assert admin.patch(f"/api/users/{own}", json={"role": "viewer"}).status_code == 400


def test_schema_file_matches_the_models(app):
    assert SCHEMA_FILE.read_text(encoding="utf-8") == schema_sql()


def test_no_secret_in_the_source():
    from config import Config
    assert not hasattr(Config, "SECRET_KEY") and Config.PASSWORD_HASH == "scrypt"
