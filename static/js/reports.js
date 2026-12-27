/* reports.js - create, download and delete PDF reports. */
"use strict";
(async () => {
  const { $, esc, icon, api, busy } = FS;
  async function refresh() {
    const { reports } = await api("GET", "/api/reports");
    $("#list").innerHTML = reports.length ? `<table class="data"><thead><tr><th>Report</th><th>Created by</th><th>Date</th><th class="right">Size</th><th></th></tr></thead><tbody>${reports.map((r) =>
      `<tr data-id="${r.id}"><td><strong>${esc(r.title)}</strong></td><td>${esc(r.user)}</td><td>${FS.dateTime(r.created_at)}</td><td class="right">${r.size_kb} KB</td><td><div class="btn-row" style="justify-content:flex-end;flex-wrap:nowrap">
      ${r.available ? `<a class="btn compact" href="/reports/${r.id}/download">${icon("download", "sm")} Download</a>` : '<span class="tag warn">File missing</span>'}
      ${FS.canEditScenarios ? `<button class="btn compact icon danger" type="button" data-delete aria-label="Delete report" title="Delete">${icon("trash-2")}</button>` : ""}</div></td></tr>`).join("")}</tbody></table>`
      : FS.empty("file-text", "No reports yet. Choose a simulation result above.");
  }
  $("#report-form").addEventListener("submit", (event) => {
    event.preventDefault();
    busy($("#create"), async () => {
      await api("POST", "/api/reports", { result_id: Number($("#result").value) });
      FS.toast("Report created.");
      await refresh();
    });
  });
  $("#list").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-delete]");
    if (button && await FS.confirmAction({ title: "Delete this report?", text: "The PDF file is removed from the reports folder.", action: "Delete report" })) busy(button, async () => {
      await api("DELETE", `/api/reports/${button.closest("tr").dataset.id}`);
      await refresh();
    });
  });
  const { results } = await api("GET", "/api/simulations");
  $("#result").innerHTML = results.map((r) => `<option value="${r.id}">${esc(r.building)}, ${esc(r.scenario)} (${FS.dateTime(r.created_at)})</option>`).join("") || '<option value="">Run a simulation first</option>';
  $("#create").disabled = !results.length;
  await refresh();
})().catch((error) => FS.toast(error.message, "bad"));
