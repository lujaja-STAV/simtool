"""Typical energy strategies to start from (REQ-VEH-084). Invented and generic: the SysFD references are «TBC» (to be
completed) and the values are the ones the user types before creating the strategy."""
from __future__ import annotations

from .file import FORMAT, check

TBC = "TBC"

#: id: (title, description, sources needed, main values {key: (label, unit, default)})
TEMPLATES = {
    "catenary_battery": ("Catenary + battery",
                         "The line feeds the train and charges the battery; the battery helps above the line limit and runs "
                         "the sections without catenary.", ("line", "battery"),
                         {"soc_high": ("Charge up to", "%", 80), "soc_low": ("Help only above", "%", 30),
                          "p_line_max": ("Line power limit", "kW", 600), "p_charge": ("Charging power", "kW", 150),
                          "hyst": ("Hysteresis", "%", 5)}),
    "battery_only": ("Battery only (BEMU)",
                     "The battery runs the train; under catenary the line feeds the train and charges the battery.",
                     ("line", "battery"),
                     {"p_charge": ("Charging power", "kW", 400), "p_line_max": ("Line power limit", "kW", 800),
                      "soc_min": ("Protection floor", "%", 15)}),
    "catenary_backup": ("Catenary with battery as backup",
                        "The battery stays idle under catenary and is used only for the sections without catenary.",
                        ("line", "battery"),
                        {"soc_high": ("Charge up to", "%", 90), "p_charge": ("Charging power", "kW", 100),
                         "hyst": ("Hysteresis", "%", 5)}),
    "diesel_battery": ("Diesel + battery (series hybrid)",
                       "The diesel follows the demand and charges the battery; at stations the diesel is off and the battery "
                       "feeds the train and the auxiliaries.", ("diesel", "battery"),
                       {"soc_high": ("Charge up to", "%", 80), "soc_low": ("Charge again below", "%", 50),
                        "soc_min": ("Restart the diesel below", "%", 30), "p_charge": ("Charging power", "kW", 150)}),
    "trimode": ("Tri-mode: catenary, diesel, battery",
                "Catenary when available, diesel outside it, battery for peaks and at stations.",
                ("line", "diesel", "battery"),
                {"soc_high": ("Charge up to", "%", 80), "p_line_max": ("Line power limit", "kW", 600),
                 "p_charge": ("Charging power", "kW", 150), "hyst": ("Hysteresis", "%", 5)}),
    "empty": ("Empty strategy", "One state fed by the line, no transitions. Build it step by step.", (), {}),
}


def catalogue(sources: dict | None = None) -> list[dict]:
    """The templates, those whose sources the vehicle has first. ``sources``: {line, battery, diesel} → bool."""
    src = sources or {}
    out = []
    for k, (title, desc, need, vals) in TEMPLATES.items():
        fits = all(src.get(n) for n in need)
        out.append({"id": k, "title": title, "description": desc, "needs": list(need), "fits": fits,
                    "values": [{"key": kk, "label": l, "unit": u, "value": v} for kk, (l, u, v) in vals.items()]})
    return sorted(out, key=lambda x: (x["id"] == "empty", not x["fits"]))


def _c(name, signal, op, value, hold=0, **kw):
    c = {"name": name, "items": [{"signal": signal, "op": op, "value": value, **kw}]}
    if hold:
        c["hold_s"] = hold
    return c


def _st(desc, **kw):
    return {"description": desc, "sysfd": TBC, **kw}


def _t(i, fr, to, when, prio=10, returns=None):
    t = {"id": f"T{i:02d}", "from": fr, "to": to, "when": when, "sysfd": TBC, "priority": prio}
    if returns:
        t["returns"] = returns
    return t


def make(kind: str, values: dict | None = None, name: str | None = None) -> dict:
    """A complete, valid strategy from a template with the main values typed by the user."""
    if kind not in TEMPLATES:
        raise ValueError(f"Unknown template «{kind}»")
    title, desc, _, vals = TEMPLATES[kind]
    v = {k: float(d[2]) for k, d in vals.items()}
    for k, x in (values or {}).items():
        if k in v and x not in (None, ""):
            v[k] = float(x)

    def par(**kw):
        return {k: {"value": x[0], "unit": x[1], "description": x[2]} for k, x in kw.items()}
    hot = {"t_batt_max": (45.0, "°C", "Battery protection temperature"), "t_batt_ok": (40.0, "°C", "Battery cooled down")}
    s: dict = {"format": FORMAT, "name": name or title, "description": desc, "sysfd": {"document": "", "version": ""}}
    if kind == "catenary_battery":
        s["parameters"] = par(soc_high=(v["soc_high"], "%", "Above it the line stops charging the battery"),
                              soc_again=(v["soc_high"] - v["hyst"], "%", "Below it the line charges the battery again"),
                              soc_low=(v["soc_low"], "%", "Below it the battery stops helping the line"),
                              soc_min=(15.0, "%", "Protection floor without catenary"),
                              soc_ok=(20.0, "%", "Battery recovered above the floor"),
                              p_line_max=(v["p_line_max"], "kW", "Power taken from the catenary"),
                              p_line_back=(round(v["p_line_max"] * 0.9, 1), "kW", "Demand back under the line limit"),
                              p_charge=(v["p_charge"], "kW", "Charging power from the line"), **hot)
        s["conditions"] = {
            "C1": _c("Battery full", "soc", ">=", "soc_high"), "C2": _c("Battery needs charge", "soc", "<", "soc_again"),
            "C3": _c("High demand", "p_demand", ">", "p_line_max"), "C4": _c("Demand back", "p_demand", "<=", "p_line_back"),
            "C5": _c("Battery can help", "soc", ">", "soc_low"),
            "C6": _c("No catenary", "line_available", "==", False, hold=1),
            "C7": _c("Catenary back", "line_available", "==", True, hold=1),
            "C8": _c("Battery empty", "soc", "<=", "soc_min"), "C9": _c("Battery too hot", "t_batt", ">", "t_batt_max"),
            "C10": _c("Battery cooled", "t_batt", "<", "t_batt_ok"), "C11": _c("Battery above floor", "soc", ">", "soc_ok")}
        s["initial"] = "Line + charging"
        s["states"] = {
            "Line + charging": _st("The line powers the train and charges the battery.", line_limit_kW="p_line_max",
                                   battery="charge", charge_kW="p_charge", regen="battery_then_line"),
            "Line only": _st("The line powers the train, battery idle.", line_limit_kW="p_line_max", battery="idle",
                             regen="line_then_battery"),
            "Hybrid boost": _st("The battery gives what is above the line limit.", line_limit_kW="p_line_max",
                                battery="discharge", priority="line", regen="battery_then_line"),
            "Battery only": _st("Section without catenary: the battery alone.", line=False, battery="discharge",
                                regen="battery"),
            "Degraded": _st("Battery protected, the line alone.", line_limit_kW="p_line_max", battery="idle", regen="line")}
        s["transitions"] = [
            _t(8, "*", "Degraded", "C9", 0), _t(5, ["Line + charging", "Line only", "Hybrid boost"], "Battery only", "C6", 1),
            _t(7, "Battery only", "Degraded", "C8", 2),
            _t(1, "Line + charging", "Line only", "C1", 10), _t(2, "Line only", "Line + charging", "C2", 11, "T01"),
            _t(3, ["Line + charging", "Line only"], "Hybrid boost", "C3 and C5", 12),
            _t(4, "Hybrid boost", "Line + charging", "C4 or not C5", 13, "T03"),
            _t(6, "Battery only", "Line + charging", "C7", 14), _t(9, "Degraded", "Line + charging", "C7 and C10 and C11", 15)]
    elif kind == "battery_only":
        s["parameters"] = par(p_charge=(v["p_charge"], "kW", "Charging power under catenary"),
                              p_line_max=(v["p_line_max"], "kW", "Power taken from the catenary"),
                              soc_min=(v["soc_min"], "%", "Protection floor"), **hot)
        s["conditions"] = {"C1": _c("Under catenary", "line_available", "==", True, hold=1),
                           "C2": _c("No catenary", "line_available", "==", False, hold=1),
                           "C3": _c("Battery empty", "soc", "<=", "soc_min"),
                           "C4": _c("Battery too hot", "t_batt", ">", "t_batt_max"),
                           "C5": _c("Battery cooled", "t_batt", "<", "t_batt_ok")}
        s["initial"] = "Battery traction"
        s["states"] = {
            "Battery traction": _st("The battery runs the train.", line=False, battery="discharge", regen="battery"),
            "Charging under catenary": _st("The line feeds the train and charges the battery.", line_limit_kW="p_line_max",
                                           battery="charge", charge_kW="p_charge", regen="battery_then_line"),
            "Degraded": _st("Battery protected: the line alone where there is one.", line_limit_kW="p_line_max",
                            battery="idle", regen="line")}
        s["transitions"] = [_t(4, "*", "Degraded", "C4 or C3", 0),
                            _t(1, "Battery traction", "Charging under catenary", "C1", 10),
                            _t(2, "Charging under catenary", "Battery traction", "C2", 11, "T01"),
                            _t(5, "Degraded", "Battery traction", "C5 and not C3", 12)]
    elif kind == "catenary_backup":
        s["parameters"] = par(soc_high=(v["soc_high"], "%", "Charged"),
                              soc_again=(v["soc_high"] - v["hyst"], "%", "Charge again below"),
                              p_charge=(v["p_charge"], "kW", "Charging power from the line"))
        s["conditions"] = {"C1": _c("No catenary", "line_available", "==", False, hold=1),
                           "C2": _c("Catenary back", "line_available", "==", True, hold=1),
                           "C3": _c("Battery full", "soc", ">=", "soc_high"),
                           "C4": _c("Battery needs charge", "soc", "<", "soc_again")}
        s["initial"] = "Line only"
        s["states"] = {
            "Line only": _st("The line powers the train, battery idle.", battery="idle", regen="line"),
            "Battery only": _st("Section without catenary: the battery alone.", line=False, battery="discharge",
                                regen="battery"),
            "Line + charging": _st("The line powers the train and charges the battery.", battery="charge",
                                   charge_kW="p_charge", regen="battery_then_line")}
        s["transitions"] = [_t(1, ["Line only", "Line + charging"], "Battery only", "C1", 1),
                            _t(2, "Battery only", "Line + charging", "C2", 10),
                            _t(3, "Line + charging", "Line only", "C3", 11),
                            _t(4, "Line only", "Line + charging", "C4", 12, "T03")]
    elif kind == "diesel_battery":
        s["parameters"] = par(soc_high=(v["soc_high"], "%", "Charged"), soc_low=(v["soc_low"], "%", "Charge again below"),
                              soc_min=(v["soc_min"], "%", "Restart the diesel below"),
                              p_charge=(v["p_charge"], "kW", "Charging power from the diesel"), **hot)
        s["conditions"] = {"C1": _c("Battery needs charge", "soc", "<", "soc_low"),
                           "C2": _c("Battery full", "soc", ">=", "soc_high"),
                           "C3": _c("Stopped", "v_kmh", "<", 1, hold=10), "C4": _c("Moving", "v_kmh", ">=", 1),
                           "C5": _c("Battery low", "soc", "<", "soc_min"),
                           "C6": _c("Battery too hot", "t_batt", ">", "t_batt_max"),
                           "C7": _c("Battery cooled", "t_batt", "<", "t_batt_ok")}
        s["initial"] = "Diesel follow"
        s["states"] = {
            "Diesel follow": _st("The diesel follows the demand, the battery helps.", line=False, battery="discharge",
                                 diesel="follow", sources=["diesel", "battery"], regen="battery"),
            "Diesel + charging": _st("The diesel feeds the train and charges the battery.", line=False, battery="charge",
                                     charge_kW="p_charge", charge_from="diesel", diesel="follow", sources=["diesel"],
                                     regen="battery"),
            "Station, diesel off": _st("Stopped with the diesel off: the battery feeds everything.", line=False,
                                       battery="discharge", diesel="off", aux_from="battery", regen="battery"),
            "Degraded": _st("Battery protected: the diesel alone.", line=False, battery="idle", diesel="follow",
                            regen="none")}
        s["transitions"] = [_t(6, "*", "Degraded", "C6", 0),
                            _t(3, ["Diesel follow", "Diesel + charging"], "Station, diesel off", "C3 and not C5", 5),
                            _t(4, "Station, diesel off", "Diesel follow", "C4 or C5", 6, "T03"),
                            _t(1, "Diesel follow", "Diesel + charging", "C1", 10),
                            _t(2, "Diesel + charging", "Diesel follow", "C2", 11, "T01"),
                            _t(7, "Degraded", "Diesel follow", "C7", 12)]
    elif kind == "trimode":
        s["parameters"] = par(soc_high=(v["soc_high"], "%", "Charged"),
                              soc_again=(v["soc_high"] - v["hyst"], "%", "Charge again below"),
                              p_line_max=(v["p_line_max"], "kW", "Power taken from the catenary"),
                              p_charge=(v["p_charge"], "kW", "Charging power"), **hot)
        s["conditions"] = {"C1": _c("No catenary", "line_available", "==", False, hold=1),
                           "C2": _c("Catenary back", "line_available", "==", True, hold=1),
                           "C3": _c("Battery full", "soc", ">=", "soc_high"),
                           "C4": _c("Battery needs charge", "soc", "<", "soc_again"),
                           "C5": _c("Stopped", "v_kmh", "<", 1, hold=10), "C6": _c("Moving", "v_kmh", ">=", 1),
                           "C7": _c("Battery too hot", "t_batt", ">", "t_batt_max"),
                           "C8": _c("Battery cooled", "t_batt", "<", "t_batt_ok")}
        s["initial"] = "Line + charging"
        s["states"] = {
            "Line + charging": _st("The line powers the train and charges the battery.", line_limit_kW="p_line_max",
                                   battery="charge", charge_kW="p_charge", regen="battery_then_line"),
            "Line + battery boost": _st("The line powers the train, the battery helps above its limit.",
                                        line_limit_kW="p_line_max", battery="discharge", priority="line",
                                        regen="battery_then_line"),
            "Diesel + charging": _st("No catenary: the diesel feeds the train and charges the battery.", line=False,
                                     battery="charge", charge_kW="p_charge", charge_from="diesel", diesel="follow",
                                     sources=["diesel"], regen="battery"),
            "Diesel + battery": _st("No catenary: the diesel follows the demand, the battery helps.", line=False,
                                    battery="discharge", diesel="follow", sources=["diesel", "battery"], regen="battery"),
            "Station, diesel off": _st("No catenary, stopped: the battery feeds everything.", line=False,
                                       battery="discharge", diesel="off", aux_from="battery", regen="battery"),
            "Degraded": _st("Battery protected: line or diesel alone.", line_limit_kW="p_line_max", battery="idle",
                            diesel="follow", sources=["line", "diesel"], regen="line")}
        L = ["Line + charging", "Line + battery boost"]
        Dz = ["Diesel + charging", "Diesel + battery", "Station, diesel off"]
        s["transitions"] = [_t(7, "*", "Degraded", "C7", 0), _t(1, L, "Diesel + charging", "C1", 1),
                            _t(2, Dz, "Line + charging", "C2", 2),
                            _t(3, "Line + charging", "Line + battery boost", "C3", 10),
                            _t(4, "Line + battery boost", "Line + charging", "C4", 11, "T03"),
                            _t(5, ["Diesel + charging", "Diesel + battery"], "Station, diesel off", "C5", 12),
                            _t(6, "Station, diesel off", "Diesel + battery", "C6", 13, "T05"),
                            _t(9, "Diesel + charging", "Diesel + battery", "C3", 14),
                            _t(10, "Diesel + battery", "Diesel + charging", "C4", 15, "T09"),
                            _t(8, "Degraded", "Line + charging", "C8", 16)]
    else:
        s["parameters"] = {}
        s["initial"] = "Pure electric"
        s["states"] = {"Pure electric": _st("The line powers the train.", battery="idle", regen="line")}
        s["transitions"] = []
    return check(s)
