"""The state machine of an energy management strategy, run step by step with the battery (REQ-VEH-052).

:class:`Controller` is called by :meth:`simtool.battery.model.Battery.simulate` at every step with the SOC and the cell
temperature; it reads the other signals from the run, changes state when a transition holds and returns the power the
battery must give (W, > 0 discharge). It records the state, the line power and what no source covers."""
from __future__ import annotations

import math

import numpy as np

from .file import SIGNALS, compile_formula, source_order

INF = math.inf


def share_all(state: dict, D: float, line_ok: bool, val, gensets=(), battery: bool = True) -> dict:
    """Power of one step shared between the line, the diesel gensets and the battery (Appendix B with «Diesel»,
    REQ-VEH-058). ``D`` demand in kW (> 0 traction); ``gensets``: the working gensets
    (:class:`simtool.vehicle.genset.Genset`); ``battery=False`` when there is no battery (it gives and takes nothing).
    Returns ``line``, ``battery``, ``diesel`` (kW), ``left`` (> 0 traction power no source gives, < 0 braking power to
    the rheostat), ``notch`` (-1 stopped) and ``fuel_L_h``."""
    from ..vehicle.genset import share_notch
    L = (INF if state["line_limit_kW"] is None else float(val(state["line_limit_kW"]))) if line_ok else 0.0
    B = (INF if state["battery_limit_kW"] is None else float(val(state["battery_limit_kW"]))) if battery else 0.0
    mode = state["battery"] if battery else "idle"
    dm = state.get("diesel") or "off"
    if not gensets:
        dm = "off"
    fixed = None
    if dm == "notch":
        fixed = int(float(val(state.get("diesel_notch") or 0)))
    elif dm == "idle":
        fixed = 0
    # power the diesel can give at the DC link in this state (kW)
    if dm == "off":
        Dmax = 0.0
    else:
        k = gensets[0].top if dm == "follow" else fixed
        Dmax = sum(g.P_dc(k) for g in gensets) / 1e3
        if state.get("diesel_limit_kW") is not None:
            Dmax = min(Dmax, float(val(state["diesel_limit_kW"])))
    line = bat = dsl = 0.0
    if D >= 0:
        caps = {"line": L, "battery": B if mode == "discharge" else 0.0, "diesel": Dmax}
        rest = D
        for src in source_order(state):
            give = min(rest, caps.get(src, 0.0))
            if src == "line":
                line += give
            elif src == "battery":
                bat += give
            else:
                dsl += give
            rest -= give
        if mode == "charge":
            frm = state.get("charge_from") or "line"
            room = (L - line) if frm == "line" else (Dmax - dsl)
            ch = min(float(val(state["charge_kW"])), room, B) if room > 0 else 0.0
            bat = -ch
            if frm == "line":
                line += ch
            else:
                dsl += ch
        left = D - line - max(bat, 0.0) - dsl
        left = left if left > 1e-9 else 0.0
    else:
        R = -D
        rg = state["regen"]
        line_takes = R if line_ok else 0.0
        if rg == "battery":
            bat, line = min(R, B), 0.0
        elif rg == "line":
            bat, line = 0.0, line_takes
        elif rg == "battery_then_line":
            bat = min(R, B)
            line = min(R - bat, line_takes)
        elif rg == "line_then_battery":
            line = line_takes
            bat = min(R - line, B)
        left = R - bat - line
        line, bat, left = -line, -bat, (-left if left > 1e-9 else 0.0)
        if mode == "charge" and (state.get("charge_from") or "line") == "diesel" and Dmax > 0:
            ch = max(min(float(val(state["charge_kW"])), Dmax, B + bat), 0.0)   # the diesel keeps charging while braking
            bat -= ch
            dsl += ch
    if dm == "off":
        notch, fuel = -1, 0.0
    else:
        notch, given, fuel = share_notch(gensets, dsl * 1e3, fixed)
        if dm == "follow" and dsl <= 0:
            notch, given, fuel = share_notch(gensets, 0.0, 0)              # running, idle
    return {"line": line, "battery": bat, "diesel": dsl, "left": left, "notch": notch, "fuel_L_h": fuel}


def share(state: dict, D: float, line_ok: bool, val) -> tuple[float, float, float]:
    """Power of one step shared between the line and the battery (Appendix B). ``D`` demand in kW (> 0 traction),
    ``line_ok``: the line exists in this state and is available; ``val(x)`` the value of a number or parameter.
    Returns (line, battery, left) in kW: ``left`` > 0 is traction power no source gives, < 0 braking power to the
    rheostat. The same as :func:`share_all` without gensets."""
    r = share_all(state, D, line_ok, val)
    return r["line"], r["battery"], r["left"]


def no_catenary(text) -> list[tuple[float, float]]:
    """Sections without catenary of a case: «8-14; 20.5-21» (km) → [(8, 14), (20.5, 21)]. ``ValueError`` if wrong."""
    out = []
    for part in str(text or "").replace(",", ";").split(";"):
        p = part.strip()
        if not p:
            continue
        a, sep, b = p.partition("-")
        try:
            lo, hi = float(a), float(b)
        except ValueError:
            raise ValueError(f"Sections without catenary: «{p}» must be «from-to» in km (e.g. 8-14)") from None
        if not sep or hi <= lo:
            raise ValueError(f"Sections without catenary: «{p}» must be «from-to» with «to» after «from»")
        out.append((lo, hi))
    return sorted(out)


class Controller:
    """One run of a strategy. ``t`` (s), ``D_W`` (demand of this battery, W), ``v_kmh``, ``x_m`` are the series of the
    Performance run; ``gaps`` the sections without catenary in km."""

    def __init__(self, strategy: dict, t, D_W, v_kmh, x_m, gaps=(), gensets=(), battery: bool = True):
        self.gensets, self.battery = list(gensets), battery
        self.diesel = {"notch": -1, "p_diesel": 0.0, "diesel_on": False, "fuel_l": 0.0}
        self.t_prev = None
        self.s = strategy
        self.names = list(strategy["states"])
        self.par = {k: float(v["value"]) for k, v in strategy["parameters"].items()}
        names = set(SIGNALS) | set(self.par)
        self.tr = [(t_, compile_formula(t_["when"], names)) for t_ in sorted(strategy["transitions"], key=lambda x: x["priority"])]
        self.t, self.D = np.asarray(t, float), np.asarray(D_W, float) / 1e3
        self.v, self.x = np.asarray(v_kmh, float), np.asarray(x_m, float) / 1e3
        self.gaps = list(gaps)
        self.state, self.t_in = strategy["initial"], None
        self.log: list[dict] = []
        self.rec = {"k": [], "t": [], "state": [], "D": [], "line": [], "bat": [], "left": [], "line_available": [],
                    "diesel": [], "notch": [], "fuel": []}

    def val(self, v):
        return self.par[v] if isinstance(v, str) else v

    def line_available(self, x_km: float) -> bool:
        return not any(a <= x_km <= b for a, b in self.gaps)

    def __call__(self, k: int, tk: float, soc: float, T: float) -> float:
        """Power the battery must give in step ``k`` (W): the state machine is evaluated with the signals at ``tk``."""
        D = float(np.interp(tk, self.t, self.D))
        x = float(np.interp(tk, self.t, self.x))
        avail = self.line_available(x)
        if self.t_in is None:
            self.t_in = tk
        env = {"soc": soc * 100.0, "t_batt": T, "p_demand": D, "line_available": avail,
               "v_kmh": float(np.interp(tk, self.t, self.v)), "x_km": x, "t_s": tk - self.t[0],
               "time_in_state_s": tk - self.t_in, **self.diesel, **self.par}
        for t_, code in self.tr:
            if self.state not in t_["from"] and not ("*" in t_["from"] and t_["to"] != self.state):
                continue
            try:
                ok = eval(code, {"__builtins__": {}}, env)          # checked formula: names, numbers and operators only
            except ZeroDivisionError:
                raise ValueError(f"Strategy {self.s['name']}, transition {t_['id']}: division by zero at t = {tk:.1f} s") from None
            if ok:
                self.log.append({"t_s": float(tk - self.t[0]), "x_km": x, "id": t_["id"], "from": self.state, "to": t_["to"],
                                 "sysfd": t_["sysfd"], "soc_pct": None if math.isnan(soc) else float(soc) * 100.0})
                self.state, self.t_in = t_["to"], tk
                break
        st = self.s["states"][self.state]
        sh = share_all(st, D, st["line"] and avail, self.val, self.gensets, self.battery)
        line, bat, left = sh["line"], sh["battery"], sh["left"]
        dt = 0.0 if self.t_prev is None else tk - self.t_prev
        self.t_prev = tk
        d = self.diesel                                    # signals of the next step (REQ-VEH-058)
        d["fuel_l"] += sh["fuel_L_h"] * dt / 3600.0
        d["notch"], d["p_diesel"], d["diesel_on"] = sh["notch"], sh["diesel"], sh["notch"] >= 0
        r = self.rec
        r["k"].append(k); r["t"].append(tk); r["state"].append(self.names.index(self.state)); r["D"].append(D)
        r["line"].append(line); r["bat"].append(bat); r["left"].append(left); r["line_available"].append(avail)
        r["diesel"].append(sh["diesel"]); r["notch"].append(sh["notch"]); r["fuel"].append(sh["fuel_L_h"])
        return bat * 1e3

    def result(self, h: float) -> dict:
        """What the results show: state along the run, transitions, time and energies per state (kWh)."""
        r = {k: np.asarray(v, float) for k, v in self.rec.items()}
        idx = r["state"].astype(int) if len(r["state"]) else np.zeros(0, int)
        per = []
        for i, name in enumerate(self.names):
            m = idx == i
            kwh = lambda a: float(np.sum(a[m]) * h / 3600.0)        # kW × s → kWh
            per.append({"state": name, "sysfd": self.s["states"][name]["sysfd"], "time_s": float(np.sum(m) * h),
                        "E_line_kWh": kwh(np.clip(r["line"], 0, None)), "E_line_regen_kWh": kwh(np.clip(-r["line"], 0, None)),
                        "E_diesel_kWh": kwh(np.clip(r["diesel"], 0, None)),
                        "fuel_L": float(np.sum(r["fuel"][m]) * h / 3600.0),
                        "E_battery_out_kWh": kwh(np.clip(r["bat"], 0, None)), "E_battery_in_kWh": kwh(np.clip(-r["bat"], 0, None)),
                        "E_not_supplied_kWh": kwh(np.clip(r["left"], 0, None)), "E_rheostat_kWh": kwh(np.clip(-r["left"], 0, None))})
        tot = {k: sum(p[k] for p in per) for k in per[0] if k not in ("state", "sysfd")} if per else {}
        notes = []
        if tot.get("E_not_supplied_kWh", 0) > 1e-6:
            notes.append(f"Strategy {self.s['name']}: {tot['E_not_supplied_kWh']:.2f} kWh of traction power not supplied "
                         "by the sources of the state (line limit, no line, diesel off or battery idle)")
        from .file import uses_diesel
        diesel = None
        if uses_diesel(self.s):
            from ..vehicle.genset import summarise
            if not self.gensets:
                notes.append(f"Strategy {self.s['name']} runs the diesel but the architecture has no working genset in "
                             "this mode: the diesel gives nothing")
            else:
                n = len(r["t"])
                diesel = summarise(self.gensets, r["t"], np.clip(r["diesel"], 0, None) * 1e3, r["notch"].astype(int),
                                   np.clip(r["diesel"], 0, None) * 1e3, r["fuel"]) if n else None
        return {"name": self.s["name"], "states": self.names, "state": idx, "P_line": r["line"], "P_strategy_left": r["left"],
                "P_diesel": r["diesel"], "notch": r["notch"], "diesel": diesel,
                "line_available": r["line_available"].astype(bool), "transitions": self.log, "per_state": per, "totals": tot,
                "sysfd": self.s.get("sysfd") or {}, "notes": notes, "initial": self.s["initial"]}


def run_alone(strategy: dict, t, D_W, v_kmh, x_m, gaps=(), gensets=(), dt: float = 0.5) -> dict:
    """The state machine run without a traction battery (REQ-VEH-058: a hybrid of line and diesel): at every step of
    ``dt`` it shares the demand between the line and the gensets; ``soc`` and ``t_batt`` are not numbers (a transition
    that reads them never holds)."""
    t = np.asarray(t, float)
    ctrl = Controller(strategy, t, D_W, v_kmh, x_m, gaps, gensets, battery=False)
    n = max(int(math.ceil((t[-1] - t[0]) / dt - 1e-9)), 1)
    h = (t[-1] - t[0]) / n
    for k in range(n):
        ctrl(k, float(t[0] + (k + 0.5) * h), math.nan, math.nan)
    return ctrl.result(h)
