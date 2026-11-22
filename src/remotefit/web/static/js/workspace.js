"use strict";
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
