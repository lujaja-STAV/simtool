"""Component library of the power architecture (drag and drop).

It is the single source of truth: the UI fetches it from the server
(`/api/library`) and every calculation reads the same parameters. All default
values are generic and illustrative.

Port kinds (what can be connected to what):
  hv   line high voltage (catenary, DC or AC)
  dc   internal DC bus (DC link)
  ac   internal single-phase AC (transformer secondary)
  ac3  three-phase AC (inverter–motor, auxiliary output)
  mech mechanical (motor shaft, gearbox, wheelset)
  lv   battery low voltage

Parameter kinds: ``number`` (default), ``axle`` / ``bogie`` / ``car`` (chosen
from the vehicle layout), ``table`` (rows of numbers, e.g. a datasheet curve),
``text``, ``choice`` (one of ``options``), ``notches`` (notch table of a diesel engine) and ``modtable`` (modulation table of a
motor converter by fundamental frequency, REQ-HARM-028).

Port sides: ``l``/``t`` are inputs and ``r``/``b`` outputs, in the direction of the power in traction (from the line,
the diesel or the battery towards the wheels; REQ-VEH-060). The diagram draws inputs on top and outputs below; a
component can be rotated in steps of 90° (``rotation`` of the node, REQ-VEH-059). ``rotation`` of a type is the
rotation of a new component of that type: the sources that sit under the DC link (ESC, traction battery and the
diesel genset) feed it upwards, so they start rotated 180°.
"""
from __future__ import annotations

COMPATIBLE = {("hv", "dc")}   # in DC vehicles the line feeds the DC link directly


def _p(key, label, unit, default, kind="number", **kw):
    return {"key": key, "label": label, "unit": unit, "default": default, "kind": kind, **kw}


ETA = _p("efficiency", "Efficiency", "p.u.", 0.97)
HFC = "Harmonics: converter"
HFM = "Harmonics: equivalent circuit"
CAR = _p("car", "Car (empty = from its connections)", "", "", "car")

#: Generic, illustrative notch table of a diesel engine (REQ-VEH-055): [notch, speed rpm, shaft power kW, fuel L/h]
DEFAULT_NOTCHES = [[0, 700, 0, 10], [1, 900, 100, 32], [2, 1000, 190, 52], [3, 1100, 280, 73], [4, 1250, 380, 96],
                   [5, 1400, 480, 120], [6, 1550, 580, 144], [7, 1700, 670, 166], [8, 1800, 750, 186]]

#: Traction battery (REQ-VEH-040…043): what the user enters outside the model file. The model itself (``params.model``,
#: the whole file of Appendix A) is copied into the component by «Load .yaml model». The cooling data have no default.
TRACTION_BATTERY_PARAMS = [
    _p("n_packs", "Batteries in parallel", "", 1, section="Battery"),
    _p("n_series", "Batteries in series", "", 1, section="Battery"),
    _p("ns", "Cells in series (cell model only)", "", None, section="Battery"),
    _p("np", "Strings in parallel (cell model only)", "", None, section="Battery"),
    _p("state", "Ageing state", "", "BOL", "text", section="Battery"),
    _p("soc0_pct", "Initial SOC", "%", 90, section="Duty"),
    _p("T0_C", "Initial cell temperature", "°C", 25, section="Duty"),
    _p("T_amb_C", "Ambient temperature", "°C", 25, section="Duty"),
    _p("share_pct", "Share of the train power", "%", 100, section="Duty"),
    _p("R_cable_mohm", "Cables outside the packs (total)", "mΩ", 0, section="Connection"),
    _p("cooling", "Cooling", "", "none", "choice", section="Cooling",
       options=[["none", "None (adiabatic)"], ["ambient", "Ambient"], ["liquid", "Liquid"]]),
    _p("G_amb_W_per_K_cell", "Conductance cell–ambient", "W/K per cell", None, section="Cooling"),
    _p("P_cool_kW", "Cooling power extracted from the battery", "kW", None, section="Cooling"),
    _p("T_set_C", "Coolant set temperature", "°C", None, section="Cooling"),
    _p("eta_extract_pct", "Extraction efficiency", "%", 100, section="Cooling"),
    _p("G_cool_W_per_K_cell", "Conductance cell–coolant (empty: from the model)", "W/K per cell", None, section="Cooling"),
    _p("C_coolant_kJ_per_K", "Heat capacity of the coolant (empty: from the model)", "kJ/K", None, section="Cooling"),
    # REQ-THERM-041: limits of the thermal validation; empty cell limit = upper bound of the validated range of the model
    _p("T_cell_max_C", "Maximum cell temperature (empty: from the model)", "°C", None, section="Temperature limits"),
    _p("T_coolant_max_C", "Maximum coolant temperature", "°C", None, section="Temperature limits"),
]

ARCHITECTURE = [
    {"type": "pantograph", "label": "Pantograph", "category": "Current collection", "color": "#3B4250",
     "ports": [{"id": "out", "side": "r", "kind": "hv"}],
     "params": [_p("U_line_V", "Nominal line voltage", "V", 750), _p("I_max_A", "Maximum current", "A", 1500),
                _p("car", "Car", "", 1, "car")]},
    {"type": "transformer", "label": "Main transformer", "category": "Conversion", "color": "#12866B",
     "ports": [{"id": "prim", "side": "l", "kind": "hv"}, {"id": "sec", "side": "r", "kind": "ac"}],
     "params": [_p("S_kVA", "Rated power", "kVA", 1500), _p("U1_V", "Primary voltage", "V", 15000),
                _p("U2_V", "Secondary voltage", "V", 1000), _p("u_k_pct", "Short-circuit voltage", "%", 30), ETA]},
    {"type": "line_converter", "label": "Line converter (4QC)", "category": "Conversion", "color": "#D9622B",
     "ports": [{"id": "ac", "side": "l", "kind": "ac"}, {"id": "dc", "side": "r", "kind": "dc"}],
     "params": [_p("P_kW", "Rated power", "kW", 1000), _p("f_sw_Hz", "Switching frequency", "Hz", 500), ETA]},
    {"type": "line_filter", "label": "Line filter", "category": "Conversion", "color": "#12866B",
     "ports": [{"id": "in", "side": "l", "kind": "hv"}, {"id": "out", "side": "r", "kind": "dc"}],
     "params": [_p("L_mH", "Inductance", "mH", 4), _p("R_mohm", "Resistance", "mΩ", 30),
                _p("C_mF", "Filter capacitance", "mF", 0),
                _p("ESR_mohm", "Filter capacitor: series resistance (ESR)", "mΩ", "", section="Harmonics"),
                _p("ESL_nH", "Filter capacitor: series inductance (ESL)", "nH", "", section="Harmonics")]},
    {"type": "dc_link", "label": "DC link", "category": "Conversion", "color": "#14171C",
     "ports": [{"id": "a", "side": "l", "kind": "dc"}, {"id": "b", "side": "r", "kind": "dc"}, {"id": "c", "side": "b", "kind": "dc"}],
     "params": [_p("U_nom_V", "Nominal voltage", "V", 750), _p("C_mF", "Capacitance", "mF", 5),
                _p("ESR_mohm", "Series resistance (ESR)", "mΩ", "", section="Harmonics"),
                _p("ESL_nH", "Series inductance (ESL, with its busbars)", "nH", "", section="Harmonics")]},
    {"type": "traction_inverter", "label": "Motor converter", "category": "Traction", "color": "#D9622B",
     "ports": [{"id": "dc", "side": "l", "kind": "dc"}, {"id": "ac", "side": "r", "kind": "ac3"}],
     "params": [_p("P_kW", "Maximum power (DC side)", "kW", 450), _p("f_sw_Hz", "Switching frequency", "Hz", 1000), ETA,
                # high-fidelity harmonic model (REQ-HARM-028): every field optional, documented defaults
                _p("modulation_table", "Modulation by fundamental frequency", "", [], "modtable", section=HFC),
                _p("topology", "Topology", "", "2L", "choice", options=[["2L", "Two-level"], ["3L-NPC", "Three-level NPC"]],
                   section=HFC),
                _p("dead_time_us", "Dead time", "µs", 3.0, section=HFC),
                _p("min_pulse_us", "Minimum pulse width", "µs", 10.0, section=HFC),
                _p("V_ce0_V", "IGBT threshold voltage", "V", 1.0, section=HFC),
                _p("r_ce_mohm", "IGBT slope resistance", "mΩ", 1.5, section=HFC),
                _p("V_f0_V", "Diode threshold voltage", "V", 0.9, section=HFC),
                _p("r_f_mohm", "Diode slope resistance", "mΩ", 1.2, section=HFC),
                _p("C_dc_mF", "Own DC-link capacitor (in the converter, 0 = none)", "mF", 0, section=HFC),
                _p("ESR_mohm", "Own capacitor: ESR", "mΩ", "", section=HFC),
                _p("ESL_nH", "Own capacitor: ESL", "nH", "", section=HFC),
                _p("carrier_group", "Carrier group (synchronised carriers share a name; empty = independent)", "", "",
                   "text", section=HFC),
                _p("carrier_phase_deg", "Carrier phase in its group", "°", 0, section=HFC),
                _p("dc_compensation", "DC-link voltage compensation of the modulator", "", True, "choice",
                   options=[[True, "Yes"], [False, "No"]], section=HFC),
                _p("control_bw_Hz", "Bandwidth of the torque / DC-link control", "Hz", 100, section=HFC),
                _p("current_bw_Hz", "Bandwidth of the current control (empty = f_sw / 10, at most 300 Hz)", "Hz", "",
                   section=HFC),
                _p("damping_S", "Active damping conductance (DC-link stabilisation)", "S", 0, section=HFC),
                _p("sampling", "Sampling of the references", "", "natural", "choice", options=[["natural", "Natural"],
                   ["symmetrical", "Regular symmetrical"], ["asymmetrical", "Regular asymmetrical"]], section=HFC),
                _p("sampling_delay", "Calculation delay (updates)", "", 1, section=HFC),
                _p("speed_factor", "Speed of its motors against the nominal (e.g. 1.02 with worn wheels)", "", 1.0,
                   section=HFC),
                _p("cable_R_mohm", "Motor cable: resistance per phase", "mΩ", 0, section=HFC),
                _p("cable_L_uH", "Motor cable: inductance per phase", "µH", 0, section=HFC)]},
    {"type": "traction_motor", "label": "Traction motor", "category": "Traction", "color": "#1F6FEB",
     "ports": [{"id": "ac", "side": "l", "kind": "ac3"}, {"id": "shaft", "side": "r", "kind": "mech"}],
     "params": [
         _p("T_max_Nm", "Traction: maximum torque", "N·m", 1100, section="Traction"),
         _p("P_max_kW", "Traction: maximum power", "kW", 190, section="Traction"),
         _p("n_bd_rpm", "Traction: start of breakdown region", "rpm", 3800, section="Traction"),
         _p("T_brake_max_Nm", "Brake: maximum torque", "N·m", 1200, section="Electric brake"),
         _p("P_brake_max_kW", "Brake: maximum power", "kW", 260, section="Electric brake"),
         _p("n_bd_brake_rpm", "Brake: start of breakdown region", "rpm", 3800, section="Electric brake"),
         _p("T_boost_Nm", "Traction boost: torque (0 = no boost)", "N·m", 0, section="Boost"),
         _p("P_boost_kW", "Traction boost: power (0 = no boost)", "kW", 0, section="Boost"),
         _p("T_brake_boost_Nm", "Brake boost: torque (0 = no boost)", "N·m", 0, section="Boost"),
         _p("P_brake_boost_kW", "Brake boost: power (0 = no boost)", "kW", 0, section="Boost"),
         # REQ-VEH-073: own start of the 1/v² region of the boost curves; empty = that of the normal curve
         _p("n_bd_boost_rpm", "Traction boost: start of breakdown region (empty = as traction)", "rpm", "", section="Boost"),
         _p("n_bd_brake_boost_rpm", "Brake boost: start of breakdown region (empty = as brake)", "rpm", "", section="Boost"),
         _p("n_max_rpm", "Maximum speed", "rpm", 5200, section="General"),
         _p("I_rated_A", "Rated current", "A", 160, section="General"),
         _p("efficiency", "Efficiency", "p.u.", 0.94, section="General"),
         # equivalent circuit for the harmonics (REQ-HARM-029); empty = from the thermal motor data, then generic
         _p("Rs_mohm", "Stator resistance per phase", "mΩ", "", section=HFM),
         _p("Rr_mohm", "Rotor resistance per phase (referred to the stator)", "mΩ", "", section=HFM),
         _p("Lsig_s_mH", "Stator leakage inductance", "mH", "", section=HFM),
         _p("Lsig_r_mH", "Rotor leakage inductance", "mH", "", section=HFM),
         _p("Lm_mH", "Magnetising inductance", "mH", "", section=HFM),
         _p("pole_pairs", "Pole pairs", "", "", section=HFM),
         _p("U_rated_V", "Rated voltage (line-to-line, RMS)", "V", "", section=HFM),
         _p("f_base_Hz", "Base frequency (start of field weakening)", "Hz", "", section=HFM)]},
    {"type": "gearbox", "label": "Gearbox", "category": "Traction", "color": "#5A6270",
     "ports": [{"id": "in", "side": "l", "kind": "mech"}, {"id": "out", "side": "r", "kind": "mech"}],
     "params": [_p("ratio", "Gear ratio", "", 6.5), _p("efficiency", "Efficiency", "p.u.", 0.975)]},
    {"type": "wheelset", "label": "Wheelset (axle)", "category": "Traction", "color": "#5A6270",
     "ports": [{"id": "in", "side": "l", "kind": "mech"}],
     "params": [_p("axle", "Axle in the layout", "", "", "axle"), _p("D_new_mm", "Wheel diameter, new (reference of the motor data)", "mm", ""),
                _p("D_wheel_mm", "Wheel diameter, half worn", "mm", 640),
                _p("D_worn_mm", "Wheel diameter, fully worn", "mm", "")]},
    {"type": "friction_brake", "label": "Friction brake (hydraulic)", "category": "Brake", "color": "#B42318",
     "ports": [],
     "params": [_p("bogie", "Bogie", "", "", "bogie"), _p("F_max_kN", "Maximum brake effort on the bogie", "kN", 40)]},
    {"type": "brake_chopper", "label": "Brake chopper", "category": "Brake", "color": "#D9622B",
     "ports": [{"id": "dc", "side": "l", "kind": "dc"}, {"id": "out", "side": "r", "kind": "dc"}],
     "params": [_p("P_kW", "Maximum power", "kW", 700)]},
    {"type": "brake_resistor", "label": "Brake resistor", "category": "Brake", "color": "#B42318",
     "ports": [{"id": "in", "side": "l", "kind": "dc"}],
     "params": [_p("R_ohm", "Resistance", "Ω", 1.2), _p("E_kJ", "Admissible energy", "kJ", 4000)]},
    {"type": "aux_converter", "label": "Auxiliary converter", "category": "Auxiliaries", "color": "#6150D6",
     # REQ-VEH-074: the outputs only carry the low-voltage chain (the loads are entered in Auxiliaries): optional
     "ports": [{"id": "dc", "side": "l", "kind": "dc"},
               {"id": "ac", "side": "r", "kind": "ac3", "optional": True,
                "title": "Three-phase output: to the battery charger (optional; the auxiliary loads are entered in the Auxiliaries module)"},
               {"id": "lv", "side": "b", "kind": "lv", "optional": True,
                "title": "Low-voltage output of an APS with a built-in battery charger: to the battery (optional)"}],
     "params": [_p("S_kVA", "Rated apparent power", "kVA", 90), _p("P_max_kW", "Maximum active power", "kW", 75),
                _p("cos_phi", "Maximum cos φ", "", 0.85), _p("U_out_V", "Output voltage", "V", 400),
                _p("car", "Car", "", 1, "car"), ETA]},
    {"type": "battery_charger", "label": "Battery charger (LVPS)", "category": "Low voltage", "color": "#3E7D21",
     "ports": [{"id": "in", "side": "l", "kind": "ac3"}, {"id": "out", "side": "r", "kind": "lv"}],
     "params": [_p("P_kW", "Rated power", "kW", 12), _p("U_out_V", "Output voltage", "V", 110), ETA]},
    {"type": "lv_distribution", "label": "Battery distribution", "category": "Low voltage", "color": "#3E7D21",
     "ports": [{"id": "in", "side": "l", "kind": "lv"}, {"id": "out", "side": "r", "kind": "lv"}],
     "params": [_p("I_rated_A", "Rated current", "A", 200)], "effect": "ideal"},
    {"type": "battery", "label": "Battery", "category": "Low voltage", "color": "#3E7D21",
     "ports": [{"id": "lv", "side": "l", "kind": "lv"}],
     "params": [_p("U_nom_V", "Nominal voltage", "V", 110), _p("C_Ah", "Capacity", "Ah", 160)]},
    # ESC (REQ-VEH-048): always between a traction battery and the DC link; a connection box (direct) or an ESC chopper
    {"type": "esc", "label": "ESC (battery converter)", "category": "Conversion", "color": "#12866B", "rotation": 180,
     "ports": [{"id": "bat", "side": "l", "kind": "dc"}, {"id": "dc", "side": "r", "kind": "dc"}],
     "params": [_p("type", "Type", "", "chopper", "choice", options=[["chopper", "ESC chopper"], ["connection_box", "Connection box"]]),
                _p("P_kW", "Rated power", "kW", 300, show_if={"type": "chopper"}),
                _p("efficiency", "Efficiency", "p.u.", 0.98, show_if={"type": "chopper"}),
                _p("I_bat_max_A", "Battery current limit (empty: none)", "A", None, show_if={"type": "chopper"}),
                _p("U_bat_min_V", "Battery voltage window, minimum (empty: none)", "V", None, show_if={"type": "chopper"}),
                _p("U_bat_max_V", "Battery voltage window, maximum (empty: none)", "V", None, show_if={"type": "chopper"}),
                _p("I_rated_A", "Rated current (empty: not checked)", "A", None, show_if={"type": "connection_box"}),
                _p("R_mohm", "Resistance (contactors, fuses, busbars)", "mΩ", 0, show_if={"type": "connection_box"})]},
    {"type": "traction_battery", "label": "Traction battery", "category": "Conversion", "color": "#12866B", "rotation": 180,
     "ports": [{"id": "dc", "side": "r", "kind": "dc"}],
     "params": TRACTION_BATTERY_PARAMS},
    # Diesel genset (REQ-VEH-055…057): diesel engine → traction generator → generator converter → DC link
    {"type": "diesel_engine", "label": "Diesel engine", "category": "Diesel", "color": "#8A5A12", "rotation": 180,
     "ports": [{"id": "shaft", "side": "r", "kind": "mech"}],
     "params": [_p("notches", "Notches", "", DEFAULT_NOTCHES, "notches", columns=["notch", "speed rpm", "power kW", "fuel L/h"],
                   help="One row per notch, from notch 0 (idle, power 0) to the highest: notch, engine speed (rpm), "
                        "power at the shaft (kW) and fuel consumption at that point (L/h).")]},
    {"type": "traction_generator", "label": "Traction generator", "category": "Diesel", "color": "#8A5A12", "rotation": 180,
     "ports": [{"id": "shaft", "side": "l", "kind": "mech"}, {"id": "ac", "side": "r", "kind": "ac3"}],
     "params": [_p("P_kW", "Rated power", "kW", 700), _p("n_rated_rpm", "Rated speed", "rpm", 1800),
                _p("efficiency", "Efficiency (fixed)", "p.u.", 0.95)]},
    {"type": "generator_converter", "label": "Generator converter", "category": "Diesel", "color": "#8A5A12", "rotation": 180,
     "ports": [{"id": "ac", "side": "l", "kind": "ac3"}, {"id": "dc", "side": "r", "kind": "dc"}],
     "params": [_p("P_kW", "Rated power", "kW", 700), ETA]},
]

for _c in ARCHITECTURE:                 # where it is installed (car columns of the diagram, REQ-ARCH-015)
    if _c["type"] in ("lv_distribution",
                      "transformer", "line_converter", "line_filter", "dc_link", "traction_inverter",
                      "brake_chopper", "brake_resistor", "battery_charger", "battery", "traction_battery", "esc",
                      "diesel_engine", "traction_generator", "generator_converter"):
        _c["params"].append(CAR)

ELECTRIC_KINDS = {"hv", "dc", "ac", "ac3"}


def library() -> dict:
    return {"architecture": ARCHITECTURE, "compatible": [list(p) for p in COMPATIBLE]}


def arch_type(t: str) -> dict | None:
    return next((c for c in ARCHITECTURE if c["type"] == t), None)


def port_kind(node_type: str, port: str) -> str | None:
    t = arch_type(node_type)
    if not t:
        return None
    return next((p["kind"] for p in t["ports"] if p["id"] == port), None)


def defaults(node_type: str) -> dict:
    t = arch_type(node_type) or {"params": []}
    return {p["key"]: p["default"] for p in t["params"]}
