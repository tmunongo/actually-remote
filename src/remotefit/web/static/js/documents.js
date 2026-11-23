"use strict";
(() => {
  const workspace = document.querySelector("[data-application]");
  const form = document.getElementById("document-editor");
  if (!workspace || !(form instanceof HTMLFormElement)) return;
  const base = `/applications/${workspace.dataset.application}`;
  const status = document.getElementById("save-status");
  const revision = form.elements.namedItem("revision");
  const frame = document.getElementById("document-preview");
  const resume = document.getElementById("resume-markdown");
  const cover = document.getElementById("cover-editor");
  let selected = "resume", dirty = false, saving = false, conflicted = false, timer;
  function text(message) { if (status) status.textContent = message; }
  async function refreshHistory() {
    const number = revision.value;
    try {
      const response = await fetch(`${base}/history?revision=${number}`);
      if (!response.ok) return;
      const html = await response.text();
      if (number !== revision.value) return;
      document.getElementById("version-history").outerHTML = html;
    } catch { /* The existing version links remain available while offline. */ }
  }
  async function preview() {
    const number = revision.value;
    document.querySelector('[data-export="resume"]').href = `${base}/resume.pdf?revision=${number}`;
    document.querySelector('[data-export="cover"]').href = `${base}/cover.pdf?revision=${number}`;
    document.querySelector('[data-export="both"]').href = `${base}/download.zip?revision=${number}`;
    frame.src = `${base}/${selected}.pdf?revision=${number}&preview=1#toolbar=0&navpanes=0&view=FitH`;
    frame.title = `${selected === "resume" ? "Résumé" : "Cover letter"} PDF preview`;
    try {
      const response = await fetch(`${base}/page-count?revision=${number}&kind=resume`);
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (number !== revision.value) return;
      const overflow = result.pages > 1;
      const pageStatus = document.getElementById("page-status");
      pageStatus.textContent = overflow ? `${result.pages} pages · résumé exceeds the one-page target. Shorten it or explicitly export multiple pages.` : result.underfilled ? `1 page · uses only ${Math.round(result.page_fill * 100)}% of the printable page. Review the selected achievements for more relevant detail.` : "1 page · résumé fits the target.";
      pageStatus.className = overflow || result.underfilled ? "notice" : "help";
      document.querySelector('[data-export="resume"]').href = `${base}/resume.pdf?revision=${number}${overflow ? "&allow_overflow=1" : ""}`;
      document.querySelector('[data-export="resume"]').textContent = overflow ? "Export multi-page résumé" : "Résumé PDF";
      document.querySelector('[data-export="cover"]').href = `${base}/cover.pdf?revision=${number}`;
      document.querySelector('[data-export="both"]').textContent = overflow ? "Download both (multi-page résumé)" : "Download both";
      document.querySelector('[data-export="both"]').href = `${base}/download.zip?revision=${number}${overflow ? "&allow_overflow=1" : ""}`;
    } catch { document.getElementById("page-status").textContent = "Preview unavailable. Your text is saved; try again after checking document length."; }
  }
  document.querySelectorAll("[data-document-tab]").forEach(button => button.addEventListener("click", () => {
    selected = button.dataset.documentTab;
    document.querySelectorAll("[data-document-tab]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
    resume.hidden = selected !== "resume";
    document.querySelector('label[for="resume-markdown"]').hidden = selected !== "resume";
    cover.hidden = selected !== "cover";
    preview();
  }));
  cover.hidden = true;
  let generationPending = false;
  function generationBusy() {
    return generationPending || document.getElementById("generation-status").dataset.running === "true";
  }
  function syncGenerationControls() {
    const busy = generationBusy();
    document.querySelectorAll("[data-run-form]").forEach(runForm => {
      runForm.setAttribute("aria-busy", String(busy));
      runForm.querySelectorAll("button").forEach(button => { button.disabled = busy; });
    });
  }
  syncGenerationControls();
  document.addEventListener("submit", event => {
    if (!(event.target instanceof HTMLFormElement) || !event.target.matches("[data-run-form]")) return;
    if (generationBusy()) { event.preventDefault(); return; }
    if (dirty || saving || conflicted) {
      event.preventDefault(); text("Save your edits before requesting a proposal.");
      if (!conflicted) save();
      return;
    }
    // Disabled submit buttons are omitted from native form data; preserve the chosen mode.
    if (event.submitter instanceof HTMLButtonElement && event.submitter.name) {
      const mode = document.createElement("input");
      mode.type = "hidden"; mode.name = event.submitter.name; mode.value = event.submitter.value;
      event.target.append(mode);
    }
    generationPending = true;
    syncGenerationControls();
  });
  document.addEventListener("htmx:afterSwap", event => {
    if (event.detail.target.id === "generation-status") syncGenerationControls();
  });
  if (form.dataset.autosave !== "true") return;
  async function save() {
    if (saving || conflicted || !dirty) return;
    saving = true; dirty = false; text("Saving…");
    try {
      const response = await fetch(form.action, {method:"POST", body:new FormData(form), headers:{Accept:"application/json"}});
      const result = await response.json();
      if (!response.ok) {
        dirty = true;
        if (response.status === 409) conflicted = true;
        text(result.error || "Save failed. Your changes remain in this editor.");
        return;
      }
      revision.value = String(result.revision);
      window.history.replaceState(null, "", base);
      document.querySelectorAll('[data-run-form] input[name="revision"]').forEach(field => { field.value = revision.value; });
      text(`Saved · revision ${result.revision}`);
      refreshHistory();
      preview();
    } catch { dirty = true; text("Not saved. Check the connection, then use Save documents to retry."); return; }
    finally { saving = false; }
    if (dirty && !conflicted) timer = setTimeout(save, 800);
  }
  form.addEventListener("input", () => {
    dirty = true; text("Unsaved changes"); clearTimeout(timer); timer = setTimeout(save, 800);
  });
  form.addEventListener("submit", event => { event.preventDefault(); dirty = true; clearTimeout(timer); save(); });
  document.querySelectorAll("[data-export]").forEach(link => link.addEventListener("click", event => {
    if (dirty || saving || conflicted) { event.preventDefault(); text("Save your latest edits before downloading."); if (!conflicted) save(); }
  }));
  document.addEventListener("htmx:afterSwap", event => {
    if (event.detail.target.id !== "generation-status") return;
    const generation = document.getElementById("generation-status");
    const current = generation.dataset.currentRevision;
    if (Number(current) > Number(revision.value) && !dirty && !saving && !conflicted) window.location.replace(base);
    else if (Number(generation.dataset.latestRevision) > Number(document.getElementById("version-history").dataset.latestRevision)) refreshHistory();
  });
  window.addEventListener("beforeunload", event => { if (dirty || saving) { event.preventDefault(); event.returnValue = ""; } });
})();
