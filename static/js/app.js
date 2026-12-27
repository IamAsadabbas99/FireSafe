/* app.js - helpers shared by every page: API calls, dialogs, messages, formatting. */
"use strict";

const FS = (() => {
  const ICONS = "/static/images/icons.svg";
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const canEditBuildings = document.body.dataset.canEditBuildings === "1";
  const canEditScenarios = document.body.dataset.canEditScenarios === "1";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const icon = (name, cls = "") => `<svg class="ic ${cls}" aria-hidden="true"><use href="${ICONS}#${name}"></use></svg>`;

  /** JSON request. Rejects with an Error whose message can be shown to the user. */
  async function api(method, url, data) {
    let response;
    try {
      response = await fetch(url, {
        method,
        headers: { "X-CSRFToken": csrf, ...(data !== undefined && { "Content-Type": "application/json" }) },
        body: data !== undefined ? JSON.stringify(data) : undefined,
      });
    } catch {
      throw new Error("The FireSafe server does not respond. Check that it is still running.");
    }
    if (response.status === 401) {
      location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
      throw new Error("Your session has ended.");
    }
    const payload = await response.json().catch(() => ({ ok: false, error: "The server sent an unreadable answer." }));
    if (!response.ok || !payload.ok) {
      const error = new Error(payload.error || "The request failed.");
      error.details = payload.details || [];
      throw error;
    }
    return payload;
  }

  function toast(message, type = "ok") {
    const box = document.createElement("div");
    box.className = `toast ${type}`;
    box.innerHTML = `${icon(type === "bad" ? "triangle-alert" : "circle-check")}<span>${esc(message)}</span>`;
    $("#toasts").append(box);
    setTimeout(() => box.remove(), type === "bad" ? 7000 : 3500);
  }

  /** Run an async action with a busy button; errors become a message, never a silent failure. */
  async function busy(button, action) {
    button?.classList.add("busy");
    if (button) button.disabled = true;
    try {
      return await action();
    } catch (error) {
      toast(error.message, "bad");
      if (!(error instanceof Error) || error.stack?.includes("TypeError")) console.error(error);
      return undefined;
    } finally {
      button?.classList.remove("busy");
      if (button) button.disabled = false;
    }
  }

  /** Ask before something is removed. Resolves true or false. */
  function confirmAction({ title, text, action = "Delete" }) {
    return new Promise((resolve) => {
      const dialog = document.createElement("dialog");
      dialog.className = "modal";
      dialog.innerHTML = `<div class="inner"><h2>${esc(title)}</h2><p class="muted">${esc(text)}</p>
        <footer><button class="btn" value="no">Cancel</button><button class="btn solid-danger" value="yes">${esc(action)}</button></footer></div>`;
      document.body.append(dialog);
      dialog.addEventListener("click", (event) => { if (event.target.value) dialog.close(event.target.value); });
      dialog.addEventListener("close", () => { dialog.remove(); resolve(dialog.returnValue === "yes"); });
      dialog.showModal();
    });
  }

  /** Open a <dialog> holding a form. `submit(values)` runs on save and may throw. */
  function openForm(dialog, values, submit) {
    const form = $("form", dialog);
    form.reset();
    const message = $("[data-error]", dialog);
    message.hidden = true;
    for (const [key, value] of Object.entries(values)) {
      const field = form.elements[key];
      if (!field) continue;
      if (field.type === "checkbox") field.checked = Boolean(value); else field.value = value ?? "";
    }
    form.onsubmit = async (event) => {
      event.preventDefault();
      const button = $("[type=submit]", form);
      button.disabled = true;
      try {
        const data = Object.fromEntries(new FormData(form));
        $$("input[type=checkbox]", form).forEach((box) => { data[box.name] = box.checked; });
        await submit(data);
        dialog.close();
      } catch (error) {
        message.textContent = error.message;
        message.hidden = false;
      } finally {
        button.disabled = false;
      }
    };
    dialog.showModal();
  }

  // -- formatting ----------------------------------------------------------
  const seconds = (value) => {
    if (value === null || value === undefined) return "\u2013";
    if (value < 100) return `${Math.round(value * 10) / 10} s`;
    return `${Math.floor(value / 60)} min ${Math.round(value % 60)} s`;
  };
  const clock = (value) => `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(Math.floor(value % 60)).padStart(2, "0")}`;
  const ms = (value) => (value < 0.1 ? `${(value * 1000).toFixed(1)} \u00b5s` : `${value.toFixed(value < 10 ? 3 : 1)} ms`);
  const ago = (iso) => {
    const diff = (Date.now() - new Date(iso)) / 1000;
    if (diff < 60) return "just now";
    if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
    return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  };
  const dateTime = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const status = (value) => ({
    complete: ["ok", "Complete"], incomplete: ["bad", "People left behind"],
    time_limit: ["warn", "Time limit reached"], empty: ["", "No occupants"],
  }[value] || ["", value]);
  const statusTag = (value) => { const [cls, label] = status(value); return `<span class="tag ${cls}">${label}</span>`; };
  const empty = (name, text) => `<div class="empty">${icon(name)}<p>${text}</p></div>`;

  // -- selectors used on many pages ------------------------------------------
  /** Fill a <select> with all scenarios. Order: ?scenario=, then the active one, then the first. */
  async function scenarioSelect(select, onChange) {
    const { scenarios } = await api("GET", "/api/scenarios");
    const groups = Map.groupBy ? Map.groupBy(scenarios, (s) => s.building) : scenarios.reduce(
      (map, s) => map.set(s.building, [...(map.get(s.building) || []), s]), new Map());
    select.innerHTML = [...groups].map(([building, list]) => `<optgroup label="${esc(building)}">${list.map((s) =>
      `<option value="${s.id}">${esc(s.name)}${s.is_active ? " (active)" : ""}</option>`).join("")}</optgroup>`).join("");
    if (!scenarios.length) {
      select.innerHTML = "<option value=''>No scenarios yet</option>";
      select.disabled = true;
      return null;
    }
    const wanted = Number(new URLSearchParams(location.search).get("scenario"));
    const chosen = scenarios.find((s) => s.id === wanted) || scenarios.find((s) => s.is_active) || scenarios[0];
    select.value = chosen.id;
    const change = () => {
      const url = new URL(location);
      url.searchParams.set("scenario", select.value);
      history.replaceState(null, "", url);
      return onChange(Number(select.value));
    };
    select.addEventListener("change", change);
    await onChange(chosen.id);
    return chosen;
  }

  function locationOptions(layout, types) {
    return layout.floors.map((floor) => {
      const nodes = layout.nodes.filter((n) => n.floor_id === floor.id && types.includes(n.type))
        .sort((a, b) => types.indexOf(a.type) - types.indexOf(b.type) || a.name.localeCompare(b.name, undefined, { numeric: true }));
      return nodes.length ? `<optgroup label="${esc(floor.name)}">${nodes.map((n) =>
        `<option value="${n.id}">${esc(n.name)}</option>`).join("")}</optgroup>` : "";
    }).join("");
  }

  document.addEventListener("click", (event) => {
    const close = event.target.closest("[data-close]");
    if (close) close.closest("dialog").close();
    const sidebar = $("#sidebar");
    const button = $("#menu-btn");
    if (event.target.closest("#menu-btn")) sidebar.classList.toggle("open");
    else if (!event.target.closest("#sidebar")) sidebar?.classList.remove("open");
    button?.setAttribute("aria-expanded", String(Boolean(sidebar?.classList.contains("open"))));
  });

  return { $, $$, esc, icon, api, toast, busy, confirmAction, openForm, seconds, clock, ms, ago, dateTime, status,
    statusTag, empty, scenarioSelect, locationOptions, canEditBuildings, canEditScenarios, ICONS };
})();
