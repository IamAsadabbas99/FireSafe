/* scenarios.js - manage scenarios, place hazards on the plan, show what they change. */
"use strict";
(async () => {
  const { $, $$, esc, icon, api, busy } = FS;
  const canEdit = FS.canEditScenarios;
  const plan = new FloorPlan("#plan", { onPoint: place });
  plan.setClickable(false);
  let scenarios = [], current = null, placing = null;

  const HELP = {
    fire: "Fire closes its target completely. People already inside a burning room can still leave it.",
    smoke: "Low to High smoke slows people down and adds an exposure penalty. Critical smoke is impassable.",
    blocked_corridor: "Closes a connection, or a whole corridor section.",
    blocked_exit: "Nobody can use this exit.",
    stair_unavailable: "Closes every flight of the selected staircase.",
    capacity_limit: "Fewer people can pass a connection, staircase or exit in each interval.",
  };
  const TARGETS = {
    fire: "Click the room, corridor or connection that is on fire.", smoke: "Click the room, corridor or connection that fills with smoke.",
    blocked_corridor: "Click the connection or corridor to close.", blocked_exit: "Click the exit to close.",
    stair_unavailable: "Click the staircase to close.", capacity_limit: "Click the connection, staircase or exit to limit.",
  };

  // -- list ------------------------------------------------------------------
  async function loadList(selectId) {
    ({ scenarios } = await api("GET", "/api/scenarios"));
    if (!scenarios.length) {
      $("#scenario-list").innerHTML = FS.empty("siren", "No scenarios yet.");
      $("#scenario-info").innerHTML = `<p class="muted">Create a scenario to place hazards.</p>`;
      return;
    }
    const wanted = selectId || Number(new URLSearchParams(location.search).get("scenario"));
    const chosen = scenarios.find((s) => s.id === wanted) || scenarios.find((s) => s.is_active) || scenarios[0];
    renderList(chosen.id);
    await select(chosen.id);
  }

  function renderList(currentId) {
    let building = null;
    $("#scenario-list").innerHTML = scenarios.map((s) => {
      const head = s.building !== building ? `<div class="small muted" style="padding:10px 14px 4px">${esc(building = s.building)}</div>` : "";
      return `${head}<button type="button" class="scenario-item" data-id="${s.id}" aria-current="${s.id === currentId}">
        <span class="title">${esc(s.name)}</span><span class="small muted">${esc(s.type_label)}, ${s.hazards} hazard${s.hazards === 1 ? "" : "s"}, ${s.occupants} people</span>
        ${s.is_active ? '<span><span class="tag info">Active</span></span>' : ""}</button>`;
    }).join("");
  }
  $("#scenario-list").addEventListener("click", (event) => {
    const item = event.target.closest("[data-id]");
    if (item) busy(null, () => select(Number(item.dataset.id)));
  });

  async function select(id) {
    stopPlacing();
    const url = new URL(location);
    url.searchParams.set("scenario", id);
    history.replaceState(null, "", url);
    show(await api("GET", `/api/scenarios/${id}`), current?.building.id !== scenarios.find((s) => s.id === id).building_id);
    $$(".scenario-item").forEach((b) => b.setAttribute("aria-current", String(Number(b.dataset.id) === id)));
  }

  function show(view, resetView = false) {
    current = view;
    plan.clearStates();
    plan.setRoutes([]);
    plan.load(view, { keepView: !resetView });
    plan.showEffect();
    const s = view.scenario, row = scenarios.find((x) => x.id === s.id);
    Object.assign(row, { hazards: s.hazards.length, occupants: s.occupant_total, name: s.name, type_label: s.type_label });
    renderList(s.id);
    $("#s-name").textContent = s.name;
    $("#scenario-info").innerHTML = `<p class="small">${esc(s.description) || "No description."}</p>
      <dl class="mini-stats"><div><dt>Blocked connections</dt><dd>${view.effect.blocked_edges.length}</dd></div><div><dt>Blocked locations</dt><dd>${view.effect.blocked_nodes.length}</dd></div>
        <div><dt>Slowed by smoke</dt><dd>${view.effect.slowed_edges.length}</dd></div><div><dt>Occupants</dt><dd>${s.occupant_total}</dd></div></dl>
      ${view.effect.warnings.map((w) => `<div class="notice warn">${icon("triangle-alert")}<div>${esc(w)}</div></div>`).join("")}
      <div class="btn-row">${canEdit ? `<a class="btn go compact" href="/simulation?scenario=${s.id}">${icon("play", "sm")} Simulate</a>` : ""}
        <a class="btn compact" href="/planner?scenario=${s.id}">${icon("route", "sm")} Plan a route</a>
        ${canEdit ? `${s.is_active ? "" : `<button class="btn compact" type="button" data-act="activate">${icon("power", "sm")} Make active</button>`}
        <button class="btn compact" type="button" data-act="edit">${icon("pencil", "sm")} Edit</button>
        <button class="btn compact danger" type="button" data-act="delete">${icon("trash-2", "sm")} Delete</button>` : ""}</div>`;
    $("#hazards").innerHTML = s.hazards.map((h) => {
      const details = [h.type === "capacity_limit" ? `${h.capacity} per interval` : `${h.severity_label} severity`, h.radius ? `${h.radius} m radius` : "", h.activation_time ? `from ${h.activation_time} s` : ""].filter(Boolean).join(", ");
      return `<li data-hazard="${h.id}" style="${h.is_active ? "" : "opacity:.62"}">${icon({ fire: "flame", smoke: "cloud-fog", capacity_limit: "gauge" }[h.type] || "ban")}
        <div class="grow"><div class="title">${h.type_label}${h.is_active ? "" : " (off)"}</div><div class="small muted">${esc(h.target)}<br>${details}</div></div>
        ${canEdit ? `<button class="btn compact icon" data-act="toggle" title="${h.is_active ? "Deactivate" : "Activate"}" aria-label="${h.is_active ? "Deactivate" : "Activate"} this hazard" aria-pressed="${h.is_active}">${icon("power")}</button>
        <button class="btn compact icon" data-act="edit-hazard" title="Edit" aria-label="Edit this hazard">${icon("pencil")}</button>
        <button class="btn compact icon danger" data-act="remove" title="Remove" aria-label="Remove this hazard">${icon("trash-2")}</button>` : ""}</li>`;
    }).join("") || `<li class="muted small">No hazards. Every route is available.</li>`;
    if ($("#reset")) $("#reset").hidden = !s.hazards.length;
    loadImpact(s.id);
  }

  async function loadImpact(id) {
    const d = await api("GET", `/api/scenarios/${id}/impact`).catch((error) => ({ error }));
    if (current?.scenario.id !== id) return;
    if (d.error) { $("#impact").innerHTML = FS.empty("triangle-alert", esc(d.error.message)); return; }
    $("#impact-note").textContent = `${d.open_exits} of ${d.exits} exits open, ${d.unchanged} rooms unchanged`;
    const cut = d.changed.filter((r) => !r.after).length;
    $("#impact").innerHTML = d.changed.length ? `${cut ? `<div class="notice bad" style="margin:12px">${icon("triangle-alert")}<div>${cut} room${cut === 1 ? " has" : "s have"} no open route to any exit.</div></div>` : ""}
      <div class="table-wrap scroll"><table class="data"><thead><tr><th>Room</th><th>Normal exit</th><th class="right">Time</th><th>Exit now</th><th class="right">Time now</th></tr></thead><tbody>${d.changed.map((r) =>
      `<tr><td>${esc(r.room)}</td><td>${r.before ? esc(r.before.exit) : "None"}</td><td class="right">${r.before ? `${r.before.time} s` : ""}</td>
      <td>${r.after ? `${r.before?.exit !== r.after.exit ? '<span class="tag warn">Changed</span> ' : ""}${esc(r.after.exit)}` : '<span class="tag bad">No route</span>'}</td><td class="right">${r.after ? `${r.after.time} s` : ""}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty">${icon("circle-check")}<p>These hazards do not change the recommended exit or time of any room.</p></div>`;
  }

  // -- place hazards ------------------------------------------------------------
  const form = $("#hazard-form");
  function syncForm() {
    if (!form) return;
    const type = form.elements.type.value;
    $$("[data-for]", form).forEach((e) => { e.hidden = !e.dataset.for.split(" ").includes(type); });
    $("[data-zone]", form).hidden = !(["fire", "smoke"].includes(type) && form.elements.place.value === "zone");
    $("#h-help").textContent = HELP[type];
    if (placing) stopPlacing();
  }
  form?.addEventListener("change", syncForm);
  form?.addEventListener("submit", (event) => {
    event.preventDefault();
    if (placing) return stopPlacing();
    if (!current) return FS.toast("Create or select a scenario first.", "bad");
    if (!form.reportValidity()) return undefined;
    placing = Object.fromEntries(new FormData(form));
    placing.zone = ["fire", "smoke"].includes(placing.type) && placing.place === "zone";
    plan.setClickable(true);
    plan.svg.style.cursor = "crosshair";
    $("#place").innerHTML = `${icon("x")} Cancel placing`;
    $("#place-hint").hidden = false;
    $("#place-hint").textContent = placing.zone ? "Click the centre of the zone on the plan." : TARGETS[placing.type];
    return undefined;
  });

  function stopPlacing() {
    placing = null;
    plan.setClickable(false);
    plan.svg.style.cursor = "";
    $("#place-hint").hidden = true;
    if ($("#place")) $("#place").innerHTML = `${icon("map-pin")} Place on the plan`;
  }

  function place(point, hit) {
    if (!placing) return true;
    const data = { type: placing.type, severity: Number(placing.severity), activation_time: placing.activation_time || 0 };
    if (placing.type === "capacity_limit") data.capacity = placing.capacity;
    if (placing.zone) {
      if (!point.inside) return true;
      Object.assign(data, { floor_id: point.floorId, x: Math.round(point.x * 10) / 10, y: Math.round(point.y * 10) / 10, radius: placing.radius });
    } else if (hit.node) data.node_id = hit.node.id;
    else if (hit.edge) data.edge_id = hit.edge.id;
    else return true;
    busy(null, async () => {
      show(await api("POST", `/api/scenarios/${current.scenario.id}/hazards`, data));
      stopPlacing();
      FS.toast("Hazard placed. Routes were recalculated.");
    });
    return true;
  }

  $("#hazards").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const hazard = current.scenario.hazards.find((h) => h.id === Number(button.closest("[data-hazard]").dataset.hazard));
    if (button.dataset.act === "toggle") busy(button, async () => show(await api("POST", `/api/hazards/${hazard.id}/toggle`)));
    if (button.dataset.act === "remove") busy(button, async () => show(await api("DELETE", `/api/hazards/${hazard.id}`)));
    if (button.dataset.act === "edit-hazard") {
      $("#hd-target").textContent = `${hazard.type_label}: ${hazard.target}`;
      $("#hd-radius-field").hidden = Boolean(hazard.edge_id) || !["fire", "smoke"].includes(hazard.type);
      $("#hd-cap-field").hidden = hazard.type !== "capacity_limit";
      FS.openForm($("#hazard-dialog"), hazard, async (values) => {
        const { type, node_id, edge_id, floor_id, x, y, is_active } = hazard;
        const target = node_id ? { node_id } : edge_id ? { edge_id } : { floor_id, x, y };
        show(await api("PUT", `/api/hazards/${hazard.id}`, { type, is_active, ...target, ...values }));
      });
    }
  });
  $("#reset")?.addEventListener("click", async () => {
    if (!await FS.confirmAction({ title: "Reset this scenario?", text: "All its hazards are removed and every route becomes available again. Occupants are kept.", action: "Remove all hazards" })) return;
    busy($("#reset"), async () => show(await api("POST", `/api/scenarios/${current.scenario.id}/reset`)));
  });

  // -- create, edit, delete, activate ----------------------------------------------
  const dialog = $("#scenario-dialog");
  async function openScenario(scenario) {
    const { buildings } = await api("GET", "/api/buildings");
    if (!buildings.length) return FS.toast("Create a building first.", "bad");
    $("#sd-building").innerHTML = buildings.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("");
    $("#sd-building").disabled = Boolean(scenario);
    $("#sd-title").textContent = scenario ? "Edit scenario" : "New scenario";
    const floors = async (id) => {
      const layout = await api("GET", `/api/buildings/${id}/layout`);
      $("#sd-floor").innerHTML = `<option value="">Whole building</option>${layout.floors.map((f) => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}`;
    };
    const buildingId = scenario ? current.building.id : current?.building.id || buildings[0].id;
    await floors(buildingId);
    $("#sd-building").onchange = () => busy(null, () => floors($("#sd-building").value));
    FS.openForm(dialog, scenario ? { ...scenario, building_id: buildingId } : { type: "fire", building_id: buildingId }, async (values) => {
      if (scenario) {
        await api("PUT", `/api/scenarios/${scenario.id}`, values);
        await loadList(scenario.id);
      } else {
        const created = await api("POST", "/api/scenarios", values);
        await loadList(created.scenario.id);
        FS.toast("Scenario created. Now place hazards on the plan.");
      }
    });
    return undefined;
  }
  $("#new-scenario")?.addEventListener("click", (event) => busy(event.currentTarget, () => openScenario(null)));
  $("#scenario-info").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const s = current.scenario;
    if (button.dataset.act === "edit") busy(button, () => openScenario(s));
    if (button.dataset.act === "activate") busy(button, async () => {
      await api("POST", `/api/scenarios/${s.id}/activate`);
      FS.toast(`"${s.name}" is now the active scenario.`);
      await loadList(s.id);
    });
    if (button.dataset.act === "delete" && await FS.confirmAction({ title: `Delete ${s.name}?`, text: "Its hazards, occupants and simulation results are removed too. This cannot be undone.", action: "Delete scenario" })) busy(button, async () => {
      await api("DELETE", `/api/scenarios/${s.id}`);
      current = null;
      await loadList();
    });
  });

  addEventListener("keydown", (event) => { if (event.key === "Escape" && placing) stopPlacing(); });
  syncForm();
  await loadList().catch((error) => FS.toast(error.message, "bad"));
})();
