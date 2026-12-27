"""
Core algorithms, written from scratch. No graph library is imported here.

    bfs.py        Breadth-First Search          minimum number of hops
    dijkstra.py   Dijkstra with a binary heap   minimum total cost
    astar.py      A* with an admissible h(n)    minimum total cost, fewer nodes explored
    max_flow.py   Edmonds-Karp                  maximum occupants per interval
"""
from .astar import astar
from .bfs import bfs
from .dijkstra import dijkstra
from .max_flow import edmonds_karp

SEARCH_ALGORITHMS = {"bfs": bfs, "dijkstra": dijkstra, "astar": astar}

__all__ = ["bfs", "dijkstra", "astar", "edmonds_karp", "SEARCH_ALGORITHMS"]
