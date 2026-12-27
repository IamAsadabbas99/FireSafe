/* complexity.js - tabs and the theory-versus-measurement table. */
"use strict";
(() => {
  const { $, $$, api, busy } = FS;
  $("#tabs").addEventListener("click", (event) => {
    const button = event.target.closest("[data-tab]");
    if (!button) return;
    $$("[data-tab]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    $$("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== button.dataset.tab; });
  });

  $("#measure").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const { rows } = await api("POST", "/api/algorithms/benchmark", {});
    $("#measured").hidden = false;
    const heapWork = (r) => (r.nodes + r.edges) * Math.log2(r.nodes);
    const ns = (value) => (value >= 0.1 ? value.toFixed(1) : value.toPrecision(2));
    const perPath = (r) => r.edmonds_karp.mean_ms * 1e6 / ((r.edmonds_karp.augmentations + 1) * (r.nodes + r.edges));
    $("#ratio").innerHTML = `<table class="data"><thead><tr><th class="right">V</th><th class="right">E</th><th class="right">BFS, whole graph</th><th class="right">BFS / (V + E)</th><th class="right">Dijkstra, whole graph</th><th class="right">Dijkstra / ((V + E) log V)</th>
      <th class="right">Edmonds-Karp</th><th class="right">Augmenting paths</th><th class="right">EK / (searches \u00d7 (V + E))</th></tr></thead><tbody>${rows.map((r) =>
      `<tr><td class="right">${r.nodes}</td><td class="right">${r.edges}</td><td class="right">${r.bfs.full_median_ms.toFixed(4)} ms</td><td class="right"><strong>${ns(r.bfs.full_median_ms * 1e6 / (r.nodes + r.edges))} ns</strong></td>
      <td class="right">${r.dijkstra.full_median_ms.toFixed(4)} ms</td><td class="right"><strong>${ns(r.dijkstra.full_median_ms * 1e6 / heapWork(r))} ns</strong></td>
      <td class="right">${r.edmonds_karp.mean_ms.toFixed(3)} ms</td><td class="right">${r.edmonds_karp.augmentations}</td><td class="right"><strong>${ns(perPath(r))} ns</strong></td></tr>`).join("")}</tbody></table>
      <p class="small muted" style="padding:8px 12px">BFS and Dijkstra: median of at least ${rows[0].trials} runs without a destination, so every node is expanded. 1 ns = one billionth of a second.</p>`;
    const xFormat = (v) => `${v} nodes`;
    const series = (key, names) => names.map((a) => ({ name: Charts.NAMES[a], color: Charts.COLORS[a], points: rows.map((r) => ({ x: r.nodes, y: r[a][key] })) }));
    const searches = ["bfs", "dijkstra", "astar"];
    Charts.lines("#m-time", { series: series("mean_ms", searches), xTitle: "Nodes in the graph", yTitle: "Milliseconds", format: FS.ms, xFormat });
    Charts.lines("#m-flow", { series: series("mean_ms", ["edmonds_karp"]), xTitle: "Nodes in the graph", yTitle: "Milliseconds", format: FS.ms, xFormat });
    Charts.lines("#m-memory", { series: series("peak_kb", [...searches, "edmonds_karp"]), xTitle: "Nodes in the graph", yTitle: "Kilobytes", format: (v) => `${v} KB`, xFormat });
  }));
})();
