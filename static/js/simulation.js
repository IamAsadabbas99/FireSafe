/* simulation.js - occupants, run settings, playback controls and live figures. */
"use strict";
(async () => {
  const { $, $$, esc, icon, api, busy } = FS;
  const canEdit = FS.canEditScenarios;
  const PROFILES = JSON.parse($("#profiles").textContent);
  const plan = new FloorPlan("#plan");
  const player = new SimulationPlayer(plan, tick);
  let layout = null, groups = [], dirty = false, resultId = null, chart = null;

  // -- occupants table ------------------------------------------------------------
  function renderGroups() {
    const total = groups.reduce((sum, g) => sum + (Number(g.count) || 0), 0);
    $("#occupant-total").textContent = `${total} people in ${groups.length} groups`;
    if ($("#save-groups")) $("#save-groups").disabled = !dirty;
    if (!groups.length) { $("#groups").innerHTML = FS.empty("users", "Nobody is in this building yet. Distribute occupants or add a group."); return; }
    const rooms = FS.locationOptions(layout, ["room", "corridor"]), off = canEdit ? "" : "disabled";
    $("#groups").innerHTML = `<table class="data"><thead><tr><th>Room</th><th>Profile</th><th>People</th><th>Walking speed (m/s)</th><th>Reaction delay (s)</th><th></th></tr></thead><tbody>${groups.map((g, i) => `<tr data-i="${i}">
      <td><select class="input tight" name="node_id" aria-label="Room" ${off}>${rooms}</select></td>
      <td><select class="input tight" name="profile" aria-label="Profile" ${off}>${Object.entries(PROFILES).map(([k, p]) => `<option value="${k}" ${k === g.profile ? "selected" : ""}>${p.label}</option>`).join("")}</select></td>
      <td style="width:100px"><input class="input tight" name="count" aria-label="People" type="number" min="1" max="1000" value="${g.count}" ${off}></td>
      <td style="width:130px"><input class="input tight" name="speed" aria-label="Walking speed" type="number" min="0.1" max="5" step="0.05" value="${g.speed}" ${off}></td>
      <td style="width:130px"><input class="input tight" name="delay" aria-label="Reaction delay" type="number" min="0" max="1800" value="${g.delay}" ${off}></td>
      <td>${canEdit ? `<button class="btn compact icon danger" type="button" data-remove aria-label="Remove group">${icon("trash-2")}</button>` : ""}</td></tr>`).join("")}</tbody></table>`;
    $$("#groups tr[data-i]").forEach((row) => { $("[name=node_id]", row).value = groups[row.dataset.i].node_id; });
  }
  $("#groups").addEventListener("change", (event) => {
    const row = event.target.closest("[data-i]");
    if (!row) return;
    const g = groups[row.dataset.i], { name, value } = event.target;
    g[name] = name === "profile" ? value : Number(value);
    if (name === "profile") Object.assign(g, { speed: PROFILES[value].speed, delay: PROFILES[value].delay });
    dirty = true;
    renderGroups();
  });
  $("#groups").addEventListener("click", (event) => {
    if (!event.target.closest("[data-remove]")) return;
    groups.splice(Number(event.target.closest("[data-i]").dataset.i), 1);
    dirty = true;
    renderGroups();
  });
  $("#add-group")?.addEventListener("click", () => {
    const rooms = layout.nodes.filter((n) => n.type === "room");
    const free = rooms.find((r) => !groups.some((g) => g.node_id === r.id && g.profile === "standard")) || rooms[0];
    if (!free) return FS.toast("This building has no rooms yet.", "bad");
    groups.unshift({ node_id: free.id, profile: "standard", count: 10, speed: PROFILES.standard.speed, delay: PROFILES.standard.delay });
    dirty = true;
    renderGroups();
    return $("#groups select").focus();
  });
  let lastFrame = null;
  async function saveGroups() {
    accept(await api("PUT", `/api/scenarios/${layout.scenario.id}/occupants`, { groups }));
  }
  $("#save-groups")?.addEventListener("click", (event) => busy(event.currentTarget, async () => { await saveGroups(); FS.toast("Occupants saved."); }).then(renderGroups));
  $("#distribute-form")?.addEventListener("submit", (event) => {
    event.preventDefault();
    busy($("#distribute"), async () => {
      const mix = Object.fromEntries($$("[data-mix]").map((i) => [i.dataset.mix, i.value]));
      accept(await api("POST", `/api/scenarios/${layout.scenario.id}/occupants/distribute`, { total: $("#total").value, mix }));
      FS.toast(`${layout.scenario.occupant_total} occupants placed.`);
    });
  });

  function accept(view) {
    layout = view;
    groups = view.scenario.occupants.map((o) => ({ ...o }));
    dirty = false;
    player.clear();
    resetPanels();
    plan.clearStates();
    plan.load(view, { keepView: true });
    plan.showEffect();
    renderGroups();
  }

  // -- run and playback --------------------------------------------------------------
  $("#run-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!canEdit) return;
    busy($("#start"), async () => {
      if (dirty) await saveGroups();
      $("#status-text").textContent = "Calculating every interval in Python \u2026";
      try {
        const d = await api("POST", "/api/simulations", { scenario_id: layout.scenario.id, algorithm: $("#algorithm").value, strategy: $("#strategy").value,
          focus_id: Number($("#focus").value) || null, delay_spread: $("#spread").value, max_time: $("#limit").value });
        resultId = d.id;
        loadRun(d.result);
        player.play();
      } catch (error) {
        $("#status-text").textContent = "The simulation did not start.";
        throw error;
      }
    });
  });

  function loadRun(data) {
    const duration = data.history.length ? data.history.at(-1).time : 0;
    $("#outcome").hidden = true;
    for (const id of ["#play", "#reset", "#scrub"]) $(id).disabled = false;
    $("#scrub").max = duration;
    chart = Charts.lines("#c-progress", {
      series: [{ name: "Evacuated", color: Charts.css("--green") }, { name: "Remaining", color: Charts.css("--navy-500") }, { name: "Waiting", color: Charts.css("--orange") }].map((s) => ({ ...s, points: [] })),
      xTitle: "Seconds since the alarm", yTitle: "People", points: false, xFormat: (v) => `${v} s`, yMax: data.total });
    chart.options.scales.x.max = Math.ceil(duration / 60) * 60 || 60;
    chart.options.animation = false;
    lastFrame = null;
    player.load(data);                 // draws the first frame through tick()
  }

  function tick(frame) {
    const d = player.data;
    $("#clock").textContent = FS.clock(player.time);
    $("#scrub").value = player.time;
    const ended = player.time >= player.duration;
    $("#play").innerHTML = player.playing ? `${icon("pause")} Pause` : `${icon("play")} ${ended ? "Replay" : player.time ? "Resume" : "Start"}`;
    if (frame === lastFrame && !ended) return;
    lastFrame = frame;
    live(frame, d.total);
    const upto = d.history.filter((h) => h.time <= frame.time);
    const points = [{ time: 0, evacuated: 0, remaining: d.total, waiting: 0 }, ...upto];
    ["evacuated", "remaining", "waiting"].forEach((key, i) => { chart.data.datasets[i].data = points.map((h) => ({ x: h.time, y: h[key] })); });
    chart.update("none");
    drawExits(d.exit_usage.map((e) => ({ name: e.name, count: frame.exits[e.node_id] || 0 })), d.total);
    const queues = Object.entries(frame.queues).sort((a, b) => b[1] - a[1]).slice(0, 5);
    $("#congestion").innerHTML = queues.map(([id, n]) => `<li><div class="grow">${esc(plan.nodes.get(Number(id)).name)}</div><span class="tag ${n >= 10 ? "bad" : "warn"}">${n} waiting</span></li>`).join("") || `<li class="small muted">Nobody is waiting.</li>`;
    const event = d.events.filter((e) => e.time <= player.time).at(-1);
    $("#status-text").textContent = ended ? `Finished: ${d.evacuated} of ${d.total} people evacuated${d.completion_time ? ` in ${FS.seconds(d.completion_time)}` : ""}.`
      : event && player.time - event.time < 15 ? `A hazard started at ${event.time} s. Routes were recalculated.` : player.time ? `${frame.moving} moving, ${frame.waiting} waiting, ${frame.preparing} still reacting.` : "Ready.";
    if (ended) outcome(d); else $("#outcome").hidden = true;
  }

  function live(f, total) {
    const status = !player.data ? "Not started" : player.time >= player.duration ? FS.status(player.data.status)[1] : player.playing ? "Running" : "Paused";
    $("#live").innerHTML = `<div><dt>Total</dt><dd>${total}</dd></div><div><dt>Evacuated</dt><dd style="color:var(--green-dark)">${f.evacuated}</dd></div><div><dt>Remaining</dt><dd>${f.remaining}</dd></div>
      <div><dt>Waiting</dt><dd style="color:var(--orange-dark)">${f.waiting}</dd></div><div><dt>Moving</dt><dd>${f.moving}</dd></div><div><dt>No route</dt><dd ${f.trapped ? 'style="color:var(--red-dark)"' : ""}>${f.trapped}</dd></div>
      <div style="grid-column:1/-1"><dt>Status</dt><dd>${status}</dd></div>`;
    $("#progress").style.width = `${total ? (100 * f.evacuated) / total : 0}%`;
  }

  function drawExits(rows, total) {
    const canvas = $("#c-exits"), existing = Chart.getChart(canvas);
    if (existing && existing.data.labels.join() === rows.map((r) => r.name).join()) {
      existing.data.datasets[0].data = rows.map((r) => r.count);
      existing.update("none");
      return;
    }
    Charts.bars(canvas, { labels: rows.map((r) => r.name), values: rows.map((r) => r.count), colors: Charts.css("--green"), horizontal: true, format: (v) => String(v), title: "People", max: Math.max(10, Math.ceil(total * 0.7)) });
  }

  function outcome(d) {
    $("#outcome").hidden = false;
    const bound = d.capacity.lower_bound_s;
    $("#outcome-body").innerHTML = `<div>${FS.statusTag(d.status)}</div>
      ${d.stranded.map((s) => `<div class="notice bad">${icon("triangle-alert")}<div><strong>${s.count} ${s.count === 1 ? "person" : "people"} at ${esc(s.name)}</strong><br>${s.reason}</div></div>`).join("")}
      <dl class="mini-stats num"><div><dt>Last person out</dt><dd>${FS.seconds(d.completion_time)}</dd></div><div><dt>Average time</dt><dd>${FS.seconds(d.average_time)}</dd></div>
      <div><dt>Average wait</dt><dd>${FS.seconds(d.average_wait)}</dd></div><div><dt>Most people waiting</dt><dd>${d.peak_waiting}</dd></div>
      <div><dt>Maximum flow</dt><dd>${d.capacity.max_flow} per ${d.interval} s</dd></div><div><dt>Lower bound from flow</dt><dd>${FS.seconds(bound)}</dd></div></dl>
      <a class="btn" href="/results/${resultId}">${icon("clipboard-list")} Open full results</a>`;
  }

  function resetPanels() {
    resultId = null;
    for (const id of ["#play", "#reset", "#scrub"]) $(id).disabled = true;
    $("#clock").textContent = "00:00";
    $("#scrub").value = 0;
    $("#outcome").hidden = true;
    $("#status-text").textContent = canEdit ? "Press Start to simulate this scenario." : "Open a stored result to replay it.";
    const total = layout.scenario.occupant_total;
    live({ evacuated: 0, remaining: total, waiting: 0, moving: 0, trapped: 0 }, total);
    Charts.lines("#c-progress", { series: [{ name: "Evacuated", color: Charts.css("--green"), points: [] }], xTitle: "Seconds since the alarm", yTitle: "People", yMax: total || 1 });
    drawExits(layout.nodes.filter((n) => n.type === "exit").map((n) => ({ name: n.name, count: 0 })), total);
    $("#congestion").innerHTML = '<li class="small muted">Queues appear here during the run.</li>';
  }

  $("#play").addEventListener("click", () => { if (player.playing) { player.pause(); player.draw(); tick(player.frame()); } else player.play(); });
  $("#reset").addEventListener("click", () => { player.pause(); player.seek(0); });
  $("#scrub").addEventListener("input", () => { player.pause(); player.seek(Number($("#scrub").value)); });
  $("#speed").addEventListener("change", () => { player.speed = Number($("#speed").value); });
  addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });

  await FS.scenarioSelect($("#scenario"), (id) => busy(null, async () => {
    const view = await api("GET", `/api/scenarios/${id}`);
    $("#focus").innerHTML = `<option value="">The fullest room</option>${FS.locationOptions(view, ["room", "corridor"])}`;
    accept(view);
    plan.fit();
  })).catch((error) => FS.toast(error.message, "bad"));
})();
