"""The state machine of an energy management strategy, run step by step with the battery (REQ-VEH-052).

:class:`Controller` is called by :meth:`simtool.battery.model.Battery.simulate` at every step with the SOC and the cell
temperature; it reads the other signals from the run, changes state when a transition holds and returns the power the
battery must give (W, > 0 discharge). It records the state, the line power and what no source covers."""
from __future__ import annotations

import math

import numpy as np

from .file import SIGNALS, compile_formula, source_order

INF = math.inf


def share_all(state: dict, D: float, line_ok: bool, val, gensets=(), battery: bool = True, w: float = 1.0,
              aux: float = 0.0) -> dict:
    """Power of one step shared between the line, the diesel gensets and the battery (Appendix B with «Diesel»,
    REQ-VEH-058). ``D`` demand in kW (> 0 traction); ``gensets``: the working gensets
    (:class:`simtool.vehicle.genset.Genset`); ``battery=False`` when there is no battery (it gives and takes nothing).
    Returns ``line``, ``battery``, ``diesel`` (kW), ``left`` (> 0 traction power no source gives, < 0 braking power to
    the rheostat), ``notch`` (-1 stopped) and ``fuel_L_h``.

    ``w``: share of one battery in the vehicle (REQ-VEH-085): the limits and powers of the state are multiplied by it.
    ``aux``: auxiliary power of the step (kW, part of ``D``): with ``aux_from`` other than ``traction`` that source gives
    it first (REQ-VEH-086); ``aux_given`` says how much it gave."""
    from ..vehicle.genset import share_notch
    L = (INF if state["line_limit_kW"] is None else float(val(state["line_limit_kW"])) * w) if line_ok else 0.0
    B = (INF if state["battery_limit_kW"] is None else float(val(state["battery_limit_kW"])) * w) if battery else 0.0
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
            Dmax = min(Dmax, float(val(state["diesel_limit_kW"])) * w)
    line = bat = dsl = 0.0
    af, a = state.get("aux_from") or "traction", 0.0     # REQ-VEH-086: the auxiliaries from one source first
    if af != "traction" and aux > 0:
        if af == "line" and L > 0:
            a = min(aux, L)
            L -= a
        elif af == "battery" and battery and B > 0:
            a = min(aux, B)
            B -= a
        elif af == "diesel" and Dmax > 0:
            a = min(aux, Dmax)
            Dmax -= a
        D -= a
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
            ch = min(float(val(state["charge_kW"])) * w, room, B) if room > 0 else 0.0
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
            ch = max(min(float(val(state["charge_kW"])) * w, Dmax, B + bat), 0.0)   # the diesel keeps charging while braking
            bat -= ch
            dsl += ch
    if a > 0:                                            # the source of the auxiliaries gives them too
        if af == "line":
            line += a
        elif af == "battery":
            bat += a
        else:
            dsl += a
    if dm == "off":
        notch, fuel = -1, 0.0
    else:
        notch, given, fuel = share_notch(gensets, dsl * 1e3, fixed)
        if dm == "follow" and dsl <= 0:
            notch, given, fuel = share_notch(gensets, 0.0, 0)              # running, idle
    return {"line": line, "battery": bat, "diesel": dsl, "left": left, "notch": notch, "fuel_L_h": fuel, "aux_given": a}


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


def line_voltage(text) -> list[tuple[float, float, float]]:
    """Voltage of the line by section of a case (REQ-VEH-085): «0-8: 750; 8-14: 600» (km: V) → [(0, 8, 750), (8, 14, 600)].
    ``ValueError`` if wrong."""
    out = []
    for part in str(text or "").replace(",", ";").split(";"):
        p = part.strip()
        if not p:
            continue
        sec, sep, v = p.partition(":")
        a, dash, b = sec.partition("-")
        try:
            lo, hi, u = float(a), float(b), float(v)
        except ValueError:
            raise ValueError(f"Line voltage by section: «{p}» must be «from-to: volts» (e.g. 8-14: 600)") from None
        if not sep or not dash or hi <= lo or u < 0:
            raise ValueError(f"Line voltage by section: «{p}» must be «from-to: volts» with «to» after «from»")
        out.append((lo, hi, u))
    return sorted(out)


_OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
        "==": lambda a, b: a == b, "!=": lambda a, b: a != b}


class Controller:
    """One run of a strategy. ``t`` (s), ``D_W`` (demand of this battery, W), ``v_kmh``, ``x_m`` are the series of the
    Performance run; ``gaps`` the sections without catenary in km."""

    def __init__(self, strategy: dict, t, D_W, v_kmh, x_m, gaps=(), gensets=(), battery: bool = True, batteries=None,
                 weights=None, aux_W=None, u_sections=(), u_nominal: float = math.nan):
        """``batteries``: ids of the traction batteries run together (one state machine for the vehicle, REQ-VEH-085),
        ``weights`` their shares of ``D_W`` (sum 1); ``aux_W`` the auxiliary power within ``D_W``; ``u_sections`` the
        voltage of the line by section (km, km, V) and ``u_nominal`` the voltage elsewhere."""
        self.gensets, self.battery = list(gensets), battery
        self.bats = list(batteries) if batteries is not None else (["_"] if battery else [])
        self.w = list(weights) if weights is not None else [1.0 / len(self.bats)] * len(self.bats) if self.bats else []
        self.p_prev = {b: 0.0 for b in self.bats}
        self.diesel = {"notch": -1, "p_diesel": 0.0, "diesel_on": False, "fuel_l": 0.0}
        self.t_prev = None
        self.s = strategy
        self.names = list(strategy["states"])
        self.par = {k: float(v["value"]) for k, v in strategy["parameters"].items()}
        self.conds = strategy.get("conditions") or {}
        for cid, c in self.conds.items():
            for it in c["items"]:
                if it.get("of") and it["of"] not in self.bats:
                    raise ValueError(f"Strategy {strategy['name']}, condition {cid} ({c['name']}): the traction battery "
                                     f"«{it['of']}» is not in the architecture")
        self.since: dict[str, float] = {}
        names = set(SIGNALS) | set(self.par) | set(self.conds)
        self.tr = [(t_, compile_formula(t_["when"], names)) for t_ in sorted(strategy["transitions"], key=lambda x: x["priority"])]
        self.t, self.D = np.asarray(t, float), np.asarray(D_W, float) / 1e3
        self.aux = np.zeros_like(self.t) if aux_W is None else np.asarray(aux_W, float) / 1e3
        self.v, self.x = np.asarray(v_kmh, float), np.asarray(x_m, float) / 1e3
        self.gaps = list(gaps)
        self.u_sec, self.u_nom = list(u_sections), float(u_nominal)
        self.state, self.t_in = strategy["initial"], None
        self.log: list[dict] = []
        self.rec = {"k": [], "t": [], "state": [], "D": [], "line": [], "bat": [], "left": [], "line_available": [],
                    "diesel": [], "notch": [], "fuel": [], "aux": [], "aux_fb": []}

    def val(self, v):
        return self.par[v] if isinstance(v, str) else v

    def line_available(self, x_km: float) -> bool:
        return not any(a <= x_km <= b for a, b in self.gaps)

    def u_line(self, x_km: float) -> float:
        for a, b, u in self.u_sec:
            if a <= x_km <= b:
                return u
        return self.u_nom

    def _cond(self, cid: str, c: dict, env: dict, socs: dict, Ts: dict, tk: float) -> bool:
        """A named condition at ``tk`` (REQ-VEH-081): its checks, all or any, held for ``hold_s``."""
        res = []
        for it in c["items"]:
            sig, of = it["signal"], it.get("of")
            if of:
                v = {"soc": socs[of] * 100.0, "t_batt": Ts[of], "p_batt": self.p_prev[of]}[sig]
            else:
                v = env[sig]
            ref = self.val(it["value"]) if not isinstance(it["value"], bool) else it["value"]
            res.append(bool(_OPS[it["op"]](v, ref)))
        raw = all(res) if c["match"] == "all" else any(res)
        if not raw:
            self.since.pop(cid, None)
            return False
        t0 = self.since.setdefault(cid, tk)
        return tk - t0 >= c["hold_s"] - 1e-9

    def __call__(self, k: int, tk: float, soc: float, T: float) -> float:
        """Power the battery must give in step ``k`` (W) when the strategy runs with one battery."""
        if not self.bats:
            self.step(k, tk, {}, {})
            return 0.0
        b = self.bats[0]
        return self.step(k, tk, {b: soc}, {b: T})[b]

    def step(self, k: int, tk: float, socs: dict, Ts: dict) -> dict:
        """Power each battery must give in step ``k`` (W): the state machine of the vehicle is evaluated with the signals
        at ``tk`` (``socs`` 0-1 and ``Ts`` °C of every battery at the start of the step)."""
        D = float(np.interp(tk, self.t, self.D))
        A = float(np.interp(tk, self.t, self.aux))
        x = float(np.interp(tk, self.t, self.x))
        avail = self.line_available(x)
        if self.t_in is None:
            self.t_in = tk
        sv = [v for v in socs.values() if not math.isnan(v)]
        tv = [v for v in Ts.values() if not math.isnan(v)]
        env = {"soc": min(sv) * 100.0 if sv else math.nan, "t_batt": max(tv) if tv else math.nan, "p_demand": D,
               "line_available": avail, "v_kmh": float(np.interp(tk, self.t, self.v)), "x_km": x, "t_s": tk - self.t[0],
               "time_in_state_s": tk - self.t_in, "p_batt": sum(self.p_prev.values()), "u_line": self.u_line(x),
               "p_aux": A, **self.diesel, **self.par}
        for cid, c in self.conds.items():
            env[cid] = self._cond(cid, c, env, socs, Ts, tk)
        soc = env["soc"] / 100.0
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
        line_ok = st["line"] and avail
        if self.bats:
            parts = [share_all(st, D * w, line_ok, self.val, self.gensets, True, w, A * w) for w in self.w]
        else:
            parts = [share_all(st, D, line_ok, self.val, self.gensets, False, 1.0, A)]
        line = sum(p["line"] for p in parts)
        bat = sum(p["battery"] for p in parts)
        left = sum(p["left"] for p in parts)
        given = sum(p["aux_given"] for p in parts)
        sh = parts[0]
        dsl, fuel = sum(p["diesel"] for p in parts), sum(p["fuel_L_h"] for p in parts)
        dt = 0.0 if self.t_prev is None else tk - self.t_prev
        self.t_prev = tk
        d = self.diesel                                    # signals of the next step (REQ-VEH-058)
        d["fuel_l"] += fuel * dt / 3600.0
        d["notch"], d["p_diesel"], d["diesel_on"] = sh["notch"], dsl, sh["notch"] >= 0
        r = self.rec
        r["k"].append(k); r["t"].append(tk); r["state"].append(self.names.index(self.state)); r["D"].append(D)
        r["line"].append(line); r["bat"].append(bat); r["left"].append(left); r["line_available"].append(avail)
        r["diesel"].append(dsl); r["notch"].append(sh["notch"]); r["fuel"].append(fuel); r["aux"].append(A)
        r["aux_fb"].append((st.get("aux_from") or "traction") != "traction" and A > 0 and given < A - 1e-6)
        out = {}
        for b, p in zip(self.bats, parts):
            self.p_prev[b] = p["battery"]
            out[b] = p["battery"] * 1e3
        return out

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
                        "E_aux_kWh": kwh(r["aux"]), "aux_fallback_s": float(np.sum(r["aux_fb"][m]) * h),
                        "E_not_supplied_kWh": kwh(np.clip(r["left"], 0, None)), "E_rheostat_kWh": kwh(np.clip(-r["left"], 0, None))})
        tot = {k: sum(p[k] for p in per) for k in per[0] if k not in ("state", "sysfd")} if per else {}
        notes = []
        if tot.get("E_not_supplied_kWh", 0) > 1e-6:
            notes.append(f"Strategy {self.s['name']}: {tot['E_not_supplied_kWh']:.2f} kWh of traction power not supplied "
                         "by the sources of the state (line limit, no line, diesel off or battery idle)")
        fb = tot.get("aux_fallback_s", 0.0)
        if fb > 0:
            notes.append(f"Strategy {self.s['name']}: during {fb:.0f} s the source chosen for the auxiliaries could not give "
                         "them: they went with traction")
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
