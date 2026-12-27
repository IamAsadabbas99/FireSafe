# FireSafe

**Intelligent Multi-Floor Fire Evacuation and Emergency Decision Support System**

FireSafe is a web application that turns a building floor plan into a graph and uses algorithms written from scratch to find evacuation routes, choose exits, locate bottlenecks and simulate how people leave the building. It was built for a Bachelor's course in Analysis of Algorithms.

> **Important:** This is an academic decision-support simulation, not a certified life-safety system. Its routes do not guarantee safety in a real emergency, and it does not predict how fire or smoke spreads. In a real building, always follow the official evacuation plan and the instructions of the emergency services.

## Quick start (Windows)

You need Python 3.11 or newer from [python.org](https://www.python.org/downloads/). Then get the code and start the app from a terminal:

```
git clone https://github.com/IamAsadabbas99/FireSafe.git
cd FireSafe
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000** in a browser. Press `Ctrl+C` in the terminal to stop.

If PowerShell refuses to run `activate`, use `venv\Scripts\activate.bat` in Command Prompt, or skip activation and run `venv\Scripts\python -m pip install -r requirements.txt` followed by `venv\Scripts\python app.py`.

The first start creates the database and the demo building, and runs the five sample scenarios once so the dashboard shows real results. No internet connection is needed after installation, and no paid service is used.

## Demo accounts

These accounts exist only in your local database and are also listed on the sign-in page.

| Role | Username | Password | Can do |
|---|---|---|---|
| System Administrator | `admin` | `Admin@123` | Everything, including users and roles |
| Building Administrator | `building` | `Building@123` | Edit buildings and scenarios, run simulations |
| Safety Officer | `officer` | `Officer@123` | Edit scenarios, run simulations |
| Viewer | `viewer` | `Viewer@123` | View, plan routes, run algorithms, download reports |

People who register themselves become Viewers. A System Administrator can change their role on the **Users and roles** page. Change or disable the demo accounts before you let other people use the application.

## A five-minute tour

1. **Dashboard:** the active scenario, totals and measured algorithm times.
2. **Buildings, Edit plan:** place rooms, corridors, staircases and exits, connect them, undo and redo, save. **Load Demo Building** adds a fresh copy of the sample university building.
3. **Emergency scenarios:** choose a scenario and place a fire, smoke, a blocked corridor or a blocked exit on the plan.
4. **Route planner:** choose a starting room. FireSafe ranks every exit and explains its choice.
5. **Algorithm laboratory:** press *Show where BFS and Dijkstra differ*, then step through the search.
6. **Comparison, Capacity, Complexity:** measured times, maximum flow and bottlenecks, growth on larger graphs.
7. **Occupant simulation:** press Start and watch the people move. Pause, resume, reset or change the speed.
8. **Results and Reports:** stored runs and a PDF report.

## Features

- Sign-in with hashed passwords, sessions and four roles
- Building management with several floors, duplication and an SVG floor-plan editor
- Emergency scenarios with six hazard types (fire, smoke, blocked corridor, blocked exit, staircase unavailable, reduced capacity), severity and activation time
- Hazard-aware routing on a copy of the graph; the building itself is never changed
- Exit choice that weighs walking time, smoke exposure and expected queues, with a clear warning when no exit can be reached
- Step-by-step animation of all four algorithms with the pseudocode line that is running
- Capacity and bottleneck analysis, kept separate from evacuation time
- Simulation of up to 1,000 occupants with different speeds, reaction times and step-free needs
- Comparison charts, benchmark on 20, 200 and 1,000 nodes, NetworkX cross-check
- PDF reports with floor plans, charts, a dry run and testing outcomes

## Algorithms

All four are implemented in `algorithms/` without library functions for paths or flow. V is the number of nodes, E the number of connections.

| Algorithm | Used for | Time | Extra space |
|---|---|---|---|
| Breadth-First Search | Route with the fewest connections | O(V + E) | O(V) |
| Dijkstra with a binary heap | Route with the lowest total cost | O((V + E) log V) | O(V + E) |
| A* | Same optimal route, guided towards the exit | O((V + E) log V) with a consistent heuristic | O(V + E) |
| Edmonds-Karp | Maximum number of people per interval, bottlenecks | O(V E²) | O(V + E) |

- **Edge cost** is travel time, distance, or travel time increased by smoke exposure.
- **A\* heuristic:** straight-line 3D distance multiplied by the lowest cost per metre among open connections. It never overestimates, so the route stays optimal. The *weighted* option can overestimate and is included to show what happens then.
- **NetworkX** is used only to check the results (`services/verification.py` and the tests).

The **Complexity** page derives each bound from the code and measures it. Pseudocode is in the laboratory, and each PDF report contains a dry run of Dijkstra's algorithm.

## How the model works

| Assumption | Value |
|---|---|
| Reference walking speed | 1.2 m/s, half of that on stairs |
| Floor height | 4 m |
| Simulation interval | 5 s |
| Capacity | People who may enter a connection per interval |
| Fire, or critical smoke | Closes the location; people already inside can still leave |
| Lighter smoke | Slows walking and adds an exposure penalty |
| Step-free routes | Never use staircases |

People react after a delay, walk, and queue when a connection is full. The server calculates the whole simulation with these rules, and the browser replays it as an animation. When a hazard starts during the run, everybody's route is planned again.

**Maximum flow is a rate, not an evacuation time.** It gives a lower bound; the simulation is always slower because people need to react, walk and queue.

## Technology

Python, Flask, SQLAlchemy and SQLite on the server; HTML, CSS, JavaScript, SVG and Chart.js in the browser; ReportLab for PDF; pytest and NetworkX for testing. Chart.js, the Barlow font and the Lucide icons are included in `static/`, so nothing is loaded from the internet.

## Folder structure

```
FireSafe/
├── app.py                 entry point, error handling, security headers
├── config.py              settings (secrets come from outside the code)
├── requirements.txt
├── algorithms/            bfs, dijkstra, astar, max_flow, heap, descriptions
├── graph/                 graph_manager (adjacency list), graph_builder (plan to graph)
├── simulation/            hazard_manager, exit_selector, capacity_analyzer, occupant_simulator
├── services/              analysis, benchmark, verification, simulation_service, pdf_report
├── database/              models, demo_data, schema.sql, schema (writes schema.sql)
├── routes/                pages and REST API, one file per area
├── templates/             HTML pages
├── static/                css, js, fonts, images
├── tests/                 automated tests
├── reports/               generated PDF reports
├── docs/screenshots/
└── instance/              created on first start: database and secret key
```

## Dependencies

Listed with exact versions in `requirements.txt`: Flask, Flask-SQLAlchemy, SQLAlchemy, Flask-WTF, reportlab, networkx, pytest.

## Database

The database is a file, `instance/firesafe.db`. `python app.py` creates it when it is missing. You can also run:

```
python app.py --init-db      create the database and demo data, then stop
python app.py --reset-db     start again with fresh demo data (the old file is kept as .bak)
```

`database/schema.sql` shows the tables, keys and indexes in plain SQL. After changing `models.py`, write it again with `python -m database.schema`.

## Settings

All are optional environment variables.

| Variable | Meaning |
|---|---|
| `PORT` | Port number, 5000 by default |
| `FIRESAFE_SECRET_KEY` | Session key. Without it a random key is created in `instance/secret_key` |
| `FIRESAFE_DATABASE_URI` | Another database location |
| `FIRESAFE_DEBUG` | `1` turns on Flask's debug mode, for development only |

Example in PowerShell: `$env:PORT = "5050"; python app.py`

## Tests

```
python -m pytest
python -m pytest tests/test_dijkstra.py
```

The full run takes about half a minute. Its outcome is saved in `tests/last_run.json` and printed in the PDF reports.

| File | Covers |
|---|---|
| `test_bfs.py`, `test_dijkstra.py`, `test_astar.py`, `test_max_flow.py` | Hand-solved examples, blocked parts, no route, comparison with NetworkX |
| `test_graph.py` | Floor plan to graph, several floors, invalid and disconnected layouts |
| `test_hazards.py` | One and several blocked corridors, all exits blocked, smoke, activation time |
| `test_simulation.py` | Everybody is accounted for, exit capacity, walking speeds, changes during a run |
| `test_performance.py` | Graphs with 20, 200 and 1,000 nodes, timed with `time.perf_counter()` and averaged |
| `test_app.py` | Pages, roles, input checks, saving, PDF reports, security |

## Screenshots

| | |
|---|---|
| **Dashboard** ![Dashboard](docs/screenshots/01-dashboard.png) | **Floor-plan editor** ![Floor-plan editor](docs/screenshots/02-floor-plan-editor.png) |
| **Emergency scenarios** ![Emergency scenarios](docs/screenshots/03-scenarios.png) | **Route planner** ![Route planner](docs/screenshots/04-route-planner.png) |
| **Algorithm laboratory** ![Algorithm laboratory](docs/screenshots/05-algorithm-lab.png) | **Occupant simulation** ![Occupant simulation](docs/screenshots/06-simulation.png) |
| **Comparison** ![Comparison](docs/screenshots/07-comparison.png) | **Capacity** ![Capacity](docs/screenshots/08-capacity.png) |
| **Results** ![Results](docs/screenshots/09-results.png) | |

## Limitations

- The simulation is a simplified model and has not been checked against real evacuations. Walking speeds, delays and capacities are assumptions you can change.
- Crowding causes queues but does not slow people down between queues. People know the plan and follow it.
- Fire and smoke stay where you place them. FireSafe does not predict how they spread.
- Rooms are single points in the graph, so walking inside a room is not modelled.
- Lifts are not included. A person who needs a step-free route from an upper floor is reported as unable to leave and needs assistance.
- The balanced exit choice is a heuristic. It gives good routes but not a proven minimum evacuation time.
- `python app.py` starts Flask's development server for one computer. It is not set up for public hosting.
