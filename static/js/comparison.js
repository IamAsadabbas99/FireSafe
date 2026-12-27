/* comparison.js - side-by-side measurements of BFS, Dijkstra and A*, plus the size benchmark. */
"use strict";
(async () => {
  const { $, esc, icon, api, busy } = FS;
  let layout = null;
  const query = () => ({ scenario_id: layout.scenario.id, start_id: Number($("#start").value), goal_id: $("#goal").value === "nearest" ? "nearest" : Number($("#goal").value), mode: $("#mode").value, heuristic: $("#heuristic").value });

  async function compare() {
    const d = await api("POST", "/api/algorithms/compare", query());
    const unit = $("#mode").value === "distance" ? "m" : "s";
    $("#results").hidden = false;
    $("#graph-size").textContent = `${d.graph.vertices} nodes, ${d.graph.edges} connections`;
    $("#table").innerHTML = `<table class="data"><thead><tr><th>Algorithm</th><th class="right">Execution time</th><th class="right">Nodes visited</th><th class="right">Connections explored</th>
      <th class="right">Hops</th><th class="right">Distance</th><th class="right">Route cost</th><th class="right" title="Nodes on the route divided by nodes visited">Search efficiency</th><th>Reached</th></tr></thead><tbody>${d.rows.map((r) =>
      `<tr><td><strong>${r.name}</strong></td><td class="right">${r.timing.mean_ms.toFixed(4)} ms</td><td class="right">${r.nodes_visited}</td><td class="right">${r.edges_explored}</td>
      ${r.found ? `<td class="right">${r.hops}</td><td class="right">${r.distance} m</td><td class="right">${r.cost.toFixed(1)} ${unit}</td><td class="right">${r.efficiency}%</td><td>${esc(r.goal_name)}</td>` : '<td colspan="4"></td><td><span class="tag bad">No route</span></td>'}</tr>`).join("")}</tbody></table>
      <p class="small muted" style="padding:10px 12px">Time is the average of ${d.rows[0].timing.trials} runs. Search efficiency is the share of visited nodes that ended up on the route.</p>`;
    const labels = d.rows.map((r) => r.name), colors = d.rows.map((r) => Charts.COLORS[r.algorithm]);
    Charts.bars("#c-time", { labels, colors, values: d.rows.map((r) => r.timing.mean_ms), format: FS.ms, title: "Milliseconds" });
    Charts.bars("#c-nodes", { labels, colors, values: d.rows.map((r) => r.nodes_visited), format: (v) => String(v), title: "Nodes" });
    Charts.bars("#c-cost", { labels, colors, values: d.rows.map((r) => (r.found ? r.cost : 0)), format: (v) => (d.rows[0].found ? `${v.toFixed(1)} ${unit}` : "No route"), title: unit === "m" ? "Metres" : "Seconds" });
    $("#explanation").innerHTML = d.explanation.map((p) => `<p>${esc(p)}</p>`).join("");
    $("#verification").innerHTML = '<p class="small muted" style="padding:14px 16px">Compares our own results with the NetworkX library on this exact graph. NetworkX is used for nothing else.</p>';
  }

  $("#compare-form").addEventListener("submit", (event) => { event.preventDefault(); busy($("#compare"), compare); });
  $("#verify").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const d = await api("POST", "/api/algorithms/verify", query());
    $("#verification").innerHTML = `<table class="data"><thead><tr><th>Algorithm</th><th>Quantity</th><th class="right">FireSafe</th><th class="right">NetworkX</th><th>Result</th></tr></thead><tbody>${d.rows.map((r) =>
      `<tr><td>${r.algorithm}</td><td>${r.quantity}</td><td class="right">${r.firesafe}</td><td class="right">${r.networkx}</td><td><span class="tag ${r.match ? "ok" : "bad"}">${icon(r.match ? "check" : "x", "sm")} ${r.match ? "Match" : "Different"}</span></td></tr>`).join("")}</tbody></table>
      <p class="small muted" style="padding:10px 12px">Destination checked: ${esc(d.goal)}.</p>`;
  }));

  $("#benchmark").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const { rows } = await api("POST", "/api/algorithms/benchmark", {});
    $("#bench").hidden = false;
    const series = (key) => ["bfs", "dijkstra", "astar"].map((a) => ({ name: Charts.NAMES[a], color: Charts.COLORS[a], points: rows.map((r) => ({ x: r.nodes, y: r[a][key] })) }));
    const xFormat = (v) => `${v} nodes`;
    Charts.lines("#b-time", { series: series("mean_ms"), xTitle: "Nodes in the graph", yTitle: "Milliseconds", format: FS.ms, xFormat });
    Charts.lines("#b-nodes", { series: series("nodes_visited"), xTitle: "Nodes in the graph", yTitle: "Nodes explored", xFormat });
    $("#bench-note").textContent = `Measured just now. Each figure is the average of ${rows[0].trials} runs on a generated building graph.`;
    $("#b-table").innerHTML = `<table class="data"><thead><tr><th class="right">Nodes</th><th class="right">Connections</th><th></th><th class="right">BFS</th><th class="right">Dijkstra</th><th class="right">A*</th><th class="right">BFS nodes</th><th class="right">Dijkstra nodes</th><th class="right">A* nodes</th><th class="right">BFS cost</th><th class="right">Dijkstra cost</th><th class="right">A* cost</th></tr></thead><tbody>${rows.map((r) =>
      `<tr><td class="right">${r.nodes}</td><td class="right">${r.edges}</td><td>${r.label ? `<span class="tag">${r.label}</span>` : ""}</td>${["bfs", "dijkstra", "astar"].map((a) => `<td class="right">${r[a].mean_ms.toFixed(4)} ms</td>`).join("")}
      ${["bfs", "dijkstra", "astar"].map((a) => `<td class="right">${r[a].nodes_visited}</td>`).join("")}${["bfs", "dijkstra", "astar"].map((a) => `<td class="right">${r[a].cost.toFixed(1)} s</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }));

  await FS.scenarioSelect($("#scenario"), (id) => busy(null, async () => {
    layout = await api("GET", `/api/scenarios/${id}`);
    $("#start").innerHTML = FS.locationOptions(layout, ["room", "corridor", "stair"]);
    $("#goal").innerHTML = `<option value="nearest">Nearest exit</option>${FS.locationOptions(layout, ["exit", "assembly"])}`;
    if (!$("#start").options.length) throw new Error("This building has no rooms yet.");
    const { example } = await api("POST", "/api/algorithms/example", { scenario_id: id });
    if (example) { $("#start").value = example.start_id; $("#goal").value = example.goal_id; }
    await compare();
  })).catch((error) => FS.toast(error.message, "bad"));
})();
