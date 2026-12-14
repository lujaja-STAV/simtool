/* Diagram editor: nodes with ports, links, drag and drop, zoom and pan.
   Model: {nodes: [{id, type, name, x, y, params}], links: [{id, from: {node, port}, to: {node, port}}]} */
"use strict";

class Diagram {
  constructor(host, { types, model, compatible = [], onChange = () => {}, onSelect = () => {}, vertical = false, report = false }) {
    this.host = host;
    this.types = types;                     // type → {label, color, ports, params}
    this.model = model;
    this.compatible = new Set(compatible.map(([a, b]) => `${a}|${b}`));
    this.onChange = onChange;
    this.onSelect = onSelect;
    this.sel = null;                        // {kind: "node"|"link", id}
    this.group = new Set();                 // more components selected with it (REQ-VEH-093)
    this.vertical = vertical;               // top to bottom by car (REQ-ARCH-014): inputs on top, outputs below
    this.report = report;                   // rendering for a report (REQ-PERF-030): full texts, boxes grow, no editing
    this.view = { x: -20, y: -40, k: 1 };
    this.W = 168; this.H = 60;
    host.innerHTML = `<svg class="diagram" tabindex="0" role="application" aria-label="Power architecture editor">
      <defs><pattern id="dgrid" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#D7DBE1"/></pattern></defs>
      <rect class="bg" x="-5000" y="-5000" width="10000" height="10000" fill="url(#dgrid)"/>
      <g class="bands"></g><g class="links"></g><g class="nodes"></g><path class="ghost" d="" fill="none"/><rect class="marquee" x="0" y="0" width="0" height="0" visibility="hidden"/></svg>`;
    this.svg = host.querySelector("svg");
    this.gLinks = this.svg.querySelector(".links");
    this.gBands = this.svg.querySelector(".bands");
    this.gNodes = this.svg.querySelector(".nodes");
    this.ghost = this.svg.querySelector(".ghost");
    this.marquee = this.svg.querySelector(".marquee");
    this._events();
    this.fit();
  }

  /* ------------------------------------------------------------ geometry */
  pt(ev) {
    const r = this.svg.getBoundingClientRect();
    return { x: this.view.x + (ev.clientX - r.left) / this.view.k, y: this.view.y + (ev.clientY - r.top) / this.view.k };
  }
  applyView() {
    const r = this.svg.getBoundingClientRect();
    this.svg.setAttribute("viewBox", `${this.view.x} ${this.view.y} ${Math.max(r.width, 100) / this.view.k} ${Math.max(r.height, 100) / this.view.k}`);
  }
  /* Rotation of a node in steps of 90° (REQ-VEH-059): 0 inputs on top, 90 inputs on the right, 180 inputs below,
     270 inputs on the left (clockwise). The box and its texts stay upright; only the ports move. */
  rot(node) { const r = Number(node.rotation) || 0; return ((Math.round(r / 90) * 90) % 360 + 360) % 360; }
  isInput(p) { return p.side === "l" || p.side === "t"; }
  portPos(node, pid) {
    const t = this.types[node.type];
    const p = t.ports.find((x) => x.id === pid);
    if (this.vertical) {
      const inp = this.isInput(p);
      const same = t.ports.filter((x) => this.isInput(x) === inp);
      const i = same.indexOf(p), n = same.length, h = this.hOf(node), r = this.rot(node);
      // side of this port after the rotation: inputs start on top (t), outputs below (b)
      const side = { 0: inp ? "t" : "b", 90: inp ? "r" : "l", 180: inp ? "b" : "t", 270: inp ? "l" : "r" }[r];
      const f = (r >= 180 ? n - i : i + 1) / (n + 1);                     // order kept as a true rotation
      if (side === "t") return { x: node.x + this.W * f, y: node.y, dx: 0, dy: -1, side };
      if (side === "b") return { x: node.x + this.W * f, y: node.y + h, dx: 0, dy: 1, side };
      if (side === "l") return { x: node.x, y: node.y + h * f, dx: -1, dy: 0, side };
      return { x: node.x + this.W, y: node.y + h * f, dx: 1, dy: 0, side };
    }
    const same = t.ports.filter((x) => x.side === p.side);
    const i = same.indexOf(p), n = same.length;
    const { W, H } = this;
    switch (p.side) {
      case "l": return { x: node.x, y: node.y + H * (i + 1) / (n + 1), dx: -1, dy: 0 };
      case "r": return { x: node.x + W, y: node.y + H * (i + 1) / (n + 1), dx: 1, dy: 0 };
      case "t": return { x: node.x + W * (i + 1) / (n + 1), y: node.y, dx: 0, dy: -1 };
      default: return { x: node.x + W * (i + 1) / (n + 1), y: node.y + H, dx: 0, dy: 1 };
    }
  }
  curve(a, b) {
    if (this.vertical) return this.ortho(a, b);
    const d = Math.max(40, Math.hypot(b.x - a.x, b.y - a.y) / 2.5);
    return `M${a.x},${a.y} C${a.x + a.dx * d},${a.y + a.dy * d} ${b.x + (b.dx ?? 0) * d},${b.y + (b.dy ?? 0) * d} ${b.x},${b.y}`;
  }
  /* Orthogonal path between two ports: out of each port vertically, one horizontal run in between. */
  /* Height of the horizontal run of an orthogonal link. */
  orthoMid(a, b) {
    const s = 18;
    if (a.dx || b.dx) return (a.y + b.y) / 2;
    const ady = a.dy ?? 1, bdy = b.dy ?? 0;
    const a1 = { x: a.x, y: a.y + ady * s }, b1 = bdy ? { x: b.x, y: b.y + bdy * s } : { x: b.x, y: b.y };
    if (ady > 0 && bdy < 0) return b1.y > a1.y ? (a1.y + b1.y) / 2 : Math.max(a1.y, b1.y);
    if (ady < 0 && bdy > 0) return b1.y < a1.y ? (a1.y + b1.y) / 2 : Math.min(a1.y, b1.y);
    return ady > 0 ? Math.max(a1.y, b1.y) : Math.min(a1.y, b1.y);
  }
  ortho(a, b) {
    const s = 18;
    const adx = a.dx ?? 0, bdx = b.dx ?? 0;
    if (adx || bdx) return this.orthoH(a, b);          // a rotated port leaves sideways (REQ-VEH-059)
    const ady = a.dy ?? 1, bdy = b.dy ?? 0;
    const a1 = { x: a.x, y: a.y + ady * s }, b1 = bdy ? { x: b.x, y: b.y + bdy * s } : { x: b.x, y: b.y };
    let my;
    if (ady > 0 && bdy < 0) my = b1.y > a1.y ? (a1.y + b1.y) / 2 : Math.max(a1.y, b1.y);
    else if (ady < 0 && bdy > 0) my = b1.y < a1.y ? (a1.y + b1.y) / 2 : Math.min(a1.y, b1.y);
    else if (ady > 0) my = Math.max(a1.y, b1.y);
    else my = Math.min(a1.y, b1.y);
    if (!bdy) return `M${a.x},${a.y} V${my} H${b.x} V${b.y}`;
    return `M${a.x},${a.y} V${my} H${b.x} V${b.y}`;
  }
  /* Orthogonal path when one end (or both) leaves a box sideways: out of each port in its own direction, then one
     horizontal or vertical run, so that only horizontal and vertical lines are drawn. */
  orthoH(a, b) {
    const s = 18;
    const a1 = { x: a.x + (a.dx ?? 0) * s, y: a.y + (a.dy ?? 0) * s };
    const hasB = b.dx !== undefined || b.dy !== undefined;
    const b1 = hasB ? { x: b.x + (b.dx ?? 0) * s, y: b.y + (b.dy ?? 0) * s } : { x: b.x, y: b.y };
    const aH = !!(a.dx), bH = hasB && !!(b.dx);
    let mid;
    if (aH && (bH || !hasB)) {                        // both sideways: across at a middle x
      const mx = (a.dx > 0 && b1.x > a1.x) || (a.dx < 0 && b1.x < a1.x) ? (a1.x + b1.x) / 2 : a1.x;
      mid = `H${mx} V${b1.y} H${b1.x}`;
    } else if (aH) mid = `H${b1.x} V${b1.y}`;           // sideways, then down or up into b
    else mid = `V${b1.y} H${b1.x}`;                     // up or down, then sideways into b
    return `M${a.x},${a.y} L${a1.x},${a1.y} ${mid} L${b.x},${b.y}`;
  }
  fit() {
    const ns = this.model.nodes;
    const r = this.svg.getBoundingClientRect();
    if (!ns.length || !r.width) { this.applyView(); this.render(); return; }
    const x0 = Math.min(...ns.map((n) => n.x)) - 40, y0 = Math.min(...ns.map((n) => n.y)) - 40;
    const x1 = Math.max(...ns.map((n) => n.x + this.W)) + 40, y1 = Math.max(...ns.map((n) => n.y + this.hOf(n))) + 40;
    const kFit = Math.min(1.25, r.width / (x1 - x0), r.height / (y1 - y0));
    const k = Math.max(0.7, kFit);                 // readable even if it does not all fit: pan by dragging
    const cx = kFit >= 0.7 ? x0 - (r.width / k - (x1 - x0)) / 2 : x0;
    const cy = kFit >= 0.7 ? y0 - (r.height / k - (y1 - y0)) / 2 : y0;
    this.view = { k, x: cx, y: cy };
    this.applyView();
    this.render();
  }
  zoom(f, cx, cy) {
    const r = this.svg.getBoundingClientRect();
    const px = cx ?? r.left + r.width / 2, py = cy ?? r.top + r.height / 2;
    const before = this.pt({ clientX: px, clientY: py });
    this.view.k = Math.min(3, Math.max(0.25, this.view.k * f));
    this.view.x = before.x - (px - r.left) / this.view.k;
    this.view.y = before.y - (py - r.top) / this.view.k;
    this.applyView();
  }

  /* ------------------------------------------------------------ model */
  node(id) { return this.model.nodes.find((n) => n.id === id); }
  newId(prefix) {
    let i = this.model.nodes.length + this.model.links.length + 1;
    const used = new Set([...this.model.nodes.map((n) => n.id), ...this.model.links.map((l) => l.id)]);
    while (used.has(prefix + i)) i++;
    return prefix + i;
  }
  addNode(type, x, y) {
    const t = this.types[type];
    if (!t) return null;
    const count = this.model.nodes.filter((n) => n.type === type).length + 1;
    const n = { id: this.newId("n"), type, name: `${t.label} ${count}`, x: Math.round(x / 20) * 20, y: Math.round(y / 20) * 20,
      tags: [], params: Object.fromEntries((t.params || []).map((p) => [p.key, JSON.parse(JSON.stringify(p.default))])) };
    if (this.vertical && t.rotation) n.rotation = t.rotation;          // sources under the DC link feed it upwards
    this.model.nodes.push(n);
    this.assignCar(n);                                                 // REQ-VEH-078: dropped on a car → that car
    this.select({ kind: "node", id: n.id });
    this.label(`add ${n.name}`);
    this.changed();
    return n;
  }
  /* Car column under the centre of a component (REQ-VEH-078), or null outside the car columns. */
  colAt(n) {
    if (!this.vertical) return null;
    const cx = n.x + this.W / 2;
    return (this.model.cars || []).find((c) => cx >= c.x0 && cx < c.x1) || null;
  }
  /* A component dropped or moved into a car column takes that car (REQ-VEH-078). */
  assignCar(n, quiet = false) {
    const col = this.colAt(n);
    if (!col || this.report) return false;
    const t = this.types[n.type] || { params: [] };
    const carName = col.car ? col.name || "Car " + col.car : "No car";
    const p = (t.params || []).find((q) => q.kind === "car");
    if (p) {
      const now = Number((n.params || {})[p.key]) || 0, want = col.car || 0;
      if (now === want) return false;
      (n.params || (n.params = {}))[p.key] = want || "";
      if (!quiet) toast(want ? `${n.name} assigned to ${carName}` : `${n.name} left without a car`, "info", 2500);
      return carName;
    }
    const ref = (t.params || []).find((q) => q.kind === "axle" || q.kind === "bogie");
    if (ref && col.car) {
      const v = String((n.params || {})[ref.key] || ""), c = Number(v.split(".")[0]) || 0;
      if (c && c !== col.car) toast(`${n.name} takes its car from its ${ref.kind} (${v}): change the ${ref.kind} in its form to move it to ${carName}`, "warn", 6000);
    }
    return false;
  }
  /* Resize a car column (REQ-VEH-077): the cars on its right move with their components. */
  resizeCar(d, x) {
    const cols = this.model.cars, c = cols[d.i];
    const min = d.x0 + this.W + 24;
    const delta = Math.round((Math.max(min, x) - d.x1) / 4) * 4;
    c.x1 = d.x1 + delta;
    cols.forEach((o, k) => { if (k !== d.i && d.cols[k][0] >= d.x1 - 1) { o.x0 = d.cols[k][0] + delta; o.x1 = d.cols[k][1] + delta; } });
    for (const [n, nx] of d.nodes) n.x = nx + delta;
    d.moved = d.moved || delta !== 0;
    this.render();
  }
  addAtCenter(type) {
    const r = this.svg.getBoundingClientRect();
    const c = this.pt({ clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 });
    const off = (this.model.nodes.length % 5) * 20;
    this.addNode(type, c.x - this.W / 2 + off, c.y - this.H / 2 + off);
  }
  kindOf(end) { const n = this.node(end.node); return this.types[n.type].ports.find((p) => p.id === end.port).kind; }
  canLink(a, b) {
    if (a.node === b.node) return "A component cannot be connected to itself";
    const ka = this.kindOf(a), kb = this.kindOf(b);
    if (ka !== kb && !this.compatible.has(`${ka}|${kb}`) && !this.compatible.has(`${kb}|${ka}`)) return `Incompatible ports: ${ka} and ${kb}`;
    const dup = this.model.links.some((l) => (l.from.node === a.node && l.from.port === a.port && l.to.node === b.node && l.to.port === b.port) ||
      (l.to.node === a.node && l.to.port === a.port && l.from.node === b.node && l.from.port === b.port));
    return dup ? "They are already connected" : null;
  }
  deleteSelection() {
    if (!this.sel) return;
    const ids = this.sel.kind === "node" ? this.picked() : new Set();
    this.label(ids.size > 1 ? `delete ${ids.size} components` : this.sel.kind === "node" ? `delete ${(this.node(this.sel.id) || {}).name || "component"}` : "delete a link");
    if (this.sel.kind === "node") {
      const touched = new Set([...ids].map((id) => this.colIndex(this.node(id))));
      this.model.nodes = this.model.nodes.filter((n) => !ids.has(n.id));
      this.model.links = this.model.links.filter((l) => !ids.has(l.from.node) && !ids.has(l.to.node));
      this.fitCars(touched);
    } else {
      this.model.links = this.model.links.filter((l) => l.id !== this.sel.id);
    }
    this.select(null);
    this.changed();
  }
  /* Rotate the selected component 90° clockwise (REQ-VEH-059): «Rotate 90°» in its form, or the key R. */
  rotateSelection(step = 90) {
    if (!this.vertical || !this.sel || this.sel.kind !== "node") return;
    const ns = [...this.picked()].map((id) => this.node(id)).filter(Boolean);
    if (!ns.length) return;
    for (const n of ns) {
      const r = (this.rot(n) + step + 360) % 360;
      if (r) n.rotation = r; else delete n.rotation;
    }
    this.label(ns.length > 1 ? `rotate ${ns.length} components` : `rotate ${ns[0].name}`);
    this.changed();
  }
  select(sel) { this.sel = sel; this.group = new Set(); this.render(); this.onSelect(sel); }
  /* Several components selected (REQ-VEH-093): Ctrl or Shift + click adds or removes one, Shift + drag on the
     background draws a box, Ctrl+A takes them all; they move, rotate and are deleted together. */
  picked() {
    const s = new Set(this.group);
    if (this.sel && this.sel.kind === "node") s.add(this.sel.id);
    return s;
  }
  isPicked(id) { return this.group.has(id) || !!(this.sel && this.sel.kind === "node" && this.sel.id === id); }
  selectMany(ids) {
    ids = [...new Set(ids)].filter((id) => this.node(id));
    this.group = new Set(ids);
    this.sel = ids.length ? { kind: "node", id: ids[ids.length - 1] } : null;
    this.render();
    this.onSelect(this.sel);
  }
  togglePick(id) {
    const s = this.picked();
    if (s.has(id)) s.delete(id); else s.add(id);
    const ids = [...s];
    if (s.has(id)) { ids.splice(ids.indexOf(id), 1); ids.push(id); }       // the one clicked is the main one
    this.selectMany(ids);
  }
  changed() { this.fitCars(); this.render(); this.onChange(); }

  /* ------------------------------------------------------------ car boxes follow their components (REQ-VEH-094) */
  /* Car of a component from its own data: its car, or the car of its axle or bogie; null when its data say nothing
     (it then belongs to the column where it is drawn). */
  carOf(n) {
    const t = this.types[n.type] || { params: [] }, p = n.params || {};
    const c = (t.params || []).find((q) => q.kind === "car");
    if (c) return Number(p[c.key]) || null;
    const ref = (t.params || []).find((q) => q.kind === "axle" || q.kind === "bogie");
    return ref ? Number(String(p[ref.key] || "").split(".")[0]) || null : null;
  }
  /* Column a component is drawn in (-1: none). */
  colIndex(n) { const c = n && this.colAt(n); return c ? this.model.cars.indexOf(c) : -1; }
  /* Column a component belongs to: that of its car, else where it is drawn. */
  colOwn(n) {
    const cols = this.model.cars || [], c = this.carOf(n);
    const k = c ? cols.findIndex((o) => o.car === c) : -1;
    return k >= 0 ? k : this.colIndex(n);
  }
  /* A component whose car changed goes into the column of that car (first free place at its height); a column that
     gained or lost components (``touched``, or found here) is fitted to them, and a column whose components stick out
     grows; the columns on its right move with their components. The other columns keep their width. */
  fitCars(touched = new Set()) {
    const cols = this.vertical && !this.report ? this.model.cars || [] : [];
    if (!cols.length) return;
    const PAD = 28, GAP = 28, STEP = this.W + 28;
    touched = new Set([...touched].filter((k) => k >= 0));
    const members = cols.map(() => []);
    const moving = [];
    for (const n of this.model.nodes) {
      const k = this.colOwn(n), at = this.colIndex(n);
      if (k < 0) continue;
      members[k].push(n);
      if (at !== k) { moving.push(n); touched.add(k); if (at >= 0) touched.add(at); }
    }
    for (const n of moving) {                      // into the column of its new car
      const k = this.colOwn(n), c = cols[k];
      const others = members[k].filter((m) => m !== n && !moving.includes(m) || m._placed);
      const clash = (x) => others.some((m) => Math.abs(m.x - x) < this.W + 8 && Math.abs(m.y - n.y) < Math.max(this.hOf(m), this.hOf(n)) + 8);
      let x = c.x0 + PAD;
      for (let i = 0; i < 60 && clash(x); i++) x += STEP;
      n.x = Math.round(x);
      n._placed = true;
    }
    moving.forEach((n) => delete n._placed);
    let cursor = cols[0].x0;
    cols.forEach((c, k) => {
      const ms = members[k];
      const r0 = ms.length ? Math.min(...ms.map((m) => m.x)) - PAD : c.x0;
      const r1 = ms.length ? Math.max(...ms.map((m) => m.x + this.W)) + PAD : c.x0 + this.W + 2 * PAD;
      const tight = touched.has(k) || r0 < c.x0 - 0.5 || r1 > c.x1 + 0.5;
      const from = tight ? r0 : c.x0, width = tight ? r1 - r0 : c.x1 - c.x0;
      const dx = Math.round(cursor - from);
      if (dx) for (const m of ms) m.x += dx;
      c.x0 = cursor;
      c.x1 = cursor + width;
      cursor = c.x1 + GAP;
    });
  }
  /* What the next change is, for «Undo» and «Redo» (REQ-GEN-047). */
  label(text) { if (typeof histNext === "function") histNext(text); }

  /* ------------------------------------------------------------ drawing */
  render() {
    const linked = new Set();
    this.gLinks.innerHTML = this.model.links.map((l) => {
      const a = this.node(l.from.node), b = this.node(l.to.node);
      if (!a || !b) return "";
      linked.add(`${a.id}.${l.from.port}`); linked.add(`${b.id}.${l.to.port}`);
      const d = this.curve(this.portPos(a, l.from.port), this.portPos(b, l.to.port));
      const sel = this.sel && this.sel.kind === "link" && this.sel.id === l.id;
      let lab = "";
      if (l.cable) {                         // power cable (REQ-VEH-028): short label on the line
        const pa = this.portPos(a, l.from.port), pb = this.portPos(b, l.to.port);
        const t = typeof cableLabel === "function" ? cableLabel(l.cable) : String(l.cable.name || "cable");
        const vertical = Math.abs(pb.x - pa.x) < 30;
        const x = vertical ? pa.x + 8 : (pa.x + pb.x) / 2, y = vertical ? (pa.y + pb.y) / 2 + 4 : this.orthoMid(pa, pb) - 5;
        const tw = t.length * 5.1 + 8;
        lab = `<g class="cable-l"><rect x="${vertical ? x - 2 : x - tw / 2}" y="${y - 11}" width="${tw}" height="15" rx="4"/>
          <text x="${vertical ? x + 2 : x}" y="${y}" text-anchor="${vertical ? "start" : "middle"}">${esc(t)}</text></g>`;
      }
      return `<g class="link${sel ? " sel" : ""}${l.cable ? " cable" : ""}" data-link="${esc(l.id)}"><path class="hit" d="${d}"/><path class="wire k-${esc(this.kindOf(l.from))}" d="${d}"/>${lab}</g>`;
    }).join("");
    const { W, H } = this;
    const cars = this.vertical ? (this.model.cars || []) : [];
    if (cars.length && this.model.nodes.length) {
      const y0 = Math.min(...this.model.nodes.map((n) => n.y)) - 44, y1 = Math.max(...this.model.nodes.map((n) => n.y + this.hOf(n))) + 24;
      this.gBands.innerHTML = cars.map((c, i) => `<rect class="band${i % 2 ? " odd" : ""}${c.car ? "" : " nocar"}" x="${c.x0}" y="${y0}" width="${c.x1 - c.x0}" height="${y1 - y0}" rx="22"/>
        <text class="band-t${c.car ? "" : " nocar"}" x="${c.x0 + 18}" y="${y0 + 26}">${esc(c.car ? c.name || "Car " + c.car : "No car — set the car of these components")}</text>
        ${this.report ? "" : `<g class="car-grip" data-car-col="${i}"><title>Drag to make ${esc(c.car ? c.name || "Car " + c.car : "this column")} wider or narrower</title>
          <rect class="hit" x="${c.x1 - 9}" y="${y0}" width="18" height="${y1 - y0}"/><rect class="knob" x="${c.x1 - 3}" y="${(y0 + y1) / 2 - 22}" width="6" height="44" rx="3"/></g>`}`).join("")
        + this.bogieBoxes();
    } else this.gBands.innerHTML = this.vertical ? this.bogieBoxes() : "";
    this.gNodes.innerHTML = this.model.nodes.map((n) => {
      const t = this.types[n.type] || { label: n.type, color: "#6B7280", ports: [], params: [] };
      const sel = !this.report && this.isPicked(n.id);
      const tx2 = this.texts(n), nh = this.hOf(n);
      const ports = t.ports.map((p) => {
        const pp = this.portPos(n, p.id);
        const free = !this.report && !p.optional && !linked.has(`${n.id}.${p.id}`);   // REQ-VEH-074: optional outputs never warn
        const io = this.vertical ? this.ioLabel(pp, this.isInput(p)) : "";
        return `${io}<circle class="port k-${p.kind}${free ? " free" : ""}" cx="${pp.x}" cy="${pp.y}" r="6" data-node="${esc(n.id)}" data-port="${esc(p.id)}"><title>${esc(p.id)} · ${esc(p.kind)} · ${this.isInput(p) ? "input" : "output"}${p.title ? " — " + esc(p.title) : ""}</title></circle>`;
      }).join("");
      const ic = typeof archIcon === "function" ? archIcon(n.type, t.color, 24, n) : "";
      const tx = ic ? 50 : 16;
      return `<g class="node${sel ? " sel" : ""}" data-node="${esc(n.id)}">
        <rect class="body" x="${n.x}" y="${n.y}" width="${W}" height="${nh}" rx="14"/>
        ${ic ? `<rect x="${n.x + 8}" y="${n.y + 12}" width="36" height="36" rx="11" fill="${t.color}" opacity="0.12"/><g transform="translate(${n.x + 14},${n.y + 18})">${ic}</g>`
          : `<rect x="${n.x}" y="${n.y}" width="6" height="${nh}" rx="3" fill="${t.color}"/>`}
        <text class="t1" x="${n.x + tx}" y="${n.y + 26}">${tx2.t1.map((s, i) => `<tspan x="${n.x + tx}" dy="${i ? 16 : 0}">${esc(s)}</tspan>`).join("")}</text>
        <text class="t2" x="${n.x + tx}" y="${n.y + 44 + (tx2.t1.length - 1) * 16}">${tx2.t2.map((s, i) => `<tspan x="${n.x + tx}" dy="${i ? 14 : 0}">${esc(s)}</tspan>`).join("")}</text>
        ${n.same ? `<g class="samemark"><title>${esc("Identical components: group " + n.same + " — the data are edited once for all of them")}</title><rect x="${n.x + W - 40}" y="${n.y + 4}" width="20" height="13" rx="6"/><text x="${n.x + W - 30}" y="${n.y + 14}" text-anchor="middle">=</text></g>` : ""}
        ${n.type === "traction_battery" && batMulti(n) ? `<g class="batmark"><title>${esc("Batteries in parallel × in series: " + batArr(n))}</title><rect x="${n.x + W - 58}" y="${n.y + nh - 20}" width="48" height="14" rx="7"/><text x="${n.x + W - 34}" y="${n.y + nh - 10}" text-anchor="middle">${esc(batArr(n))}</text></g>` : ""}
        ${(n.tags || []).length ? `<g class="tagmark"><title>${esc("Schematic device tags: " + n.tags.join(", "))}</title><circle cx="${n.x + W - 10}" cy="${n.y + 10}" r="5"/></g>` : ""}
        ${ports}</g>`;
    }).join("");
  }
  /* «IN» / «OUT» next to a port (REQ-VEH-060), always shown, outside the box beside the link so it covers neither. */
  ioLabel(pp, input) {
    const t = input ? "IN" : "OUT";
    const at = { t: [pp.x + 6, pp.y - 6, "start"], b: [pp.x + 6, pp.y + 14, "start"],
                 l: [pp.x - 6, pp.y - 7, "end"], r: [pp.x + 6, pp.y - 7, "start"] }[pp.side || (pp.dy < 0 ? "t" : "b")];
    return `<text class="port-io ${input ? "in" : "out"}" x="${at[0]}" y="${at[1]}" text-anchor="${at[2]}">${t}</text>`;
  }
  clip(s, n) { s = String(s ?? ""); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  /* Report rendering: texts are wrapped (never cut) and the box grows to hold them. */
  wrap(s, n) {
    const out = [];
    let line = "";
    for (const w of String(s ?? "").split(/\s+/).filter(Boolean)) {
      if (line && (line + " " + w).length > n) { out.push(line); line = w; } else line = line ? line + " " + w : w;
      while (line.length > n) { out.push(line.slice(0, n)); line = line.slice(n); }
    }
    if (line || !out.length) out.push(line);
    return out;
  }
  texts(n) {
    const t = this.types[n.type] || { label: n.type, params: [] };
    const main = (t.params || [])[0];
    let sub = "";
    if (main) {
      const v = n.params && n.params[main.key] !== undefined ? n.params[main.key] : main.default;
      const opt = main.kind === "choice" ? (main.options || []).find(([k]) => k === v) : null;
      sub = opt ? opt[1] : `${v} ${main.unit}`;
    }
    if (n.type === "diesel_engine") {         // REQ-VEH-055: highest notch and its power
      const rows = Array.isArray((n.params || {}).notches) ? n.params.notches : (main && main.default) || [];
      const top = rows.reduce((a, r) => (Array.isArray(r) && Number(r[0]) > Number(a[0]) ? r : a), [0, 0, 0]);
      sub = `${top[0]} notches · ${top[2]} kW`;
    }
    if (n.type === "traction_battery") {      // REQ-VEH-049: the arrangement is seen without opening the form
      const m = (n.params || {}).model;
      sub = `${batArr(n)} · ${m ? m.name : "no model"}`;
    }
    const ic = typeof archIcon === "function" && archIcon(n.type, "#000");
    const t2 = `${t.label}${sub ? " · " + sub : ""}`;
    if (!this.report) return { t1: [this.clip(n.name, ic ? 17 : 22)], t2: [this.clip(t2, ic ? 22 : 30)] };
    return { t1: this.wrap(n.name, ic ? 17 : 22), t2: this.wrap(t2, ic ? 22 : 30) };
  }
  /* Report: a box that grew pushes down the boxes below it in the same column, so links keep their room. */
  spread() {
    const ns = [...this.model.nodes].sort((a, b) => a.y - b.y);
    const shift = new Map();
    for (const n of ns) {
      let s = 0;
      for (const m of ns) {
        if (m === n || m.y >= n.y || Math.abs(m.x - n.x) >= this.W) continue;
        s = Math.max(s, (shift.get(m) || 0) + this.hOf(m) - this.H);
      }
      shift.set(n, s);
    }
    for (const n of ns) n.y += shift.get(n);
  }
  /* Bogies (REQ-VEH-039): one box around the wheelsets of each bogie («car.bogie.axle»), the gearboxes and motors
     chained to them and the friction brakes of the bogie; it follows the components, and its name can be changed
     (double-click on the name; stored in architecture.bogie_names). */
  bogies() {
    const nodes = new Map(this.model.nodes.map((n) => [n.id, n])), adj = new Map();
    for (const l of this.model.links || []) {
      if (!nodes.has(l.from.node) || !nodes.has(l.to.node)) continue;
      (adj.get(l.from.node) || adj.set(l.from.node, []).get(l.from.node)).push(l.to.node);
      (adj.get(l.to.node) || adj.set(l.to.node, []).get(l.to.node)).push(l.from.node);
    }
    const out = new Map(), add = (k, n) => (out.get(k) || out.set(k, new Set()).get(k)).add(n);
    for (const n of this.model.nodes) {
      const p = n.params || {};
      if (n.type === "wheelset" && /^\d+\.\d+\.\d+$/.test(String(p.axle || "").trim())) {
        const k = String(p.axle).trim().split(".").slice(0, 2).join(".");
        const seen = new Set([n.id]), stack = [n.id];
        while (stack.length) for (const m of adj.get(stack.pop()) || []) {
          const t = nodes.get(m).type;
          if (!seen.has(m) && (t === "gearbox" || t === "traction_motor" || t === "wheelset")) {
            if (t === "wheelset" && String((nodes.get(m).params || {}).axle || "").split(".").slice(0, 2).join(".") !== k) continue;
            seen.add(m); if (t !== "traction_motor") stack.push(m);
          }
        }
        seen.forEach((m) => add(k, nodes.get(m)));
      }
      if (n.type === "friction_brake" && /^\d+\.\d+$/.test(String(p.bogie || "").trim())) add(String(p.bogie).trim(), n);
    }
    return out;
  }
  bogieBoxes() {
    const names = this.model.bogie_names || {};
    return [...this.bogies()].map(([k, set]) => {
      const ns = [...set];
      const x0 = Math.min(...ns.map((n) => n.x)) - 12, x1 = Math.max(...ns.map((n) => n.x + this.W)) + 12;
      const y0 = Math.min(...ns.map((n) => n.y)) - 26, y1 = Math.max(...ns.map((n) => n.y + this.hOf(n))) + 12;
      return `<g class="bogie" data-bogie="${esc(k)}"><rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" rx="14"/>
        <text x="${x0 + 12}" y="${y0 + 16}">${esc(names[k] || "Bogie " + k)}<title>Double-click to rename</title></text></g>`;
    }).join("");
  }

  hOf(n) {
    if (!this.report) return this.H;
    const { t1, t2 } = this.texts(n);
    return this.H + (t1.length - 1) * 16 + (t2.length - 1) * 14;
  }

  /* ------------------------------------------------------------ events */
  _events() {
    const svg = this.svg;
    let drag = null;
    svg.addEventListener("dblclick", (ev) => {          // rename a bogie box (REQ-VEH-039)
      const b = ev.target.closest(".bogie");
      if (!b || this.report) return;
      ev.stopPropagation();
      const k = b.dataset.bogie, names = this.model.bogie_names || (this.model.bogie_names = {});
      const v = prompt(`Name of bogie ${k} (empty = «Bogie ${k}»)`, names[k] || "");
      if (v === null) return;
      if (v.trim()) names[k] = v.trim(); else delete names[k];
      this.render();
      this.onChange();
    });
    svg.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      svg.focus({ preventScroll: true });
      const grip = ev.target.closest(".car-grip");
      if (grip && !this.report) {                        // REQ-VEH-077: resize a car column
        const i = Number(grip.dataset.carCol), c = this.model.cars[i];
        drag = { kind: "carw", i, x0: c.x0, x1: c.x1, moved: false, cols: this.model.cars.map((o) => [o.x0, o.x1]),
          nodes: this.model.nodes.filter((n) => n.x + this.W / 2 >= c.x1).map((n) => [n, n.x]) };
        svg.setPointerCapture(ev.pointerId);
        return;
      }
      const port = ev.target.closest(".port");
      const nodeEl = ev.target.closest(".node");
      const linkEl = ev.target.closest(".link");
      const p = this.pt(ev);
      if (port) {
        drag = { kind: "wire", from: { node: port.dataset.node, port: port.dataset.port } };
        const a = this.portPos(this.node(drag.from.node), drag.from.port);
        drag.a = a;
        this.ghost.setAttribute("d", this.curve(a, { x: p.x, y: p.y }));
      } else if (nodeEl) {
        const n = this.node(nodeEl.dataset.node);
        if (!this.report && (ev.ctrlKey || ev.metaKey || ev.shiftKey)) { this.togglePick(n.id); return; }   // REQ-VEH-093
        if (!this.isPicked(n.id)) this.select({ kind: "node", id: n.id });
        else if (this.sel.id !== n.id) { this.sel = { kind: "node", id: n.id }; this.onSelect(this.sel); }
        const ns = [...this.picked()].map((id) => this.node(id)).filter(Boolean);
        drag = { kind: "move", n, dx: p.x - n.x, dy: p.y - n.y, moved: false, x0: n.x, y0: n.y,
          all: ns.map((m) => [m, m.x, m.y]), cols: new Set(ns.map((m) => this.colIndex(m))) };
      } else if (linkEl) {
        this.select({ kind: "link", id: linkEl.dataset.link });
        return;
      } else if (!this.report && (ev.shiftKey || ev.ctrlKey || ev.metaKey)) {      // REQ-VEH-093: select with a box
        drag = { kind: "box", x: p.x, y: p.y, keep: [...this.picked()] };
        this.marquee.setAttribute("visibility", "visible");
        this.marquee.setAttribute("x", p.x); this.marquee.setAttribute("y", p.y);
        this.marquee.setAttribute("width", 0); this.marquee.setAttribute("height", 0);
      } else {
        drag = { kind: "pan", sx: ev.clientX, sy: ev.clientY, vx: this.view.x, vy: this.view.y, moved: false };
      }
      svg.setPointerCapture(ev.pointerId);
    });
    svg.addEventListener("pointermove", (ev) => {
      if (!drag) return;
      const p = this.pt(ev);
      if (drag.kind === "carw") { this.resizeCar(drag, p.x); return; }
      if (drag.kind === "move") {
        const ddx = Math.round((p.x - drag.dx) / 20) * 20 - drag.x0, ddy = Math.round((p.y - drag.dy) / 20) * 20 - drag.y0;
        for (const [m, x, y] of drag.all) { m.x = x + ddx; m.y = y + ddy; }
        drag.moved = true;
        this.render();
      } else if (drag.kind === "box") {
        const [x0, x1] = [Math.min(drag.x, p.x), Math.max(drag.x, p.x)], [y0, y1] = [Math.min(drag.y, p.y), Math.max(drag.y, p.y)];
        Object.assign(drag, { x0, x1, y0, y1 });
        this.marquee.setAttribute("x", x0); this.marquee.setAttribute("y", y0);
        this.marquee.setAttribute("width", x1 - x0); this.marquee.setAttribute("height", y1 - y0);
      } else if (drag.kind === "wire") {
        this.ghost.setAttribute("d", this.curve(drag.a, { x: p.x, y: p.y }));
      } else {
        this.view.x = drag.vx - (ev.clientX - drag.sx) / this.view.k;
        this.view.y = drag.vy - (ev.clientY - drag.sy) / this.view.k;
        drag.moved = drag.moved || Math.abs(ev.clientX - drag.sx) + Math.abs(ev.clientY - drag.sy) > 3;
        this.applyView();
      }
    });
    svg.addEventListener("pointerup", (ev) => {
      if (!drag) return;
      const d = drag;
      drag = null;
      this.ghost.setAttribute("d", "");
      if (d.kind === "move" && d.moved) {
        this.label(d.all.length > 1 ? `move ${d.all.length} components` : `move ${d.n.name}`);
        const many = d.all.length > 1, to = new Set();
        for (const [m] of d.all) { const c = this.assignCar(m, many); if (c) to.add(c); d.cols.add(this.colIndex(m)); }
        if (many && to.size) toast(`Components assigned to ${[...to].join(", ")}`, "info", 2500);
        this.fitCars(d.cols);                                            // REQ-VEH-094
        this.render(); this.onChange();
      }
      if (d.kind === "box") {
        this.marquee.setAttribute("visibility", "hidden");
        if (d.x1 === undefined) return;
        const inside = this.model.nodes.filter((n) => n.x < d.x1 && n.x + this.W > d.x0 && n.y < d.y1 && n.y + this.hOf(n) > d.y0).map((n) => n.id);
        this.selectMany([...d.keep, ...inside]);
      }
      if (d.kind === "carw" && d.moved) { this.label(`resize ${this.model.cars[d.i].name || "car"}`); this.onChange(); }
      if (d.kind === "pan" && !d.moved) this.select(null);
      if (d.kind === "wire") {
        const el = document.elementFromPoint(ev.clientX, ev.clientY);
        const port = el && el.closest && el.closest(".port");
        if (!port) return;
        const to = { node: port.dataset.node, port: port.dataset.port };
        const err = this.canLink(d.from, to);
        if (err) { toast(err, true); return; }
        const l = { id: this.newId("l"), from: d.from, to };
        this.model.links.push(l);
        this.label(`connect ${(this.node(d.from.node) || {}).name} and ${(this.node(to.node) || {}).name}`);
        this.select({ kind: "link", id: l.id });
        this.changed();
      }
    });
    svg.addEventListener("wheel", (ev) => { ev.preventDefault(); this.zoom(ev.deltaY < 0 ? 1.12 : 1 / 1.12, ev.clientX, ev.clientY); }, { passive: false });
    svg.addEventListener("keydown", (ev) => {
      if ((ev.key === "Delete" || ev.key === "Backspace") && this.sel) { ev.preventDefault(); this.deleteSelection(); }
      if (ev.key === "Escape" && this.sel) { ev.preventDefault(); this.select(null); }
      if ((ev.key === "a" || ev.key === "A") && (ev.ctrlKey || ev.metaKey) && !this.report) { ev.preventDefault(); this.selectMany(this.model.nodes.map((n) => n.id)); }
      if ((ev.key === "r" || ev.key === "R") && !ev.ctrlKey && !ev.metaKey && !ev.altKey && this.sel && this.sel.kind === "node" && !this.report) {
        ev.preventDefault(); this.rotateSelection(ev.shiftKey ? -90 : 90);
      }
    });
    svg.addEventListener("dragover", (ev) => { ev.preventDefault(); ev.dataTransfer.dropEffect = "copy"; });
    svg.addEventListener("drop", (ev) => {
      ev.preventDefault();
      const type = ev.dataTransfer.getData("text/plain");
      const p = this.pt(ev);
      this.addNode(type, p.x - this.W / 2, p.y - this.H / 2);
    });
    new ResizeObserver(() => this.applyView()).observe(this.host);
  }
}
