/* Icons of the architecture components (REQ-ARCH-017): simple 24×24 line drawings, drawn in the component colour. */
"use strict";

const ARCH_ICONS = {
  lv_distribution: '<path d="M4 6h16M8 6v12M16 6v12M4 18h16"/>',
  pantograph: '<path d="M4 4h16M8 4l6 8-6 8M6 20h12"/>',
  transformer: '<circle cx="9" cy="12" r="5.5"/><circle cx="15" cy="12" r="5.5"/>',
  line_converter: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 21L21 3M6 8c1-2 2-2 3 0s2 2 3 0M13 17h6"/>',
  line_filter: '<path d="M2 9h3c1-3 2-3 3 0s2 3 3 0 2-3 3 0h3M17 9v3M14 16h6M15 18h4M17 12v4"/>',
  dc_link: '<path d="M12 2v7M12 15v7M6 9h12M6 15h12"/>',
  traction_inverter: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 21L21 3M6 8h6M13 16c1-2 2-2 3 0s2 2 3 0"/>',
  traction_motor: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 15.5V8.5l3.5 5 3.5-5v7"/>',
  gearbox: '<circle cx="8" cy="9" r="5"/><circle cx="16.5" cy="16" r="4"/><path d="M8 4v2M8 12v2M3 9h2M11 9h2M16.5 12v1M16.5 19v1"/>',
  wheelset: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2"/><path d="M2 21h20"/>',
  friction_brake: '<circle cx="11" cy="12" r="7"/><path d="M20 5v14M18 7v10"/>',
  brake_chopper: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7 15l4-6 2 4 4-6"/>',
  brake_resistor: '<path d="M2 12h3l2-5 3 10 3-10 3 10 2-5h4"/>',
  aux_converter: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 21L21 3M6 8h6M13 16c1-2 2-2 3 0s2 2 3 0"/><circle cx="18" cy="6" r="1.2"/>',
  battery_charger: '<path d="M13 2L5 13h6l-1 9 8-11h-6z"/>',
  battery: '<rect x="3" y="7" width="16" height="11" rx="2"/><path d="M21 10v5M7 12.5h4M9 10.5v4M14 12.5h2"/>',
  traction_battery: '<rect x="2" y="6" width="17" height="12" rx="2"/><path d="M21 10v4M6 9v6M10 9v6M14 9v6"/>',
  esc: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M12 4v16M3 12h4l2-3 2 6 2-6 2 3h5"/>',
  // diesel genset (REQ-VEH-055…057): engine block with a stack, generator «G», rectifier AC → DC
  diesel_engine: '<rect x="3" y="9" width="14" height="10" rx="2"/><path d="M6 9V6h3v3M17 12h3v4h-3M6 13h8M6 16h8"/>',
  traction_generator: '<circle cx="12" cy="12" r="8.5"/><path d="M15 9.5a3.5 3.5 0 1 0 0 5h-2.5v-2"/>',
  generator_converter: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 21L21 3M6 8c1-2 2-2 3 0s2 2 3 0M13 16h6M13 18.5h6"/>',
};

/* Arrangement of a traction battery (REQ-VEH-049): «3p × 2s», parallel batteries first, then series */
const batN = (n, k) => Math.max(1, Math.floor(Number(((n || {}).params || {})[k]) || 1));
const batMulti = (n) => batN(n, "n_packs") > 1 || batN(n, "n_series") > 1;
const batArr = (n) => `${batN(n, "n_packs")}p × ${batN(n, "n_series")}s`;

function archIcon(type, color, size = 24, node = null) {
  const d = ARCH_ICONS[type];
  if (!d) return "";
  const k = size / 24;
  const g = (inner, extra = "") => `<g transform="scale(${k})" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ${extra}>${inner}</g>`;
  if (type === "traction_battery" && node && batMulti(node)) {      // stacked batteries: several are seen from outside
    const copies = Math.min(3, Math.max(batN(node, "n_packs"), batN(node, "n_series") > 1 ? 2 : 1));
    return Array.from({ length: copies }, (_, i) => g(`<g transform="translate(${(copies - 1 - i) * 1.6},${-(copies - 1 - i) * 1.6})">${d}</g>`,
      `opacity="${i === copies - 1 ? 1 : 0.5}"`)).join("");
  }
  return g(d);
}

function archIconSvg(type, color, size = 20) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">${archIcon(type, color)}</svg>`;
}
