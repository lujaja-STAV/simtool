"""Motor thermal model file: complete reading and checking (REQ-VEH-046, REQ-THERM-024).

The file is the one of the local defaults (Appendix A of ``docs/requirements/thermal.md``)::

    format: simtool-motor-1            # identifier (REQ-GEN-044); files of earlier versions without it are accepted
    name: Motor X                      # optional (default: the file name)
    network: {n_max: …, C_WS: …, …}    # A.5; the keys not given take the generic values (and are reported)
    topology: {nodes: …, air: …, …}    # optional: the network of the motor (A.7, REQ-THERM-051); its parameters in network
    motor:                             # A.6: every key of ``defaults.MOTOR`` is mandatory
      ZP: …
      harmonic: {<pattern>: {traction: [[f_Hz, P_W], …], braking: [[f_Hz, P_W], …],
                             rotor_share: [[f1_Hz, share], …]}}     # rotor_share optional (REQ-THERM-052)

:func:`parse` checks the whole file **before** anything is used and raises one ``ValueError`` that lists every
problem found, like the battery loader (REQ-VEH-041). Values are never corrected or replaced.
"""
from __future__ import annotations

import copy
import math
from pathlib import Path

from ..core import strictyaml
from . import defaults as dflt
from . import topology as topo_mod

_TOP = ("format", "name", "supplier", "network", "topology", "motor")
FORMAT = "simtool-motor-1"
_FRACTIONS = ("PHI", "KB", "K_HR", "K_FT", "K_FI", "K_RX")          # shares: 0…1
_POSITIVE_MOTOR = ("ZP", "RS_150", "RR_150", "LH", "LSIG_R", "PSIH_REF", "PSIH_WP", "F_REF", "N_REF", "I_WP", "U_TRAC")


def _rule_network(k: str):
    """(test, text) for a network key, or None when a finite number is all that is asked."""
    if k == "C_RX":                                    # optional rotor node: 0 = not present (REQ-THERM-034)
        return (lambda x: x >= 0), "0 or more"
    if k in ("n_max", "U_EXP") or k.startswith("C_"):
        return (lambda x: x > 0), "greater than 0"
    if k.startswith("G_") or k in ("W0", "W1", "KSAT"):
        return (lambda x: x >= 0), "0 or more"
    if k in _FRACTIONS:
        return (lambda x: 0 <= x <= 1), "between 0 and 1"
    return None


def _rule_motor(k: str):
    if k in _POSITIVE_MOTOR or k == "U_BRAKE":
        return (lambda x: x > 0), "greater than 0"
    if k == "PSI_MIN_PU":
        return (lambda x: 0 < x <= 1), "in (0, 1]"
    return None


def check(d, filename: str = "model.yaml") -> tuple[list[str], dict | None]:
    """Every problem of a decoded file, and the model when there is none. ``(problems, model)``."""
    E: list[str] = []

    def num(v, path, rule=None):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            hint = ""
            if isinstance(v, bool):
                hint = " (yes/no values are not numbers)"
            elif isinstance(v, str):
                hint = " (use a decimal point)" if "," in v else " (write it as a plain number, e.g. 1000 or 1.0e+3)"
            E.append(f"{path} = «{v}»: a number is expected{hint}")
            return None
        if not math.isfinite(v):
            E.append(f"{path} = «{v}»: a finite number is expected")
            return None
        if rule and not rule[0](v):
            E.append(f"{path} = «{v}»: it must be {rule[1]}")
            return None
        return float(v)

    if not isinstance(d, dict):
        return ["the file is not a motor thermal model (the sections «network» and «motor» are expected)"], None
    if "format" in d and d["format"] != FORMAT:
        E.append(f"format = «{d['format']}»: {FORMAT} is expected")
    E.extend(f"file: unknown key «{k}» (allowed: {', '.join(_TOP)})" for k in d if k not in _TOP)
    name = d.get("name")
    if name is not None and (not isinstance(name, (str, int, float)) or isinstance(name, bool) or not str(name).strip()):
        E.append(f"name = «{name}»: a text is expected")
        name = None
    supplier = d.get("supplier")                       # optional, groups the library (REQ-VEH-102)
    if supplier is not None and (not isinstance(supplier, str) or not supplier.strip()):
        E.append(f"supplier = «{supplier}»: a text that is not empty is expected (or leave the key out)")
    if not isinstance(d.get("motor"), dict):
        E.append("motor: the section is missing (it holds the motor data A.6 and the harmonic curves)")
    net_in = d.get("network")
    if net_in is None:
        net_in = {}
    if not isinstance(net_in, dict):
        E.append("network: a section is expected")
        net_in = {}

    topology, extra = None, []
    if d.get("topology") is not None:                  # REQ-THERM-051: the network of the motor (A.7)
        tp, top = topo_mod.check(d["topology"])
        E.extend(tp)
        if top is not None:
            topology = d["topology"]
            extra = [k for k in top["params"] if k not in dflt.NETWORK]
    network = copy.deepcopy(dflt.NETWORK)
    given = []
    for k, v in net_in.items():
        if k not in dflt.NETWORK and k not in extra:
            E.append(f"network: unknown parameter «{k}»" + (" (not named by the topology)" if topology else ""))
            continue
        x = num(v, f"network.{k}", _rule_network(k))
        if x is not None:
            network[k] = x
            given.append(k)
    E.extend(f"network.{k}: missing (named by the topology)" for k in extra if k not in net_in)
    if topology is not None and not E:
        E.extend(topo_mod.validate(top, network))

    motor, harmonic = {}, {}
    if isinstance(d.get("motor"), dict):
        m = dict(d["motor"])
        harm = m.pop("harmonic", None)
        for k in m:
            if k not in dflt.MOTOR and k not in dflt.OPTIONAL_MOTOR:
                E.append(f"motor: unknown parameter «{k}»")
        for k in dflt.MOTOR:
            if k not in m:
                E.append(f"motor.{k}: missing")
        for k, v in m.items():
            if k in dflt.MOTOR or k in dflt.OPTIONAL_MOTOR:
                x = num(v, f"motor.{k}", _rule_motor(k))
                if x is not None:
                    motor[k] = x
        harmonic = _harmonic(harm, E, num)

    if E:
        return E, None
    out = {"name": str(name).strip() if name is not None else Path(filename).stem, "network": network,
           "motor": motor, "harmonic": harmonic, "network_given": given}
    if topology is not None:
        out["topology"] = copy.deepcopy(topology)
    if supplier is not None:
        out["supplier"] = supplier.strip()
    return [], out


def _harmonic(harm, E, num) -> dict:
    out = {}
    if not isinstance(harm, dict) or not harm:
        E.append("motor.harmonic: at least one pulse pattern with its traction and braking curves is expected")
        return out
    if "f1_Hz" in harm or "patterns" in harm:
        E.append("motor.harmonic: this is the old layout (f1_Hz + patterns): convert the file with "
                 "«03. Models/Traction Motors/_code/convert_legacy.py» and load the converted one")
        return out
    for pat, cur in harm.items():
        path = f"motor.harmonic.«{pat}»"
        if not isinstance(cur, dict):
            E.append(f"{path}: a section with «traction» and «braking» is expected")
            continue
        E.extend(f"{path}: unknown key «{k}» (allowed: traction, braking, rotor_share)" for k in cur
                 if k not in ("traction", "braking", "rotor_share"))
        res = {}
        for mode in ("traction", "braking", "rotor_share"):
            rows = cur.get(mode)
            p = f"{path}.{mode}"
            share = mode == "rotor_share"
            if rows is None:
                if not share:
                    E.append(f"{p}: missing")
                continue
            what = "[f1 Hz, share 0…1]" if share else "[frequency Hz, losses W]"
            if not isinstance(rows, list) or len(rows) < 2 or any(not isinstance(r, (list, tuple)) or len(r) != 2
                                                                  for r in rows):
                E.append(f"{p}: a list of two or more {what} pairs is expected")
                continue
            rule = (lambda x: 0 <= x <= 1, "between 0 and 1") if share else (lambda x: x >= 0, "0 or more")
            pts = [(num(a, f"{p}[{i + 1}] frequency", (lambda x: x >= 0, "0 or more")),
                    num(b, f"{p}[{i + 1}] {'share' if share else 'losses'}", rule)) for i, (a, b) in enumerate(rows)]
            if any(x is None or y is None for x, y in pts):
                continue
            if any(b[0] <= a[0] for a, b in zip(pts, pts[1:])):
                E.append(f"{p}: the frequencies must increase")
                continue
            res[mode] = [[x, y] for x, y in pts]
        if "traction" in res and "braking" in res:
            out[str(pat)] = res
    return out


def parse(data: bytes | str, filename: str = "model.yaml") -> dict:
    """The model of a file, checked completely; one ``ValueError`` listing every problem found."""
    d = strictyaml.load(data, filename)
    from ..core.filetypes import refuse_other
    refuse_other(d, "motor", filename)                 # REQ-GEN-044: a battery or strategy file says so
    problems, model = check(d, filename)
    if problems:
        raise ValueError(f"«{filename}» cannot be loaded:\n- " + "\n- ".join(problems))
    return model
