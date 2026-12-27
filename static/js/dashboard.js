/* dashboard.js - live overview. All figures come from the database. */
"use strict";
(async () => {
  const { $, esc, icon, api } = FS;
  let plan = null;

  const stat = (label, value, cls = "", unit = "") =>
    `<div class="stat ${cls}"><dt>${label}</dt><dd class="num">${value}${unit && ` <small>${unit}</small>`}</dd></div>`;

  async function refresh() {
    const d = await api("GET", "/api/dashboard");
    const t = d.totals;
    $("#stats-building").innerHTML = stat("Buildings", t.buildings) + stat("Floors", t.floors) + stat("Rooms", t.rooms) +
      stat("Emergency exits", t.exits) + stat("Saved scenarios", t.scenarios) + stat("Simulation runs", t.simulations);
    $("#stats-people").innerHTML = stat("Simulated occupants, all runs", t.occupants.toLocaleString()) +
      stat("Evacuated", t.evacuated.toLocaleString(), "ok") + stat("Remaining", t.remaining.toLocaleString(), t.remaining ? "bad" : "") +
      stat("Average evacuation time", FS.seconds(t.average_time)) +
      stat("Blocked connections, active scenario", t.blocked_corridors, t.blocked_corridors ? "bad" : "");

    showActive(d.active);

    if (d.performance.length) {
      const names = d.performance.map((p) => p.name), colors = d.performance.map((p) => Charts.COLORS[p.algorithm]);
      Charts.bars("#chart-time", { labels: names, values: d.performance.map((p) => p.mean_ms), colors, format: FS.ms, title: "Milliseconds" });
      Charts.bars("#chart-nodes", { labels: names, values: d.performance.map((p) => p.nodes), colors, format: (v) => v.toFixed(1), title: "Nodes" });
      $("#perf-runs").textContent = `${t.executions} recorded runs`;
    } else {
      for (const id of ["#chart-time", "#chart-nodes"]) $(id).parentElement.innerHTML = FS.empty("flask-conical", "Run an algorithm to see measurements here.");
    }

    $("#recent-sims").innerHTML = d.simulations.length ? `<table class="data"><thead><tr><th>Scenario</th><th>Status</th><th>Algorithm</th>
      <th class="right">Evacuated</th><th class="right">Completed in</th><th class="right">Max flow</th><th>When</th></tr></thead><tbody>${d.simulations.map((r) =>
      `<tr><td><a href="/results/${r.id}">${esc(r.scenario)}</a><br><span class="small muted">${esc(r.building)}</span></td><td>${FS.statusTag(r.status)}</td><td>${r.algorithm}</td>
      <td class="right">${r.evacuated} of ${r.total}</td><td class="right">${FS.seconds(r.completion_time)}</td><td class="right">${r.max_flow}</td><td>${FS.ago(r.created_at)}</td></tr>`).join("")}</tbody></table>`
      : FS.empty("footprints", "No simulations yet.");
    $("#recent-scenarios").innerHTML = d.scenarios.map((s) => `<li><div class="grow"><a class="title" href="/scenarios?scenario=${s.id}">${esc(s.name)}</a>
      <div class="small muted">${esc(s.type_label)}, ${s.hazards} hazard${s.hazards === 1 ? "" : "s"}</div></div>${s.is_active ? '<span class="tag info">Active</span>' : ""}</li>`).join("") || `<li class="muted">No scenarios yet.</li>`;
    $("#recent-buildings").innerHTML = d.buildings.map((b) => `<li><div class="grow"><a class="title" href="/buildings/${b.id}/editor">${esc(b.name)}</a>
      <div class="small muted">${b.floors} floors, ${b.rooms} rooms</div></div><span class="small muted">${FS.ago(b.updated_at)}</span></li>`).join("") || `<li class="muted">No buildings yet.</li>`;
    const icons = { building: "building-2", scenario: "siren", hazard: "flame", simulation: "footprints", algorithm: "flask-conical", report: "file-text", account: "user" };
    $("#activity").innerHTML = d.activity.map((a) => `<li>${icon(icons[a.category] || "activity")}<div class="grow small"><div>${esc(a.message)}</div>
      <div class="muted">${esc(a.user)}, ${FS.ago(a.created_at)}</div></div></li>`).join("");
  }

  async function showActive(active) {
    if (!active) {
      $("#active-plan").hidden = true;
      $("#top-grid").style.gridTemplateColumns = "1fr";
      $("#active-body").innerHTML = FS.empty("siren", "There is no scenario yet. Load the demo building or create a building and a scenario.");
      return;
    }
    $("#active-plan").hidden = false;
    const r = active.latest;
    $("#active-body").innerHTML = `<div class="stack">
      <div><h3><a href="/scenarios?scenario=${active.id}">${esc(active.name)}</a></h3><p class="small muted">${esc(active.building)}. ${esc(active.description)}</p></div>
      <dl class="mini-stats">
        <div><dt>Blocked connections</dt><dd>${active.blocked_corridors}</dd></div><div><dt>Exits open</dt><dd>${active.open_exits} of ${active.exits}</dd></div>
        <div><dt>Occupants</dt><dd>${active.occupants}</dd></div><div><dt>Hazards in force</dt><dd>${active.hazards}</dd></div></dl>
      ${r ? `<div class="notice ${r.remaining ? "bad" : "ok"}">${icon(r.remaining ? "triangle-alert" : "circle-check")}<div>Latest run: ${r.evacuated} of ${r.total} evacuated in ${FS.seconds(r.completion_time)}.
        <a href="/results/${r.id}">Open result</a></div></div>` : `<div class="notice">${icon("info")}<div>This scenario has not been simulated yet.</div></div>`}</div>`;
    const view = await api("GET", `/api/scenarios/${active.id}`);
    plan ||= new FloorPlan("#active-plan");
    plan.clearStates();
    plan.load(view);
    plan.showEffect();
  }

  $("#load-demo")?.addEventListener("click", (event) => FS.busy(event.currentTarget, async () => {
    const { building } = await api("POST", "/api/buildings/demo");
    FS.toast(`"${building.name}" is ready with five scenarios.`);
    await refresh();
  }));
  await refresh().catch((error) => FS.toast(error.message, "bad"));
})();
