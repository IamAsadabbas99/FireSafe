/*
 * plan.js - draws a building as SVG. Used by the editor, scenarios, laboratory,
 * capacity, simulation and results pages.
 *
 * Views:  one floor (plan view)  or  "All floors" (stacked oblique view, so that
 * staircases and routes across floors can be followed).
 */
"use strict";

class FloorPlan {
  static SCALE = 10;                 // SVG units per metre
  static NS = "http://www.w3.org/2000/svg";

  constructor(panel, { view = "all", onNode, onEdge, onPoint, labels = true, editor = false } = {}) {
    this.panel = typeof panel === "string" ? document.querySelector(panel) : panel;
    this.host = this.panel.querySelector("[data-host]");
    this.floorBar = this.panel.querySelector("[data-floors]");
    this.view = view;                // "all" or a floor id
    this.handlers = { onNode, onEdge, onPoint };
    this.labels = labels;
    this.editor = editor;
    this.states = { node: new Map(), edge: new Map() };
    this.edgeLabels = new Map();
    this.routes = [];
    this.svg = this.make("svg", { role: "img", "aria-label": "Building floor plan" });
    this.host.append(this.svg);
    this.tip = document.createElement("div");
    this.tip.className = "tooltip";
    this.tip.hidden = true;
    document.body.append(this.tip);
    this.setClickable(Boolean(onNode || onEdge || onPoint));
    this.bindNavigation();
    new ResizeObserver(() => this.applyViewBox()).observe(this.host);
  }

  make(tag, attributes = {}, parent) {
    const element = document.createElementNS(FloorPlan.NS, tag);
    for (const [key, value] of Object.entries(attributes)) if (value !== undefined) element.setAttribute(key, value);
    parent?.append(element);
    return element;
  }

  setClickable(on) { this.svg.classList.toggle("clickable", on); }

  // -- data -----------------------------------------------------------------
  load(layout, { keepView = false } = {}) {
    this.layout = layout;
    this.nodes = new Map(layout.nodes.map((n) => [n.id, n]));
    this.edges = new Map(layout.edges.map((e) => [e.id, e]));
    this.floors = [...layout.floors].sort((a, b) => a.level - b.level);
    this.hazards = layout.scenario?.hazards || [];
    if (this.view !== "all" && !this.floors.some((f) => f.id === this.view)) this.view = this.floors[0].id;
    if (this.floors.length === 1 && this.view === "all") this.view = this.floors[0].id;
    this.renderFloorBar();
    this.render();
    if (!keepView || !this.box) this.fit();
  }

  renderFloorBar() {
    const buttons = (this.editor || this.floors.length === 1 ? [] : [["all", "All floors"]])
      .concat(this.floors.map((f) => [f.id, f.name]));
    this.floorBar.innerHTML = buttons.map(([id, name]) =>
      `<button type="button" data-view="${id}" aria-pressed="${String(id) === String(this.view)}">${FS.esc(name)}</button>`).join("");
    this.floorBar.onclick = (event) => {
      const button = event.target.closest("[data-view]");
      if (button) this.show(button.dataset.view === "all" ? "all" : Number(button.dataset.view));
    };
  }

  show(view) {
    this.view = view;
    this.renderFloorBar();
    this.render();
    this.fit();
    this.onView?.(view);
  }

  // -- projection -------------------------------------------------------------
  /** Position of (x, y) on a floor in SVG units, or null if that floor is hidden. */
  project(x, y, floorId) {
    const S = FloorPlan.SCALE;
    if (this.view !== "all") return floorId === this.view ? [x * S, y * S] : null;
    const { dx, dy } = this.offsets.get(floorId);
    return [dx + (x + y * 0.42) * S, dy + y * 0.52 * S];
  }

  at(nodeId) {
    const n = this.nodes.get(nodeId);
    return n ? this.project(n.x, n.y, n.floor_id) : null;
  }

  // -- drawing ------------------------------------------------------------------
  render() {
    const S = FloorPlan.SCALE;
    this.svg.replaceChildren();
    this.nodeEls = new Map();
    this.edgeEls = new Map();
    this.offsets = new Map();
    const all = this.view === "all";
    const visible = all ? [...this.floors].reverse() : this.floors.filter((f) => f.id === this.view);
    let y = 0;
    for (const f of visible) {
      this.offsets.set(f.id, { dx: 0, dy: y });
      y += f.height * 0.52 * S + 70;
    }
    this.extent = all
      ? { x: -30, y: -50, w: Math.max(...visible.map((f) => (f.width + f.height * 0.42) * S)) + 60, h: y + 10 }
      : { x: -25, y: -25, w: visible[0].width * S + 50, h: visible[0].height * S + 50 };

    this.root = this.make("g", {}, this.svg);
    const shafts = this.make("g", {}, this.root);
    // vertical connections go behind the slabs in the stacked view
    if (all) for (const e of this.layout.edges) if (e.edge_type === "stair") this.drawEdge(e, shafts);
    for (const floor of visible) this.drawFloor(floor, all);
    this.overlay = this.make("g", {}, this.root);
    for (const e of this.layout.edges) if (!this.edgeEls.has(e.id)) this.drawEdge(e, this.overlay);
    this.routeLayer = this.make("g", {}, this.root);
    this.dotLayer = this.make("g", {}, this.root);
    for (const n of this.layout.nodes) this.drawDot(n);
    this.markLayer = this.make("g", {}, this.root);
    this.agentLayer = this.make("g", {}, this.root);
    this.labelLayer = this.make("g", {}, this.root);
    this.drawLabels(all);
    this.drawHazardMarks();
    this.applyStates();
    this.drawRoutes();
  }

  drawFloor(floor, all) {
    const S = FloorPlan.SCALE;
    const { dx, dy } = this.offsets.get(floor.id);
    const group = this.make("g", { transform: all ? `matrix(1 0 0.42 0.52 ${dx} ${dy})` : undefined }, this.root);
    this.make("rect", { class: "fp-slab", width: floor.width * S, height: floor.height * S, rx: 6 }, group);
    if (this.editor) {
      const path = [];
      for (let x = 2; x < floor.width; x += 2) path.push(`M${x * S} 0V${floor.height * S}`);
      for (let y = 2; y < floor.height; y += 2) path.push(`M0 ${y * S}H${floor.width * S}`);
      this.make("path", { class: "fp-grid", d: path.join(""), fill: "none" }, group);
    }
    const nodes = this.layout.nodes.filter((n) => n.floor_id === floor.id);
    // corridors between two corridor nodes are drawn as a walkable band under the rooms
    for (const e of this.layout.edges) {
      const a = this.nodes.get(e.source_id), b = this.nodes.get(e.target_id);
      if (!a || !b || a.floor_id !== floor.id || b.floor_id !== floor.id) continue;
      if (a.type !== "corridor" || b.type !== "corridor") continue;
      const width = Math.min(a.width, a.height, b.width, b.height, 6) * S;
      this.make("line", { class: "fp-band", x1: a.x * S, y1: a.y * S, x2: b.x * S, y2: b.y * S, "stroke-width": width }, group);
    }
    const order = { corridor: 0, assembly: 1, room: 2, stair: 3, exit: 4, hazard_area: 5 };
    for (const n of [...nodes].sort((a, b) => order[a.type] - order[b.type])) {
      const item = this.make("g", { class: "fp-item", "data-node": n.id }, group);
      const shape = this.make("rect", { class: `fp-shape ${n.type}`, x: (n.x - n.width / 2) * S, y: (n.y - n.height / 2) * S,
        width: n.width * S, height: n.height * S, rx: n.type === "corridor" ? 0 : 3 }, item);
      this.nodeEls.set(n.id, [shape]);
      if (n.type === "stair") {
        const steps = [];
        for (let s = 1; s < n.height; s += 1) steps.push(`M${(n.x - n.width / 2 + 0.6) * S} ${(n.y - n.height / 2 + s) * S}h${(n.width - 1.2) * S}`);
        this.make("path", { class: "fp-steps", d: steps.join(""), fill: "none" }, item);
      }
    }
    for (const h of this.hazards) {
      if (!h.radius) continue;
      const centre = h.node_id ? this.nodes.get(h.node_id) : h;
      if (!centre || centre.floor_id !== floor.id) continue;
      this.make("circle", { class: `fp-zone ${h.type} ${h.is_active ? "" : "off"}`, cx: centre.x * S, cy: centre.y * S, r: h.radius * S }, group);
    }
    if (all) {
      const name = this.make("text", { class: "fp-floor-name", x: dx, y: dy - 14 }, this.root);
      name.textContent = floor.name;
    }
  }

  drawEdge(e, layer) {
    const a = this.at(e.source_id), b = this.at(e.target_id);
    if (!a || !b) return;
    const group = this.make("g", { class: "fp-item", "data-edge": e.id }, layer);
    const points = { x1: a[0], y1: a[1], x2: b[0], y2: b[1] };
    this.make("line", { class: "fp-hit", ...points }, group);
    this.edgeEls.set(e.id, this.make("line", { class: `fp-edge ${e.edge_type} ${e.directed ? "directed" : ""}`, ...points }, group));
  }

  drawDot(n) {
    if (n.type === "hazard_area") return;
    const p = this.at(n.id);
    if (!p) return;
    const group = this.make("g", { class: "fp-item", "data-node": n.id }, this.dotLayer);
    if (n.type === "exit") {
      this.make("use", { href: `${FS.ICONS}#exit-sign`, x: p[0] - 12, y: p[1] - 12, width: 24, height: 24 }, group);
      return;
    }
    if (n.type === "assembly") {
      this.make("circle", { class: "fp-dot", cx: p[0], cy: p[1], r: 6 }, group);
      return;
    }
    this.nodeEls.get(n.id)?.push(this.make("circle", { class: "fp-dot", cx: p[0], cy: p[1], r: n.type === "corridor" ? 5 : 6 }, group));
  }

  text(content, x, y, cls, layer = this.labelLayer) {
    const element = this.make("text", { class: cls, x, y }, layer);
    element.textContent = content;
    return element;
  }

  drawLabels(all) {
    if (!this.labels) return;
    for (const n of this.layout.nodes) {
      const p = this.at(n.id);
      if (!p) continue;
      if (all) {
        if (n.type === "exit") this.text(n.name, p[0], p[1] + (n.y < 10 ? -17 : 27), "fp-label");
        continue;
      }
      const wide = n.width * FloorPlan.SCALE;
      if (n.type === "room") {
        // wrap long names into two lines that fit the room
        const words = n.name.split(" ");
        const limit = Math.max(6, Math.floor(wide / 7.2));
        const lines = [""];
        for (const word of words) {
          if (lines.at(-1) && `${lines.at(-1)} ${word}`.length > limit) lines.push(word);
          else lines[lines.length - 1] = `${lines.at(-1)} ${word}`.trim();
        }
        lines.slice(0, 2).forEach((line, i) => this.text(line, p[0], p[1] + 21 + i * 15, "fp-label"));
      } else if (n.type === "exit") this.text(n.name, Math.max(34, Math.min(this.extent.w - 84, p[0])), p[1] + (n.y < 6 ? 27 : n.y > 30 ? 27 : -21), "fp-label");
      else if (n.type === "stair") this.text(n.name.split(" (")[0], Math.max(34, p[0]), p[1] + n.height * 5 + 15, "fp-label sub");
      else if (n.type === "assembly") this.text(n.name.split(" (")[0], p[0], p[1] - 11, "fp-label sub");
      else if (n.type === "hazard_area") this.text(n.name, p[0], p[1] + 4, "fp-label sub");
    }
  }

  drawHazardMarks() {
    for (const h of this.hazards) {
      if (!h.is_active) continue;
      let p = null;
      if (h.edge_id) {
        const e = this.edges.get(h.edge_id);
        const a = e && this.at(e.source_id), b = e && this.at(e.target_id);
        if (a && b) p = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      } else if (h.node_id) p = this.at(h.node_id);
      else p = this.project(h.x, h.y, h.floor_id);
      if (!p) continue;
      const colour = h.type === "fire" ? "#d3302f" : h.type === "smoke" ? "#64748b" : h.type === "capacity_limit" ? "#d9760a" : "#ac2322";
      const symbol = { fire: "flame", smoke: "cloud-fog", capacity_limit: "gauge" }[h.type] || "ban";
      const offset = h.type === "smoke" ? 26 : 0;
      this.make("circle", { cx: p[0], cy: p[1] - offset, r: 13, fill: colour, stroke: "#fff", "stroke-width": 1.5, "pointer-events": "none" }, this.markLayer);
      this.make("use", { href: `${FS.ICONS}#${symbol}`, x: p[0] - 8, y: p[1] - 8 - offset, width: 16, height: 16, color: "#fff", "pointer-events": "none" }, this.markLayer);
    }
  }

  // -- states and routes ----------------------------------------------------------
  /** Mark nodes or edges with a CSS state such as "visited", "route" or "blocked". */
  setState(kind, id, ...names) {
    this.states[kind].set(id, names.filter(Boolean));
    this.applyState(kind, id);
  }

  addState(kind, id, name) {
    this.setState(kind, id, ...new Set([...(this.states[kind].get(id) || []), name]));
  }

  applyState(kind, id) {
    const names = this.states[kind].get(id) || [];
    const elements = kind === "node" ? this.nodeEls?.get(id) : this.edgeEls?.get(id) && [this.edgeEls.get(id)];
    for (const element of elements || []) {
      element.setAttribute("class", element.getAttribute("class").replace(/\s*s-[\w-]+/g, "") + names.map((n) => ` s-${n}`).join(""));
    }
  }

  applyStates() {
    for (const id of this.states.node.keys()) this.applyState("node", id);
    for (const id of this.states.edge.keys()) this.applyState("edge", id);
    for (const [id, text] of this.edgeLabels) this.drawEdgeLabel(id, text);
  }

  clearStates() {
    for (const kind of ["node", "edge"]) {
      const ids = [...this.states[kind].keys()];
      this.states[kind].clear();
      for (const id of ids) this.applyState(kind, id);
    }
    this.edgeLabels.clear();
    this.labelLayer?.querySelectorAll(".fp-edge-label").forEach((e) => e.remove());
  }

  /** Colour what the scenario has closed, slowed or limited. */
  showEffect(effect = this.layout.effect) {
    if (!effect) return;
    for (const id of effect.slowed_edges) this.setState("edge", id, "smoke");
    for (const id of effect.limited_edges) this.setState("edge", id, "limited");
    for (const id of effect.blocked_edges) this.setState("edge", id, "blocked");
    for (const id of effect.blocked_nodes) this.setState("node", id, "blocked");
  }

  labelEdge(id, text) {
    this.edgeLabels.set(id, text);
    this.drawEdgeLabel(id, text);
  }

  drawEdgeLabel(id, text) {
    const e = this.edges.get(id);
    const a = e && this.at(e.source_id), b = e && this.at(e.target_id);
    if (a && b) this.text(text, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 5, "fp-edge-label");
  }

  setRoutes(routes) {
    this.routes = routes;              // [{path: [ids], alt: bool}]
    this.drawRoutes();
  }

  drawRoutes() {
    if (!this.routeLayer) return;
    this.routeLayer.replaceChildren();
    for (const { path, alt } of this.routes) {
      let pen = false, d = "";
      for (const id of path) {
        const p = this.at(id);
        if (!p) { pen = false; continue; }
        d += `${pen ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`;
        pen = true;
      }
      if (!d) continue;
      this.make("path", { class: `fp-route ${alt ? "alt" : ""}`, d }, this.routeLayer);
      if (!alt) this.make("path", { class: "fp-route-flow", d }, this.routeLayer);
    }
  }

  // -- view box: fit, zoom, pan ------------------------------------------------------
  fit() { this.box = { ...this.extent }; this.applyViewBox(); }

  applyViewBox() {
    if (!this.box) return;
    this.svg.setAttribute("viewBox", `${this.box.x} ${this.box.y} ${this.box.w} ${this.box.h}`);
  }

  zoom(factor, centre) {
    const box = this.box;
    const w = Math.min(this.extent.w * 3, Math.max(this.extent.w / 12, box.w * factor));
    const k = w / box.w;
    const c = centre || { x: box.x + box.w / 2, y: box.y + box.h / 2 };
    this.box = { x: c.x - (c.x - box.x) * k, y: c.y - (c.y - box.y) * k, w, h: box.h * k };
    this.applyViewBox();
  }

  svgPoint(event) {
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(this.svg.getScreenCTM().inverse());
    return { x: p.x, y: p.y };
  }

  /** Mouse position as metres on a floor. In the stacked view the floor under the cursor is used. */
  planPoint(event) {
    const S = FloorPlan.SCALE;
    const p = this.svgPoint(event);
    if (this.view !== "all") {
      const f = this.floors.find((x) => x.id === this.view);
      const x = p.x / S, y = p.y / S;
      return { x, y, floorId: f.id, inside: x >= 0 && y >= 0 && x <= f.width && y <= f.height };
    }
    for (const f of this.floors) {
      const o = this.offsets.get(f.id);
      const y = (p.y - o.dy) / S / 0.52, x = (p.x - o.dx) / S - y * 0.42;
      if (x >= 0 && y >= 0 && x <= f.width && y <= f.height) return { x, y, floorId: f.id, inside: true };
    }
    return { inside: false };
  }

  bindNavigation() {
    this.panel.addEventListener("click", (event) => {
      const button = event.target.closest("[data-zoom]");
      if (!button) return;
      if (button.dataset.zoom === "fit") this.fit(); else this.zoom(button.dataset.zoom === "in" ? 0.75 : 1.33);
    });
    this.svg.addEventListener("wheel", (event) => {
      event.preventDefault();
      this.zoom(event.deltaY > 0 ? 1.12 : 0.89, this.svgPoint(event));
    }, { passive: false });

    let drag = null;
    this.svg.addEventListener("pointerdown", (event) => {
      if (this.beforeDrag && this.beforeDrag(event)) return;       // the editor is moving something
      drag = { x: event.clientX, y: event.clientY, box: { ...this.box }, moved: false };
    });
    this.svg.addEventListener("pointermove", (event) => {
      if (drag) {
        const scale = this.svg.getScreenCTM().a;
        const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 5) return;
        if (!drag.moved) this.svg.setPointerCapture(event.pointerId);
        drag.moved = true;
        this.box = { ...drag.box, x: drag.box.x - dx / scale, y: drag.box.y - dy / scale };
        this.applyViewBox();
        this.tip.hidden = true;
        return;
      }
      this.hover(event);
    });
    const end = (event) => {
      const wasDrag = drag?.moved;
      const active = Boolean(drag);
      drag = null;
      if (active && !wasDrag && event.type === "pointerup" && event.button === 0) this.click(event);
    };
    this.svg.addEventListener("pointerup", end);
    this.svg.addEventListener("pointercancel", end);
    this.svg.addEventListener("pointerleave", () => { this.tip.hidden = true; });
  }

  hit(event) {
    const item = event.target.closest?.("[data-node], [data-edge]");
    if (!item) return {};
    return item.dataset.node !== undefined ? { node: this.nodes.get(Number(item.dataset.node)) } : { edge: this.edges.get(Number(item.dataset.edge)) };
  }

  click(event) {
    const { onNode, onEdge, onPoint } = this.handlers;
    if (onPoint && onPoint(this.planPoint(event), this.hit(event)) === true) return;
    const { node, edge } = this.hit(event);
    if (node && onNode) onNode(node); else if (edge && onEdge) onEdge(edge);
  }

  hover(event) {
    const { node, edge } = this.hit(event);
    const text = node ? this.describeNode(node) : edge ? this.describeEdge(edge) : null;
    this.tip.hidden = !text;
    if (!text) return;
    this.tip.innerHTML = text;
    const { offsetWidth: w, offsetHeight: h } = this.tip;
    this.tip.style.left = `${Math.min(event.clientX + 14, innerWidth - w - 8)}px`;
    this.tip.style.top = `${event.clientY + 18 + h > innerHeight ? event.clientY - h - 10 : event.clientY + 18}px`;
  }

  static TYPES = { room: "Room", corridor: "Corridor", stair: "Staircase", exit: "Emergency exit", assembly: "Assembly point", hazard_area: "Hazard area" };

  describeNode(n) {
    const lines = [`<b>${FS.esc(n.name)}</b>`, `${FloorPlan.TYPES[n.type]} \u00b7 ${FS.esc(n.code)}`];
    if (n.type === "room" && n.max_occupancy) lines.push(`Holds up to ${n.max_occupancy} people`);
    if (n.type === "exit") lines.push(`${n.current_capacity ?? n.capacity} people per interval`);
    if (n.blocked) lines.push("Blocked in this scenario");
    if (this.extraNode) lines.push(...[this.extraNode(n)].flat().filter(Boolean));
    return lines.join("<br>");
  }

  describeEdge(e) {
    const a = this.nodes.get(e.source_id), b = this.nodes.get(e.target_id);
    const lines = [`<b>${FS.esc(a.name)} ${e.directed ? "\u2192" : "\u2013"} ${FS.esc(b.name)}</b>`,
      `${e.distance} m \u00b7 ${e.current_travel_time ?? e.travel_time} s \u00b7 ${e.current_capacity ?? e.capacity} people per interval`];
    if (!e.accessible) lines.push("Not step-free");
    if (e.blocked) lines.push("Blocked in this scenario");
    else if (e.hazard === "smoke") lines.push("Slowed by smoke");
    else if (e.hazard === "risk_area") lines.push("Passes a permanent risk area");
    if (this.extraEdge) lines.push(...[this.extraEdge(e)].flat().filter(Boolean));
    return lines.join("<br>");
  }
}
