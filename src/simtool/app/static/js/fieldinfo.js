/* Help on every field (REQ-GEN-065): hovering a field shows what the value means, its unit, the range usual for
   railway vehicles and the public standard it relates to. One table by field name, shared with the live check of
   REQ-GEN-062 (fvField finds the name of any input); a field not in the table gets the meaning of its unit. The
   ranges are indicative and never block a value. */
"use strict";

const FI = {
  // vehicle
  mass_t: { what: "Static mass of the axle in this load case: the share of the vehicle mass that this axle carries.", unit: "t", typical: "trams 8–12 t per axle, multiple units 14–18 t, locomotives 20–22.5 t", std: "EN 15663 (reference masses and load conditions); EN 15528 (line categories by axle load)" },
  rotating_mass_t: { what: "Rotating inertia of the axle (wheelset, gears, motor rotor) as an equivalent mass added to the acceleration, not to gravity.", unit: "t", typical: "0.3–1.5 t per motored axle; 4–10 % of the vehicle mass in total" },
  A_kN: { what: "Constant term A of the running resistance R = A + B·v + C·v² (bearing and rolling resistance).", unit: "kN", typical: "1–5 kN for a tram or a multiple unit (from coast-down tests or the manufacturer)" },
  B_kN_per_kmh: { what: "Linear term B of the running resistance R = A + B·v + C·v² (flange friction, momentum of the cooling air).", unit: "kN/(km/h)", typical: "0.005–0.05 kN/(km/h)" },
  // extended running resistance formula (REQ-VEH-098): R = C + C0·m·g + C1·m·g·v + C2·(v+v0)² + C3·m·g·(v+v0)² + (Kb/r)·m·g
  C_kN: { what: "Constant term C of the extended running resistance formula, independent of mass and speed.", unit: "kN", typical: "often 0 (the constant part goes in C0·m·g)" },
  C0: { what: "Rolling term C0·m·g of the extended formula: kN of resistance per kN of weight (dimensionless).", unit: "–", typical: "0.001–0.002" },
  C1_per_kmh: { what: "Term C1·m·g·v of the extended formula, proportional to weight and speed.", unit: "1/(km/h)", typical: "10⁻⁶–10⁻⁵ 1/(km/h)" },
  C2_kN_per_kmh2: { what: "Aerodynamic term C2·(v + v0)² of the extended formula, independent of mass.", unit: "kN/(km/h)²", typical: "0.0002–0.001 kN/(km/h)² for urban and regional vehicles" },
  C3_per_kmh2: { what: "Aerodynamic term C3·m·g·(v + v0)² of the extended formula, proportional to weight.", unit: "1/(km/h)²", typical: "usually 0 (aerodynamic drag in C2)" },
  vo_kmh: { what: "Head wind speed v0, added to the speed of the vehicle in the aerodynamic terms of the extended formula.", unit: "km/h", typical: "0 (still air); 10–15 km/h for a conservative case" },
  Kb_m: { what: "Curve term (Kb/r)·m·g of the extended formula, r = radius of the curve in m. It replaces the Röckl curve resistance of the tool, never both; 0 = curves add no resistance.", unit: "m", typical: "0.5–0.8 m for standard gauge (Röckl ≈ 0.65/(r − 55))" },
  C_kN_per_kmh2: { what: "Quadratic term C of the running resistance R = A + B·v + C·v² (aerodynamic drag).", unit: "kN/(km/h)²", typical: "0.0002–0.001 kN/(km/h)² for urban and regional vehicles" },
  traction: { what: "Adhesion available in traction: the largest share of the axle weight that the wheel can transmit as tractive effort.", unit: "p.u.", typical: "0.25–0.35 dry rail; 0.15–0.20 wet or contaminated rail" },
  brake: { what: "Adhesion available in braking for the electric and friction brakes of each axle.", unit: "p.u.", typical: "0.15–0.25 used for design", std: "EN 14531 (stopping distances); EN 15595 (wheel slide protection)" },
  adhesion_traction: { what: "Traction adhesion used in this case (overrides the vehicle value).", unit: "p.u.", typical: "0.25–0.35 dry rail; 0.15–0.20 wet rail" },
  adhesion_brake: { what: "Braking adhesion used in this case (overrides the vehicle value).", unit: "p.u.", typical: "0.15–0.25", std: "EN 14531; EN 15595" },
  v_max_kmh: { what: "Maximum speed of the vehicle in this mode (empty = the speed limit of the motors and the track).", unit: "km/h", typical: "trams 50–80 km/h, metros 80–100 km/h, regional units 120–160 km/h" },
  D_wheel_mm: { what: "Half-worn wheel diameter: the usual design value and the wheel of every calculation unless a case or check chooses new or fully worn wheels. With a new diameter entered, the motor torque is limited to keep the maximum effort of the new wheel.", unit: "mm", typical: "trams 600–700 mm, multiple units 840–920 mm, locomotives 1100–1250 mm" },
  D_new_mm: { what: "New wheel diameter: the wheel for which the data of the traction motor are given. With a smaller (worn) wheel the torque is limited to T_max · D / D_new, so the maximum effort at the wheel stays that of the new wheel. Empty = the half-worn diameter is the reference (no limitation).", unit: "mm", typical: "half worn + 30–50 mm; e.g. 920 mm for a multiple unit" },
  D_worn_mm: { what: "Fully worn wheel diameter (last reprofiling). The motors turn fastest with it, so it gives the lowest maximum speed; used when a case or check chooses fully worn wheels.", unit: "mm", typical: "new − 60–90 mm; e.g. 840 mm for a multiple unit" },
  ratio: { what: "Gear ratio: motor speed divided by wheelset speed.", unit: "", typical: "4–8 for trams and multiple units" },
  efficiency: { what: "Efficiency of the component at its usual operating point: power out divided by power in.", unit: "p.u. (0–1)", typical: "gearbox 0.97–0.98, converter 0.97–0.99, traction motor 0.92–0.96" },
  // electrical
  U_line_V: { what: "Nominal voltage of the line (catenary or third rail).", unit: "V", typical: "600, 750, 1500 or 3000 V DC; 15 kV 16.7 Hz or 25 kV 50 Hz AC", std: "EN 50163 (supply voltages of traction systems)" },
  U_nom_V: { what: "Nominal voltage of the component.", unit: "V", typical: "750 V DC link: about 500–900 V in permanent operation", std: "EN 50163" },
  U_traction_V: { what: "Line voltage at the pantograph used for traction in this case.", unit: "V", typical: "the nominal voltage, or the lowest permanent voltage to check a weak line", std: "EN 50163 (e.g. 750 V DC: 500–900 V permanent)" },
  U_regen_V: { what: "Line voltage up to which the vehicle returns energy to the line when braking.", unit: "V", typical: "up to the highest permanent voltage (e.g. 900 V on a 750 V DC line)", std: "EN 50163; EN 50388 (coordination of power supply and rolling stock)" },
  line_voltage_V: { what: "Line voltage of a static check; empty = nominal, no reduction. Traction and electric brake follow Vehicle → Line voltage at this voltage.", unit: "V", typical: "the thresholds of the supply system, e.g. 500, 750, 900, 1000 V on a 750 V DC line", std: "EN 50163" },
  U_rheostatic_V: { what: "Line voltage used when braking on the brake resistors.", unit: "V", std: "EN 50163" },
  I_catenary_max_A: { what: "Largest current the train may take from the line in traction (0 = no limit). It does not limit the regenerative braking: only the pantograph limit does.", unit: "A", typical: "set by the infrastructure manager for each line", std: "EN 50388 (maximum train current)" },
  I_pantograph_max_A: { what: "Largest current through one pantograph or collector (0 = no limit).", unit: "A", std: "EN 50367 (pantograph and overhead line interaction)" },
  P_kW: { what: "Rated power of the component.", unit: "kW" },
  dead_time_us: { what: "Blanking time between the two switches of a leg.", unit: "µs", typical: "2–6 µs for traction IGBT; 1–2 µs for SiC" },
  min_pulse_us: { what: "Shortest pulse that the gate units allow; shorter ones are dropped.", unit: "µs", typical: "5–20 µs" },
  sampling_delay: { what: "Updates between the measurement and the new reference.", unit: "", typical: "1; 0 to 4" },
  C_tol_pct: { what: "Tolerance of the capacitances of the filter and the DC link.", unit: "%", typical: "-10 % for film capacitors" },
  f_sw_Hz: { what: "Switching frequency of the power semiconductors.", unit: "Hz", typical: "500 Hz–2 kHz for traction converters" },
  L_mH: { what: "Inductance of the line filter.", unit: "mH", typical: "2–10 mH on 750 V DC vehicles" },
  C_mF: { what: "Capacitance of the DC link.", unit: "mF", typical: "2–10 mF on 750 V DC vehicles" },
  T_max_Nm: { what: "Largest torque of the traction motor (start-up region of the envelope).", unit: "N·m", std: "EN 60349-2 (traction motors fed by converters)" },
  n_max_rpm: { what: "Largest speed of the traction motor, at the maximum speed of the vehicle with fully worn wheels.", unit: "rpm", typical: "3000–6000 rpm", std: "EN 60349-2" },
  pole_pairs: { what: "Pole pairs of the traction motor.", unit: "", typical: "2–3", std: "EN 60349-2" },
  R_ohm: { what: "Resistance of the brake resistor.", unit: "Ω" },
  E_kJ: { what: "Energy the brake resistor can absorb in one braking.", unit: "kJ" },
  soc0_pct: { what: "State of charge of the battery at the start of the case.", unit: "%", typical: "usually 80–95 % at departure" },
  // cases and static requirements
  a_max_mps2: { what: "Maximum acceleration on level track above which the traction effort is cut, as the driver or ATO limits it in service (only used when the limit by acceleration is ticked).", unit: "m/s²", typical: "0.8–1.4 m/s² for light rail vehicles and multiple units" },
  aux_P_kW: { what: "Power taken by the auxiliaries (HVAC, compressors, lighting, battery charging) of each vehicle.", unit: "kW", typical: "trams 30–80 kW, multiple units 100–300 kW with heating or air conditioning" },
  a_max_mps2: { what: "Largest acceleration allowed by the driving (comfort limit), below the capability of the vehicle.", unit: "m/s²", typical: "1.0–1.3 m/s² for trams and metros, 0.8–1.1 m/s² for regional trains" },
  decel_mps2: { what: "Service braking deceleration used by the driving.", unit: "m/s²", typical: "1.0–1.3 m/s² trams and metros, 0.6–1.0 m/s² regional trains", std: "EN 13452 (braking of urban rail); EN 14531 (stopping distances)" },
  jerk_mps3: { what: "Rate of change of the acceleration (comfort).", unit: "m/s³", typical: "0.5–1.0 m/s³" },
  regen_fraction: { what: "Share of the braking energy the line accepts back (1 = all of it, 0 = no receptive line).", unit: "p.u.", typical: "0.6–1 depending on the traffic and the substations" },
  vehicles: { what: "Vehicles coupled in multiple traction: effort, mass and running resistance are multiplied.", unit: "", typical: "1–3" },
  towed_static_t: { what: "Mass of the towed wagons, used on gradients and curves.", unit: "t" },
  gradient_permil: { what: "Gradient of the track: positive uphill.", unit: "‰", typical: "main lines up to 25–35 ‰, metros up to 40–50 ‰, trams up to 60–80 ‰" },
  traction_fraction: { what: "Share of the traction of the mode that is available (e.g. 0.5 = half of the motors).", unit: "p.u.", typical: "1 normal, 0.5–0.75 with failures" },
  dx_m: { what: "Distance step of the simulation.", unit: "m", typical: "1–5 m; larger steps run faster but are less exact" },
  limit: { what: "Value the requirement asks for: at least (≥) or at most (≤) this, in the unit shown." },
  v_kmh: { what: "Speed at which the requirement is checked.", unit: "km/h" },
  v1_kmh: { what: "Initial speed of the interval.", unit: "km/h" },
  v2_kmh: { what: "Final speed of the interval (above the initial one).", unit: "km/h" },
  distance_m: { what: "Distance to cover from standstill.", unit: "m" },
  // thermal
  t_a_s: { what: "Delay time of the brake: from the command until the effort starts to build up.", unit: "s", typical: "emergency brake about 0.2–0.5 s", std: "EN 14531-1 (stopping distances, equivalent response time t_e = t_a + t_b/2)" },
  t_b_s: { what: "Build-up time of the brake: from the start of the build-up until the full effort.", unit: "s", typical: "about 1–3 s", std: "EN 14531-1" },
  time_supplement_pct: { what: "Running-time supplement added to the all-out time of the case; the tool spends it where it saves most energy.", unit: "%", typical: "3–7 % (regular supplement)", std: "UIC 451-1 (timetable supplements)" },
  coast_to_kmh: { what: "Driving «All-out, coasting before braking»: before each braking the vehicle cuts the traction at the point that lets it coast down to this speed, then brakes normally. The tool works out the point. A lower speed coasts longer: more time, less energy.", unit: "km/h", typical: "about 60–80 % of the line speed" },
  T_cell_max_C: { what: "Highest cell temperature admitted in the thermal validation of the traction battery; empty: the upper bound of the validated range of the model.", unit: "°C", typical: "Li-ion traction cells, about 45…60 °C in operation", std: "IEC 62928 (on-board lithium-ion traction batteries)" },
  T_coolant_max_C: { what: "Highest coolant temperature admitted (liquid cooling).", unit: "°C", typical: "about 30…45 °C" },
  bat_T0_C: { what: "Cell temperature of the traction battery at the start of this case; empty: that of the battery form.", unit: "°C", typical: "the ambient, or the end of a previous duty" },
  ambient_C: { what: "Temperature of the air at the inlet of the motor cooling.", unit: "°C", typical: "design classes T1 −25…+40 °C, T2 −40…+35 °C, T3 −25…+45 °C, TX −40…+50 °C", std: "EN 50125-1 (environmental conditions of rolling stock)" },
  step_s: { what: "Integration step of the thermal network.", unit: "s", typical: "1–2 s" },
  cycles: { what: "Times the load cycle is repeated.", unit: "", typical: "until the temperatures stop rising (several hours of service)" },
  duration_h: { what: "Continuous operation: the cycle is repeated until this time.", unit: "h", typical: "4–8 h" },
};

const FI_UNITS = [
  [/_kW$/, "A power", "kW"], [/_kVA$/, "An apparent power", "kVA"], [/_V$/, "A voltage", "V"], [/_A$/, "A current", "A"],
  [/_Hz$/, "A frequency", "Hz"], [/_mH$/, "An inductance", "mH"], [/_uH$/, "An inductance", "µH"], [/_mF$/, "A capacitance", "mF"],
  [/_ohm$/, "A resistance", "Ω"], [/_mohm$/, "A resistance", "mΩ"], [/_kmh$/, "A speed", "km/h"], [/_rpm$/, "A rotational speed", "rpm"],
  [/_t$/, "A mass", "t"], [/_kg$/, "A mass", "kg"], [/_m$/, "A length", "m"], [/_mm$/, "A length", "mm"], [/_km$/, "A distance", "km"],
  [/_s$/, "A time", "s"], [/_h$/, "A time", "h"], [/_kN$/, "A force", "kN"], [/_Nm$/, "A torque", "N·m"], [/_C$/, "A temperature", "°C"],
  [/_pct$/, "A percentage", "%"], [/_kJ$/, "An energy", "kJ"], [/_kWh$/, "An energy", "kWh"], [/_Ah$/, "A capacity", "Ah"],
];

/* The card of a field: { what, unit, typical, std } or null. */
function fiInfo(key) {
  if (!key) return null;
  if (FI[key]) return FI[key];
  for (const [re, what, unit] of FI_UNITS) if (re.test(key)) return { what: `${what}.`, unit };
  return null;
}

let FI_T = null, FI_EL = null;
function fiLabel(el) {
  const lab = el.closest("label");
  const t = el.getAttribute("aria-label") || (lab && lab.querySelector("span") && lab.querySelector("span").textContent) || "";
  return t.replace(/\s*\?\s*$/, "").replace(/\s+/g, " ").trim();
}
function fiHide() { clearTimeout(FI_T); FI_EL = null; const c = $("fiCard"); if (c) c.hidden = true; }
function fiShow(el) {
  const f = typeof fvField === "function" ? fvField(el) : null;
  const info = f && fiInfo(f.key);
  if (!info) return;
  let c = $("fiCard");
  if (!c) { c = document.createElement("div"); c.id = "fiCard"; c.className = "fi-card"; c.setAttribute("role", "tooltip"); document.body.appendChild(c); }
  const name = fiLabel(el);
  const check = el.dataset.fvMsg ? `<div class="fi-check ${el.classList.contains("fv-bad") ? "bad" : "warn"}">${esc(el.dataset.fvMsg)}</div>` : "";
  c.innerHTML = `${name ? `<b>${esc(name)}</b>` : ""}<p>${esc(info.what)}</p><dl>
    ${info.unit ? `<dt>Unit</dt><dd>${esc(info.unit)}</dd>` : ""}
    ${info.typical ? `<dt>Typical</dt><dd>${esc(info.typical)}</dd>` : ""}
    ${info.std ? `<dt>Standard</dt><dd>${esc(info.std)}</dd>` : ""}</dl>${check}`;
  c.hidden = false;
  const r = el.getBoundingClientRect(), w = c.offsetWidth, h = c.offsetHeight;
  let x = Math.min(window.innerWidth - w - 10, Math.max(10, r.left));
  let y = r.bottom + 8;
  if (y + h > window.innerHeight - 10) y = Math.max(10, r.top - h - 8);
  c.style.left = x + "px"; c.style.top = y + "px";
}

document.addEventListener("mouseover", (ev) => {
  const el = ev.target.closest && ev.target.closest("input[type=text], input:not([type]), input[type=number], select");
  if (el === FI_EL) return;
  fiHide();
  if (!el || el.closest("#fiCard, .pal, .mb-pop")) return;
  FI_EL = el;
  FI_T = setTimeout(() => { if (FI_EL === el && document.activeElement !== el) fiShow(el); }, 650);
});
document.addEventListener("focusin", fiHide);
document.addEventListener("scroll", fiHide, true);
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") fiHide(); });
