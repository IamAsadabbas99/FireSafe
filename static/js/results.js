/* results.js - list of stored results, and the detail page of one result. */
"use strict";
(async () => {
  const { $, esc, icon, api, busy } = FS;

  async function list() {
    const { results } = await api("GET", "/api/simulations");
    $("#list").innerHTML = results.length ? `<table class="data"><thead><tr><th>Scenario</th><th>Status</th><th>Algorithm</th><th class="right">Evacuated</th><th class="right">Remaining</th><th class="right">Last person out</th><th class="right">Max flow</th><th>Date</th><th></th></tr></thead><tbody>${results.map((r) =>
      `<tr data-id="${r.id}"><td><a href="/results/${r.id}"><strong>${esc(r.scenario)}</strong></a><br><span class="small muted">${esc(r.building)}</span></td><td>${FS.statusTag(r.status)}</td><td>${r.algorithm}</td>
      <td class="right">${r.evacuated} of ${r.total}</td><td class="right">${r.remaining}</td><td class="right">${FS.seconds(r.completion_time)}</td><td class="right">${r.max_flow}</td><td>${FS.dateTime(r.created_at)}</td>
      <td><div class="btn-row" style="flex-wrap:nowrap;justify-content:flex-end"><button class="btn compact" type="button" data-report>${icon("file-text", "sm")} PDF</button>${FS.canEditScenarios ? `<button class="btn compact icon danger" type="button" data-delete aria-label="Delete result ${r.id}" title="Delete">${icon("trash-2")}</button>` : ""}</div></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("clipboard-list")}<p>No results yet. Run a simulation first.</p><a class="btn" href="/simulation">Open the simulation</a></div>`;
  }

  async function report(id) {
    const { report: made } = await api("POST", "/api/reports", { result_id: id });
    FS.toast("Report ready. The download starts now.");
    location.href = `/reports/${made.id}/download`;
  }

  if ($("#list")) {
    $("#list").addEventListener("click", async (event) => {
      const id = Number(event.target.closest("tr")?.dataset.id);
      const pdf = event.target.closest("[data-report]"), del = event.target.closest("[data-delete]");
      if (pdf) busy(pdf, () => report(id));
      if (del && await FS.confirmAction({ title: "Delete this result?", text: "The stored simulation is removed. PDF reports you already made are kept.", action: "Delete result" })) busy(del, async () => {
        await api("DELETE", `/api/simulations/${id}`);
        await list();
      });
    });
    await list().catch((error) => FS.toast(error.message, "bad"));
    return;
  }

  // -- one result ----------------------------------------------------------------
  const id = Number($("#detail").dataset.id);
  const { row, result: d } = await api("GET", `/api/simulations/${id}`);
  const stat = (label, value, cls = "") => `<div class="stat ${cls}"><dt>${label}</dt><dd class="num">${value}</dd></div>`;
  $("#headline").innerHTML = stat("Evacuated", `${d.evacuated} <small>of ${d.total}</small>`, "ok") + stat("Remaining", d.remaining, d.remaining ? "bad" : "") + stat("Simulated completion time", FS.seconds(d.completion_time)) +
    stat("Average evacuation time", FS.seconds(d.average_time)) + stat("Maximum theoretical flow", `${d.capacity.max_flow} <small>per ${d.interval} s</small>`) + stat("Most people waiting", d.peak_waiting);
  $("#stranded").innerHTML = d.stranded.map((s) => `<div class="notice bad">${icon("triangle-alert")}<div><strong>${s.count} ${s.count === 1 ? "person" : "people"} could not leave ${esc(s.name)}.</strong> ${s.reason}.</div></div>`).join("");

  const plan = new FloorPlan("#plan");
  plan.load({ ...d.layout, scenario: { hazards: d.hazards } });
  const player = new SimulationPlayer(plan, () => {
    $("#clock").textContent = FS.clock(player.time);
    $("#scrub").value = player.time;
    $("#play").innerHTML = player.playing ? `${icon("pause")} Pause` : `${icon("play")} ${player.time > 0 && player.time < player.duration ? "Resume" : "Replay"}`;
  });
  player.speed = 20;
  player.load(d);
  $("#scrub").max = player.duration;
  $("#play").addEventListener("click", () => { if (player.playing) { player.pause(); player.draw(); } else player.play(); });
  $("#scrub").addEventListener("input", () => { player.pause(); player.seek(Number($("#scrub").value)); });
  $("#speed").addEventListener("change", () => { player.speed = Number($("#speed").value); });

  const best = d.exits.recommended;
  if (best) plan.setRoutes([{ path: best.path }]);
  $("#from").textContent = `From ${d.exits.start_name}, group of ${d.exits.group_size}`;
  $("#route").innerHTML = best ? `<div class="notice ok">${icon("circle-check")}<div><strong>${esc(d.exits.start_name)} to ${esc(best.exit_name)}</strong><br>${best.travel_time} s, ${best.distance} m, ${best.hops} connections</div></div>
    <ol class="route-steps">${best.path_names.map((n) => `<li>${esc(n)}</li>`).join("")}</ol><div class="prose small">${d.exits.explanation.map((l) => `<p>${esc(l)}</p>`).join("")}</div>`
    : `<div class="notice bad">${icon("triangle-alert")}<div>${d.exits.explanation.map(esc).join("<br>")}</div></div>`;
  $("#config").innerHTML = `<dl class="mini-stats"><div><dt>Building</dt><dd style="font-size:15px">${esc(row.building)}</dd></div><div><dt>Scenario</dt><dd style="font-size:15px">${esc(d.scenario.name)}</dd></div>
    <div><dt>Algorithm</dt><dd style="font-size:15px">${row.algorithm_name}</dd></div><div><dt>Exit choice</dt><dd style="font-size:15px">${d.strategy === "balanced" ? "Balanced" : "Own shortest route"}</dd></div>
    <div><dt>Run by</dt><dd style="font-size:15px">${esc(row.user)}</dd></div><div><dt>Date</dt><dd style="font-size:15px">${FS.dateTime(row.created_at)}</dd></div></dl>
    <h3 style="margin:14px 0 4px">Hazards</h3>${d.hazards.length ? `<ul class="prose small">${d.hazards.map((h) => `<li>${h.type_label}: ${esc(h.target)}${h.type === "capacity_limit" ? `, ${h.capacity} per interval` : `, ${h.severity_label.toLowerCase()} severity`}${h.activation_time ? `, from ${h.activation_time} s` : ""}${h.is_active ? "" : " (off)"}</li>`).join("")}</ul>` : '<p class="small muted">None</p>'}`;

  const points = [{ time: 0, evacuated: 0, remaining: d.total, waiting: 0 }, ...d.history];
  Charts.lines("#c-progress", { xTitle: "Seconds since the alarm", yTitle: "People", points: false, xFormat: (v) => `${v} s`,
    series: [["Evacuated", "evacuated", "--green"], ["Remaining", "remaining", "--navy-500"], ["Waiting", "waiting", "--orange"]].map(([name, key, color]) => ({ name, color: Charts.css(color), points: points.map((h) => ({ x: h.time, y: h[key] })) })) });
  Charts.bars("#c-exits", { labels: d.exit_usage.map((e) => e.name), values: d.exit_usage.map((e) => e.count), colors: Charts.css("--green"), horizontal: true, format: (v) => String(v), title: "People" });

  $("#alternatives").innerHTML = `<table class="data"><thead><tr><th>Exit</th><th class="right">Total estimate</th><th class="right">Walking</th><th class="right">Exposure penalty</th><th class="right">Queue</th><th class="right">Distance</th><th class="right">Narrowest point</th><th>Route</th></tr></thead><tbody>${d.exits.options.map((o) => o.reachable ?
    `<tr><td>${esc(o.exit_name)}${o.rank === 1 ? ' <span class="tag ok">Recommended</span>' : ""}</td><td class="right">${o.score} s</td><td class="right">${o.travel_time} s</td><td class="right">${o.exposure_penalty} s</td><td class="right">${o.queue_time} s</td><td class="right">${o.distance} m</td><td class="right">${o.narrowest_capacity}</td><td class="small muted">${o.path_names.map(esc).join(" \u203a ")}</td></tr>`
    : `<tr><td>${esc(o.exit_name)}</td><td colspan="7"><span class="tag bad">${o.status}</span></td></tr>`).join("")}</tbody></table>`;
  $("#algorithms").innerHTML = `<table class="data"><thead><tr><th>Algorithm</th><th class="right">Time</th><th class="right">Nodes explored</th><th class="right">Hops</th><th class="right">Cost</th></tr></thead><tbody>${d.comparison.map((c) =>
    `<tr><td>${c.name}</td><td class="right">${c.mean_ms.toFixed(4)} ms</td><td class="right">${c.nodes_visited}</td>${c.found ? `<td class="right">${c.hops}</td><td class="right">${c.cost} s</td>` : '<td colspan="2"><span class="tag bad">No route</span></td>'}</tr>`).join("")}
    <tr><td>Edmonds-Karp</td><td class="right">${d.capacity.mean_ms.toFixed(4)} ms</td><td colspan="3">${d.capacity.augmentations} augmenting paths, maximum flow ${d.capacity.max_flow}</td></tr></tbody></table>
    <p class="small muted" style="padding:9px 12px">Average of ${d.comparison[0].trials} runs, cost includes the exposure penalty. The simulation itself took ${d.compute_ms} ms.</p>`;
  $("#capacity").innerHTML = `<div><h3>Bottlenecks at maximum flow</h3><ul class="prose small">${d.capacity.bottlenecks.map((b) => `<li>${esc(b)}</li>`).join("") || "<li>None</li>"}</ul></div>
    <div><h3>Longest queues in the simulation</h3>${d.congestion.length ? `<table class="data"><thead><tr><th>Connection</th><th class="right">Longest queue</th><th class="right">Total waiting</th></tr></thead><tbody>${d.congestion.slice(0, 5).map((c) => `<tr><td>${esc(c.name)}</td><td class="right">${c.max_queue}</td><td class="right">${FS.seconds(c.queued_s)}</td></tr>`).join("")}</tbody></table>` : '<p class="small muted">Nobody had to wait.</p>'}</div>
    <p class="small muted">Maximum flow gives a lower bound of ${FS.seconds(d.capacity.lower_bound_s)}. The simulated time is longer because people react, walk and queue.</p>`;
  $("#make-report").addEventListener("click", (event) => busy(event.currentTarget, () => report(id)));
})().catch((error) => FS.toast(error.message, "bad"));
