/* Claude assistant (REQ-AST): the page shares its project with the Claude bridge, applies the changes Claude makes
   (with a notice and Undo), and offers «Connect to Claude» for Claude Desktop and Claude Code. */
"use strict";

const ICON_CLAUDE = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z"/><path d="M19 17l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/></svg>';
const LIVE = { rev: 0, pushT: null, pending: false, applying: false, polling: false, seen: null };
const CLAUDE_STATE = {
  connected: ["Connected", "ok"], outdated: ["Connected · path out of date", "warn"], found: ["Found · not connected", ""],
  not_found: ["Not found on this computer", "muted"], unreadable: ["Configuration file not readable", "bad"],
};

/* ------------------------------------------------------------------ shared project (REQ-AST-001, 006, 007) */
async function livePushNow() {
  clearTimeout(LIVE.pushT);
  LIVE.pending = false;
  if (!S.project) return;
  try { LIVE.rev = (await api("/api/live/push", { project: S.project })).rev; } catch (_) { /* best effort */ }
}
function livePush() {
  LIVE.pending = true;
  clearTimeout(LIVE.pushT);
  LIVE.pushT = setTimeout(livePushNow, 250);
}

const _markDirty = markDirty;
markDirty = function (module) {          // eslint-disable-line no-global-assign
  _markDirty(module);
  if (!LIVE.applying) livePush();
};
const _setProject = setProject;
setProject = function (...args) {        // eslint-disable-line no-global-assign
  _setProject(...args);
  livePushNow();
};

async function livePoll() {
  if (!S.project || LIVE.polling) return;
  LIVE.polling = true;
  try {
    const r = await api("/api/live/poll", { since: LIVE.rev });
    const wasActive = claudeActive();
    LIVE.seen = r.bridge_seen_s;
    if (r.project && r.rev > LIVE.rev) {
      if (LIVE.pending) {               // the user was editing: the user wins (REQ-AST-007)
        await livePushNow();
        toast("Claude changed the project while you were editing; your edit was kept. Ask Claude to repeat its change.", false, 9000);
      } else applyClaude(r);
    }
    if (wasActive !== claudeActive()) renderStatus();
  } catch (_) { /* server busy or closed */ } finally { LIVE.polling = false; }
}

function applyClaude(r) {
  const before = S.project;
  S.project = r.project;
  LIVE.rev = r.rev;
  LIVE.applying = true;
  histNext(`Claude: ${r.summary || "change of the project"}`);     // one step of undo (REQ-GEN-047)
  try { markDirty(); } finally { LIVE.applying = false; }
  refresh();
  claudeNotice(r.summary || "Claude changed the project", before);
}

function claudeNotice(summary, before) {
  let n = $("claudeNotice");
  if (!n) {
    n = document.createElement("div");
    n.id = "claudeNotice";
    n.className = "claude-notice";
    n.setAttribute("role", "status");
    document.body.appendChild(n);
  }
  n.innerHTML = `<span class="claude-ic">${ICON_CLAUDE}</span><div class="grow"><b>Claude changed the project</b>
    <span class="mono">${esc(summary)}</span><div class="row"><button type="button" class="btn" data-claude="undo">Undo</button>
    <button type="button" class="btn ghost" data-claude="close">Dismiss</button></div></div>`;
  n.hidden = false;
  clearTimeout(claudeNotice._t);
  claudeNotice._t = setTimeout(() => { n.hidden = true; }, 30000);
  n.querySelector('[data-claude="undo"]').onclick = () => {
    S.project = before;
    histNext("undo Claude's change");
    markDirty();
    refresh();
    n.hidden = true;
    toast("Claude's change undone");
  };
  n.querySelector('[data-claude="close"]').onclick = () => { n.hidden = true; };
}

/* ------------------------------------------------------------------ status, header, start screen (REQ-AST-010, 014) */
function claudeActive() { return LIVE.seen !== null && LIVE.seen < 60; }

async function claudeRefresh() {
  try { S.claude = await api("/api/claude/status"); } catch (_) { S.claude = null; }
  if (S.info && S.project) {
    renderHeader();
    if (S.route === "home") refresh();
  }
  return S.claude;
}

function claudeButton() {
  if (!S.claude) return "";
  return S.claude.connected
    ? `<button type="button" class="btn claude-btn on" data-act="claude" title="Claude connection">${ICON_CLAUDE}Claude connected<span class="claude-dot" aria-hidden="true"></span></button>`
    : `<button type="button" class="btn claude-btn" data-act="claude">${ICON_CLAUDE}Connect to Claude</button>`;
}

function claudeStatusbar() {
  if (!S.claude || !S.claude.connected) return "";
  return `<span class="claude-sb" title="Claude can work on this project through simtool">Claude · ${claudeActive() ? "working with this project" : "connected"}</span>`;
}

function claudeCard() {
  const c = S.claude;
  if (!c) return "";
  const rows = c.targets.map((t) => {
    const [label, cls] = CLAUDE_STATE[t.state] || [t.state, ""];
    return `<li><span>${esc(t.id === "desktop" ? "Claude Desktop" : "Claude Code in VS Code")}</span><span class="st ${cls}">${esc(label)}</span></li>`;
  }).join("");
  return `<div class="card claude-card"><div class="claude-card-head"><span class="claude-mark">${ICON_CLAUDE}</span>
      <div><span class="claude-title">Claude assistant</span><span class="hint">Optional · works on this open project</span></div></div>
    <p>Ask Claude to change the model, run studies or compare variants. Every number comes from simtool's own calculations.</p>
    <ul class="claude-apps">${rows}</ul>
    <button type="button" class="btn ${c.connected ? "claude-btn on" : "claude-btn block"}" data-act="claude">${c.connected ? "Manage connection" : `${ICON_CLAUDE}Connect to Claude`}</button></div>`;
}

/* ------------------------------------------------------------------ dialog (REQ-AST-010…013, 016) */
async function claudeDialog() {
  const c = await claudeRefresh();
  if (!c) { toast("The Claude connection is not available", true); return; }
  const back = document.createElement("div");
  back.className = "modal-back";
  const canConnect = (t) => t.installed || t.state === "connected" || t.state === "outdated";
  const apps = c.targets.map((t) => {
    const [label, cls] = CLAUDE_STATE[t.state] || [t.state, ""];
    const dis = !canConnect(t) || t.state === "unreadable" || !c.bridge_ready;
    return `<div class="claude-app"><div class="row"><div class="grow"><b>${esc(t.name)}</b><span class="st ${cls}">${esc(label)}</span></div>
      <label class="row"><input type="checkbox" data-target="${esc(t.id)}" ${dis ? "disabled" : ""} ${!dis && t.state !== "not_found" ? "checked" : ""}> Connect</label></div>
      <span class="mono hint">${esc(t.file)}</span>${t.error ? `<span class="hint bad">${esc(t.error)}</span>` : ""}</div>`;
  }).join("");
  back.innerHTML = `<div class="modal claude-dlg" role="dialog" aria-modal="true" aria-labelledby="claudeDlgTitle">
    <div class="claude-dlg-head"><span class="claude-mark big">${ICON_CLAUDE}</span><div class="grow"><h2 id="claudeDlgTitle">Connect simtool to Claude</h2>
      <p>Claude will be able to read and change the open project and run simtool's calculations. Everything runs on this computer except the conversation with Claude.</p></div>
      <button type="button" class="icon-x" data-v="cancel" aria-label="Close">×</button></div>
    <div class="claude-dlg-body" id="claudeDlgBody">
      ${c.bridge_ready ? "" : `<div class="claude-warn"><b>One step first.</b> simtool runs from the source code and the Claude bridge needs the <span class="mono">mcp</span> package. Install it with <span class="mono">${esc(c.install_hint)}</span> and restart simtool.</div>`}
      <span class="eyebrow">Claude apps on this computer</span>${apps}
      <div class="claude-info"><b>What simtool will do</b><ul>
        <li>Add a «simtool» entry to the files above, keeping everything else in them.</li>
        <li>Save a backup copy of each file before changing it.</li>
        <li>Check the connection every time simtool starts and fix it after an update.</li>
        <li>Then restart Claude Desktop or VS Code once to load simtool's tools.</li></ul>
        <b>What Claude can do</b><p>Read the open project, change values (you see each change, with Undo), and run the vehicle, performance and auxiliary balance calculations. simtool must be open.</p>
        <b>What leaves this computer</b><p>Your messages to Claude and the results the tools return to it. Use it only with data your company allows to be sent to Claude.</p></div>
    </div>
    <div class="claude-dlg-foot">${c.connected ? '<button type="button" class="btn danger" data-v="disconnect">Disconnect all</button>' : ""}<span class="grow"></span>
      <button type="button" class="btn" data-v="cancel">Cancel</button><button type="button" class="btn claude-btn" data-v="connect" ${c.bridge_ready ? "" : "disabled"}>Connect</button></div></div>`;
  document.body.appendChild(back);
  const close = () => back.remove();
  back.addEventListener("keydown", (ev) => { if (ev.key === "Escape") close(); });
  back.querySelectorAll('[data-v="cancel"]').forEach((b) => b.onclick = close);
  const done = (r, verb) => {
    const files = (r.changed || []).map((x) => `<li><b>${esc(x.name)}</b><br><span class="mono hint">${esc(x.file)}</span></li>`).join("");
    $("claudeDlgBody").innerHTML = files
      ? `<p>${verb}:</p><ul class="claude-done">${files}</ul><p><b>Restart Claude Desktop or VS Code</b> so that they load the change. A backup copy of each file was saved next to it (<span class="mono">.simtool-backup</span>).</p>`
      : "<p>Nothing to change.</p>";
    back.querySelector(".claude-dlg-foot").innerHTML = '<span class="grow"></span><button type="button" class="btn claude-btn" data-v="ok">Done</button>';
    back.querySelector('[data-v="ok"]').onclick = close;
    claudeRefresh();
  };
  const connectBtn = back.querySelector('[data-v="connect"]');
  connectBtn.onclick = async () => {
    const targets = [...back.querySelectorAll("[data-target]:checked")].map((x) => x.dataset.target);
    if (!targets.length) { toast("Choose at least one Claude app", true); return; }
    try { done(await api("/api/claude/connect", { targets }), "Connected"); } catch (e) { toast(e.message, true); }
  };
  const dis = back.querySelector('[data-v="disconnect"]');
  if (dis) dis.onclick = async () => {
    try { done(await api("/api/claude/disconnect", {}), "Disconnected"); } catch (e) { toast(e.message, true); }
  };
  (connectBtn.disabled ? back.querySelector('[data-v="cancel"]') : connectBtn).focus();
}

/* ------------------------------------------------------------------ start */
document.addEventListener("click", (ev) => {
  const a = ev.target.closest('[data-act="claude"], [data-route="claude"]');
  if (!a) return;
  ev.preventDefault();
  ev.stopPropagation();
  claudeDialog();
}, true);

window.addEventListener("DOMContentLoaded", () => {
  setTimeout(async () => {
    const c = await claudeRefresh();
    if (c && c.updated_at_start && c.updated_at_start.length) {
      toast(`Claude connection updated for this simtool: ${c.updated_at_start.join(", ")}. Restart them to load it.`, false, 12000);
    }
  }, 300);
  setInterval(livePoll, 1200);
});
