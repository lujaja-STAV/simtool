/* Drag files onto the window (REQ-GEN-061): a project opens; a motor or battery model goes to the library of this
   computer (and into the motor or battery whose form is open); a track data workbook on the Routes page is imported.
   While a file is over the window, a frame says what will happen. */
"use strict";

const DROP = { depth: 0, box: null };

function dropKind(name) {
  const n = String(name || "").toLowerCase();
  if (n.endsWith(".simtool")) return "project";
  if (n.endsWith(".simmot")) return "motor";
  if (n.endsWith(".simbat")) return "battery";
  if (n.endsWith(".simconv")) return "converter";
  if (n.endsWith(".xlsx")) return "track";
  if (/\.ya?ml$/.test(n)) return "project";               // earlier versions
  return null;
}

function dropVisible(sel) { const b = document.querySelector(sel); return b && b.offsetParent !== null ? b : null; }

function dropWhat(kind) {
  if (kind === "project") return { ok: true, text: "Drop to open the project" };
  if (kind === "motor") return { ok: true, text: dropVisible('[data-mot="load"]') ? "Drop to load the motor model into this motor" : "Drop to add the motor model to the library of this computer" };
  if (kind === "battery") return { ok: true, text: dropVisible('[data-bat="load"]') ? "Drop to load the battery model into this battery" : "Drop to add the battery model to the library of this computer" };
  if (kind === "converter") return { ok: true, text: dropVisible('[data-cv="load"]') ? "Drop to load the converter model into this converter" : "Drop to add the converter model to the library of this computer" };
  if (kind === "track") return S.route === "perf.lines" && S.project ? { ok: true, text: "Drop to import the track data (routes)" } : { ok: false, text: "Track data: open Performance → Routes, then drop the workbook there" };
  return { ok: false, text: "simtool opens .simtool projects, .simmot, .simbat and .simconv models and track data workbooks (.xlsx)" };
}

function dropFrame(text, ok) {
  if (!DROP.box) { DROP.box = document.createElement("div"); DROP.box.className = "drop-frame"; document.body.appendChild(DROP.box); }
  DROP.box.className = "drop-frame" + (ok ? "" : " no");
  DROP.box.innerHTML = `<div class="drop-msg"><svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/></svg><span>${esc(text)}</span></div>`;
  DROP.box.hidden = false;
}
function dropHide() { DROP.depth = 0; if (DROP.box) DROP.box.hidden = true; }

function dragName(ev) {                                     // the name is not known before the drop in every browser
  const it = ev.dataTransfer && ev.dataTransfer.items && ev.dataTransfer.items[0];
  const f = it && it.kind === "file" && it.getAsFile ? it.getAsFile() : null;
  return f ? f.name : null;
}

async function dropFile(f) {
  const kind = dropKind(f.name), what = dropWhat(kind);
  if (!what.ok) { toast(`«${f.name}»: ${what.text}`, "warn", 7000); return; }
  if (kind === "project") {
    if (!confirmDiscard()) return;
    if (f.pywebviewFullPath) {                              // the own window gives the path: saved in place afterwards
      const r = await busy("Opening…", () => api("/api/file/open", { path: f.pywebviewFullPath }));
      if (r) { setProject(r.project, r.filename, r.path); showNotes(r.notes, `Opened ${r.path}`); rememberProject(r.text); }
      return;
    }
    const text = await readFile(f, false);
    const r = await busy("Opening…", () => api("/api/open", { text }));
    if (r) { setProject(r.project, f.name, null, null); showNotes(r.notes, `Opened ${f.name}`); rememberProject(text); }
    return;
  }
  const into = kind === "motor" ? dropVisible('[data-mot="load"]') : kind === "battery" ? dropVisible('[data-bat="load"]') : kind === "converter" ? dropVisible('[data-cv="load"]') : kind === "track" ? $("trUpload") : null;
  if (into) { PICK_DROPPED = f; into.click(); return; }   // the same path as the button: same checks and messages
  const data = await readFile(f, true);
  const path = kind === "motor" ? "/api/thermal/library_import" : kind === "converter" ? "/api/convmodel/import" : "/api/battery/import";
  let r;
  try { r = await api(path, { name: f.name, data }); }
  catch (e) { modal("The model was not added", `<p>Nothing was changed. Problems found:</p><pre class="mono" style="white-space:pre-wrap;max-height:50vh;overflow:auto">${esc(e.message)}</pre>`, [["cancel", "Close", "primary"]]); return; }
  if (r.exists) {
    if (!confirm(`A model called «${r.name}» is already in the library of this computer. Replace it?`)) return;
    try { r = await api(path, { name: f.name, data, replace: true }); } catch (e) { toast(e.message, true); return; }
  }
  delete S.cache[{ motor: "mot.library", battery: "bat.library", converter: "cv.library" }[kind]];
  toast(`Model «${(r.model && r.model.name) || r.name || f.name}» added to the library of this computer. Choose it in the form of the ${kind} (Vehicle → Power architecture)`, "ok", 8000);
}

window.addEventListener("dragenter", (ev) => {
  if (!ev.dataTransfer || ![...(ev.dataTransfer.types || [])].includes("Files")) return;
  ev.preventDefault();
  DROP.depth++;
  const name = dragName(ev), w = name ? dropWhat(dropKind(name)) : { ok: true, text: "Drop the file to open it" };
  dropFrame(w.text, w.ok);
});
window.addEventListener("dragover", (ev) => { if (ev.dataTransfer && [...(ev.dataTransfer.types || [])].includes("Files")) { ev.preventDefault(); ev.dataTransfer.dropEffect = "copy"; } });
window.addEventListener("dragleave", () => { DROP.depth = Math.max(0, DROP.depth - 1); if (!DROP.depth) dropHide(); });
window.addEventListener("drop", (ev) => {
  if (!ev.dataTransfer || !ev.dataTransfer.files.length) return;
  ev.preventDefault();
  dropHide();
  if (ev.dataTransfer.files.length > 1) toast("One file at a time: only the first one is used", "warn");
  dropFile(ev.dataTransfer.files[0]);
});
