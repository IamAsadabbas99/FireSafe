"""
pdf_report.py - builds the PDF report of one stored simulation result with ReportLab.

Every figure comes from the stored result, from algorithm runs made while the report
is written (dry run, benchmark, NetworkX check), or from the last recorded pytest run.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Circle, Drawing, Group, Line, PolyLine, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, ListFlowable, ListItem, CondPageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from algorithms import dijkstra
from algorithms.descriptions import ALGORITHM_INFO
from services.analysis import ALGORITHM_NAMES, scenario_graphs
from services.benchmark import run_benchmark
from services.verification import verify

TEST_RECORD = Path(__file__).resolve().parent.parent / "tests" / "last_run.json"

NAVY, INK, MUTED, RULE = HexColor("#15304F"), HexColor("#16263B"), HexColor("#55657A"), HexColor("#D5DEE9")
PALE, RED, GREEN, ORANGE = HexColor("#F1F5FA"), HexColor("#B3261E"), HexColor("#13915A"), HexColor("#D9750B")
SERIES = {"bfs": HexColor("#2F6FDE"), "dijkstra": HexColor("#0E9AA7"), "astar": HexColor("#8A4FD6"),
          "edmonds_karp": NAVY}
WIDTH = A4[0] - 36 * mm

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.6, leading=13.6, textColor=INK, spaceAfter=5)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.2, leading=11, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.3, leading=10.6, spaceAfter=0)
CELL_R = ParagraphStyle("cellr", parent=CELL, alignment=TA_RIGHT)
CODE = ParagraphStyle("code", parent=CELL, fontName="Courier", fontSize=7.8, leading=10)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold", textColor=NAVY)
HEAD_R = ParagraphStyle("headr", parent=HEAD, alignment=TA_RIGHT)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=NAVY,
                    spaceBefore=12, spaceAfter=6, keepWithNext=1)
H2 = ParagraphStyle("h2", parent=H1, fontSize=11, leading=14, spaceBefore=8, spaceAfter=3)
TITLE = ParagraphStyle("title", parent=H1, fontSize=25, leading=30, spaceBefore=0, spaceAfter=4)

SYMBOLS = "\u2190\u2192\u2264\u2265\u2212\u221e\u222a\u2208"


def text(value) -> str:
    """
    Escape a value for a Paragraph. The built-in PDF fonts cover Western European text;
    mathematical signs come from the Symbol font, anything else is shown as '?'.
    """
    raw = "".join(c if c in SYMBOLS else c.encode("cp1252", "replace").decode("cp1252") for c in str(value))
    return re.sub(f"([{SYMBOLS}])", r'<font name="Symbol">\1</font>', escape(raw))


def plain(value) -> str:
    """Text for drawings, which cannot mix fonts."""
    return str(value).encode("cp1252", "replace").decode("cp1252")


def p(value, style=BODY):
    return Paragraph(text(value), style)


def seconds(value) -> str:
    if value is None:
        return "not reached"
    return f"{value:.1f} s" if value < 120 else f"{int(value // 60)} min {int(value % 60)} s"


def bullets(items):
    return ListFlowable([ListItem(p(i), leftIndent=12) for i in items], bulletType="bullet", bulletFontSize=6,
                        leftIndent=12, bulletOffsetY=-2)


def table(header, rows, widths, right=(), code=()):
    """A ruled table whose header repeats on every page. Widths are fractions of the text width."""
    data = [[p(h, HEAD_R if i in right else HEAD) for i, h in enumerate(header)]]
    for row in rows:
        data.append([c if hasattr(c, "wrapOn") else p(c, CELL_R if i in right else CODE if i in code else CELL)
                     for i, c in enumerate(row)])
    result = Table(data, colWidths=[w * WIDTH for w in widths], repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.8), ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5)]))
    return result


def facts(pairs):
    """Two columns of label and value."""
    cells = [[p(k, SMALL), p(v, CELL)] for k, v in pairs]
    if len(cells) % 2:
        cells.append(["", ""])
    rows = [cells[i] + cells[i + 1] for i in range(0, len(cells), 2)]
    result = Table(rows, colWidths=[w * WIDTH for w in (0.19, 0.31, 0.19, 0.31)], hAlign="LEFT")
    result.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return result


# -- drawings ----------------------------------------------------------------------
def floor_drawing(data, floor, route):
    """One floor to scale, with hazards in red and the recommended route in green."""
    nodes = {n["id"]: n for n in data["layout"]["nodes"]}
    scale = min(WIDTH / floor["width"], 175 / floor["height"])
    height = floor["height"] * scale
    drawing = Drawing(floor["width"] * scale, height + 16)
    at = lambda n: (n["x"] * scale, height - n["y"] * scale)                                    # noqa: E731
    drawing.add(String(0, height + 5, plain(floor["name"]), fontName="Helvetica-Bold", fontSize=9, fillColor=NAVY))
    drawing.add(Rect(0, 0, floor["width"] * scale, height, fillColor=HexColor("#F7F9FC"), strokeColor=RULE))
    fills = {"room": white, "corridor": HexColor("#E4EBF4"), "stair": HexColor("#C9D7E8"),
             "exit": HexColor("#BFE6D3"), "assembly": HexColor("#DDF1E7"), "hazard_area": HexColor("#FBE3C8")}
    here = [n for n in data["layout"]["nodes"] if n["floor_id"] == floor["id"]]
    blocked = set(data["effect"]["blocked_nodes"])
    for n in sorted(here, key=lambda n: n["type"] != "corridor"):
        x, y = at(n)
        drawing.add(Rect(x - n["width"] * scale / 2, y - n["height"] * scale / 2, n["width"] * scale,
                         n["height"] * scale, fillColor=HexColor("#F3C9C5") if n["id"] in blocked else fills[n["type"]],
                         strokeColor=HexColor("#A9B8CB") if n["type"] != "corridor" else None, strokeWidth=0.5))
    closed, slowed = set(data["effect"]["blocked_edges"]), set(data["effect"]["slowed_edges"])
    for e in data["layout"]["edges"]:
        a, b = nodes[e["source_id"]], nodes[e["target_id"]]
        if a["floor_id"] != floor["id"] or b["floor_id"] != floor["id"] or b["type"] == "assembly":
            continue
        color, width = (RED, 2) if e["id"] in closed else (ORANGE, 1.4) if e["id"] in slowed else (HexColor("#8FA3BC"), 0.6)
        drawing.add(Line(*at(a), *at(b), strokeColor=color, strokeWidth=width,
                         strokeDashArray=[3, 2] if e["id"] in closed else None))
    for h in data["hazards"]:
        if h["is_active"] and h["radius"] and h["floor_id"] == floor["id"]:
            drawing.add(Circle(h["x"] * scale, height - h["y"] * scale, h["radius"] * scale, strokeColor=RED,
                               fillColor=None, strokeWidth=1, strokeDashArray=[2, 2]))
    run = []
    for node_id in route + [None]:
        n = nodes.get(node_id)
        if n and n["floor_id"] == floor["id"]:
            run += at(n)
        else:
            if len(run) > 2:
                drawing.add(PolyLine(run, strokeColor=GREEN, strokeWidth=3, strokeLineJoin=1, strokeLineCap=1))
            run = []
    for n in here:
        if n["type"] in ("room", "exit", "stair"):
            x, y = at(n)
            words, lines = plain(n["name"]).replace(f"({plain(floor['name'])})", "").split(), [""]
            for word in words:                          # wrap to the width of the room
                if lines[-1] and (len(lines[-1]) + len(word)) * 2.7 > n["width"] * scale:
                    lines.append("")
                lines[-1] = f"{lines[-1]} {word}".strip()
            for i, line in enumerate(lines):
                drawing.add(String(x, y - 8 - i * 6, line, fontName="Helvetica", fontSize=5.4, fillColor=INK,
                                   textAnchor="middle"))
    return drawing


def style_axis(axis, size=7.5):
    axis.labels.fontName, axis.labels.fontSize, axis.labels.fillColor = "Helvetica", size, MUTED
    axis.strokeColor = RULE


def nice_max(value):
    if value <= 0:
        return 1
    power = 10.0
    while power > value:
        power /= 10
    while power * 10 <= value:
        power *= 10
    return next(m * power for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * power >= value)


def bar_drawing(title, labels, values, colors, fmt, width):
    drawing = Drawing(width, 128)
    drawing.add(String(0, 118, title, fontName="Helvetica-Bold", fontSize=8.5, fillColor=INK))
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 30, 18, width - 36, 86
    chart.data, chart.categoryAxis.categoryNames = [values], labels
    chart.valueAxis.valueMin, chart.valueAxis.valueMax = 0, nice_max(max(values) * 1.15)
    chart.valueAxis.valueStep = chart.valueAxis.valueMax / 4
    chart.valueAxis.visibleGrid, chart.valueAxis.gridStrokeColor = 1, HexColor("#E8EDF4")
    chart.valueAxis.labelTextFormat = lambda v: f"{v:.3g}"
    chart.groupSpacing = 14
    for i, color in enumerate(colors):
        chart.bars[(0, i)].fillColor, chart.bars[(0, i)].strokeColor = color, None
    chart.barLabels.nudge, chart.barLabels.fontSize, chart.barLabels.fontName = 6, 7.5, "Helvetica-Bold"
    chart.barLabels.fillColor, chart.barLabelFormat = INK, fmt
    style_axis(chart.valueAxis), style_axis(chart.categoryAxis)
    drawing.add(chart)
    return drawing


def exit_drawing(usage):
    height = 22 * len(usage) + 24
    drawing = Drawing(WIDTH, height)
    chart = HorizontalBarChart()
    chart.x, chart.y, chart.width, chart.height = 90, 18, WIDTH - 130, height - 24
    ordered = list(reversed(usage))
    chart.data, chart.categoryAxis.categoryNames = [[e["count"] for e in ordered]], [plain(e["name"]) for e in ordered]
    chart.valueAxis.valueMin, chart.valueAxis.valueMax = 0, nice_max(max(1, max(e["count"] for e in ordered)) * 1.1)
    chart.valueAxis.visibleGrid, chart.valueAxis.gridStrokeColor = 1, HexColor("#E8EDF4")
    chart.valueAxis.valueStep = chart.valueAxis.valueMax / 5
    chart.valueAxis.labelTextFormat = lambda v: f"{v:g}"
    chart.bars[0].fillColor, chart.bars[0].strokeColor = GREEN, None
    chart.barLabelFormat, chart.barLabels.nudge = "%d", 9
    chart.barLabels.fontName, chart.barLabels.fontSize, chart.barLabels.fillColor = "Helvetica-Bold", 8, INK
    style_axis(chart.valueAxis), style_axis(chart.categoryAxis, 8)
    drawing.add(chart)
    return drawing


def line_drawing(series, x_title, y_title, width=WIDTH, height=165, markers=False):
    """series: [(name, colour, [(x, y), ...])]"""
    drawing = Drawing(width, height)
    chart = LinePlot()
    chart.x, chart.y, chart.width, chart.height = 38, 30, width - 50, height - 58
    chart.data = [points for _, _, points in series]
    for i, (_, color, _) in enumerate(series):
        chart.lines[i].strokeColor, chart.lines[i].strokeWidth = color, 1.6
        if markers:
            from reportlab.graphics.widgets.markers import makeMarker
            chart.lines[i].symbol = makeMarker("FilledCircle", size=4, fillColor=color, strokeColor=None)
    chart.xValueAxis.valueMin, chart.yValueAxis.valueMin = 0, 0
    chart.xValueAxis.valueMax = nice_max(max(x for _, _, pts in series for x, _ in pts))
    chart.yValueAxis.valueMax = nice_max(max(y for _, _, pts in series for _, y in pts))
    chart.xValueAxis.valueStep, chart.yValueAxis.valueStep = chart.xValueAxis.valueMax / 5, chart.yValueAxis.valueMax / 4
    chart.xValueAxis.labelTextFormat = chart.yValueAxis.labelTextFormat = lambda v: f"{v:.3g}" if v < 100 else f"{v:.0f}"
    chart.yValueAxis.visibleGrid, chart.yValueAxis.gridStrokeColor = 1, HexColor("#E8EDF4")
    style_axis(chart.xValueAxis), style_axis(chart.yValueAxis)
    drawing.add(chart)
    drawing.add(String(38 + (width - 50) / 2, 6, x_title, fontName="Helvetica", fontSize=7.5, fillColor=MUTED, textAnchor="middle"))
    label = Group(String(0, 0, y_title, fontName="Helvetica", fontSize=7.5, fillColor=MUTED, textAnchor="middle"))
    label.rotate(90)
    side = Group(label)
    side.translate(9, 30 + (height - 58) / 2)
    drawing.add(side)
    legend = Legend()
    legend.x, legend.y, legend.alignment, legend.columnMaximum = 38, height - 8, "right", 1
    legend.fontName, legend.fontSize, legend.fillColor = "Helvetica", 8, INK
    legend.dx = legend.dy = 7
    legend.deltax, legend.dxTextSpace, legend.strokeWidth = 75, 4, 0
    legend.colorNamePairs = [(color, name) for name, color, _ in series]
    drawing.add(legend)
    return drawing


# -- sections ------------------------------------------------------------------------
def dry_run(graph, data):
    """The first expansions of Dijkstra on this route, taken from a traced run."""
    names = lambda n: graph.nodes[n].name                                                       # noqa: E731
    goal = data["exits"]["recommended"]["exit_id"]
    steps = dijkstra(graph, data["exits"]["start"], goal, mode="safety", trace=True).steps
    rows, current = [], None
    for step in steps:
        if step["op"] == "pop":
            current = [len(rows) + 1, names(step["node"]), f"{step['g']:.1f}", [], step["frontier"]]
            rows.append(current)
        elif step["op"] in ("push", "relax") and current:
            current[3].append(f"{names(step['to'])} = {step['g']:.1f}")
            current[4] = step["frontier"]
    shown = rows if len(rows) <= 9 else rows[:7] + rows[-1:]
    body = []
    for row in shown:
        queue = ", ".join(f"{names(n)} {c:.1f}" for n, c in row[4][:4]) + (" ..." if len(row[4]) > 4 else "")
        body.append([row[0], row[1], row[2], "; ".join(row[3]) or "nothing cheaper", queue or "empty"])
    note = f" Steps 8 to {len(rows) - 1} are left out here; the Algorithm Laboratory shows all of them." if len(rows) > 9 else ""
    return body, note


def testing_section():
    try:
        record = json.loads(TEST_RECORD.read_text(encoding="utf-8"))
        rows = [[f["file"], f["passed"], f["failed"], f["skipped"], f"{f['seconds']:.2f} s"] for f in record["files"]]
        summary = (f"Last recorded run of the automated tests: {record['finished']}. {record['passed']} passed, "
                   f"{record['failed']} failed, {record['skipped']} skipped.")
        return [p(summary), table(["Test file", "Passed", "Failed", "Skipped", "Duration"], rows,
                                  (0.44, 0.13, 0.13, 0.13, 0.17), right=(1, 2, 3, 4))]
    except (OSError, ValueError, KeyError, TypeError):
        return [p("No recorded test run was found on this computer. Run \"python -m pytest\" and create the report again.")]


LIMITATIONS = [
    "This is an academic decision-support simulation, not a certified life-safety system. A simulated route does not guarantee safety in a real fire.",
    "Fire and smoke are placed by the user. FireSafe does not predict how they spread.",
    "Walking speeds, reaction delays, capacities and smoke penalties are assumptions that can be changed. They were not calibrated against real evacuations.",
    "Crowding causes queues at connections but does not reduce walking speed. People do not panic, form groups or turn back for others.",
    "The simulation moves in fixed intervals, so capacities act per interval and not continuously.",
    "Maximum flow is a steady-state throughput. It is not an evacuation time.",
    "Rooms are single graph nodes, so walking inside a room is only covered by its door connection.",
]


def build_report(result, path) -> None:
    data = json.loads(result.result_json)
    scenario = result.scenario
    building, exits, capacity = data["layout"]["building"], data["exits"], data["capacity"]
    interval = f"{data['interval']:g} s"
    base, effect = scenario_graphs(scenario)
    graph = effect.graph
    best = exits["recommended"] if exits["found"] else None
    story = []

    # 1. summary
    story += [p("FireSafe", ParagraphStyle("brand", parent=H2, textColor=RED, spaceBefore=0)),
              p("Evacuation simulation report", TITLE),
              p(f"{building['name']}, {data['scenario']['name']}", ParagraphStyle("sub", parent=BODY, fontSize=12, leading=16, spaceAfter=10)),
              facts([("Building", f"{building['name']} ({building['building_type']})"), ("Address", building["address"] or "not given"),
                     ("Scenario type", data["scenario"]["type_label"]), ("Simulated", result.created_at.strftime("%d %B %Y, %H:%M UTC")),
                     ("Run by", result.user.full_name if result.user else "System"), ("Result number", result.id),
                     ("Routing algorithm", ALGORITHM_NAMES[data["algorithm"]]),
                     ("Exit choice", "Balanced over exits" if data["strategy"] == "balanced" else "Own shortest route")]),
              Spacer(1, 10)]
    if data["remaining"]:
        verdict = f"{data['evacuated']} of {data['total']} simulated occupants reached an exit. {data['remaining']} did not."
    else:
        verdict = f"All {data['total']} simulated occupants reached an exit in {seconds(data['completion_time'])}."
    story.append(Paragraph(f"<b>{text(verdict)}</b>", ParagraphStyle("verdict", parent=BODY, fontSize=11, leading=15,
                           textColor=RED if data["remaining"] else GREEN)))
    story += [p(f"{s['count']} at {s['name']}: {s['reason']}.") for s in data["stranded"]]
    story += [facts([("Last person out", seconds(data["completion_time"])), ("Average time", seconds(data["average_time"])),
                     ("Average waiting", seconds(data["average_wait"])), ("Most people waiting", data["peak_waiting"]),
                     ("Maximum flow", f"{capacity['max_flow']} people per {interval}"), ("Flow lower bound", seconds(capacity["lower_bound_s"]))]),
              Spacer(1, 6), p(LIMITATIONS[0], SMALL)]

    # 2. problem
    story += [p("1. Problem and model", H1),
              p("When part of a building becomes unusable, the nearest exit may be unreachable or crowded. FireSafe models the building as a graph and answers three questions: which route has the lowest cost, which exit suits a group, and how many people the network can carry."),
              table(["Item", "Definition"], [
                  ["Input", "Building graph, hazards with severity and start time, occupants with speed and reaction delay"],
                  ["Output", "Route, recommended exit, maximum flow and bottlenecks, simulated movement of every occupant"],
                  ["Vertices V", "Rooms, corridor sections, staircases, exits and assembly points"],
                  ["Edges E", "Doors, corridor connections, stair flights and exit passages with distance, travel time and capacity"],
                  ["Edge cost", "Travel time, increased by the exposure penalty where smoke or a hazard area is present"]], (0.2, 0.8)),
              p("2. Scenario", H1), p(data["scenario"]["description"] or "No description was entered.")]
    if data["hazards"]:
        story.append(table(["Hazard", "Location", "Effect", "Starts", "In use"], [
            [h["type_label"], h["target"], f"{h['capacity']} per interval" if h["type"] == "capacity_limit" else f"{h['severity_label']} severity",
             f"{h['activation_time']:g} s", "Yes" if h["is_active"] else "No"] for h in data["hazards"]], (0.2, 0.4, 0.2, 0.1, 0.1), right=(3,)))
    else:
        story.append(p("No hazards. This run is the baseline."))
    profiles = {}
    for g in data["groups"]:
        item = profiles.setdefault((g["profile"], g["speed"], g["delay"]), 0)
        profiles[(g["profile"], g["speed"], g["delay"])] = item + g["count"]
    story += [p("Occupants", H2), table(["Profile", "People", "Walking speed", "Reaction delay"], [
        [data["assumptions"]["profiles"][k[0]]["label"], n, f"{k[1]:g} m/s", f"{k[2]:g} s + up to {data['assumptions']['delay_spread']:g} s"]
        for k, n in sorted(profiles.items(), key=lambda i: -i[1])], (0.4, 0.15, 0.2, 0.25), right=(1, 2, 3))]

    # 3. graph
    g = data["graph"]
    story += [p("3. Graph representation", H1),
              p(f"The building is stored as an adjacency list with {g['vertices']} vertices and {g['edges']} connections. Two-way connections appear in the list of both ends. Hazards change a copy of the graph, so the original building stays the same. A few entries:"),
              table(["Vertex", "Neighbours (travel time, capacity per interval)"], [
                  [row["node"], "; ".join(f"{a['to']} ({a['time']} s, {a['capacity']}{'' if a['open'] else ', closed'})" for a in row["arcs"])]
                  for row in g["adjacency_sample"]], (0.26, 0.74)), Spacer(1, 8),
              p("Floor plans", H2),
              p("Green: recommended route. Red dashed: closed. Orange: slowed by smoke. Drawn to scale from the stored plan.", SMALL)]
    route = best["path"] if best else []
    for floor in data["layout"]["floors"]:
        story += [KeepTogether([floor_drawing(data, floor, route), Spacer(1, 8)])]

    # 4. algorithms
    story.append(p("4. Algorithms", H1))
    for info in ALGORITHM_INFO.values():
        story += [KeepTogether([p(info["name"], H2), p(f"{info['purpose']} Data structure: {info['structure']}. {info['why_correct']}")])]

    # 5. routes
    story.append(p("5. Route and exit selection", H1))
    story += [p(line) for line in exits["explanation"]]
    if best:
        story.append(Paragraph("<b>Route:</b> " + text(" \u2192 ".join(best["path_names"])), BODY))
    story += [table(["Exit", "Status", "Walk", "Penalty", "Queue", "Total", "Distance"], [
        [o["exit_name"], "Recommended" if o.get("rank") == 1 else o["status"]] +
        ([f"{o['travel_time']} s", f"{o['exposure_penalty']} s", f"{o['queue_time']} s", f"{o['score']} s", f"{o['distance']} m"]
         if o["reachable"] else [""] * 5) for o in exits["options"]], (0.2, 0.2, 0.12, 0.12, 0.12, 0.12, 0.12), right=(2, 3, 4, 5, 6))]
    if best and exits["start"] in graph.nodes and best["exit_id"] in graph.nodes:
        rows, note = dry_run(graph, data)
        if rows:
            story += [CondPageBreak(130), p("Dry run of Dijkstra's algorithm", H2),
                      p(f"From {exits['start_name']} to {best['exit_name']}. Each row takes the cheapest vertex out of the heap and relaxes its connections.{note}"),
                      table(["Step", "Taken out", "Cost", "Improved costs", "Heap afterwards"], rows, (0.07, 0.2, 0.09, 0.32, 0.32), right=(0, 2))]

    # 6. comparison
    names = [c["name"] for c in data["comparison"]]
    colors = [SERIES[c["algorithm"]] for c in data["comparison"]]
    found = all(c["found"] for c in data["comparison"])
    third = WIDTH / 3
    charts = [[bar_drawing("Execution time (ms)", names, [c["mean_ms"] for c in data["comparison"]], colors, "%.4f", third - 6),
               bar_drawing("Nodes explored", names, [c["nodes_visited"] for c in data["comparison"]], colors, "%d", third - 6),
               bar_drawing("Route cost (s)", names, [c["cost"] for c in data["comparison"]], colors, "%.1f", third - 6) if found else ""]]
    story += [p("6. Algorithm results", H1),
              p(f"The three searches answered the same query on the same graph. Times are averages of {data['comparison'][0]['trials']} runs measured with time.perf_counter() on the computer that ran the simulation."),
              table(["Algorithm", "Mean time", "Nodes", "Connections", "Hops", "Distance", "Cost"], [
                  [c["name"], f"{c['mean_ms']:.4f} ms", c["nodes_visited"], c["edges_explored"]] +
                  ([c["hops"], f"{c['distance']} m", f"{c['cost']} s"] if c["found"] else ["no route", "", ""])
                  for c in data["comparison"]], (0.16, 0.16, 0.12, 0.16, 0.12, 0.14, 0.14), right=(1, 2, 3, 4, 5, 6)),
              Spacer(1, 6), Table(charts, colWidths=[third] * 3, style=[("LEFTPADDING", (0, 0), (-1, -1), 0)]),
              p("BFS minimises the number of connections, so its route can cost more. Dijkstra and A* always return the same minimum cost; A* usually expands fewer vertices.")]

    # 7. capacity
    story += [p("7. Capacity and bottlenecks", H1),
              p(f"Edmonds-Karp found a maximum flow of {capacity['max_flow']} people per {interval} from all rooms to all open exits, using {capacity['augmentations']} augmenting paths in {capacity['mean_ms']:.4f} ms on average. This is network throughput, not an evacuation time."),
              table(["Exit", "Flow", "Capacity", "Utilization", "Status"], [
                  [x["name"], x["flow"], x["capacity"], f"{x['utilization'] * 100:.0f}%", "Closed" if x["blocked"] else "Full" if x["utilization"] >= 1 else "Open"]
                  for x in capacity["exits"]], (0.36, 0.14, 0.16, 0.16, 0.18), right=(1, 2, 3)),
              Spacer(1, 5), p("The flow is limited by: " + ("; ".join(capacity["bottlenecks"]) or "no open route") + ".")]
    levels = {f["level"]: f["name"] for f in data["layout"]["floors"]}
    story.append(table(["If only this floor leaves", "Maximum flow", "Limited by"], [
        [levels[f["level"]], f["max_flow"], "; ".join(f["limited_by"]) or "no open route"] for f in capacity["by_floor"]],
        (0.27, 0.17, 0.56), right=(1,)))

    # 8. simulation
    points = [(0, 0, data["total"], 0)] + [(h["time"], h["evacuated"], h["remaining"], h["waiting"]) for h in data["history"]]
    replans = data["replans"]
    replanned = ("No hazard started during the run, so routes were planned once." if not replans else
                 f"Routes were planned again {'once' if replans == 1 else f'{replans} times'} because a hazard started during the run.")
    story += [p("8. Occupant simulation", H1),
              p(f"Every occupant reacts, walks along the chosen route and queues where a connection is full. The model advances in intervals of {interval}. {replanned}"),
              KeepTogether([line_drawing([("Evacuated", GREEN, [(t, e) for t, e, _, _ in points]),
                                          ("Remaining", HexColor("#46628A"), [(t, r) for t, _, r, _ in points]),
                                          ("Waiting", ORANGE, [(t, w) for t, _, _, w in points])], "Seconds since the alarm", "People")]),
              p("People per exit", H2), exit_drawing(data["exit_usage"])]
    if data["congestion"]:
        story += [p("Longest queues", H2), table(["Connection", "People passed", "Longest queue", "Total waiting"], [
            [c["name"], c["passed"], c["max_queue"], seconds(c["queued_s"])] for c in data["congestion"][:6]],
            (0.46, 0.18, 0.18, 0.18), right=(1, 2, 3))]

    # 9. complexity
    story += [p("9. Complexity analysis", H1),
              table(["Algorithm", "Time", "Space", "Data structure"], [
                  [i["name"], i["time"], i["space"], i["structure"]] for i in ALGORITHM_INFO.values()], (0.24, 0.36, 0.14, 0.26))]
    for info in ALGORITHM_INFO.values():
        story += [p(info["name"], H2), table(["Pseudocode", "Cost once", "Times executed"],
                  [[Paragraph("&nbsp;" * (len(t) - len(t.lstrip())) + text(t.lstrip()), CODE), c, n] for t, c, n in info["lines"]],
                  (0.62, 0.17, 0.21), code=(1, 2)), Spacer(1, 3),
                  Paragraph(f"<b>Sum:</b> {text(info['sum'].rstrip('.'))}. {text(info['growth'])}", BODY)]
    rows = run_benchmark((20, 200, 1000), trials=8)
    story += [KeepTogether([p("Measured growth", H2),
              p("Runs on generated building graphs, made while this report was written. Each time is the mean of 8 runs from a room to an exit."),
              table(["Nodes", "Connections", "BFS", "Dijkstra", "A*", "Edmonds-Karp"], [
                  [f"{r['nodes']} ({r['label'].lower()})", r["edges"]] + [f"{r[a]['mean_ms']:.4f} ms" for a in ("bfs", "dijkstra", "astar", "edmonds_karp")]
                  for r in rows], (0.18, 0.16, 0.16, 0.16, 0.16, 0.18), right=(0, 1, 2, 3, 4, 5)), Spacer(1, 6),
              line_drawing([(ALGORITHM_NAMES[a], SERIES[a], [(r["nodes"], r[a]["mean_ms"]) for r in rows]) for a in ("bfs", "dijkstra", "astar")],
                           "Nodes in the graph", "Milliseconds", markers=True)])]

    # 10. testing
    story += [p("10. Testing", H1), *testing_section()]
    target = best["exit_id"] if best else next(iter(graph.open_exits()), graph.of_type("exit")[0] if graph.of_type("exit") else None)
    target = getattr(target, "id", target)
    if exits["start"] in graph.nodes and target in graph.nodes:
        checks = verify(graph, exits["start"], target, mode="safety")
        story += [p("Independent check", H2), p("Our results compared with the NetworkX library on this scenario's current graph. NetworkX is used for checking only."),
                  table(["Algorithm", "Quantity", "FireSafe", "NetworkX", "Result"], [
                      [c["algorithm"], c["quantity"], c["firesafe"], c["networkx"], "Match" if c["match"] else "DIFFERENT"] for c in checks],
                      (0.24, 0.28, 0.16, 0.16, 0.16), right=(2, 3))]
    story += [KeepTogether([p("11. Limitations", H1), bullets(LIMITATIONS)])]

    created = datetime.now().strftime("%d %B %Y, %H:%M")

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, A4[1] - 8 * mm, A4[0], 8 * mm, stroke=0, fill=1)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, f"FireSafe, academic simulation. Created {created}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document = BaseDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=17 * mm,
                               bottomMargin=17 * mm, title=plain(f"FireSafe report: {data['scenario']['name']}"),
                               author="FireSafe", subject="Evacuation simulation")
    frame = Frame(document.leftMargin, document.bottomMargin, document.width, document.height, id="main",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    document.addPageTemplates(PageTemplate(id="page", frames=[frame], onPage=decorate))
    document.build(story)
