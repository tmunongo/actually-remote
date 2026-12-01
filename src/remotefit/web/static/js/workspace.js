"use strict";
(() => {
  const storageKey = "actually-remote:filters:v1";
  const filterNames = new Set([
    "q", "role", "seniority", "label", "source", "scope", "workplace", "salary",
    "min_salary", "currency", "days", "status", "sort", "country"
  ]);
  const currentFilters = () => {
    const workspace = document.getElementById("workspace");
    if (!workspace?.hasAttribute("data-filter-query")) return null;
    const query = new URLSearchParams(workspace.dataset.filterQuery);
    for (const name of [...query.keys()]) {
      if (!filterNames.has(name)) query.delete(name);
    }
    return query;
  };
  const storedFilters = () => {
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey));
      if (typeof stored !== "string") return null;
      const query = new URLSearchParams(stored);
      if (!query.has("workplace") || !query.has("sort")) return null;
      if ([...query.keys()].some(name => !filterNames.has(name))) return null;
      return query;
    } catch {
      return null;
    }
  };
  const rememberFilters = () => {
    const query = currentFilters();
    if (!query) return;
    try {
      localStorage.setItem(storageKey, JSON.stringify(query.toString()));
    } catch {
      // Browsing still works when browser storage is unavailable or full.
    }
  };
  document.addEventListener("DOMContentLoaded", () => {
    const current = currentFilters();
    if (!current) return;
    const explicit = new URLSearchParams(location.search);
    if (location.pathname === "/" && ![...explicit.keys()].some(name => name !== "country")) {
      const query = storedFilters() || current;
      if (explicit.has("country")) query.set("country", current.get("country") || "");
      // Replace the bare entry so Back returns to the previous page directly.
      location.replace("/?" + query.toString() + location.hash);
      return;
    }
    rememberFilters();
  });
  document.addEventListener("htmx:afterSwap", rememberFilters);
  document.addEventListener("htmx:historyRestore", rememberFilters);
  addEventListener("pageshow", event => {
    if (event.persisted) rememberFilters();
  });
})();

(() => {
  const key = "actually-remote:save-position";
  const form = document.querySelector("form[data-preserve-scroll]");
  const sections = () => document.querySelectorAll("main details[id]");
  form?.addEventListener("submit", () => {
    const open = [...sections()].filter(section => section.open).map(section => section.id);
    try {
      sessionStorage.setItem(key, JSON.stringify({path: location.pathname, y: scrollY, open}));
    } catch { /* The native form still submits when storage is unavailable. */ }
  });
  addEventListener("pageshow", event => {
    try {
      const pending = sessionStorage.getItem(key);
      if (!pending) return;
      sessionStorage.removeItem(key);
      if (!form || event.persisted || new URLSearchParams(location.search).get("saved") !== "1") return;
      const {path, y, open} = JSON.parse(pending);
      if (path !== location.pathname) return;
      for (const section of sections()) section.open = open.includes(section.id);
      window.scrollTo(0, y);
    } catch { /* Use the browser's default position if the saved state is unavailable. */ }
  });
})();

document.addEventListener("change", async event => {
  const field = event.target;
  if (!(field instanceof HTMLInputElement) || !field.dataset.markdownTarget) return;
  const file = field.files?.[0];
  if (!file) return;
  const target = document.getElementById(field.dataset.markdownTarget);
  if (file.size > 1000000) { field.setCustomValidity("Choose a Markdown file smaller than 1 MB."); field.reportValidity(); return; }
  field.setCustomValidity("");
  if (target instanceof HTMLTextAreaElement) target.value = await file.text();
});
