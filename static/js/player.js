/*
 * player.js - replays a finished simulation on a FloorPlan.
 *
 * The Python engine calculates every interval and returns, for each occupant, the
 * connections walked with start and end times. The browser only interpolates
 * positions between those times.
 */
"use strict";

class SimulationPlayer {
  constructor(plan, onTick) {
    this.plan = plan;
    this.onTick = onTick;
    this.time = 0;
    this.speed = 10;
    this.playing = false;
    this.data = null;
    plan.onView = () => { this.createMarkers(); this.draw(); };
  }

  load(data) {
    this.pause();
    this.data = data;
    this.time = 0;
    this.duration = data.history.length ? data.history.at(-1).time : 0;
    this.eventIndex = -1;
    this.createMarkers();
    this.draw();
  }

  clear() {
    this.pause();
    this.data = null;
    this.plan.agentLayer?.replaceChildren();
  }

  createMarkers() {
    if (!this.data) return;
    this.plan.agentLayer.replaceChildren();
    this.queueLayer = this.plan.make("g", {}, this.plan.agentLayer);
    const scale = this.plan.view === "all" ? 4.6 : 5.6;
    this.markers = this.data.tracks.map((t) => {
      const marker = this.plan.make("circle", { class: `fp-agent ${t.profile}`, r: scale }, this.plan.agentLayer);
      // spread people inside their start room with a fixed, repeatable pattern
      const angle = t.id * 2.39996, radius = Math.sqrt((t.id % 29) / 29);
      return { marker, t, ox: Math.cos(angle) * radius, oy: Math.sin(angle) * radius, cls: "" };
    });
  }

  /** Statistics of the interval that contains `time`. */
  frame(time = this.time) {
    const { history, interval, total } = this.data;
    const index = Math.floor(time / interval) - 1;
    if (index < 0) return { time: 0, preparing: total, moving: 0, waiting: 0, trapped: 0, evacuated: 0, remaining: total, exits: {}, queues: {}, load: {} };
    return history[Math.min(index, history.length - 1)];
  }

  locate({ t, ox, oy }) {
    const time = this.time;
    if (t.out !== null && time >= t.out) return null;
    let lo = 0, hi = t.segments.length - 1, segment = null;
    while (lo <= hi) {                       // binary search for the last segment that has started
      const mid = (lo + hi) >> 1;
      if (t.segments[mid][0] <= time) { segment = t.segments[mid]; lo = mid + 1; } else hi = mid - 1;
    }
    if (!segment) {
      const room = this.plan.nodes.get(t.start);
      if (!room) return null;
      return { p: this.plan.project(room.x + ox * room.width * 0.4, room.y + oy * room.height * 0.38, room.floor_id), state: t.segments.length ? "" : this.time >= this.duration ? "trapped" : "" };
    }
    const [t0, t1, from, to, f0, f1] = segment;
    const share = Math.min(1, (time - t0) / Math.max(0.01, t1 - t0)), f = f0 + (f1 - f0) * share;
    const a = this.plan.at(from), b = this.plan.at(to);
    const still = share >= 1;
    if (!a || !b) return still ? null : { p: null };
    const spread = still ? 13 : 5;
    const state = !still ? "" : t.out === null && segment === t.segments.at(-1) && t.state === "trapped" ? "trapped" : "waiting";
    return { p: [a[0] + (b[0] - a[0]) * f + ox * spread, a[1] + (b[1] - a[1]) * f + oy * spread * 0.7], state };
  }

  draw() {
    if (!this.data) return;
    for (const m of this.markers) {
      const where = this.locate(m);
      if (!where?.p) { if (!m.hidden) { m.marker.setAttribute("display", "none"); m.hidden = true; } continue; }
      if (m.hidden) { m.marker.removeAttribute("display"); m.hidden = false; }
      m.marker.setAttribute("cx", where.p[0].toFixed(1));
      m.marker.setAttribute("cy", where.p[1].toFixed(1));
      if (m.cls !== where.state) { m.marker.setAttribute("class", `fp-agent ${m.t.profile} ${where.state}`); m.cls = where.state; }
    }
    const frame = this.frame();
    this.queueLayer.replaceChildren();
    for (const [id, count] of Object.entries(frame.queues)) {
      const p = this.plan.at(Number(id));
      if (p && count > 1) this.plan.make("circle", { class: "fp-queue", cx: p[0], cy: p[1], r: Math.min(46, 12 + Math.sqrt(count) * 5) }, this.queueLayer);
    }
    // hazards that start during the run change the plan at that moment
    const active = this.data.events.filter((e) => e.time <= this.time).length - 1;
    if (active !== this.eventIndex) { this.eventIndex = active; this.showHazards(); }
    this.onTick?.(frame);
  }

  showHazards() {
    this.plan.clearStates();
    const current = this.eventIndex >= 0 ? this.data.events[this.eventIndex] : this.data.initial_effect;
    if (current) this.plan.showEffect({ limited_edges: this.data.effect.limited_edges, ...current });
  }

  play() {
    if (!this.data || this.playing) return;
    if (this.time >= this.duration) this.time = 0;
    this.playing = true;
    let last = performance.now();
    const loop = (now) => {
      if (!this.playing) return;
      this.time = Math.min(this.duration, this.time + Math.min(0.25, (now - last) / 1000) * this.speed);
      last = now;
      if (this.time >= this.duration) this.playing = false;
      this.draw();
      if (this.playing) requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
    this.onTick?.(this.frame());
  }

  pause() { this.playing = false; }
  seek(time) { this.time = Math.max(0, Math.min(this.duration, time)); this.draw(); }
}
