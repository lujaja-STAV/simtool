"""Auxiliary balance module (REQ-AUX-*): loads fed by the auxiliary converters of the architecture."""
from .model import combinations, converters, evaluate, evaluate_all, feeding, validate

__all__ = ["combinations", "converters", "default_auxiliaries", "evaluate", "evaluate_all", "example_auxiliaries",
           "feeding", "sync_buses", "validate"]


def sync_buses(project: dict) -> dict:
    """One main bus section per auxiliary converter of the architecture (kept if it exists).

    New sections take the cars nearest to their converter, so that every car has one."""
    from ..vehicle.layout import car_names
    aux = project.setdefault("auxiliaries", {})
    for k, v in (("buses", []), ("couplers", []), ("systems", []), ("loads", []), ("modes", []), ("cases", []), ("factors", {})):
        if not isinstance(aux.get(k), type(v)):
            aux[k] = v
    convs = converters(project)
    ncar = len(car_names((project.get("vehicle") or {}).get("layout"))) or 1
    have = {b.get("converter") for b in aux["buses"]}
    for c in convs:
        if c["id"] in have:
            continue
        aux["buses"].append({"id": f"BUS_{c['id']}", "name": f"3×{int(c['U_V'])} VAC · {c['name']}", "converter": c["id"],
                             "voltage_V": c["U_V"], "phases": 3, "cars": []})
    mains = [b for b in aux["buses"] if b.get("converter")]
    if mains and not any(b.get("cars") for b in mains):
        cpos = {c["id"]: c["car"] for c in convs}
        for car in range(1, ncar + 1):
            best = min(mains, key=lambda b: abs(cpos.get(b["converter"], 1) - car))
            best.setdefault("cars", []).append(car)
    if not aux["modes"]:
        aux["modes"] = [{"id": "normal", "name": "Normal", "converters_out": [], "couplers": {}}]
    if not aux["cases"]:
        aux["cases"] = [{"id": "nominal", "name": "Nominal"}]
    return aux


def default_auxiliaries(project: dict) -> dict:
    project["auxiliaries"] = {}
    return sync_buses(project)


def example_auxiliaries(project: dict) -> dict:
    """Generic example for the example project: two converters, a coupler, groups, a 230 V sub-bus."""
    convs = converters(project)
    a, b = (convs + convs)[:2] if convs else ({"id": "aux1", "U_V": 400}, {"id": "aux2", "U_V": 400})
    L = lambda i, name, system, units, P, cos, **kw: {"id": i, "name": name, "system": system,
                                                      "units": {str(k): v for k, v in units.items()}, "P_W": P,
                                                      "cos_phi": cos, "source": kw.pop("source", "Example value"), **kw}
    S = lambda i, parent, name, qty, P, cos, **kw: {"id": i, "name": name, "parent": parent, "qty": qty, "P_W": P,
                                                    "cos_phi": cos, "source": "Example value", **kw}
    aux = {
        "buses": [
            {"id": "BUS1", "name": "3×400 VAC · AUX 1", "converter": a["id"], "voltage_V": 400, "phases": 3, "cars": [1, 2]},
            {"id": "BUS2", "name": "3×400 VAC · AUX 2", "converter": b["id"], "voltage_V": 400, "phases": 3, "cars": [3]},
            {"id": "SOCK1", "name": "230 VAC sockets", "parent": "BUS1", "transformer": True, "voltage_V": 230, "phases": 1,
             "car": 1},
            {"id": "HV3", "name": "HVAC feeder car C", "parent": "BUS2", "transformer": False, "voltage_V": 400, "phases": 3,
             "car": 3},
        ],
        "couplers": [{"id": "K1", "name": "K_AUX 1", "a": "BUS1", "b": "BUS2", "car": 2}],
        "systems": ["Powertrain", "Brake equipment", "HVAC", "Lighting and comfort", "Low voltage"],
        "loads": [
            L("L1", "Motor converter cooling fan", "Powertrain", {1: 1, 3: 1}, 1800, 0.82),
            L("L2", "Brake resistor fan", "Powertrain", {2: 1}, 2500, 0.85),
            L("L3", "Converter cooling fan (AUX 1)", "Powertrain", {1: 1}, 400, 0.8, internal=True, converter=a["id"]),
            L("L4", "Converter cooling fan (AUX 2)", "Powertrain", {3: 1}, 400, 0.8, internal=True, converter=b["id"]),
            L("L5", "Hydraulic brake unit pump", "Brake equipment", {1: 1, 2: 1, 3: 1}, 750, 0.8),
            {"id": "G1", "name": "Saloon HVAC unit", "system": "HVAC", "group": True, "units": {"1": 1, "2": 1, "3": 1},
             "bus": {"3": "HV3"}, "location": "roof"},
            S("L6", "G1", "Compressor", 2, 6500, 0.86),
            S("L7", "G1", "Heater bank", 2, 5000, 1.0),
            S("L8", "G1", "Supply fan", 1, 1100, 0.8),
            {"id": "G2", "name": "Cab HVAC unit", "system": "HVAC", "group": True, "units": {"1": 1, "3": 1},
             "location": "cab"},
            S("L9", "G2", "Compressor", 1, 2500, 0.86),
            S("L10", "G2", "Heater", 1, 2000, 1.0),
            L("L11", "Saloon lighting", "Lighting and comfort", {1: 1, 2: 1, 3: 1}, 600, 0.95, location="saloon"),
            L("L12", "Floor heating", "Lighting and comfort", {1: 1, 2: 1, 3: 1}, 1500, 1.0, location="saloon"),
            L("L13", "Service sockets 230 V", "Lighting and comfort", {1: 2}, 300, 0.95, bus={"1": "SOCK1"}, location="cab"),
            L("L14", "Battery charger input", "Low voltage", {3: 1}, 12000, 0.95, to_battery=True),
        ],
        "modes": [
            {"id": "normal", "name": "Normal", "converters_out": [], "couplers": {"K1": "open"}},
            {"id": "aux1_out", "name": "AUX 1 out", "converters_out": [a["id"]], "couplers": {"K1": "closed"}},
            {"id": "aux2_out", "name": "AUX 2 out", "converters_out": [b["id"]], "couplers": {"K1": "closed"}},
        ],
        "cases": [{"id": "summer", "name": "Summer"}, {"id": "winter", "name": "Winter"},
                  {"id": "preheat", "name": "Pre-heating"}],
        "factors": {},
    }
    f = aux["factors"]
    allc = {"1": None, "2": None, "3": None}

    def setf(case, load, val, cars=("1", "2", "3")):
        f.setdefault(f"normal|{case}", {}).setdefault(load, {}).update({c: val for c in cars})
    for load, (su, wi, pr) in {"L6": (1.0, 0, 0), "L7": (0, 0.7, 1.0), "L8": (1.0, 1.0, 1.0), "L9": (1.0, 0, 0),
                               "L10": (0, 0.8, 1.0), "L12": (0, 1.0, 1.0), "L11": (1.0, 1.0, 0.3), "L1": (1.0, 0.8, 0.2),
                               "L2": (0.6, 0.4, 0), "L13": (0.3, 0.3, 0.5), "L14": (1.0, 1.0, 1.0)}.items():
        setf("summer", load, su)
        setf("winter", load, wi)
        setf("preheat", load, pr)
    del allc
    project["auxiliaries"] = aux
    return aux
