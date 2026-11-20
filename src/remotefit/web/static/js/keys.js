"use strict";
(() => {
  const rows = () => [...document.querySelectorAll("[data-job-row]")];
  let selected = null;
  let urlSelected = null;
  const sync = (reset = true) => {
    const id = new URL(location.href).searchParams.get("selected");
    if (reset && id !== urlSelected) selected = id;
    urlSelected = id;
    rows().forEach(row => {
      row.classList.toggle("is-keyboard-selected", row.dataset.jobRow === selected);
      const link = row.querySelector(".job-link");
      if (row.dataset.jobRow === id) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
    const input = document.getElementById("search");
    if (input && document.activeElement !== input) input.value = new URL(location.href).searchParams.get("q") || "";
    document.querySelectorAll(".filter-sheet").forEach(sheet => {
      if (!sheet.dataset.initialized) {
        sheet.open = matchMedia("(min-width: 48rem)").matches;
        sheet.dataset.initialized = "true";
      }
    });
  };
  document.addEventListener("DOMContentLoaded", sync);
  document.addEventListener("htmx:afterSettle", event => {
    sync();
    if (event.detail.target?.id === "detail-panel") document.getElementById("detail-panel")?.focus({ preventScroll: true });
  });
  document.addEventListener("htmx:historyRestore", sync);
  addEventListener("popstate", () => setTimeout(sync, 0));
  document.addEventListener("htmx:beforeRequest", event => {
    const element = event.detail.elt;
    if (element.matches(".job-link") && matchMedia("(max-width: 79.99rem)").matches) {
      event.preventDefault();
      location.assign(element.href);
    }
  });
  document.addEventListener("click", event => {
    const opener = event.target.closest("[data-shortcuts-open]");
    const dialog = document.getElementById("shortcut-help");
    if (opener && dialog) { event.preventDefault(); dialog.showModal(); }
  });
  document.addEventListener("keydown", event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest("input, textarea, select, [contenteditable=true]")) return;
    const dialog = document.getElementById("shortcut-help");
    if (dialog && dialog.open) return;
    if (event.key === "/") { event.preventDefault(); document.getElementById("search")?.focus(); return; }
    if (event.key === "?") { event.preventDefault(); if (dialog) dialog.showModal(); else location.assign("/shortcuts"); return; }
    const available = rows();
    if (!available.length) return;
    let index = available.findIndex(row => row.dataset.jobRow === selected);
    if (event.key === "j" || event.key === "k") {
      event.preventDefault();
      index = Math.max(0, Math.min(available.length - 1, index + (event.key === "j" ? 1 : -1)));
      selected = available[index].dataset.jobRow;
      available[index].querySelector(".job-link").focus();
      available[index].scrollIntoView({ block: "nearest" });
      sync(false); return;
    }
    const row = available[index < 0 ? 0 : index];
    if (event.key === "Enter" && !event.target.closest("a, button")) { event.preventDefault(); row.querySelector(".job-link").click(); }
    if (event.key === "o" && /^https?:/.test(row.dataset.applyUrl)) { event.preventDefault(); window.open(row.dataset.applyUrl, "_blank", "noopener,noreferrer"); }
    const state = { s: "saved", a: "applied", h: "hidden" }[event.key];
    const button = state && row.querySelector(`[data-state="${state}"]`);
    if (button) { event.preventDefault(); button.click(); }
  });
})();
