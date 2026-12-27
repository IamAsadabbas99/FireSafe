/* buildings.js - building list: create, edit, duplicate, delete, load demo. */
"use strict";
(async () => {
  const { $, $$, esc, icon, api, busy } = FS;
  let buildings = [];

  async function refresh() {
    ({ buildings } = await api("GET", "/api/buildings"));
    $("#list").innerHTML = buildings.length ? `<table class="data"><thead><tr><th>Building</th><th>Type</th><th class="right">Floors</th><th class="right">Rooms</th>
      <th class="right">Exits</th><th class="right">Graph</th><th class="right">Scenarios</th><th>Updated</th><th><span class="visually-hidden">Actions</span></th></tr></thead><tbody>${buildings.map((b) => `
      <tr data-id="${b.id}"><td><a href="/buildings/${b.id}/editor"><strong>${esc(b.name)}</strong></a><br><span class="small muted">${esc(b.address) || "No address"}</span></td>
      <td>${esc(b.building_type)}</td><td class="right">${b.floors}</td><td class="right">${b.rooms}</td><td class="right">${b.exits}</td>
      <td class="right">${b.nodes} V, ${b.edges} E</td><td class="right">${b.scenarios}</td><td>${FS.ago(b.updated_at)}</td>
      <td><div class="btn-row" style="flex-wrap:nowrap;justify-content:flex-end"><a class="btn compact" href="/buildings/${b.id}/editor">${FS.canEditBuildings ? "Edit plan" : "View plan"}</a>${FS.canEditBuildings ? `
        <button class="btn compact icon" data-act="edit" title="Edit details" aria-label="Edit details of ${esc(b.name)}">${icon("pencil")}</button>
        <button class="btn compact icon" data-act="copy" title="Duplicate layout" aria-label="Duplicate ${esc(b.name)}">${icon("copy")}</button>
        <button class="btn compact icon danger" data-act="delete" title="Delete" aria-label="Delete ${esc(b.name)}">${icon("trash-2")}</button>` : ""}</div></td></tr>`).join("")}</tbody></table>`
      : FS.empty("building-2", "No buildings yet. Load the demo building or create your own.");
  }

  const dialog = $("#building-dialog");
  function edit(building) {
    $("#dialog-title").textContent = building ? "Edit building" : "New building";
    $$(".new-only", dialog).forEach((e) => { e.hidden = Boolean(building); });
    FS.openForm(dialog, building || { building_type: "University", floor_count: 1, width: 60, height: 36 }, async (values) => {
      if (building) {
        await api("PUT", `/api/buildings/${building.id}`, values);
        FS.toast("Building details saved.");
        await refresh();
      } else {
        const created = await api("POST", "/api/buildings", values);
        location.href = `/buildings/${created.building.id}/editor`;
      }
    });
  }
  $("#new-building")?.addEventListener("click", () => edit(null));
  $("#load-demo")?.addEventListener("click", (event) => busy(event.currentTarget, async () => {
    const { building } = await api("POST", "/api/buildings/demo");
    FS.toast(`"${building.name}" is ready with five scenarios.`);
    await refresh();
  }));
  $("#list").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const building = buildings.find((b) => b.id === Number(button.closest("tr").dataset.id));
    if (button.dataset.act === "edit") edit(building);
    if (button.dataset.act === "copy") busy(button, async () => {
      await api("POST", `/api/buildings/${building.id}/duplicate`);
      FS.toast(`Copied "${building.name}".`);
      await refresh();
    });
    if (button.dataset.act === "delete" && await FS.confirmAction({ title: `Delete ${building.name}?`,
      text: `This removes its plan, ${building.scenarios} scenario(s) and all their simulation results. It cannot be undone.`, action: "Delete building" })) busy(button, async () => {
      await api("DELETE", `/api/buildings/${building.id}`);
      FS.toast("Building deleted.");
      await refresh();
    });
  });
  await refresh().catch((error) => FS.toast(error.message, "bad"));
})();
