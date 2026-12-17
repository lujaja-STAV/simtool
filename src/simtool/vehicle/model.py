"""Vehicle capability in one operating condition: mode, load case and adhesion.

Built from the architecture (motors, converters, brakes, pantographs) and the
vehicle data (layout, axle masses, running resistance). All forces in N,
speeds in m/s, masses in kg.

Adhesion is checked per axle: the effort of a motored axle (traction or
electric brake) is at most μ·m_axle·g, m_axle being its static mass or its dynamic mass (static + rotating) as the
project chooses (REQ-VEH-096); the friction brake of a bogie adds
effort up to its own maximum and up to the adhesion left on its axles.
Running resistance (Davis): R(v) = A + B·v + C·v² with v in km/h.
Towed load (REQ-PERF-064): wagons without traction hauled by the vehicle. It adds a static mass (gradient and curve
forces) and a dynamic mass (inertia), and its own Davis law, R = m_static·g·(A + B·v + C·v²) with A in N/kN, B in
N/kN per km/h and C in N/kN per (km/h)², added to that of the vehicle. It adds no adhesion and no brake capacity. With
n vehicles in multiple traction all of them pull the whole load: each one is given 1/n of it, so that the motion of
one vehicle is the motion of the train (the results are scaled by n, REQ-PERF-056).
Curve resistance (Röckl, standard gauge): r = 650/(R − 55) N/kN for R ≥ 300 m,
500/(R − 30) N/kN for 50 ≤ R < 300 m; below 50 m the 50 m value is used. A running resistance formula with its own
curve term (Kb/r)·m·g replaces Röckl (REQ-VEH-098, ``resistance.py``); the Davis law above is then the formula expanded
in powers of v for the static mass of the load case.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .layout import G, adhesion_mass, axles_of, masses
from .powertrain import CONDITION_LABELS, Graph, availability, condition_sources, drives

KMH = 3.6


def default_mode() -> dict:
    return {"id": "normal", "name": "Normal", "failed": [], "traction_boost": False, "brake_boost": False,
            "v_max_kmh": None}


def find_mode(vehicle: dict, mode_id: str | None) -> dict:
    modes = vehicle.get("modes") or [default_mode()]
    if not mode_id:
        return modes[0]
    for m in modes:
        if m.get("id") == mode_id:
            return m
    raise ValueError(f"Unknown mode {mode_id} (defined: {', '.join(m.get('id', '?') for m in modes)})")


@dataclass
class Capability:
    name: str
    load: str
    mode: dict
    m: float                    # static mass
    m_eq: float                 # equivalent mass
    A: float
    B: float
    C: float
    drives_tr: list             # [(drive, adhesion limit N)]
    drives_rg: list
    drives_rh: list
    drives_all: list            # every motor, healthy reference for brake blending
    inverters: dict
    friction: list              # [(F_max N, adhesion limit N, [motored axle ids on the bogie])]
    mu_t: float
    mu_b: float
    n_pant: int
    I_pant: float               # A per pantograph
    U_line: float
    P_chopper: float            # W
    v_max: float                # m/s
    towed_m: float = 0.0        # towed static mass, share of this vehicle (kg)
    towed_m_eq: float = 0.0     # towed dynamic mass, share of this vehicle (kg)
    # power source condition (REQ-PERF-065/066); None: the line, as before, and no power limit in the static checks
    source: str | None = None
    line_ok: bool = True        # a working pantograph is a source of the condition
    P_ess: float = 0.0          # W the batteries of the condition can give at the DC link
    P_ess_in: float = 0.0       # W they can take (regenerative braking)
    P_diesel: float = 0.0       # W the gensets of the condition give at the DC link in their highest notch
    source_notes: tuple = ()    # why a source of the condition gives less (no model, no ESC…)
    gensets: tuple = ()         # working gensets of the condition (simtool.vehicle.genset.Genset)
    curve_kb: float | None = None   # REQ-VEH-098: Kb (m) of the formula; None = Röckl
    line_voltage: tuple = ()        # REQ-VEH-100: ((U_V, power factor, effort factor), …); () = no reduction
    lv_brake: tuple = ()            # REQ-VEH-101: ((U_V, fraction of the reference), …) of the electric brake to the line
    lv_chopper: tuple = ()          # … of the brake chopper
    lv_aux: tuple = ()              # … share of the auxiliary power still fed
    P_ref_set: float | None = None  # reference (100 %) entered by hand (W); None = calculated (P_ref)
    U_eval: float | None = None     # REQ-PERF-105: line voltage of a static check (None = nominal, no reduction)

    @property
    def P_sources(self) -> float:
        """Power the sources of the condition can give at the DC link (W); infinite while the line is a source (its
        limits are those of the case: current limit and voltage)."""
        return math.inf if self.line_ok else self.P_ess + self.P_diesel

    # ------------------------------------------------------------ resistances
    def resistance(self, v):
        vk = np.asarray(v, float) * KMH
        return self.A + self.B * vk + self.C * vk ** 2

    def grade_force(self, permil):
        return self.m * G * np.asarray(permil, float) / 1000

    def curve_force(self, radius):
        R = np.asarray(radius, float)
        if self.curve_kb is not None:                   # REQ-VEH-098: (Kb/r)·m·g of the formula replaces Röckl
            with np.errstate(divide="ignore", invalid="ignore"):
                r = np.where((R > 0) & np.isfinite(R), self.curve_kb / np.where(R > 0, R, 1.0), 0.0)
            return self.m * G * r
        with np.errstate(divide="ignore", invalid="ignore"):
            Rc = np.maximum(R, 50.0)
            r = np.where(Rc >= 300, 650 / (Rc - 55), 500 / (Rc - 30))
        r = np.where((R > 0) & np.isfinite(R), r, 0.0)
        return self.m * G * r / 1000

    # ------------------------------------------------------------ efforts
    def _sum(self, items, v, kind, k_torque: float = 1.0, k_power: float = 1.0):
        v = np.asarray(v, float)
        F = np.zeros_like(v)
        by_inv = {}
        for d, lim in items:
            f = np.minimum(d.force(v, kind, k_torque, k_power), lim)
            by_inv.setdefault(d.inverter, []).append((d, f))
        for inv, lst in by_inv.items():
            f_inv = sum(f for _, f in lst)
            P_max = (self.inverters.get(inv) or {}).get("P_max", 0) if inv else 0
            if P_max > 0 and kind.startswith("traction"):
                eta = np.mean([d.eta_motor * d.eta_gear for d, _ in lst])
                f_inv = np.minimum(f_inv, P_max * eta / np.maximum(v, 1e-6))
            F = F + f_inv
        return F

    def line_factors(self, U: float | None) -> tuple[float, float]:
        """(power factor, effort factor) of the traction at the line voltage U (REQ-VEH-100); (1, 1) for U None."""
        from .linevoltage import factors
        return factors(self.line_voltage, U)

    # ------------------------------------------------------------ line voltage diagram (REQ-VEH-101)
    @property
    def P_ref(self) -> float:
        """Reference (100 %) of the line voltage diagram (W): entered by hand, else the peak traction power at the
        wheel of every traction motor (no adhesion limit, cut by the inverter ratings)."""
        return float(self.P_ref_set) if self.P_ref_set else self.P_ref_calc()

    def P_ref_calc(self) -> float:
        """Peak traction power at the wheel of every traction motor (W), as calculated for the reference."""
        if getattr(self, "_P_ref", None) is None:
            ds = [(d, math.inf) for d, _ in self.drives_all]
            vm = max([d.v_max for d, _ in ds] or [1.0])
            v = np.linspace(0.05, vm, 1500)
            self._P_ref = float(np.max(self._sum(ds, v, "traction") * v)) if ds else 0.0
        return self._P_ref

    @staticmethod
    def _frac(curve: tuple, U) -> float | None:
        from .linevoltage import at
        return at(curve, U) if curve else None

    def brake_line_max(self, U) -> float:
        """Electric brake power that can go back to the line at the voltage U, at the DC link (W; inf = no limit)."""
        f = self._frac(self.lv_brake, U)
        return math.inf if f is None else f * self.P_ref * self.eta_brake

    def chopper_max(self, U) -> float:
        """Power the brake chopper can take at the voltage U (W): its rating, cut by the chopper curve."""
        f = self._frac(self.lv_chopper, U)
        return self.P_chopper if f is None else min(self.P_chopper, f * self.P_ref)

    def aux_factor(self, U) -> float:
        """Share of the auxiliary power still fed at the voltage U (1 without an auxiliary curve)."""
        f = self._frac(self.lv_aux, U)
        return 1.0 if f is None else f

    def traction(self, v, U: float | None = None):
        """Traction effort (N) at the speeds v (m/s). ``U``: line voltage (V) that feeds the motors; the table of the
        vehicle reduces the envelope at that voltage (REQ-VEH-100). None = no reduction (nominal voltage), or the
        voltage of a static check (``U_eval``, REQ-PERF-105)."""
        if U is None:
            U = self.U_eval
        kind = "traction_boost" if self.mode.get("traction_boost") else "traction"
        kp, ke = self.line_factors(U)
        F = self._sum(self.drives_tr, v, kind, ke, kp)
        if self.source is not None and math.isfinite(self.P_sources):     # REQ-PERF-066: F ≤ P_sources·η / v
            F = np.minimum(F, self.P_sources * self.eta_traction / np.maximum(np.asarray(v, float), 1e-3))
        return np.where(np.asarray(v, float) <= self.v_max + 1e-9, F, 0.0)

    def electric_brake(self, v, rheostatic_only: bool = False, healthy: bool = False):
        kind = "brake_boost" if self.mode.get("brake_boost") else "brake"
        if healthy:
            items = self.drives_all
        else:
            items = self.drives_rh if rheostatic_only else list({id(d): (d, l) for d, l in self.drives_rg + self.drives_rh}.values())
        E = self._sum(items, v, kind)
        if self.U_eval is not None and not healthy and (self.lv_brake or self.lv_chopper):   # REQ-PERF-105
            P = (0.0 if rheostatic_only else self.brake_line_max(self.U_eval)) + self.chopper_max(self.U_eval) / max(self.eta_brake, 1e-6)
            if math.isfinite(P):
                E = np.minimum(E, P / np.maximum(np.asarray(v, float), 1e-3))
        return E

    def friction_capacity(self, E_el=0.0):
        """Friction brake effort available (N) when the motors already brake with E_el.

        The electric effort is shared out over the motored axles; on each bogie the
        friction brake can only use the adhesion that the electric brake leaves."""
        E_el = np.asarray(E_el, float)
        n_mot = max(1, len(self.drives_all))
        cap = np.zeros_like(E_el)
        for Fmax, lim, mot in self.friction:
            cap = cap + np.minimum(Fmax, np.maximum(0.0, lim - E_el * len(mot) / n_mot))
        return cap

    def acceleration(self, v, permil=0.0, k: float = 1.0, U: float | None = None):
        return (k * self.traction(v, U) - self.resistance(v) - self.grade_force(permil)) / self.m_eq

    def time_between(self, v1: float, v2: float, permil=0.0, k: float = 1.0, n: int = 4000):
        """Time (s) and distance (m) to accelerate from v1 to v2 (m/s); inf if never reached."""
        vs = np.linspace(v1, v2, n)
        a = self.acceleration(vs, permil, k)
        if np.any(a[:-1] <= 1e-6):
            return float("inf"), float("inf")
        inv = 1 / a
        trap = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
        return float(trap(inv, vs)), float(trap(vs * inv, vs))

    def time_to_distance(self, distance: float, v1: float = 0.0, permil=0.0, k: float = 1.0, n: int = 6000):
        """Time (s) to cover ``distance`` (m) at full effort from the speed v1 (m/s); inf if it is never covered.

        The distance covered while accelerating is integrated up to the speed where the acceleration ends (balancing
        speed or top speed of the mode); beyond it the vehicle keeps that speed.
        """
        vs = np.linspace(v1, max(self.v_max, v1 + 1e-3), n)
        a = self.acceleration(vs, permil, k)
        bad = np.where(a <= 1e-6)[0]
        end = bad[0] if bad.size else len(vs)
        if end < 2:
            return float("inf")
        vs, a = vs[:end], a[:end]
        dv = np.diff(vs)
        t = np.concatenate([[0.0], np.cumsum(dv * 0.5 * (1 / a[1:] + 1 / a[:-1]))])
        x = np.concatenate([[0.0], np.cumsum(dv * 0.5 * (vs[1:] / a[1:] + vs[:-1] / a[:-1]))])
        if distance <= x[-1]:
            return float(np.interp(distance, x, t))
        v_end = vs[-1]
        if end < len(vs) and v_end < 0.1:                       # stalls before reaching the distance
            return float("inf")
        if end < len(vs) and a[-1] <= 1e-3 and v_end <= 0:
            return float("inf")
        return float(t[-1] + (distance - x[-1]) / v_end)

    def balancing_speed(self, permil=0.0, k: float = 1.0) -> float:
        vs = np.linspace(0, max(self.v_max, 1.0), 6000)
        a = self.acceleration(vs, permil, k)
        ok = np.where(a >= 0)[0]
        if not ok.size or ok[0] != 0:
            return 0.0
        last = ok[0]
        for i in ok[1:]:
            if i != last + 1:
                break
            last = i
        return float(vs[last])

    @property
    def eta_traction(self) -> float:
        ds = [d for d, _ in self.drives_tr] or [d for d, _ in self.drives_all]
        return float(np.mean([d.eta_traction for d in ds])) if ds else 0.85

    @property
    def eta_brake(self) -> float:
        ds = [d for d, _ in self.drives_rg + self.drives_rh] or [d for d, _ in self.drives_all]
        return float(np.mean([d.eta_brake for d in ds])) if ds else 0.85


def towed_masses(static_t, dynamic_t=None) -> tuple[float, float]:
    """Validated towed masses in tonnes (REQ-PERF-064): static ≥ 0; dynamic empty = static, never below it."""
    def num(v, what):
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{what}: «{v}» is not a number") from None
        if not np.isfinite(x) or x < 0:
            raise ValueError(f"{what}: «{v}» must be a number of 0 or more")
        return x
    s = 0.0 if static_t in (None, "") else num(static_t, "Towed static mass (t)")
    d = s if dynamic_t in (None, "") else num(dynamic_t, "Towed dynamic mass (t)")
    if d < s - 1e-9:
        raise ValueError(f"Towed dynamic mass ({d:g} t) cannot be lower than the towed static mass ({s:g} t)")
    return s, d


def towed_davis(veh: dict) -> tuple[float, float, float]:
    """Davis constants of the towed load (A in N/kN, B in N/kN per km/h, C in N/kN per (km/h)²)."""
    td = veh.get("towed_davis")
    if not isinstance(td, dict):
        raise ValueError("A towed load is set but its running resistance is not defined: "
                         "enter A, B and C in Vehicle → Running resistance of the towed load")
    try:
        return (float(td.get("A_N_per_kN") or 0), float(td.get("B_N_per_kN_per_kmh") or 0),
                float(td.get("C_N_per_kN_per_kmh2") or 0))
    except (TypeError, ValueError):
        raise ValueError("The running resistance of the towed load must be numbers") from None


def capability(project: dict, load: str, mode_id: str | None = None,
               mu_traction: float | None = None, mu_brake: float | None = None,
               vehicles: int = 1, towed_static_t=0.0, towed_dynamic_t=None, source: str | None = None,
               wheels: str | None = None) -> Capability:
    """``wheels``: wheel state «new», «half» (default) or «worn» (REQ-PERF-096, REQ-VEH-097). ``source``: power source condition (REQ-PERF-065/066: «electric», «ess», «diesel» or «hybrid»); the motors that
    pull and brake follow its sources and the tractive effort is limited by their power at the DC link. ``None``: the
    line, as before, with no power limit."""
    veh = project.get("vehicle") or {}
    adh = veh.get("adhesion") or {}
    mu_t = float(mu_traction if mu_traction is not None else adh.get("traction", 0.3))
    mu_b = float(mu_brake if mu_brake is not None else adh.get("brake", 0.25))
    mode = find_mode(veh, mode_id)
    g = Graph.from_architecture(project.get("architecture"))
    ds = drives(g, wheels)
    if not ds:
        raise ValueError("The architecture has no traction motors")
    ax_ids = {a.id for a in axles_of(veh.get("layout"))}
    for d in ds:
        if d.axle not in ax_ids:
            raise ValueError(f"Motor «{d.name}» drives axle {d.axle}, which is not in the vehicle layout")
    sources = condition_sources(source)
    av = availability(g, set(mode.get("failed") or []), sources)
    cond = None if source in (None, "") else str(source).strip().lower()
    label = CONDITION_LABELS.get(cond, "")
    if cond is not None and not av.traction:
        what = {"ess": "a traction battery connected to the DC link through an ESC",
                "diesel": "a complete diesel genset (engine, generator and generator converter) feeding the DC link",
                "electric": "a working pantograph", "hybrid": "a working source (pantograph, ESC with its battery or genset)"}[cond]
        raise ValueError(f"Condition {label}: no motor can pull — the architecture needs {what} that reaches the motors"
                         + (" in this mode" if mode.get("failed") else ""))
    P_ess = P_ess_in = 0.0
    notes: list[str] = []
    if av.ess:
        from ..battery.run import available_power
        bats = [b for _, b in av.ess]
        P_ess, _, notes = available_power(project, bats)
        P_ess_in = available_power(project, bats, charge=True)[0]
    P_diesel = sum(x.P_max_W for x in av.gensets)
    m, meq = masses(veh, load)
    lim_t = lambda d: mu_t * adhesion_mass(veh, d.axle, load) * G
    lim_b = lambda d: mu_b * adhesion_mass(veh, d.axle, load) * G
    motored = {d.axle for d in ds}
    fr = []
    for b in av.friction:
        bog = str(b["params"].get("bogie") or "")
        axs = [a.id for a in axles_of(veh.get("layout")) if a.bogie_id == bog]
        if not axs:
            raise ValueError(f"Friction brake «{b['name']}» is not assigned to a bogie of the layout")
        fr.append((float(b["params"].get("F_max_kN") or 0) * 1e3,
                   mu_b * sum(adhesion_mass(veh, a, load) for a in axs) * G, [a for a in axs if a in motored]))
    d_by = {d.id: d for d in ds}
    vm_mode = mode.get("v_max_kmh")
    v_max = min(d.v_max for d in ds)
    if vm_mode not in (None, "", 0):
        v_max = min(v_max, float(vm_mode) / KMH)
    pant = av.pantographs
    from .resistance import coefficients
    from .linevoltage import fractions as lv_fractions, points as lv_points, reference_W
    lv = tuple(tuple(p) for p in lv_points(veh))                   # REQ-VEH-100
    lvf = lv_fractions(veh)                                         # REQ-VEH-101
    A, B, C, Kb = coefficients(veh, m)                              # REQ-VEH-098: formula chosen in the vehicle
    ts, td = towed_masses(towed_static_t, towed_dynamic_t)          # REQ-PERF-064
    n_veh = max(int(vehicles or 1), 1)
    tm, tm_eq = ts * 1e3 / n_veh, td * 1e3 / n_veh                  # share of one vehicle, kg
    if tm > 0:
        a, b, c = towed_davis(veh)
        w = tm * G / 1e3                                            # weight of the share, kN
        A, B, C = A + a * w, B + b * w, C + c * w
        m, meq = m + tm, meq + tm_eq
    return Capability(
        name=veh.get("name", "Vehicle"), load=load, mode=mode, m=m, m_eq=meq,
        A=A, B=B, C=C, curve_kb=Kb,
        drives_tr=[(d_by[i], lim_t(d_by[i])) for i in sorted(av.traction)],
        drives_rg=[(d_by[i], lim_b(d_by[i])) for i in sorted(av.regen)],
        drives_rh=[(d_by[i], lim_b(d_by[i])) for i in sorted(av.rheostatic)],
        drives_all=[(d, lim_b(d)) for d in ds], inverters=av.inverters, friction=fr, mu_t=mu_t, mu_b=mu_b,
        n_pant=len(pant), I_pant=float(min((p["params"].get("I_max_A") or 0) for p in pant)) if pant else 0.0,
        U_line=float(pant[0]["params"].get("U_line_V") or 750) if pant else 750.0,
        P_chopper=sum(float(c["params"].get("P_kW") or 0) * 1e3 for c in av.choppers), v_max=v_max,
        towed_m=tm, towed_m_eq=tm_eq, source=cond, line_ok="line" in sources and bool(pant),
        P_ess=P_ess, P_ess_in=P_ess_in, P_diesel=P_diesel, source_notes=tuple(notes), gensets=tuple(av.gensets),
        line_voltage=lv, lv_brake=lvf["brake"], lv_chopper=lvf["chopper"], lv_aux=lvf["aux"], P_ref_set=reference_W(veh))
