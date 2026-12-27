/* planner.js - multi-exit selection with an explanation. */
"use strict";
(async () => {
  const { $, esc, icon, api, busy } = FS;
  let layout = null, answer = null, chosen = null, request = 0;
  const plan = new FloorPlan("#plan", { onNode: (n) => {
    if (!["room", "corridor", "stair"].includes(n.type)) return;
    $("#start").value = n.id;
    useGroup();
    calculate();
  } });

  function useGroup() {
    const people = layout.scenario.occupants.filter((o) => o.node_id === Number($("#start").value)).reduce((sum, o) => sum + o.count, 0);
    $("#group").value = people || 1;
  }

  async function calculate() {
    if (!layout || !$("#group").checkValidity()) return $("#group").reportValidity();
    const mine = ++request;
    return busy(null, async () => {
      const result = await api("POST", "/api/routes/recommend", { scenario_id: layout.scenario.id, start_id: Number($("#start").value),
        group_size: $("#group").value, accessible_only: $("#accessible").checked, algorithm: $("#algorithm").value });
      if (mine !== request) return;          // a newer question was asked meanwhile
      answer = result;
      chosen = answer.recommended?.exit_id ?? null;
      render();
    });
  }

  function render() {
    plan.clearStates();
    plan.showEffect();
    plan.addState("node", answer.start, "start");
    const option = answer.options.find((o) => o.exit_id === chosen);
    const best = answer.recommended;
    const routes = [];
    if (option && option !== best && option.exit_id !== best.exit_id) routes.push({ path: best.path }, { path: option.path, alt: true });
    else if (best) routes.push({ path: best.path });
    plan.setRoutes(routes);

    const names = (o) => o.path.map((id) => `<li>${esc(plan.nodes.get(id).name)}</li>`).join("");
    $("#recommendation").innerHTML = best ? `<div class="notice ok">${icon("circle-check")}<div><strong>Use ${esc(best.exit_name)}</strong>${best.assembly ? `, then go to ${esc(best.assembly)}` : ""}</div></div>
      <div class="prose small">${answer.explanation.map((l) => `<p>${esc(l)}</p>`).join("")}</div><ol class="route-steps">${names(best)}</ol>`
      : `<div class="notice bad" role="alert">${icon("triangle-alert")}<div><strong>No valid route</strong><br>${answer.explanation.map(esc).join("<br>")}</div></div>`;
    $("#options").innerHTML = answer.options.map((o) => o.reachable ? `<button type="button" class="option ${o.rank === 1 ? "best" : ""}" data-exit="${o.exit_id}" aria-pressed="${o.exit_id === chosen}">
      <span class="top">${icon("exit-sign")} ${esc(o.exit_name)}${o.rank === 1 ? ' <span class="tag ok">Recommended</span>' : ""}<span class="score num">${FS.seconds(o.score)}</span></span>
      <span class="facts num"><span>${o.travel_time} s walk</span><span>${o.distance} m</span><span>${o.exposure_penalty} s exposure penalty</span><span>${o.queue_time} s queue</span><span>narrowest point ${o.narrowest_capacity} per interval</span></span></button>`
      : `<button type="button" class="option" disabled><span class="top">${icon("ban")} ${esc(o.exit_name)}<span class="score"><span class="tag bad">${o.status}</span></span></span></button>`).join("");
  }

  $("#options").addEventListener("click", (event) => {
    const button = event.target.closest("[data-exit]");
    if (button) { chosen = Number(button.dataset.exit); render(); }
  });
  $("#start").addEventListener("change", () => { useGroup(); calculate(); });
  for (const id of ["#group", "#algorithm", "#accessible"]) $(id).addEventListener("change", calculate);
  $("#planner-form").addEventListener("submit", (event) => { event.preventDefault(); calculate(); });

  await FS.scenarioSelect($("#scenario"), (id) => busy(null, async () => {
    const previous = layout && plan.nodes.get(Number($("#start").value))?.id;
    layout = await api("GET", `/api/scenarios/${id}`);
    plan.clearStates();
    plan.setRoutes([]);
    plan.load(layout);
    $("#start").innerHTML = FS.locationOptions(layout, ["room", "corridor", "stair"]);
    if (!$("#start").options.length) throw new Error("This building has no rooms yet.");
    const fullest = [...layout.scenario.occupants].filter((o) => !layout.scenario.floor_id || plan.nodes.get(o.node_id).floor_id === layout.scenario.floor_id).sort((a, b) => b.count - a.count)[0];
    if (previous && plan.nodes.has(previous)) $("#start").value = previous; else if (fullest) $("#start").value = fullest.node_id;
    useGroup();
    await calculate();
  })).catch((error) => FS.toast(error.message, "bad"));
})();
