/*
 * algorithm_visualizer.js - replays the step trace recorded by the Python code.
 *
 * The server runs the algorithm and returns every queue, heap or flow operation.
 * Nothing is searched in the browser: the animation shows what Python really did.
 */
"use strict";
(async () => {
  const { $, $$, esc, icon, api, busy } = FS;
  const INFO = JSON.parse($("#algorithm-info").textContent);
  const plan = new FloorPlan("#plan");
  let layout = null, run = null, steps = [], position = 0, timer = null, runs = [];
  let queryKey = "";

  const algorithm = () => $("#algorithm").value;
  const isFlow = () => algorithm() === "edmonds_karp";
  const name = (id) => plan.nodes.get(id)?.name ?? "?";

  // -- setup ---------------------------------------------------------------------
  function renderSetup() {
    const a = algorithm();
    $("[data-weighted]").hidden = a === "edmonds_karp";
    $("[data-astar]").hidden = a !== "astar";
    $("#pseudo").innerHTML = INFO[a].lines.map(([text]) => `<li>${esc(text)}</li>`).join("");
    $("#structure-title").textContent = { bfs: "Queue (front first)", dijkstra: "Priority queue, smallest g first", astar: "Open set, smallest f = g + h first", edmonds_karp: "Current augmenting path" }[a];
    $("#legend").innerHTML = (isFlow() ? [["#67aef5", "Carries flow"], ["#2fd68b", "Augmenting path"], ["#ff9d2e", "Bottleneck (minimum cut)"], ["#ff5553", "Blocked"]]
      : [["#9aa5b5", "Unvisited"], ["#a9d3ff", "In the queue"], ["#3c80b8", "Visited"], ["#d9760a", "Current"], ["#12915a", "Final route"], ["#a92625", "Blocked"]])
      .map(([color, label]) => `<span><i style="background:${color}"></i>${label}</span>`).join("");
    const start = $("#start").value, goal = $("#goal").value;
    if (layout) {
      $("#start").innerHTML = (isFlow() ? '<option value="all">All rooms</option>' : "") + FS.locationOptions(layout, ["room", "corridor", "stair"]);
      $("#goal").innerHTML = `<option value="nearest">${isFlow() ? "All open exits" : "Nearest exit"}</option>${FS.locationOptions(layout, isFlow() ? ["exit"] : ["exit", "assembly"])}`;
      if ([...$("#start").options].some((o) => o.value === start)) $("#start").value = start;
      if ([...$("#goal").options].some((o) => o.value === goal)) $("#goal").value = goal;
    }
  }

  function clearRun() {
    stop();
    run = null;
    steps = [];
    position = 0;
    plan.clearStates();
    plan.setRoutes([]);
    if (layout) plan.showEffect();
    const start = plan.nodes?.get(Number($("#start").value));
    if (start) plan.addState("node", start.id, "start");
    $("#step-text").textContent = "Choose an algorithm and press Run.";
    $("#frontier").innerHTML = "";
    $("#stats").innerHTML = '<p class="small muted">Statistics appear here after a run.</p>';
    $("#dry-run").innerHTML = '<p class="small muted" style="padding:14px 16px">The dry run fills in while the algorithm plays.</p>';
    $$("#pseudo li").forEach((li) => li.classList.remove("on"));
    controls();
  }

  const query = () => ({ scenario_id: layout.scenario.id, algorithm: algorithm(), start_id: $("#start").value === "all" ? "all" : Number($("#start").value),
    goal_id: $("#goal").value === "nearest" ? "nearest" : Number($("#goal").value), mode: $("#mode").value, heuristic: $("#heuristic").value, accessible_only: $("#accessible").checked });

  async function start(autoplay = true) {
    if (!layout) return;
    stop();
    const q = query();
    const answer = await api("POST", "/api/algorithms/run", q);
    clearRun();
    run = { ...answer, query: q };
    const r = answer.result;
    steps = q.algorithm === "edmonds_karp" ? [{ op: "init" }, ...r.steps, { op: "cut" }] : [...r.steps, ...(r.found ? [{ op: "route" }] : [{ op: "fail" }])];
    const key = JSON.stringify([q.scenario_id, q.start_id, q.goal_id, q.mode, q.accessible_only]);
    if (key !== queryKey) { runs = []; queryKey = key; }
    if (q.algorithm !== "edmonds_karp") runs = [...runs.filter((x) => x.label !== label(q)), { label: label(q), r }];
    renderHistory();
    seek(0);
    if (autoplay) play();
  }
  const label = (q) => INFO[q.algorithm].short + (q.algorithm === "astar" && q.heuristic !== "euclidean" ? ` (${{ manhattan: "Manhattan", zero: "h = 0", weighted: "2 \u00d7 h" }[q.heuristic]})` : "");

  // -- replay ----------------------------------------------------------------------
  function controls() {
    const ready = steps.length > 0;
    for (const id of ["#play", "#step", "#reset", "#scrub"]) $(id).disabled = !ready;
    $("#scrub").max = Math.max(0, steps.length - 1);
    $("#scrub").value = position;
    $("#counter").textContent = ready ? `${position + 1} / ${steps.length}` : "0 / 0";
    $("#play").innerHTML = timer ? `${icon("pause")} Pause` : `${icon("play")} ${ready && position >= steps.length - 1 ? "Replay" : "Play"}`;
  }
  function stop() { clearTimeout(timer); timer = null; }
  function play() {
    if (position >= steps.length - 1) seek(0);
    const tick = () => {
      if (position >= steps.length - 1) { stop(); controls(); return; }
      seek(position + 1);
      timer = setTimeout(tick, Number($("#speed").value));
      controls();
    };
    timer = setTimeout(tick, Number($("#speed").value));
    controls();
  }

  /** Rebuild the picture for step `index` from the trace, so scrubbing works both ways. */
  function seek(index) {
    position = Math.max(0, Math.min(steps.length - 1, index));
    if (run.result.algorithm === "edmonds_karp") drawFlow(); else drawSearch();
    controls();
  }

  function highlight(op) {
    const lines = INFO[run.result.algorithm].highlight[op] || [];
    $$("#pseudo li").forEach((li, i) => li.classList.toggle("on", lines.includes(i)));
  }

  function drawSearch() {
    const step = steps[position];
    const visited = [], frontier = new Set(), edges = [];
    let current = null, queue = [];
    for (const s of steps.slice(0, position + 1)) {
      if (s.op === "pop") { visited.push(s.node); frontier.delete(s.node); current = s.node; }
      if (s.op === "push" || s.op === "relax") { frontier.add(s.to); edges.push(s.edge); }
      if (s.frontier) queue = s.frontier;
    }
    plan.clearStates();
    plan.showEffect();
    for (const id of frontier) plan.addState("node", id, "frontier");
    for (const id of visited) plan.addState("node", id, "visited");
    for (const id of edges) plan.addState("edge", id, "visited");
    const done = step.op === "route";
    if (current !== null && !done) plan.setState("node", current, "current");
    if (step.edge !== undefined && step.op !== "blocked") plan.setState("edge", step.edge, "current");
    if (done) for (const id of run.result.path) plan.setState("node", id, "route");
    plan.addState("node", run.result.start, "start");
    plan.setRoutes(done ? [{ path: run.result.path }] : []);

    highlight(step.op === "route" ? "goal" : step.op);
    $("#frontier").innerHTML = queue.slice(0, 40).map(([id, value]) => `<span>${esc(name(id))}<b class="num">${value}</b></span>`).join("") || '<span class="muted">Empty</span>';
    $("#step-text").textContent = describe(step);
    drawDryRun();
    drawStats(position >= steps.length - 1);
  }

  function describe(s) {
    const a = run.result.algorithm;
    const unit = run.query.mode === "distance" ? " m" : " s";
    const value = a === "bfs" ? `hop ${s.g}` : a === "astar" ? `g ${s.g} + h ${s.h} = f ${s.f}` : `cost ${s.g}${unit}`;
    switch (s.op) {
      case "init": return `Start at ${name(s.node)}. Put it in the ${a === "bfs" ? "queue" : "priority queue"}.`;
      case "pop": return `Take out ${name(s.node)} (${value}) and expand it.`;
      case "push": return `Discover ${name(s.to)} from ${name(s.node)} (${value}).`;
      case "relax": return `Cheaper way to ${name(s.to)} through ${name(s.node)}: ${value}.`;
      case "blocked": return `Skip the connection to ${name(s.to)}: it is not available.`;
      case "goal": return `${name(s.node)} is a destination. Stop searching.`;
      case "route": return `Route: ${run.result.path.map(name).join(" \u203a ")}`;
      default: return "The queue is empty and no destination was reached. There is no open route.";
    }
  }

  function drawDryRun() {
    const a = run.result.algorithm, rows = [];
    for (const s of steps.slice(0, position + 1)) {
      if (s.op === "init") rows.push({ node: null, found: [name(s.node)], queue: s.frontier });
      if (s.op === "pop") rows.push({ node: s.node, s, found: [], queue: s.frontier });
      if (s.op === "push" || s.op === "relax") { rows.at(-1).found.push(`${name(s.to)}${s.op === "relax" ? " (cheaper)" : ""}`); rows.at(-1).queue = s.frontier; }
    }
    const value = a === "bfs" ? "Hop" : a === "astar" ? "g + h = f" : "Cost g";
    $("#dry-run").innerHTML = `<table class="data"><thead><tr><th class="right">Step</th><th>Taken out</th><th class="right">${value}</th><th>Newly added</th><th>${a === "bfs" ? "Queue" : "Priority queue"} afterwards</th></tr></thead><tbody>${rows.map((r, i) =>
      `<tr><td class="right">${i}</td><td>${r.node === null ? "\u2013" : esc(name(r.node))}</td><td class="right" style="white-space:nowrap">${!r.s ? "" : a === "astar" ? `${r.s.g} + ${r.s.h} = ${r.s.f}` : r.s.g}</td><td>${r.found.map(esc).join(", ") || "\u2013"}</td>
      <td class="small muted">${r.queue.slice(0, 6).map(([id]) => esc(name(id))).join(", ") || "Empty"}${r.queue.length > 6 ? `, +${r.queue.length - 6} more` : ""}</td></tr>`).join("")}</tbody></table>`;
    $("#dry-run").scrollTop = $("#dry-run").scrollHeight;
  }

  function drawStats(finished) {
    const r = run.result, unit = run.query.mode === "distance" ? "m" : "s";
    const taken = steps.slice(0, position + 1).filter((s) => s.op === "pop").length;
    if (!finished) {
      $("#stats").innerHTML = `<dl class="mini-stats"><div><dt>Algorithm</dt><dd>${esc(label(run.query))}</dd></div><div><dt>Nodes visited so far</dt><dd>${taken}</dd></div></dl>`;
      return;
    }
    $("#stats").innerHTML = `<div class="stack"><div class="notice ${r.found ? "ok" : "bad"}">${icon(r.found ? "circle-check" : "triangle-alert")}<div>${r.found ? `Reached <strong>${esc(r.goal_name)}</strong>` : esc(r.message)}</div></div>
      <dl class="mini-stats num"><div><dt>Algorithm</dt><dd>${esc(label(run.query))}</dd></div><div><dt>Execution time</dt><dd title="${r.timing.mean_ms} ms">${r.timing.mean_ms.toFixed(4)} ms</dd></div>
      <div><dt>Nodes visited</dt><dd>${r.nodes_visited} of ${run.graph.vertices}</dd></div><div><dt>Connections checked</dt><dd>${r.edges_explored}</dd></div>
      <div><dt>Queue operations</dt><dd>${r.operations}</dd></div>${r.found ? `<div><dt>Path length</dt><dd>${r.hops} hops, ${r.distance} m</dd></div>
      <div><dt>Total path cost</dt><dd>${r.cost.toFixed(1)} ${unit}</dd></div><div><dt>Travel time</dt><dd>${r.travel_time} s</dd></div>` : ""}</dl>
      <p class="small muted">Average of ${r.timing.trials} runs without tracing, on ${run.graph.vertices} nodes and ${run.graph.edges} connections.${r.algorithm === "astar" ? ` h(n) = ${run.heuristic_rate} \u00d7 distance${run.heuristic_admissible ? "." : " \u00d7 2, which can overestimate, so the route may not be optimal."}` : ""}</p></div>`;
  }

  function renderHistory() {
    $("#history").innerHTML = runs.length ? `<table class="data"><thead><tr><th>Algorithm</th><th class="right">Nodes</th><th class="right">Cost</th><th class="right">ms</th></tr></thead><tbody>${runs.map(({ label: l, r }) =>
      `<tr><td>${esc(l)}</td><td class="right">${r.nodes_visited}</td><td class="right">${r.found ? r.cost.toFixed(1) : "none"}</td><td class="right">${r.timing.mean_ms.toFixed(4)}</td></tr>`).join("")}</tbody></table>`
      : '<p class="small muted" style="padding:14px 16px">Run several algorithms to compare them on the same graph.</p>';
  }

  // -- maximum flow ------------------------------------------------------------------
  function drawFlow() {
    const r = run.result, step = steps[position];
    plan.clearStates();
    plan.showEffect();
    plan.setRoutes([]);
    const taken = steps.slice(0, position + 1).filter((s) => s.op === "augment");
    const final = step.op === "cut";
    const used = new Set(taken.flatMap((s) => s.edges));
    for (const id of used) plan.setState("edge", id, "flow");
    if (final) {
      for (const [id, f] of Object.entries(r.edge_flows)) if (f.flow) plan.labelEdge(Number(id), `${f.flow}/${f.capacity}`); else plan.setState("edge", Number(id), ...(layout.effect.blocked_edges.includes(Number(id)) ? ["blocked"] : []));
      for (const id of r.bottleneck_edges) plan.setState("edge", id, "cut");
      for (const id of r.bottleneck_exits) plan.setState("node", id, "cut");
    } else if (step.op === "augment") plan.setRoutes([{ path: step.path }]);
    highlight(final ? "goal" : step.op);
    $("#frontier").innerHTML = step.op === "augment" ? step.path.map((id) => `<span>${esc(name(id))}</span>`).join("") : "";
    const limits = (s) => s.limit.map(([kind, id]) => kind === "exit" ? `${name(id)} capacity` : `${name(plan.edges.get(id).source_id)} \u2013 ${name(plan.edges.get(id).target_id)}`);
    $("#step-text").textContent = step.op === "init" ? "Build the residual network: S feeds the starting locations, every exit drains into T."
      : final ? `No augmenting path is left. Maximum flow: ${r.max_flow} people per interval.`
        : `Path ${taken.length} adds ${step.bottleneck} people per interval. Total ${step.total}. Now full: ${limits(step).join(", ")}.`;
    $("#dry-run").innerHTML = `<table class="data"><thead><tr><th class="right">Path</th><th>Augmenting path</th><th class="right">Adds</th><th class="right">Total flow</th><th>Saturated</th></tr></thead><tbody>${taken.map((s, i) =>
      `<tr><td class="right">${i + 1}</td><td>${s.path.map((id) => esc(name(id))).join(" \u203a ")}</td><td class="right">${s.bottleneck}</td><td class="right">${s.total}</td><td>${limits(s).map(esc).join(", ")}</td></tr>`).join("")}</tbody></table>`;
    $("#dry-run").scrollTop = $("#dry-run").scrollHeight;
    $("#stats").innerHTML = final ? `<div class="stack"><div class="notice ${r.max_flow ? "ok" : "bad"}">${icon(r.max_flow ? "circle-check" : "triangle-alert")}<div>${esc(r.message)}</div></div>
      <dl class="mini-stats num"><div><dt>Maximum flow</dt><dd>${r.max_flow} per interval</dd></div><div><dt>Minimum cut</dt><dd>${r.cut_capacity}</dd></div>
      <div><dt>Execution time</dt><dd>${r.timing.mean_ms.toFixed(4)} ms</dd></div><div><dt>Augmenting paths</dt><dd>${r.augmentations}</dd></div>
      <div><dt>Nodes visited</dt><dd>${r.nodes_visited}</dd></div><div><dt>Arcs checked</dt><dd>${r.edges_explored}</dd></div></dl>
      <p class="small muted">Labels show flow / capacity per 5 s interval. This is a throughput, not an evacuation time.</p></div>`
      : `<dl class="mini-stats num"><div><dt>Flow so far</dt><dd>${step.total || 0}</dd></div><div><dt>Paths found</dt><dd>${taken.length}</dd></div></dl>`;
  }

  // -- events ------------------------------------------------------------------------
  $("#lab-form").addEventListener("submit", (event) => { event.preventDefault(); busy($("#run"), () => start()); });
  $("#algorithm").addEventListener("change", () => { renderSetup(); clearRun(); });
  for (const id of ["#start", "#goal", "#mode", "#heuristic", "#accessible"]) $(id).addEventListener("change", clearRun);
  $("#play").addEventListener("click", () => { if (timer) { stop(); controls(); } else play(); });
  $("#step").addEventListener("click", () => { stop(); seek(position + 1); });
  $("#reset").addEventListener("click", () => { stop(); seek(0); });
  $("#scrub").addEventListener("input", () => { stop(); seek(Number($("#scrub").value)); });
  $("#example").addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const { example } = await api("POST", "/api/algorithms/example", { scenario_id: layout.scenario.id });
    if (example) {
      $("#algorithm").value = "bfs";
      $("#mode").value = "time";
      $("#accessible").checked = false;
      renderSetup();
      $("#start").value = example.start_id;
      $("#goal").value = example.goal_id;
      await start();
      FS.toast(`BFS needs ${example.bfs.toFixed(0)} s here, Dijkstra ${example.dijkstra.toFixed(0)} s. Run both to compare.`);
      return;
    }
    FS.toast("On this building both algorithms choose equally good routes for every room and exit.");
  }));

  renderSetup();
  await FS.scenarioSelect($("#scenario"), (id) => busy(null, async () => {
    layout = await api("GET", `/api/scenarios/${id}`);
    plan.load(layout);
    renderSetup();
    const top = Math.max(...layout.floors.map((f) => f.level));
    const upper = layout.nodes.find((n) => n.type === "room" && layout.floors.find((f) => f.id === n.floor_id).level === top);
    if (upper && !isFlow()) $("#start").value = upper.id;
    clearRun();
  })).catch((error) => FS.toast(error.message, "bad"));
})();
