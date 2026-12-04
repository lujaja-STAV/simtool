"""The state machine of an energy management strategy, run step by step with the battery (REQ-VEH-052).

:class:`Controller` is called by :meth:`simtool.battery.model.Battery.simulate` at every step with the SOC and the cell
temperature; it reads the other signals from the run, changes state when a transition holds and returns the power the
battery must give (W, > 0 discharge). It records the state, the line power and what no source covers."""
from __future__ import annotations

import math

import numpy as np

from .file import SIGNALS, compile_formula

INF = math.inf


def share(state: dict, D: float, line_ok: bool, val) -> tuple[float, float, float]:
    """Power of one step shared between the line and the battery (Appendix B). ``D`` demand in kW (> 0 traction),
    ``line_ok``: the line exists in this state and is available; ``val(x)`` the value of a number or parameter.
    Returns (line, battery, left) in kW: ``left`` > 0 is traction power no source gives, < 0 braking power to the
    rheostat."""
    L = (INF if state["line_limit_kW"] is None else float(val(state["line_limit_kW"]))) if line_ok else 0.0
    B = INF if state["battery_limit_kW"] is None else float(val(state["battery_limit_kW"]))
    mode = state["battery"]
    if D >= 0:
        if mode == "discharge" and state["priority"] == "battery":
            bat = min(D, B)
            line = min(D - bat, L)
        else:
            line = min(D, L)
            bat = min(D - line, B) if mode == "discharge" else 0.0
            if mode == "charge":
                room = L - line
                bat = -min(float(val(state["charge_kW"])), room, B) if room > 0 else 0.0
                line -= bat                  # the line also gives the charging power
        left = D - line - max(bat, 0.0)
        return line, bat, (left if left > 1e-9 else 0.0)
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
    else:
        bat, line = 0.0, 0.0
    left = R - bat - line
    return -line, -bat, (-left if left > 1e-9 else 0.0)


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

    def __init__(self, strategy: dict, t, D_W, v_kmh, x_m, gaps=()):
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
        self.rec = {"k": [], "t": [], "state": [], "D": [], "line": [], "bat": [], "left": [], "line_available": []}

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
               "time_in_state_s": tk - self.t_in, **self.par}
        for t_, code in self.tr:
            if self.state not in t_["from"] and not ("*" in t_["from"] and t_["to"] != self.state):
                continue
            try:
                ok = eval(code, {"__builtins__": {}}, env)          # checked formula: names, numbers and operators only
            except ZeroDivisionError:
                raise ValueError(f"Strategy {self.s['name']}, transition {t_['id']}: division by zero at t = {tk:.1f} s") from None
            if ok:
                self.log.append({"t_s": float(tk - self.t[0]), "x_km": x, "id": t_["id"], "from": self.state, "to": t_["to"],
                                 "sysfd": t_["sysfd"], "soc_pct": float(soc) * 100.0})
                self.state, self.t_in = t_["to"], tk
                break
        st = self.s["states"][self.state]
        line, bat, left = share(st, D, st["line"] and avail, self.val)
        r = self.rec
        r["k"].append(k); r["t"].append(tk); r["state"].append(self.names.index(self.state)); r["D"].append(D)
        r["line"].append(line); r["bat"].append(bat); r["left"].append(left); r["line_available"].append(avail)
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
                        "E_battery_out_kWh": kwh(np.clip(r["bat"], 0, None)), "E_battery_in_kWh": kwh(np.clip(-r["bat"], 0, None)),
                        "E_not_supplied_kWh": kwh(np.clip(r["left"], 0, None)), "E_rheostat_kWh": kwh(np.clip(-r["left"], 0, None))})
        tot = {k: sum(p[k] for p in per) for k in per[0] if k not in ("state", "sysfd")} if per else {}
        notes = []
        if tot.get("E_not_supplied_kWh", 0) > 1e-6:
            notes.append(f"Strategy {self.s['name']}: {tot['E_not_supplied_kWh']:.2f} kWh of traction power not supplied "
                         "by the sources of the state (line limit, no line or battery idle)")
        return {"name": self.s["name"], "states": self.names, "state": idx, "P_line": r["line"], "P_strategy_left": r["left"],
                "line_available": r["line_available"].astype(bool), "transitions": self.log, "per_state": per, "totals": tot,
                "sysfd": self.s.get("sysfd") or {}, "notes": notes, "initial": self.s["initial"]}
