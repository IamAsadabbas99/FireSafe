/* users.js - change roles and access. */
"use strict";
FS.$("#users").addEventListener("change", async (event) => {
  const { name, type, checked, value } = event.target;
  const url = `/api/users/${event.target.closest("tr").dataset.id}`;
  try {
    await FS.api("PATCH", url, { [name]: type === "checkbox" ? checked : value });
    FS.toast("Saved.");
  } catch (error) {
    FS.toast(error.message, "bad");
    setTimeout(() => location.reload(), 1500);
  }
});
