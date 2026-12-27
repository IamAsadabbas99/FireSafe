"""Performance on 20, 200 and 1,000 nodes, measured with time.perf_counter() over several trials."""
import pytest

from services.benchmark import run_benchmark


@pytest.fixture(scope="module")
def rows():
    return run_benchmark((20, 200, 1000), trials=10)


def test_every_size_is_measured(rows):
    assert [r["nodes"] for r in rows] == [20, 200, 1000]
    assert all(r[a]["mean_ms"] > 0 for r in rows for a in ("bfs", "dijkstra", "astar", "edmonds_karp"))


def test_algorithms_agree_on_every_size(rows):
    for r in rows:
        assert abs(r["dijkstra"]["cost"] - r["astar"]["cost"]) < 0.02
        assert r["bfs"]["cost"] >= r["dijkstra"]["cost"] - 0.02 and r["bfs"]["hops"] <= r["dijkstra"]["hops"]


def test_growth_is_close_to_linear(rows):
    """50 times more nodes must cost far less than a quadratic algorithm (2,500 times) would."""
    small, large = rows[0], rows[2]
    for name in ("bfs", "dijkstra"):
        assert large[name]["full_median_ms"] / small[name]["full_median_ms"] < 400


def test_a_large_building_is_answered_quickly(rows):
    assert rows[2]["dijkstra"]["mean_ms"] < 500 and rows[2]["edmonds_karp"]["mean_ms"] < 2000


def test_table_can_be_printed(rows, capsys):
    with capsys.disabled():
        print("\n\n  nodes  edges      BFS ms  Dijkstra ms       A* ms  Edmonds-Karp ms")
        for r in rows:
            print(f"  {r['nodes']:5} {r['edges']:6}" + "".join(f"{r[a]['mean_ms']:{w}.4f}" for a, w in
                  (("bfs", 12), ("dijkstra", 13), ("astar", 12), ("edmonds_karp", 17))))
