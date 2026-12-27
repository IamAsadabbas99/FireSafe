/* capacity.js - maximum flow, utilization and bottlenecks on the plan. */
"use strict";
(async () => {
  const { $, esc, icon, api, busy } = FS;
  const plan = new FloorPlan("#plan");
  let layout = null;

  const meter = (u, bottleneck) => `<div style="display:flex;gap:8px;align-items:center"><div class="meter ${bottleneck ? "full" : ""}" style="flex:1"><i style="width:${u * 100}%"></i></div><span class="num small" style="width:38px;text-align:right">${Math.round(u * 100)}%</span></div>`;

  async function analyse() {
    const d = await api("POST", "/api/capacity", { scenario_id: layout.scenario.id, floor_id: Number($("#floor").value) || null });
    plan.clearStates();
    for (const e of d.edges) {
      if (e.flow) { plan.setState("edge", e.edge_id, e.bottleneck ? "cut" : "flow"); plan.labelEdge(e.edge_id, `${e.flow}/${e.capacity}`); }
      if (e.bottleneck) plan.setState("edge", e.edge_id, "cut");
      if (e.blocked) plan.setState("edge", e.edge_id, "blocked");
    }
    for (const id of layout.effect.blocked_nodes) plan.setState("node", id, "blocked");
    for (const x of d.exits) if (x.bottleneck) plan.setState("node", x.node_id, "cut");
    plan.extraEdge = (edge) => { const e = d.edges.find((x) => x.edge_id === edge.id); return e && [`Flow ${e.flow} of ${e.capacity}`, e.bottleneck ? "Bottleneck" : ""]; };

    $("#summary").innerHTML = `<dl class="mini-stats num"><div><dt>Maximum flow</dt><dd>${d.max_flow} per ${d.interval_s} s</dd></div><div><dt>Per minute</dt><dd>${d.per_minute} people</dd></div>
      <div><dt>All open exits together</dt><dd>${d.exit_capacity_total} per ${d.interval_s} s</dd></div><div><dt>Occupants (${esc(d.source_name)})</dt><dd>${d.occupants}</dd></div></dl>
      ${d.max_flow ? `<div><h3>Limited by</h3><ul class="prose small">${d.bottlenecks.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></div>` : `<div class="notice bad">${icon("triangle-alert")}<div>Nobody can reach an exit in this scenario.</div></div>`}
      ${d.lower_bound_s ? `<p class="small muted">${d.occupants} people cannot leave in less than ${d.lower_bound_s} s at this rate, even with no walking time at all. The real time is longer.</p>` : ""}
      <p class="small muted">${d.flow.augmentations} augmenting paths, ${d.timing.mean_ms.toFixed(3)} ms on average over ${d.timing.trials} runs, ${d.graph.vertices} nodes and ${d.graph.edges} connections.</p>`;
    const floorName = (level) => layout.floors.find((f) => f.level === level).name;
    $("#by-floor").innerHTML = `<table class="data"><thead><tr><th>Floor</th><th class="right">Max flow</th><th>Limited by</th></tr></thead><tbody>${d.by_floor.map((f) =>
      `<tr><td>${esc(floorName(f.level))}</td><td class="right">${f.max_flow}</td><td class="small">${f.limited_by.map(esc).join("<br>") || "No route"}</td></tr>`).join("")}</tbody></table>`;

    Charts.bars("#c-exits", { labels: d.exits.map((x) => x.name), values: d.exits.map((x) => x.utilization * 100), horizontal: true, max: 150, title: "Percent of capacity",
      colors: d.exits.map((x) => (x.blocked ? "#b9c5d6" : x.utilization >= 1 ? Charts.css("--orange") : Charts.css("--blue"))),
      format: (v, i) => (d.exits[i].blocked ? "Blocked" : `${Math.round(v)}% (${d.exits[i].flow} of ${d.exits[i].capacity})`) });
    $("#exit-table").innerHTML = `<p class="small muted" style="margin-top:8px">An exit marked orange is full at maximum flow.</p>`;

    const cut = d.unreachable;
    $("#restricted").innerHTML = `${d.restricted.length ? `<table class="data"><thead><tr><th>Connection</th><th class="right">Normal</th><th class="right">Now</th></tr></thead><tbody>${d.restricted.map((r) =>
      `<tr><td>${esc(r.name)}</td><td class="right">${r.original_capacity}</td><td class="right">${r.blocked ? '<span class="tag bad">Blocked</span>' : `<span class="tag warn">${r.capacity}</span>`}</td></tr>`).join("")}</tbody></table>` : `<p class="small muted">No connection is restricted in this scenario.</p>`}
      ${cut.length ? `<div class="notice bad">${icon("triangle-alert")}<div><strong>No route to any exit from:</strong> ${cut.map((n) => esc(n.name)).join(", ")}</div></div>`
        : `<div class="notice ok">${icon("circle-check")}<div>Every room, corridor and staircase can reach an exit.</div></div>`}`;
    $("#edge-note").textContent = `${d.edges.length} connections inside the building`;
    $("#edges").innerHTML = `<table class="data"><thead><tr><th>Connection</th><th>Type</th><th>Floor</th><th class="right">Flow</th><th class="right">Capacity</th><th style="min-width:150px">Utilization</th><th></th></tr></thead><tbody>${d.edges.map((e) =>
      `<tr><td>${esc(e.name)}</td><td>${{ door: "Door", corridor: "Corridor", stair: "Staircase", exit: "Exit passage" }[e.type]}</td><td>${esc(floorName(e.level))}</td><td class="right">${e.flow}</td><td class="right">${e.capacity}</td><td>${meter(e.utilization, e.bottleneck)}</td>
      <td>${e.bottleneck ? '<span class="tag warn">Bottleneck</span>' : e.blocked ? '<span class="tag bad">Blocked</span>' : ""}</td></tr>`).join("")}</tbody></table>`;
  }

  $("#floor").addEventListener("change", () => busy(null, analyse));
  $("#form").addEventListener("submit", (event) => event.preventDefault());
  await FS.scenarioSelect($("#scenario"), (id) => busy(null, async () => {
    layout = await api("GET", `/api/scenarios/${id}`);
    const old = $("#floor").value;
    $("#floor").innerHTML = `<option value="">All rooms</option>${layout.floors.map((f) => `<option value="${f.id}">${esc(f.name)} only</option>`).join("")}`;
    if (layout.floors.some((f) => String(f.id) === old)) $("#floor").value = old;
    plan.clearStates();
    plan.load(layout);
    await analyse();
  })).catch((error) => FS.toast(error.message, "bad"));
})();
