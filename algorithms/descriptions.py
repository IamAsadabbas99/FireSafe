"""
descriptions.py - pseudocode and step-by-step cost of each algorithm.

One source of truth used by the Algorithm Laboratory (highlights the running line),
the Complexity Analysis page and the PDF report. Each line is
(pseudocode, cost of one execution, number of executions).
"""

ALGORITHM_INFO = {
    "bfs": {
        "name": "Breadth-First Search", "short": "BFS",
        "purpose": "Finds the route with the fewest connections (hops). Every connection counts the same.",
        "structure": "FIFO queue",
        "why_correct": "The queue releases nodes in non-decreasing hop count, so the first time a destination "
                       "leaves the queue, no route with fewer hops can exist.",
        "lines": [
            ("visited \u2190 {s}; parent[s] \u2190 nil; Q \u2190 [s]", "O(1)", "1"),
            ("while Q is not empty", "O(1)", "\u2264 V + 1"),
            ("    u \u2190 DEQUEUE(Q)", "O(1)", "\u2264 V"),
            ("    if u is a destination: return path", "O(1)", "\u2264 V"),
            ("    for each connection (u, v)", "O(1)", "\u2264 2E in total"),
            ("        skip it if it is blocked", "O(1)", "\u2264 2E"),
            ("        if v is not visited", "O(1) average", "\u2264 2E"),
            ("            mark v; parent[v] \u2190 u; ENQUEUE(Q, v)", "O(1)", "\u2264 V"),
            ("return NO ROUTE", "O(1)", "\u2264 1"),
        ],
        "highlight": {"init": [0], "pop": [1, 2], "goal": [3], "blocked": [4, 5], "push": [6, 7], "fail": [8]},
        "sum": "O(1) + O(V) + O(2E) = O(V + E)",
        "time": "O(V + E)", "space": "O(V)",
        "space_detail": "The queue, the visited set and the parent map each hold at most V entries. "
                        "The adjacency list itself takes O(V + E).",
        "growth": "Doubling the building doubles the work. The number of nodes and connections is all that matters.",
    },
    "dijkstra": {
        "name": "Dijkstra's Algorithm", "short": "Dijkstra",
        "purpose": "Finds the route with the smallest total cost when connections take different times.",
        "structure": "Binary min-heap ordered by g",
        "why_correct": "Weights are never negative. When a node leaves the heap with cost d, every other route to it "
                       "must pass through a node that costs at least d, so d is final.",
        "lines": [
            ("dist[s] \u2190 0; H \u2190 min-heap with (0, s)", "O(1)", "1"),
            ("while H is not empty", "O(1)", "\u2264 2E + 1"),
            ("    (d, u) \u2190 EXTRACT-MIN(H); skip if u is settled", "O(log V)", "\u2264 2E + 1"),
            ("    if u is a destination: return path", "O(1)", "\u2264 V"),
            ("    for each connection (u, v)", "O(1)", "\u2264 2E in total"),
            ("        skip it if it is blocked", "O(1)", "\u2264 2E"),
            ("        if dist[u] + w(u, v) < dist[v]", "O(1)", "\u2264 2E"),
            ("            dist[v] \u2190 dist[u] + w(u, v); parent[v] \u2190 u", "O(1)", "\u2264 2E"),
            ("            INSERT(H, (dist[v], v))", "O(log V)", "\u2264 2E"),
            ("return NO ROUTE", "O(1)", "\u2264 1"),
        ],
        "highlight": {"init": [0], "pop": [1, 2], "goal": [3], "blocked": [4, 5], "push": [6, 7, 8],
                      "relax": [6, 7, 8], "fail": [9]},
        "sum": "O(E log E) heap work + O(V + E) = O((V + E) log V), because log E \u2264 2 log V",
        "time": "O((V + E) log V)", "space": "O(V + E)",
        "space_detail": "dist, parent and the settled set hold V entries. The heap may contain outdated entries, "
                        "at most one per relaxation, so up to O(E). The graph takes O(V + E).",
        "growth": "Slightly more than linear: each doubling also adds one more level to the heap.",
    },
    "astar": {
        "name": "A* Search", "short": "A*",
        "purpose": "Finds the same minimum-cost route as Dijkstra, but searches towards the destination first.",
        "structure": "Binary min-heap ordered by f = g + h",
        "why_correct": "h(n) = r \u00d7 straight-line distance, with r the smallest cost per metre in the building. No "
                       "route can beat that, so h never overestimates. It is also consistent, so a closed node is final.",
        "lines": [
            ("g[s] \u2190 0; OPEN \u2190 min-heap with (h(s), s); CLOSED \u2190 {}", "O(1)", "1"),
            ("while OPEN is not empty", "O(1)", "\u2264 2E + 1"),
            ("    u \u2190 node with smallest f = g + h; skip if closed", "O(log V)", "\u2264 2E + 1"),
            ("    if u is a destination: return path", "O(1)", "\u2264 V"),
            ("    for each connection (u, v), v not in CLOSED", "O(1)", "\u2264 2E in total"),
            ("        skip it if it is blocked", "O(1)", "\u2264 2E"),
            ("        if g[u] + w(u, v) < g[v]", "O(1)", "\u2264 2E"),
            ("            g[v] \u2190 g[u] + w(u, v); parent[v] \u2190 u", "O(1)", "\u2264 2E"),
            ("            INSERT(OPEN, (g[v] + h(v), v))", "O(log V)", "\u2264 2E"),
            ("return NO ROUTE", "O(1)", "\u2264 1"),
        ],
        "highlight": {"init": [0], "pop": [1, 2], "goal": [3], "blocked": [4, 5], "push": [6, 7, 8],
                      "relax": [6, 7, 8], "fail": [9]},
        "sum": "On a stored graph with a consistent heuristic: O((V + E) log V). In a general search space with "
               "branching factor b and solution depth d the worst case is exponential, O(b^d).",
        "time": "O(b^d) worst case in general; O((V + E) log V) on this graph", "space": "O(V + E)",
        "space_detail": "Same as Dijkstra plus one cached h value per reached node. In a general search space OPEN and "
                        "CLOSED can also grow exponentially.",
        "growth": "Depends on the heuristic. A perfect h expands only the route; h = 0 behaves exactly like Dijkstra.",
    },
    "edmonds_karp": {
        "name": "Edmonds-Karp Maximum Flow", "short": "Edmonds-Karp",
        "purpose": "Calculates how many occupants per interval the network can carry to the exits, and what limits it.",
        "structure": "Residual network searched with BFS",
        "why_correct": "When no augmenting path is left, the nodes still reachable from S define a cut whose capacity "
                       "equals the flow. By the max-flow min-cut theorem that flow is the maximum.",
        "lines": [
            ("build residual network with super-source S and super-sink T", "O(V + E)", "1"),
            ("while BFS finds a shortest path P from S to T", "O(E)", "O(VE)"),
            ("    b \u2190 smallest residual capacity on P", "O(V)", "O(VE)"),
            ("    for each arc (u, v) on P", "O(1)", "\u2264 V per path"),
            ("        residual(u, v) \u2190 residual(u, v) \u2212 b", "O(1)", "\u2264 V per path"),
            ("        residual(v, u) \u2190 residual(v, u) + b", "O(1)", "\u2264 V per path"),
            ("    flow \u2190 flow + b", "O(1)", "O(VE)"),
            ("bottlenecks \u2190 arcs crossing the minimum cut; return flow", "O(V + E)", "1"),
        ],
        "highlight": {"init": [0], "augment": [1, 2, 3, 4, 5, 6], "goal": [7]},
        "sum": "O(VE) augmentations \u00d7 O(E) per BFS = O(VE\u00b2)",
        "time": "O(VE\u00b2)", "space": "O(V + E)",
        "space_detail": "Two residual arcs per connection plus the BFS queue and parent map.",
        "growth": "The bound grows very quickly, but real buildings need few augmenting paths: each one saturates "
                  "a door, a staircase or an exit.",
    },
}
