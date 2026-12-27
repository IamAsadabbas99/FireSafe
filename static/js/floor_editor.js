/*
 * floor_editor.js - visual floor-plan editor.
 *
 * The layout lives in `state` (nodes and edges). Every change goes through
 * commit(), which stores a snapshot for undo and redo. New items get negative ids
 * until the server stores them and returns the real ones.
 */
"use strict";
(async () => {
  const { $, $$, esc, icon, api, busy } = FS;
  const root = $("#editor");
  const buildingId = Number(root.dataset.building);
  const canEdit = root.dataset.edit === "1";
  const GRID = 0.5;                                   // metres
  const TYPES = {
    room: { name: "Room", w: 10, h: 8, extra: { max_occupancy: 20 } },
    corridor: { name: "Corridor", w: 8, h: 4 },
    stair: { name: "Staircase", w: 4, h: 8, extra: { accessible: false } },
    exit: { name: "Exit", w: 4, h: 2, extra: { capacity: 10 } },
    assembly: { name: "Assembly Point", w: 10, h: 4 },
    hazard_area: { name: "Hazard Area", w: 4, h: 4, extra: { accessible: false } },
  };
  const HINTS = {
    select: "Click a component or connection to edit it. Drag a component to move it. Drag the background to pan.",
    connect: "Click two components to connect them. For stairs: click one, switch floor, click the other.",
    delete: "Click a component or connection to delete it.",
  };

  let state = { nodes: [], edges: [] }, floors = [], building = null;
  let undoStack = [], redoStack = [], dirty = false, nextId = -1;
  let tool = "select", selected = null, pending = null, drag = null;

  const plan = new FloorPlan("#plan", { editor: true, view: null, onPoint: onClick });
  plan.onView = () => { renderFloors(); mark(); };
  if (!canEdit) plan.svg.classList.add("clickable");

  // -- state ----------------------------------------------------------------
  const snapshot = () => JSON.stringify(state);
  const node = (id) => state.nodes.find((n) => n.id === id);
  const levelOf = (n) => floors.find((f) => f.id === n.floor_id).level;

  function commit(change) {
    const before = snapshot();
    change();
    if (snapshot() === before) return;
    undoStack.push(before);
    if (undoStack.length > 100) undoStack.shift();
    redoStack = [];
    setDirty(true);
    draw();
  }

  function setDirty(value) {
    dirty = value;
    if (!canEdit) return;
    $("#save").innerHTML = `${icon("save")} ${dirty ? "Save layout" : "Saved"}`;
    $("#save").disabled = !dirty;
    $("#undo").disabled = !undoStack.length;
    $("#redo").disabled = !redoStack.length;
  }

  function travel(from, to) {
    if (!from.length) return;
    to.push(snapshot());
    state = JSON.parse(from.pop());
    if (selected && !(selected.kind === "node" ? node(selected.id) : state.edges.some((e) => e.id === selected.id))) selected = null;
    setDirty(true);
    draw();
  }

  function draw() {
    plan.load({ floors, nodes: state.nodes, edges: state.edges }, { keepView: true });
    mark();
    renderFloors();
    renderProperties();
    renderInfo();
  }

  function mark() {
    plan.clearStates();
    if (selected) plan.setState(selected.kind, selected.id, "selected");
    if (pending) plan.setState("node", pending, "selected");
  }

  // -- drawing tools ----------------------------------------------------------
  const snap = (v) => Math.round(v / GRID) * GRID;
  const clampTo = (v, size, limit) => Math.min(limit - size / 2, Math.max(size / 2, v));

  function onClick(point, hit) {
    if (tool === "select" || !canEdit) {
      selected = hit.node ? { kind: "node", id: hit.node.id } : hit.edge ? { kind: "edge", id: hit.edge.id } : null;
      mark();
      renderProperties();
    } else if (tool === "delete") {
      if (hit.node) remove("node", hit.node.id); else if (hit.edge) remove("edge", hit.edge.id);
    } else if (tool === "connect") {
      if (hit.node) connect(hit.node);
    } else if (point.inside) addNode(tool, point);
    return true;
  }

  function addNode(type, point) {
    const floor = floors.find((f) => f.id === point.floorId);
    const spec = TYPES[type];
    const codes = new Set(state.nodes.map((n) => n.code.toLowerCase()));
    const prefix = `${floor.level === 0 ? "G" : floor.level}-${{ room: "R", corridor: "C", stair: "S", exit: "X", assembly: "A", hazard_area: "H" }[type]}`;
    let number = 1;
    while (codes.has(`${prefix}${number}`.toLowerCase())) number += 1;
    const width = Math.min(spec.w, floor.width), height = Math.min(spec.h, floor.height);
    const item = { id: nextId--, floor_id: floor.id, code: `${prefix}${number}`, name: `${spec.name} ${prefix}${number}`, type,
      x: clampTo(snap(point.x), width, floor.width), y: clampTo(snap(point.y), height, floor.height), width, height,
      capacity: null, max_occupancy: 0, accessible: true, ...spec.extra };
    selected = { kind: "node", id: item.id };
    commit(() => state.nodes.push(item));
  }

  function connect(target) {
    if (target.type === "hazard_area") return FS.toast("Hazard areas are not walkable, so they cannot be connected.", "bad");
    if (pending === null || !node(pending)) { pending = target.id; mark(); return undefined; }
    const source = node(pending);
    pending = null;
    if (source.id === target.id) return mark();
    return addEdge(source, target);
  }

  function addEdge(a, b) {
    if (state.edges.some((e) => (e.source_id === a.id && e.target_id === b.id) || (e.source_id === b.id && e.target_id === a.id))) {
      mark();
      return FS.toast("These components are already connected.", "bad");
    }
    const vertical = a.floor_id !== b.floor_id;
    if (vertical && (a.type !== "stair" || b.type !== "stair" || Math.abs(levelOf(a) - levelOf(b)) !== 1)) {
      mark();
      return FS.toast("Only staircases on neighbouring floors can be connected.", "bad");
    }
    const outside = b.type === "assembly" || a.type === "assembly";
    const type = vertical ? "stair" : a.type === "exit" || b.type === "exit" ? "exit" : a.type === "corridor" && b.type === "corridor" ? "corridor" : "door";
    const [from, to] = a.type === "assembly" ? [b, a] : [a, b];
    const edge = { id: nextId--, source_id: from.id, target_id: to.id, edge_type: outside ? "corridor" : type, capacity: { corridor: 12, door: 6, stair: 8, exit: 10 }[type],
      accessible: !vertical && a.type !== "stair" && b.type !== "stair", directed: outside, ...measureEdge(from, to, type) };
    selected = { kind: "edge", id: edge.id };
    return commit(() => state.edges.push(edge));
  }

  /** Straight-line distance; one flight of stairs is assumed to be 10 m of walking at half speed. */
  function measureEdge(a, b, type) {
    const flat = Math.hypot(a.x - b.x, a.y - b.y);
    const distance = type === "stair" ? Math.max(10, Math.hypot(flat, 4)) : Math.max(0.1, flat);
    return { distance: Math.round(distance * 100) / 100, travel_time: Math.round((distance / (type === "stair" ? 0.6 : 1.2)) * 100) / 100 };
  }

  function remove(kind, id) {
    if (selected?.id === id) selected = null;
    if (pending === id) pending = null;
    commit(() => {
      if (kind === "node") {
        state.nodes = state.nodes.filter((n) => n.id !== id);
        state.edges = state.edges.filter((e) => e.source_id !== id && e.target_id !== id);
      } else state.edges = state.edges.filter((e) => e.id !== id);
    });
  }

  function remeasure(id) {
    for (const e of state.edges) {
      if (e.source_id === id || e.target_id === id) Object.assign(e, measureEdge(node(e.source_id), node(e.target_id), e.edge_type));
    }
  }

  // moving with the mouse: start in beforeDrag so that the plan does not pan
  plan.beforeDrag = (event) => {
    if (!canEdit || tool !== "select" || event.button !== 0) return false;
    const { node: hit } = plan.hit(event);
    if (!hit) return false;
    const point = plan.planPoint(event);
    drag = { id: hit.id, dx: hit.x - point.x, dy: hit.y - point.y, before: snapshot(), moved: false };
    plan.svg.setPointerCapture(event.pointerId);
    selected = { kind: "node", id: hit.id };
    mark();
    renderProperties();
    return true;
  };
  plan.svg.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const item = node(drag.id), floor = floors.find((f) => f.id === item.floor_id), point = plan.planPoint(event);
    const x = clampTo(snap(point.x + drag.dx), item.width, floor.width), y = clampTo(snap(point.y + drag.dy), item.height, floor.height);
    if (x === item.x && y === item.y) return;
    Object.assign(item, { x, y });
    drag.moved = true;
    plan.load({ floors, nodes: state.nodes, edges: state.edges }, { keepView: true });
    mark();
  });
  const drop = () => {
    if (!drag) return;
    const { id, before, moved } = drag;
    drag = null;
    if (!moved) return;
    remeasure(id);
    undoStack.push(before);
    redoStack = [];
    setDirty(true);
    draw();
  };
  plan.svg.addEventListener("pointerup", drop);
  plan.svg.addEventListener("pointercancel", drop);

  // -- side panels -------------------------------------------------------------
  const field = (name, label, value, attributes = "") => `<div class="field"><label for="p-${name}">${label}</label>
    <input class="input" id="p-${name}" name="${name}" value="${esc(value)}" ${attributes} ${canEdit ? "" : "disabled"}></div>`;
  const numberField = (name, label, value, min, max, step = "any") => field(name, label, value, `type="number" min="${min}" max="${max}" step="${step}"`);
  const checkbox = (name, label, value) => `<label class="check wide"><input type="checkbox" name="${name}" ${value ? "checked" : ""} ${canEdit ? "" : "disabled"}><span>${label}</span></label>`;

  function renderProperties() {
    const box = $("#properties");
    $("#prop-title").textContent = selected?.kind === "edge" ? "Connection" : selected ? "Component" : "Properties";
    if (!selected) { box.innerHTML = `<p class="muted small">Select a component or a connection on the plan.</p>`; return; }
    if (selected.kind === "node") {
      const n = node(selected.id);
      const links = state.edges.filter((e) => e.source_id === n.id || e.target_id === n.id);
      const near = n.type === "stair" ? state.nodes.filter((m) => m.type === "stair" && Math.abs(levelOf(m) - levelOf(n)) === 1 &&
        !links.some((e) => e.source_id === m.id || e.target_id === m.id)) : [];
      box.innerHTML = `<form class="form-grid two" id="prop-form">
        <div class="wide"><span class="tag info">${FloorPlan.TYPES[n.type]}</span> <span class="small muted">${esc(floors.find((f) => f.id === n.floor_id).name)}</span></div>
        <div class="wide">${field("name", "Name", n.name, 'maxlength="80" required')}</div>
        <div class="wide">${field("code", "Unique ID", n.code, 'maxlength="30" required')}</div>
        ${numberField("x", "X (m)", n.x, 0, 300)}${numberField("y", "Y (m)", n.y, 0, 300)}
        ${numberField("width", "Width (m)", n.width, 0.5, 300)}${numberField("height", "Depth (m)", n.height, 0.5, 300)}
        ${n.type === "room" ? `<div class="wide">${numberField("max_occupancy", "Maximum occupancy", n.max_occupancy, 0, 5000, 1)}</div>` : ""}
        ${n.type === "exit" ? `<div class="wide">${numberField("capacity", "Exit capacity (people per 5 s interval)", n.capacity, 1, 1000, 1)}</div>` : ""}
        ${n.type === "hazard_area" ? `<p class="small muted wide">A permanent risk such as chemical storage. Connections that cross it get an exposure penalty.</p>` : checkbox("accessible", "Step-free (usable with a wheelchair)", n.accessible)}</form>
        ${n.type === "hazard_area" ? "" : `<h3 style="margin:16px 0 6px">Connections (${links.length})</h3><ul class="list small">${links.map((e) => {
          const other = node(e.source_id === n.id ? e.target_id : e.source_id);
          return `<li style="padding:5px 0"><button type="button" class="btn compact grow" data-edge="${e.id}" style="justify-content:flex-start;white-space:normal;text-align:left">${esc(other.name)}</button>
            ${canEdit ? `<button type="button" class="btn compact icon danger" data-unlink="${e.id}" title="Disconnect" aria-label="Disconnect ${esc(other.name)}">${icon("unlink")}</button>` : ""}</li>`; }).join("") || `<li style="padding:5px 0" class="muted">Not connected yet</li>`}</ul>`}
        ${canEdit && near.length ? `<div class="field" style="margin-top:12px"><label for="stair-link">Connect to a staircase on another floor</label><div style="display:flex;gap:6px">
          <select class="input" id="stair-link">${near.map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join("")}</select><button class="btn" type="button" id="stair-link-btn">Link</button></div></div>` : ""}
        ${canEdit ? `<button class="btn danger" type="button" id="delete-item" style="margin-top:14px;width:100%">${icon("trash-2")} Delete component</button>` : ""}`;
    } else {
      const e = state.edges.find((x) => x.id === selected.id), a = node(e.source_id), b = node(e.target_id);
      const vertical = a.floor_id !== b.floor_id;
      box.innerHTML = `<form class="form-grid two" id="prop-form">
        <p class="wide"><strong>${esc(a.name)}</strong> ${e.directed ? "\u2192" : "\u2194"} <strong>${esc(b.name)}</strong></p>
        ${vertical ? `<div class="wide"><span class="tag info">Staircase between floors</span></div>` : `<div class="field wide"><label for="p-type">Type</label><select class="input" id="p-type" name="edge_type" ${canEdit ? "" : "disabled"}>
          ${[["corridor", "Corridor"], ["door", "Door"], ["exit", "Exit passage"]].map(([v, t]) => `<option value="${v}" ${e.edge_type === v ? "selected" : ""}>${t}</option>`).join("")}</select></div>`}
        ${numberField("distance", "Distance (m)", e.distance, 0.1, 5000)}${numberField("travel_time", "Travel time (s)", e.travel_time, 0.1, 36000)}
        <div class="wide">${numberField("capacity", "Capacity (people per 5 s interval)", e.capacity, 1, 1000, 1)}</div>
        ${vertical ? "" : checkbox("accessible", "Step-free (usable with a wheelchair)", e.accessible)}
        ${checkbox("directed", "One-way, only in the direction shown", e.directed)}</form>
        ${canEdit ? `<div class="btn-row" style="margin-top:14px">${e.directed ? `<button class="btn" type="button" id="flip">${icon("refresh-cw")} Reverse direction</button>` : ""}
          <button class="btn danger" type="button" id="delete-item">${icon("unlink")} Disconnect</button></div>` : ""}`;
    }
  }

  $("#properties").addEventListener("change", (event) => {
    const input = event.target;
    if (!input.closest("#prop-form") || !canEdit) return;
    if (!input.checkValidity()) { input.reportValidity(); input.setAttribute("aria-invalid", "true"); return; }
    const value = input.type === "checkbox" ? input.checked : input.type === "number" ? Number(input.value) : input.value.trim();
    if (input.type === "number" && input.value === "") { input.setAttribute("aria-invalid", "true"); return; }
    const { kind, id } = selected;
    commit(() => {
      const item = kind === "node" ? node(id) : state.edges.find((e) => e.id === id);
      item[input.name] = value;
      if (kind === "node") {
        const floor = floors.find((f) => f.id === item.floor_id);
        item.width = Math.min(item.width, floor.width);
        item.height = Math.min(item.height, floor.height);
        item.x = clampTo(item.x, item.width, floor.width);
        item.y = clampTo(item.y, item.height, floor.height);
        if (input.name === "x" || input.name === "y") remeasure(id);
      }
      // a typed distance updates the time; a typed time is kept as it is
      if (kind === "edge" && input.name === "distance") item.travel_time = Math.round((value / (item.edge_type === "stair" ? 0.6 : 1.2)) * 100) / 100;
    });
  });
  $("#properties").addEventListener("submit", (event) => event.preventDefault());
  $("#properties").addEventListener("click", (event) => {
    const edgeButton = event.target.closest("[data-edge]"), unlink = event.target.closest("[data-unlink]");
    if (edgeButton) { selected = { kind: "edge", id: Number(edgeButton.dataset.edge) }; mark(); renderProperties(); }
    else if (unlink) remove("edge", Number(unlink.dataset.unlink));
    else if (event.target.closest("#delete-item")) remove(selected.kind, selected.id);
    else if (event.target.closest("#stair-link-btn")) addEdge(node(selected.id), node(Number($("#stair-link").value)));
    else if (event.target.closest("#flip")) commit(() => {
      const e = state.edges.find((x) => x.id === selected.id);
      [e.source_id, e.target_id] = [e.target_id, e.source_id];
    });
  });

  function renderInfo() {
    const vertices = state.nodes.filter((n) => n.type !== "hazard_area").length;
    const arcs = state.edges.reduce((sum, e) => sum + (e.directed ? 1 : 2), 0);
    $("#graph-info").innerHTML = `<div><dt>Vertices (V)</dt><dd>${vertices}</dd></div><div><dt>Connections (E)</dt><dd>${state.edges.length}</dd></div>
      <div><dt>Adjacency entries</dt><dd>${arcs}</dd></div><div><dt>Average degree</dt><dd>${vertices ? (arcs / vertices).toFixed(1) : 0}</dd></div>`;
  }

  function renderFloors() {
    const top = Math.max(...floors.map((f) => f.level));
    $("#floors").innerHTML = [...floors].sort((a, b) => b.level - a.level).map((f) => `<li><div class="grow"><div class="title">${esc(f.name)}</div>
      <div class="small muted">${f.width} \u00d7 ${f.height} m, ${state.nodes.filter((n) => n.floor_id === f.id).length} components</div></div>${canEdit ? `
      <button class="btn compact icon" data-floor-edit="${f.id}" title="Edit floor" aria-label="Edit ${esc(f.name)}">${icon("pencil")}</button>
      ${f.level === top && floors.length > 1 ? `<button class="btn compact icon danger" data-floor-delete="${f.id}" title="Delete floor" aria-label="Delete ${esc(f.name)}">${icon("trash-2")}</button>` : ""}` : ""}</li>`).join("");
  }

  function showWarnings(warnings) {
    $("#warnings").innerHTML = warnings.length ? `<div class="notice warn">${icon("triangle-alert")}<ul>${warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div>`
      : `<div class="notice ok">${icon("circle-check")}<div>Every connected room, corridor and staircase has a route to an exit.</div></div>`;
  }

  // -- server ---------------------------------------------------------------------
  function accept(data, keepView) {
    building = data.building;
    floors = data.floors;
    state = { nodes: data.nodes, edges: data.edges };
    undoStack = [];
    redoStack = [];
    selected = null;
    pending = null;
    if (plan.view === null || !floors.some((f) => f.id === plan.view)) plan.view = floors[0].id;
    plan.load({ floors, nodes: state.nodes, edges: state.edges }, { keepView });
    setDirty(false);
    renderFloors();
    renderProperties();
    renderInfo();
    showWarnings(data.warnings);
  }
  const reload = async (keepView = false) => accept(await api("GET", `/api/buildings/${buildingId}/layout`), keepView);

  $("#save")?.addEventListener("click", (event) => busy(event.currentTarget, async () => {
    try {
      accept(await api("PUT", `/api/buildings/${buildingId}/layout`, state), true);
      FS.toast("Layout saved and graph rebuilt.");
    } catch (error) {
      if (error.details?.length > 1) $("#warnings").innerHTML = `<div class="notice bad">${icon("triangle-alert")}<ul>${error.details.map((d) => `<li>${esc(d)}</li>`).join("")}</ul></div>`;
      throw error;
    }
  }).then(() => setDirty(dirty)));
  $("#undo")?.addEventListener("click", () => travel(undoStack, redoStack));
  $("#redo")?.addEventListener("click", () => travel(redoStack, undoStack));
  $("#reload")?.addEventListener("click", async () => {
    if (dirty && !await FS.confirmAction({ title: "Discard your changes?", text: "The editor goes back to the last saved layout.", action: "Discard changes" })) return;
    busy($("#reload"), () => reload(true));
  });
  $("#tools")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-tool]");
    if (button) setTool(button.dataset.tool);
  });
  function setTool(name) {
    tool = name;
    pending = null;
    $$("[data-tool]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tool === name)));
    $("#tool-hint").textContent = HINTS[name] || `Click the plan to place a ${TYPES[name].name.toLowerCase()}.`;
    plan.svg.style.cursor = name === "select" ? "" : "crosshair";
    mark();
  }

  const floorDialog = $("#floor-dialog");
  const saveFirst = () => { if (dirty) { FS.toast("Save the layout before you change the floors.", "bad"); return true; } return false; };
  $("#add-floor")?.addEventListener("click", () => {
    if (saveFirst()) return;
    const last = floors.at(-1);
    FS.openForm(floorDialog, { name: `Floor ${floors.length}`, width: last.width, height: last.height }, async (values) => {
      const { floor } = await api("POST", `/api/buildings/${buildingId}/floors`, values);
      await reload();
      plan.show(floor.id);
      FS.toast(`${floor.name} added.`);
    });
  });
  $("#floors").addEventListener("click", async (event) => {
    const edit = event.target.closest("[data-floor-edit]"), del = event.target.closest("[data-floor-delete]");
    if ((edit || del) && saveFirst()) return;
    if (edit) FS.openForm(floorDialog, floors.find((f) => f.id === Number(edit.dataset.floorEdit)), async (values) => {
      await api("PUT", `/api/floors/${edit.dataset.floorEdit}`, values);
      await reload();
      FS.toast("Floor saved.");
    });
    if (del && await FS.confirmAction({ title: "Delete the top floor?", text: "All its components, and hazards placed on them, are removed. This cannot be undone.", action: "Delete floor" })) busy(del, async () => {
      await api("DELETE", `/api/floors/${del.dataset.floorDelete}`);
      await reload();
    });
  });

  addEventListener("keydown", (event) => {
    if (!canEdit || event.target.closest("input, textarea, select, dialog")) return;
    const key = event.key.toLowerCase();
    if (event.ctrlKey && key === "z") { event.preventDefault(); if (event.shiftKey) travel(redoStack, undoStack); else travel(undoStack, redoStack); }
    else if (event.ctrlKey && key === "y") { event.preventDefault(); travel(redoStack, undoStack); }
    else if (event.ctrlKey && key === "s") { event.preventDefault(); if (dirty) $("#save").click(); }
    else if (key === "delete" && selected) remove(selected.kind, selected.id);
    else if (key === "escape") setTool("select");
  });
  addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });

  if (canEdit) setTool("select");
  await reload().catch((error) => FS.toast(error.message, "bad"));
})();
