/* Team chat (REQ-GEN-087): bugs, improvements and new functionality written from simtool. Each message is a text file
   in a shared folder (app/teamchat.py); this file draws the «Chat» button of the top bar, the side panel, the notice of
   new messages, the status-bar state and the page Settings → Team chat. The panel looks for new messages by itself. */

const CHAT = { data: null, open: false, filter: "all", q: "", onlyProj: false, type: null, attach: true, timer: null,
  seenAtOpen: "", notified: "", sig: "", busy: false };
const CHAT_TYPES = [["bug", "Bug"], ["improvement", "Improvement"], ["new", "New functionality"]];
const CHAT_LABEL = Object.fromEntries(CHAT_TYPES);
const CHAT_AVATAR = ["#1F6FEB", "#12866B", "#6150D6", "#D9622B", "#B54708", "#0E7490", "#9D174D", "#4D7C0F"];
const ICON_CHAT = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>';
const CHAT_IC = {
  link: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M3 7h18M3 13h18M3 17h18M7 7v6M17 7v6"/></svg>',
  x: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  refresh: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/></svg>',
  gear: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/></svg>',
  send: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12l16-8-6 16-2-7-8-1z"/></svg>',
  clock: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  warn: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/></svg>',
  folder: '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
};

/* ------------------------------------------------------------------ button, status bar, polling */
function chatButton() {
  const d = CHAT.data;
  if (d && d.state === "off") return "";
  const n = d && !CHAT.open ? d.unread : 0;
  return `<button type="button" class="btn chat-btn ${CHAT.open ? "on" : ""}" data-act="chat" title="Team chat: bugs, improvements and new functionality (Ctrl+M)" aria-label="Team chat${n ? `, ${n} new` : ""}">${ICON_CHAT}Chat${n ? `<span class="chat-badge">${n > 99 ? "99+" : n}</span>` : ""}</button>`;
}

function chatStatusbar() {
  const d = CHAT.data;
  if (!d || d.state === "off") return "";
  const st = { online: ["ok", "Chat: connected"], offline: ["warn", `Chat: folder not reachable${d.pending ? ` · ${d.pending} waiting` : ""}`],
    unset: ["idle", "Chat: no folder chosen"] }[d.state] || ["idle", "Chat"];
  return `<button type="button" class="chat-sb ${st[0]}" data-act="chat" title="${esc(d.folder || "Settings → Team chat")}"><i aria-hidden="true"></i>${esc(st[1])}</button>`;
}

function chatRefreshChrome(whole = false) {
  /* the badge and the status bar are updated in place: the header is not drawn again (an open drop-down stays open);
     only when the chat is switched on or off are the bars drawn again */
  if (whole) { if (typeof renderHeader === "function") renderHeader(); if (typeof renderStatus === "function") renderStatus(); return; }
  const btn = document.querySelector("#topbar .chat-btn");
  if (btn) btn.outerHTML = chatButton();
  const sb = document.querySelector("#statusbar .chat-sb");
  if (sb) sb.outerHTML = chatStatusbar() || "";
}

async function chatPoll() {
  if (CHAT.busy) return;
  CHAT.busy = true;
  let d;
  try { d = await api("/api/chat/poll"); } catch (_) { CHAT.busy = false; return chatSchedule(); }
  CHAT.busy = false;
  const before = CHAT.data;
  CHAT.data = d;
  if (CHAT.open) {
    chatRenderBody();
    const last = chatLastId();
    if (last && last > (d.seen || "")) { api("/api/chat/seen", { last }).catch(() => {}); d.unread = 0; }
  } else chatNotify(before, d);
  chatRefreshChrome(!before || (before.state === "off") !== (d.state === "off") || before.state !== d.state);
  chatSchedule();
}

function chatSchedule() {
  clearTimeout(CHAT.timer);
  const s = (CHAT.data && CHAT.data.interval_s) || 15;
  CHAT.timer = setTimeout(chatPoll, (CHAT.data && CHAT.data.state === "off" ? 60 : s) * 1000);
}

const chatLastId = () => { const m = ((CHAT.data && CHAT.data.messages) || []).filter((x) => !x.pending); return m.length ? m[m.length - 1].id : ""; };

function chatNotify(before, d) {
  if (!d.notify || !d.unread || d.state !== "online") return;
  const fresh = d.messages.filter((m) => !m.pending && m.id > (d.seen || "") && m.user !== d.me);
  const m = fresh[fresh.length - 1];
  if (!m || m.id <= CHAT.notified || !before) { if (m && !before) CHAT.notified = m.id; return; }
  CHAT.notified = m.id;
  document.querySelector(".chat-toast")?.remove();
  const el = document.createElement("div");
  el.className = "chat-toast";
  el.setAttribute("role", "status");
  el.innerHTML = `${chatAvatar(m)}<div><div class="ct-top">New message · Team chat ${chatTag(m.type)}</div><b>${esc(m.author)}</b>
    <div class="ct-text">${esc(m.text.length > 160 ? m.text.slice(0, 160) + "…" : m.text)}</div>
    <div class="ct-acts"><button type="button" class="btn primary" data-ct="open">Open chat</button><button type="button" class="btn" data-ct="x">Dismiss</button></div></div>`;
  el.onclick = (ev) => { const b = ev.target.closest("[data-ct]"); if (!b) return; el.remove(); if (b.dataset.ct === "open") chatOpen(); };
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 12000);
}

/* ------------------------------------------------------------------ pieces */
function chatAvatar(m) {
  let h = 0;
  for (const c of m.user || m.author) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const parts = String(m.author || m.user || "?").trim().split(/[\s.]+/).filter(Boolean);
  const ini = ((parts[0] || "?")[0] + (parts.length > 1 ? parts[1][0] : (parts[0] || "")[1] || "")).toUpperCase();
  return `<div class="chat-av" style="background:${CHAT_AVATAR[h % CHAT_AVATAR.length]}" aria-hidden="true">${esc(ini)}</div>`;
}
const chatTag = (t) => `<span class="chat-ty ${t}">${esc(CHAT_LABEL[t] || t)}</span>`;
const chatShortPage = (p) => String(p || "").split(/[›→]/).pop().trim();
function chatContext() {
  const name = S.project && S.project.project && S.project.project.name;
  if (!name) return null;
  const page = S.route && !["home", "welcome"].includes(S.route) ? pageLabel(S.route) : "Start screen";
  return { project: name, page };
}
function chatRouteOf(label) {
  if (label === "Start screen") return "home";
  for (const m of MODULES) for (const p of m.pages) if (pageLabel(p[0]) === label) return p[0];
  return null;
}
function chatDay(date) {
  const d = String(date).slice(0, 10), today = new Date(), y = new Date(Date.now() - 864e5);
  const iso = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  if (d === iso(today)) return "Today";
  if (d === iso(y)) return "Yesterday";
  const t = new Date(d + "T12:00:00");
  return isNaN(t) ? d : t.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

/* ------------------------------------------------------------------ panel */
function chatToggle() { CHAT.open ? chatClose() : chatOpen(); }

function chatOpen() {
  document.querySelector(".chat-toast")?.remove();
  CHAT.open = true;
  CHAT.seenAtOpen = (CHAT.data && CHAT.data.seen) || "";
  let el = $("chatDrawer");
  if (!el) {
    el = document.createElement("aside");
    el.id = "chatDrawer";
    el.className = "chat-drawer";
    el.setAttribute("aria-label", "Team chat");
    document.body.appendChild(el);
  }
  chatPlace();
  chatRenderAll();
  chatRefreshChrome();
  chatPoll();
  setTimeout(() => { const t = $("chatText"); if (t) t.focus(); }, 60);
}

function chatClose() {
  CHAT.open = false;
  $("chatDrawer")?.remove();
  if (CHAT.data) CHAT.data.unread = 0;
  chatRefreshChrome();
}

function chatPlace() {
  const el = $("chatDrawer");
  if (!el) return;
  const top = [$("topbar"), $("subtabs"), $("menubar")].filter((x) => x && !x.hidden && x.offsetHeight)
    .reduce((a, x) => Math.max(a, x.getBoundingClientRect().bottom), 0);
  el.style.top = `${Math.round(top)}px`;
  el.style.bottom = `${$("statusbar") ? $("statusbar").offsetHeight : 0}px`;
}
window.addEventListener("resize", chatPlace);

function chatRenderAll() {
  const el = $("chatDrawer");
  if (!el) return;
  const d = CHAT.data;
  el.innerHTML = `<div class="cd-head">
      <div class="cd-row"><span class="cd-mark">${ICON_CHAT}</span><span class="cd-title">Team chat</span><span class="grow"></span>
        <button type="button" class="cd-ic" data-cd="refresh" title="Look for new messages now">${CHAT_IC.refresh}</button>
        <button type="button" class="cd-ic" data-cd="settings" title="Settings of the team chat">${CHAT_IC.gear}</button>
        <button type="button" class="cd-ic" data-cd="close" title="Close (Esc)" aria-label="Close">${CHAT_IC.x}</button></div>
      <div class="cd-where" id="cdWhere"></div>
      <div class="cd-types" id="cdTypes" role="group" aria-label="Show"></div>
      <div class="cd-row"><input type="search" class="cd-search" id="cdSearch" placeholder="Search messages" value="${esc(CHAT.q)}" aria-label="Search messages">
        <label class="cd-only"><input type="checkbox" id="cdOnly" ${CHAT.onlyProj ? "checked" : ""}> Only this project</label></div>
    </div>
    <div id="cdBanner"></div>
    <div class="cd-list" id="cdList" aria-live="polite"></div>
    <div class="cd-comp" id="cdComp">
      <div class="cd-pick" role="radiogroup" aria-label="Type of the message">${CHAT_TYPES.map(([k, l]) =>
        `<button type="button" role="radio" class="${k} ${CHAT.type === k ? "sel" : ""}" aria-checked="${CHAT.type === k}" data-type="${k}"><i></i>${esc(l)}</button>`).join("")}</div>
      <div class="cd-box"><textarea id="chatText" rows="2" maxlength="4000" placeholder="${CHAT.type ? "Write the message…" : "Choose a type, then write…"}" aria-label="Message"></textarea>
        <div class="cd-tools"><span id="cdAttach"></span><button type="button" class="cd-send" id="cdSend" ${CHAT.type ? "" : "disabled"} title="${CHAT.type ? "Send (Enter)" : "Choose a type first"}">${CHAT_IC.send}Send</button></div></div>
      <div class="cd-hint"><span><kbd>Enter</kbd> send</span><span><kbd>Shift</kbd>+<kbd>Enter</kbd> new line</span><span class="grow"></span><span><kbd>Ctrl</kbd>+<kbd>M</kbd> open or close</span></div>
    </div>`;
  if (d) CHAT.attach = CHAT.attachTouched ? CHAT.attach : d.attach;
  chatRenderBody();
  chatRenderAttach();
  chatWire();
  chatScrollStart();
}

function chatScrollStart() {
  /* the panel opens at the foot, or at the «n new» line when there are new messages above it */
  const l = $("cdList");
  if (!l) return;
  const nl = l.querySelector(".cd-new");
  l.scrollTop = nl ? Math.max(0, nl.offsetTop - l.offsetTop - 60) : l.scrollHeight;
}

function chatRenderAttach() {
  const a = $("cdAttach"), ctx = chatContext();
  if (!a) return;
  a.innerHTML = ctx && CHAT.attach
    ? `<span class="cd-attach" title="The message says where it was written from">${CHAT_IC.link}${esc(ctx.project)} · ${esc(chatShortPage(ctx.page))}<button type="button" data-cd="noattach" aria-label="Do not attach the project and page">✕</button></span>`
    : ctx ? '<button type="button" class="sb-link" data-cd="attach">Attach the project and page</button>' : "";
}

function chatFiltered() {
  const d = CHAT.data, ctx = chatContext(), q = CHAT.q.trim().toLowerCase();
  return ((d && d.messages) || []).filter((m) => (CHAT.filter === "all" || m.type === CHAT.filter)
    && (!CHAT.onlyProj || (ctx && m.project === ctx.project))
    && (!q || `${m.author} ${m.user} ${m.text}`.toLowerCase().includes(q)));
}

function chatRenderBody() {
  const d = CHAT.data, list = $("cdList");
  if (!list) return;
  const where = $("cdWhere");
  if (where) where.innerHTML = !d ? "Looking at the folder…" : d.state === "unset" ? "No folder chosen yet"
    : `<i class="${d.state === "online" ? "ok" : "warn"}"></i><span title="${esc(d.folder)}">${esc(d.folder)}</span>${d.state === "online" ? ` · ${new Set(d.messages.map((m) => m.user)).size} people · updated ${new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : ""}`;
  const all = (d && d.messages) || [];
  const types = $("cdTypes");
  if (types) types.innerHTML = [["all", "All"], ...CHAT_TYPES].map(([k, l]) => {
    const n = k === "all" ? all.length : all.filter((m) => m.type === k).length;
    return `<button type="button" class="${CHAT.filter === k ? "sel" : ""}" data-filter="${k}" aria-pressed="${CHAT.filter === k}">${k === "all" ? "" : `<i class="${k}"></i>`}${esc(l)} <span class="n">${n}</span></button>`; }).join("");
  const banner = $("cdBanner");
  if (banner) banner.innerHTML = d && d.state === "offline"
    ? `<div class="cd-banner">${CHAT_IC.warn}<div><b>The folder is not reachable right now.</b><br>You can keep working and writing: your messages wait on this computer and are sent by themselves when the folder is back. ${all.some((m) => !m.pending) ? "Showing the last messages read." : ""}<div><button type="button" class="sb-link" data-cd="refresh">Try again</button></div></div></div>` : "";
  const comp = $("cdComp");
  const unset = !!(d && d.state === "unset");
  if (comp) comp.hidden = unset;
  if (types) types.hidden = unset;
  const sr = $("cdSearch"); if (sr) sr.parentElement.hidden = unset;
  if (d && d.state === "unset") { CHAT.sig = "unset"; list.innerHTML = chatSetupHtml(); chatWireSetup(list); return; }
  list.onclick = null;
  const sig = `${all.length}|${all.length ? all[all.length - 1].id : ""}|${d && d.pending}|${CHAT.filter}|${CHAT.q}|${CHAT.onlyProj}`;
  if (sig === CHAT.sig && list.childElementCount) return;
  CHAT.sig = sig;
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  const msgs = chatFiltered();
  if (!d) { list.innerHTML = '<p class="cd-empty">Looking at the folder…</p>'; return; }
  if (!msgs.length) {
    list.innerHTML = `<p class="cd-empty">${all.length ? "No message matches." : "No messages yet. Choose a type and write the first one: a bug you found, an improvement or a new function you need."}</p>`;
    return;
  }
  let html = "", day = "", prev = null, newDone = false;
  const ctxNow = chatContext();
  for (const m of msgs) {
    const dd = chatDay(m.date);
    if (dd !== day) { html += `<div class="cd-day">${esc(dd)}</div>`; day = dd; prev = null; }
    const isNew = !m.pending && m.id > CHAT.seenAtOpen && m.user !== d.me && CHAT.seenAtOpen;
    if (isNew && !newDone) {
      const n = msgs.filter((x) => !x.pending && x.id > CHAT.seenAtOpen && x.user !== d.me).length;
      html += `<div class="cd-new">${n} new</div>`; newDone = true; prev = null;
    }
    const mine = m.user === d.me;
    const cont = prev && prev.user === m.user && prev.type === m.type && !m.pending && !prev.pending;
    const route = m.page && ctxNow && m.project === ctxNow.project ? chatRouteOf(m.page) : null;
    html += `<div class="cd-msg k-${m.type} ${mine ? "mine" : ""} ${cont ? "cont" : ""}">${chatAvatar(m)}<div class="cd-mb">
      <div class="cd-mh"><b>${esc(m.author)}</b>${mine ? '<span class="you">YOU</span>' : ""}<span class="t" title="${esc(m.date)}${m.version ? ` · simtool ${esc(m.version)}` : ""}">${esc(String(m.date).slice(11, 16))}</span>${m.pending ? `<span class="pend">${CHAT_IC.clock}Waiting for the folder</span>` : ""}${chatTag(m.type)}</div>
      <div class="cd-mt">${esc(m.text)}</div>
      ${m.project ? `<div><${route ? `button type="button" data-goto="${esc(route)}" title="Go to this page"` : "span"} class="cd-ctx">${CHAT_IC.link}${esc(m.project)}${m.page ? ` · ${esc(chatShortPage(m.page))}` : ""}</${route ? "button" : "span"}></div>` : ""}
    </div></div>`;
    prev = m;
  }
  list.innerHTML = html;
  if (!list.dataset.drawn) chatScrollStart();
  else if (atEnd) list.scrollTop = list.scrollHeight;
  list.dataset.drawn = "1";
}

function chatSetupHtml() {
  const desk = !!(window.pywebview && window.pywebview.api && window.pywebview.api.pick_folder);
  return `<div class="cd-setup">${CHAT_IC.folder}<h3>Choose the team folder</h3>
    <p>Messages are kept as text files in a folder that everyone in the team can read and write, e.g. on the shared drive.
    The full network path (<span class="mono">\\\\server\\share\\…</span>) works on every computer, whatever letter the drive has.</p>
    <div class="path-row"><input type="text" id="cdFolder" placeholder="\\\\server\\share\\simtool\\chat" aria-label="Folder of the team chat">
    ${desk ? '<button type="button" class="btn" data-cd="browse">Browse…</button>' : ""}<button type="button" class="btn" data-cd="test">Test</button></div>
    <div id="cdTest"></div>
    <button type="button" class="btn primary" data-cd="use">Use this folder</button></div>`;
}

function chatWireSetup(root) {
  root.onclick = async (ev) => {
    const b = ev.target.closest("[data-cd]");
    if (!b) return;
    const folder = $("cdFolder").value.trim();
    if (b.dataset.cd === "browse") { const p = await window.pywebview.api.pick_folder(folder); if (p) $("cdFolder").value = p; }
    if (b.dataset.cd === "test") $("cdTest").innerHTML = chatTestHtml(await api("/api/chat/test", { folder }));
    if (b.dataset.cd === "use") {
      if (!folder) { $("cdFolder").focus(); return; }
      const t = await api("/api/chat/test", { folder });
      $("cdTest").innerHTML = chatTestHtml(t);
      if (!t.ok) return;
      await api("/api/chat/settings", { values: { folder } });
      CHAT.sig = "";
      await chatPoll();
      chatRenderAll();
    }
  };
}

function chatTestHtml(t) {
  if (!t) return "";
  if (!t.ok) return `<div class="chat-test bad">✕ ${esc(t.error)}</div>`;
  const c = t.counts || {};
  return `<div class="chat-test ok">✓ Folder reachable · can write · ${t.messages} message${t.messages === 1 ? "" : "s"}${t.messages ? ` (${c.bug || 0} bugs · ${c.improvement || 0} improvements · ${c.new || 0} new) · last one ${esc(t.last)}` : ""}</div>`;
}

function chatWire() {
  const el = $("chatDrawer");
  el.onclick = (ev) => {
    const g = ev.target.closest("[data-goto]");
    if (g) { go(g.dataset.goto); return; }
    const f = ev.target.closest("[data-filter]");
    if (f) { CHAT.filter = f.dataset.filter; CHAT.sig = ""; chatRenderBody(); return; }
    const t = ev.target.closest("[data-type]");
    if (t) {
      CHAT.type = t.dataset.type;
      el.querySelectorAll("[data-type]").forEach((x) => { x.classList.toggle("sel", x === t); x.setAttribute("aria-checked", x === t); });
      const s = $("cdSend"); s.disabled = false; s.title = "Send (Enter)";
      $("chatText").placeholder = "Write the message…";
      $("chatText").focus();
      return;
    }
    const b = ev.target.closest("[data-cd]");
    if (!b) return;
    const a = b.dataset.cd;
    if (a === "close") chatClose();
    if (a === "refresh") { CHAT.sig = ""; chatPoll(); }
    if (a === "settings") { chatClose(); go("settings.chat"); }
    if (a === "noattach" || a === "attach") { CHAT.attach = a === "attach"; CHAT.attachTouched = true; chatRenderAttach(); }
  };
  $("cdSearch").oninput = (ev) => { CHAT.q = ev.target.value; chatRenderBody(); };
  $("cdOnly").onchange = (ev) => { CHAT.onlyProj = ev.target.checked; chatRenderBody(); };
  const ta = $("chatText");
  ta.onkeydown = (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); chatSend(); }
    if (ev.key === "Escape") { ev.preventDefault(); chatClose(); }
  };
  ta.oninput = () => { ta.style.height = "auto"; ta.style.height = `${Math.min(ta.scrollHeight, 160)}px`; };
  $("cdSend").onclick = chatSend;
}

async function chatSend() {
  const ta = $("chatText"), text = ta.value.trim();
  if (!CHAT.type) { toast("Choose the type of the message first: Bug, Improvement or New functionality", "warn"); return; }
  if (!text) { ta.focus(); return; }
  const ctx = CHAT.attach ? chatContext() : null;
  $("cdSend").disabled = true;
  try {
    const r = await api("/api/chat/send", { type: CHAT.type, text, project: ctx ? ctx.project : "", page: ctx ? ctx.page : "" });
    ta.value = ""; ta.style.height = "";
    CHAT.type = null;
    if (!r.sent) toast("The folder is not reachable: the message waits on this computer and is sent by itself later", "warn");
    CHAT.sig = "";
    await chatPoll();
    chatRenderAll();
    const l = $("cdList"); if (l) l.scrollTop = l.scrollHeight;
  } catch (e) {
    toast(e.message, "error");
    $("cdSend").disabled = false;
  }
}

/* Ctrl+M opens or closes the panel, Esc closes it (REQ-GEN-087) */
document.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && !ev.shiftKey && !ev.altKey && ev.key.toLowerCase() === "m") { ev.preventDefault(); chatToggle(); return; }
  if (ev.key === "Escape" && CHAT.open && !document.querySelector(".modal-back, .modal") && $("chatDrawer") && $("chatDrawer").contains(document.activeElement)) chatClose();
}, true);
document.addEventListener("click", (ev) => { if (ev.target.closest("[data-act=chat]")) chatToggle(); });
window.addEventListener("load", () => setTimeout(chatPoll, 800));

/* ------------------------------------------------------------------ Settings → Team chat */
page("settings.chat", { title: "Team chat", async render(el) {
  const s = await api("/api/chat/settings");
  const pv = await api("/api/chat/preview", { type: "bug", text: "When the order of the cars is changed, the 3D picture of the start screen is not updated until simtool is restarted.", project: (chatContext() || {}).project || "Example project", page: "Vehicle → Layout" });
  const desk = !!(window.pywebview && window.pywebview.api && window.pywebview.api.pick_folder);
  const from = s.folder_from === "company" ? `<p class="hint">From the company brand folder (<span class="mono">${esc(s.company_source)}</span>). Write another folder here to use your own one.</p>`
    : s.company_folder ? `<p class="hint">The company folder is <span class="mono">${esc(s.company_folder)}</span>; empty this field to use it.</p>` : "";
  el.innerHTML = pageHead("Team chat", "Bugs, improvements and new functionality written from simtool, kept as text files in a shared folder. These settings are stored on this computer.") + `
    <div class="card chat-set"><div class="card-head"><span class="card-title">Team chat</span><span class="grow"></span>
      <label class="inline-check"><input type="checkbox" id="chOn" ${s.enabled ? "checked" : ""}> Chat on</label></div>
      <div class="chat-set-grid"><div class="form">
        <label><span>Shared folder for the messages</span><div class="path-row"><input type="text" id="chFolder" value="${esc(s.own_folder)}" placeholder="${esc(s.company_folder || "\\\\server\\share\\simtool\\chat")}">
          ${desk ? '<button type="button" class="btn" id="chBrowse">Browse…</button>' : ""}<button type="button" class="btn" id="chTest">Test</button></div></label>
        ${from}<div id="chTestOut"></div>
        <p class="hint">Use a folder that everyone in the team can read and write. The full network path (<span class="mono">\\\\server\\share\\…</span>) is safer than a drive letter, which can differ between computers.</p>
        <label class="field"><span>Your name in the chat</span><input type="text" id="chName" value="${esc(S.userName || "")}" placeholder="${esc(s.user)}" maxlength="80"></label>
        <p class="hint">The same name as in the project history. Empty = the Windows user (<span class="mono">${esc(s.user)}</span>).</p>
        <label class="field"><span>Look for new messages every</span><select id="chEvery">${[[10, "10 s"], [15, "15 s"], [30, "30 s"], [60, "1 min"], [300, "5 min"]].map(([v, l]) => `<option value="${v}" ${s.interval_s === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="inline-check"><input type="checkbox" id="chNotify" ${s.notify ? "checked" : ""}> Show a notice when a message arrives and the chat is closed</label>
        <label class="inline-check"><input type="checkbox" id="chAttach" ${s.attach ? "checked" : ""}> Attach the project and page I am on by default</label>
      </div><div class="form">
        <span class="label">What a message puts in the folder</span>
        <div class="chat-file"><div class="fh">${esc(pv.name)}</div><pre>${esc(pv.text)}</pre></div>
        <p class="hint">One .txt per message. The name starts with date and time so the files sort in order, then the type (BUG, IMPROVEMENT, NEW) so the folder can be filtered in the Explorer, then the Windows user and 4 random characters: two people writing in the same second never overwrite each other. Plain text, readable with Notepad and kept as a record; simtool never changes or deletes these files.</p>
        <p class="hint">For everyone at once: a <span class="mono">chat.json</span> with <span class="mono">{"folder": "…"}</span> in the <span class="mono">branding</span> folder next to simtool.exe gives the folder to every user who has not chosen another one.</p>
      </div></div></div>`;
  const save = async (values) => {
    try { await api("/api/chat/settings", { values }); CHAT.sig = ""; chatPoll(); toast("Team chat settings saved", "ok", 1800); } catch (e) { toast(e.message, "error"); }
  };
  $("chOn").onchange = (ev) => save({ enabled: ev.target.checked });
  $("chFolder").onchange = (ev) => save({ folder: ev.target.value.trim() });
  $("chEvery").onchange = (ev) => save({ interval_s: Number(ev.target.value) });
  $("chNotify").onchange = (ev) => save({ notify: ev.target.checked });
  $("chAttach").onchange = (ev) => { CHAT.attachTouched = false; save({ attach: ev.target.checked }); };
  $("chTest").onclick = async () => { $("chTestOut").innerHTML = chatTestHtml(await api("/api/chat/test", { folder: $("chFolder").value.trim() || s.company_folder })); };
  if ($("chBrowse")) $("chBrowse").onclick = async () => {
    const p = await window.pywebview.api.pick_folder($("chFolder").value.trim());
    if (p) { $("chFolder").value = p; save({ folder: p }); $("chTest").click(); }
  };
  $("chName").onchange = async (ev) => {
    try { await api("/api/settings/user", { name: ev.target.value }); S.userName = ev.target.value.trim(); chatPoll(); toast("Name saved", "ok", 1500); } catch (e) { toast(e.message, "error"); }
  };
  if (s.folder) $("chTest").click();
} });
