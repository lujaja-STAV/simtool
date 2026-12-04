"""Default parameters of the traction motor thermal model (REQ-THERM-018, REQ-THERM-022).

The names are those of Appendix A of ``docs/requirements/thermal.md`` (A.5 network, A.6 motor). The values in this file
are **generic and illustrative** (a self-ventilated motor of about 200 kW), written for this implementation; they are
not taken from any data sheet, report or earlier model. The real defaults of the company are kept outside the
repository, in a local file that overrides these values key by key:

    1. the file named by the environment variable ``SIMTOOL_THERMAL_DEFAULTS``
    2. ``thermal_defaults.yaml`` in the user folder (Windows: %APPDATA%/simtool)
    3. ``thermal/defaults.yaml`` next to the executable (or the working folder)

Format of that file: two sections, ``network`` (the keys of :data:`NETWORK`) and ``motor`` (the keys of
:data:`MOTOR` and the harmonic curves ``harmonic: {pattern: {traction: [[f, P]…], braking: [[f, P]…]}}``). Only the
keys to change are needed.
"""
from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

import yaml

#: Network parameters (A.5): C in J/K, G in W/K, convection G = G0 + G1·u with u = (|n|/n_max)^U_EXP.
NETWORK = {
    "n_max": 4500.0,                                  # rpm: normalisation of the speed
    "C_WS": 9.6e3, "C_WE": 7.7e3, "C_TT": 2.8e4, "C_TY": 5.5e4, "C_TF": 9.2e4, "C_RB": 4.6e3, "C_RR": 3.1e3,
    "C_RC": 6.9e4,
    "G_WSE": 25.0, "G_WST": 180.0, "G_TTY": 400.0, "G_TYF": 600.0, "G_RBR": 60.0, "G_RBC": 350.0, "G_RCF": 20.0,
    "G_YE0": 10.0, "G_YE1": 90.0,                     # yoke – outer air
    "G_FE0": 20.0, "G_FE1": 400.0,                    # frame – outer air
    "G_FI0": 10.0, "G_FI1": 50.0,                     # frame – inner air
    "G_WI0": 8.0, "G_WI1": 40.0,                      # end windings – inner air
    "G_RI0": 5.0, "G_RI1": 45.0,                      # rings – inner air
    "G_CI0": 6.0, "G_CI1": 30.0,                      # rotor core – inner air
    "G_AG0": 15.0, "G_AG1": 60.0,                     # rotor core – teeth (air gap)
    "G_IE0": 4.0, "G_IE1": 20.0,                      # inner air – outer air (heat exchanger)
    "W0": 30.0, "W1": 350.0, "U_EXP": 0.8,            # ventilation: W = W0 + W1·|n|/n_max (W/K)
    "KSAT": 0.3,                                      # overload factor of the harmonic losses
    "PHI": 0.6,                                       # stator copper: share in the slots (rest: end windings)
    "KB": 0.75,                                       # rotor copper: share in the bars (rest: rings)
    "K_HR": 0.6,                                      # harmonic losses: share in the rotor bars (rest: slot copper)
    "K_FT": 0.4,                                      # iron losses: share in the teeth (rest: yoke)
    "K_FI": 0.3,                                      # friction: share to the inner air (rest: outer air)
    "L_T": 0.7, "L_F": 0.5, "L_C": 0.6, "L_E": 0.9, "L_R": 0.9,      # initial temperatures from Ts, Ty, Tr (A.4)
    # speed-dependent loss factors (REQ-THERM-033): loss × (1 + X_<L>_1·x + X_<L>_2·x²), x = |n|/n_max; 0 = none
    "X_CU1_1": 0.0, "X_CU1_2": 0.0, "X_CU2_1": 0.0, "X_CU2_2": 0.0, "X_FE_1": 0.0, "X_FE_2": 0.0,
    "X_H_1": 0.0, "X_H_2": 0.0, "X_FR_1": 0.0, "X_FR_2": 0.0,
    # optional rotor node RX (REQ-THERM-034), between the bars and the core; C_RX = 0: not present
    "C_RX": 0.0, "G_RBX": 0.0, "G_RXC": 0.0, "G_RXT": 0.0, "K_RX": 0.0,
}
#: Loss types of the speed factors (REQ-THERM-033): factor name -> key of the step losses it multiplies
SPEED_FACTORS = {"CU1": "Is2", "CU2": "Ir2", "FE": "P_fe", "H": "P_h", "FR": "P_fric"}

#: Motor parameters (A.6).
MOTOR = {
    "ZP": 2.0,                                        # pole pairs
    "RS_150": 0.030, "RR_150": 0.026,                 # stator and rotor resistance per phase at 150 °C (Ω)
    "TC_CU": 0.00393,                                 # temperature coefficient of the copper (1/K)
    "LH": 0.0125, "LSIG_R": 0.0004,                   # magnetising inductance and rotor leakage inductance (H)
    "PSIH_REF": 1.05, "PSIH_WP": 1.05,                # reference flux and flux at the working point (V·s)
    "IM_LIN": 52.0, "IM_SAT": 28.0, "MEXP_IM": 7.0,   # magnetising current: IM_LIN·g + IM_SAT·g^MEXP_IM
    "F_REF": 60.0,                                    # base frequency (Hz)
    "P_FEC": 700.0, "P_FEE": 1100.0, "MEXP_FE": 4.0, "ALPHA_FE": 0.35,            # iron losses
    "P_FRIC0": 900.0, "N_REF": 4000.0, "MEXP_FR": 2.0,                           # friction and windage
    "P_ADD": 0.006,                                   # additional losses (fraction of the mechanical power)
    "PSI_MIN_PU": 0.3,                                # lowest flux of the minimum-loss search (p.u.)
    "I_WP": 160.0,                                    # current of the working point (A) for the overload factor
    "U_TRAC": 750.0,                                  # AC/DC voltage of traction (V); base of the braking voltage
    "F_ASYNC": 40.0,                                  # frequency of the asynchronous pulse pattern (Hz)
}

#: Harmonic losses (W): one frequency grid and, per pulse pattern, a traction and a braking curve.
_GRID = [0, 40, 80, 120, 200]
HARMONIC = {
    "Asynchronous PWM": {"traction": [[f, P] for f, P in zip(_GRID, [900, 1100, 1300, 1500, 1700])],
                         "braking": [[f, P] for f, P in zip(_GRID, [1000, 1200, 1450, 1650, 1850])]},
    "Six-step": {"traction": [[f, P] for f, P in zip(_GRID, [900, 1300, 2100, 2600, 3000])],
                 "braking": [[f, P] for f, P in zip(_GRID, [1000, 1400, 2300, 2800, 3200])]},
}

#: Optional motor parameters (A.6): absent = not used. U_BRAKE: braking AC voltage of the converter (V); without it
#: the braking AC voltage is U_TRAC unless the simulation gives its own (REQ-THERM-031).
OPTIONAL_MOTOR = ("U_BRAKE",)

#: Generic example of the loss data of a motor (what the Excel template contains by default).
EXAMPLE_LOSS_DATA = {"motor": copy.deepcopy(MOTOR), "harmonic": copy.deepcopy(HARMONIC)}


def candidate_files() -> list[Path]:
    from ..app.branding import user_dir
    out = []
    env = os.environ.get("SIMTOOL_THERMAL_DEFAULTS")
    if env:
        out.append(Path(env))
    out.append(user_dir() / "thermal_defaults.yaml")
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    out.append(base / "thermal" / "defaults.yaml")
    return out


def _numbers(src: dict, base: dict, name: str, where: str) -> dict:
    out = dict(base)
    for k, v in (src or {}).items():
        if k in out:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"Thermal defaults «{where}»: {name}.{k} = «{v}» is not a number") from None
    return out


def local_file() -> tuple[dict, str] | None:
    """(content, path) of the local defaults file, or None."""
    for f in candidate_files():
        if f.is_file():
            try:
                return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}), str(f)
            except (OSError, yaml.YAMLError) as exc:
                raise ValueError(f"The thermal defaults file «{f}» cannot be read: {exc}") from None
    return None


def load() -> tuple[dict, dict, str]:
    """(network defaults, motor loss data, origin): the generic values overridden by the first local defaults file."""
    net = copy.deepcopy(NETWORK)
    motor = {"motor": copy.deepcopy(MOTOR), "harmonic": copy.deepcopy(HARMONIC)}
    found = local_file()
    if not found:
        return net, motor, "generic illustrative values (no local defaults file)"
    d, path = found
    name = Path(path).name
    net = _numbers(d.get("network"), net, "network", name)
    m = d.get("motor") or {}
    motor["motor"] = _numbers(m, motor["motor"], "motor", name)
    for k in OPTIONAL_MOTOR:
        if m.get(k) not in (None, ""):
            try:
                motor["motor"][k] = float(m[k])
            except (TypeError, ValueError):
                raise ValueError(f"Thermal defaults «{name}»: motor.{k} = «{m[k]}» is not a number") from None
    if m.get("harmonic"):
        motor["harmonic"] = {str(p): {k: [[float(a), float(b)] for a, b in c] for k, c in v.items()}
                             for p, v in m["harmonic"].items()}
    return net, motor, path


def has_local() -> bool:
    return local_file() is not None


def network(overrides: dict | None) -> dict:
    """The network parameters of a motor: defaults with the overrides of the advanced menu (REQ-THERM-021)."""
    d, _, _ = load()
    for k, v in (overrides or {}).items():
        if k in d and v not in (None, ""):
            d[k] = float(v)
    return d


def motor_data() -> dict:
    """Loss data of a motor from the defaults (local file when present, else generic): used when the motor
    component has no data of its own and for the example project (REQ-THERM-018)."""
    return load()[1]
