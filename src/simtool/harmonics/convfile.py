"""Model file of a motor converter (``format: simtool-converter-1``, extension ``.simconv``, REQ-HARM-040).

The file holds what belongs to the converter type (Appendix A of ``docs/requirements/harmonics.md``): power stage,
modulation by fundamental frequency, pulse patterns, sampling, control and the source of the data. The line filter, the DC
link and the motor are other components, and the carrier group, the speed factor and the motor cable belong to each unit.

:func:`parse` checks the file completely and raises one ``ValueError`` with every problem. :func:`effective` gives the
parameters of a converter component with those of its model on top, and :func:`from_params` makes a model from the data
typed in the form.
"""
from __future__ import annotations

import copy
import math

import yaml

from ..core import strictyaml
from ..core.filetypes import KINDS, refuse_other
from . import patterns as pp
from .converter import CARRIER_BASED, CONVERTER_DEFAULTS, MODULATIONS, SAMPLING, parse_table

FORMAT = KINDS["converter"][1]
_POS = (lambda x: x > 0, "greater than 0")
_NN = (lambda x: x >= 0, "0 or more")
_POWER = {"dead_time_us": _NN, "min_pulse_us": _NN, "V_ce0_V": _NN, "r_ce_mohm": _NN, "V_f0_V": _NN, "r_f_mohm": _NN,
          "C_dc_mF": _NN, "ESR_mohm": _NN, "ESL_nH": _NN}
_CONTROL = {"control_bw_Hz": _POS, "current_bw_Hz": _POS, "damping_S": _NN}
_SOURCE = ("document", "revision", "date", "notes")
#: modulations of the file (the angles of a pattern are always in ``patterns``)
FILE_MODULATIONS = [m for m in MODULATIONS if m != "she"]
#: every key that a model can give, for ``source.assumed``
DATA_KEYS = ("topology", *_POWER, "modulation", "patterns", "sampling", "dc_compensation", *_CONTROL)


def check(m) -> list[str]:
    """Every problem of a model, as texts (empty list: the model is correct)."""
    E: list[str] = []

    def sec(d, path, allowed, needed=()):
        if not isinstance(d, dict):
            E.append(f"{path}: a section is expected, found «{d}»")
            return {}
        E.extend(f"{path}: unknown key «{k}»" for k in d if k not in allowed)
        E.extend(f"{path}.{k}: missing" for k in needed if k not in d)
        return d

    def num(v, path, rule=None):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            E.append(f"{path} = «{v}»: a number is expected" + (" (use a decimal point)" if isinstance(v, str) and "," in v else ""))
            return None
        if rule and not rule[0](v):
            E.append(f"{path} = «{v}»: it must be {rule[1]}")
            return None
        return v

    def text(v, path):
        if not isinstance(v, str) or not v.strip():
            E.append(f"{path} = «{v}»: a text that is not empty is expected")

    if not isinstance(m, dict):
        return ["the file is not a converter model (sections expected)"]
    if m.get("format") != FORMAT:
        f = str(m.get("format", ""))
        return [f"format = «{f}»: {FORMAT} is expected"
                + ("; the file may be newer: update the application" if f.startswith("simtool-converter-") else "")]
    sec(m, "file", {"format", "name", "supplier", "source", "power", "modulation", "patterns", "sampling", "control"},
        ("name", "power", "modulation"))
    for k in ("name", "supplier"):
        if k in m:
            text(m[k], k)
    src = sec(m.get("source") or {}, "source", {*_SOURCE, "assumed"})
    for k in _SOURCE:
        if k in src and not (k == "date" and hasattr(src[k], "isoformat")):
            text(src[k], f"source.{k}")
    ass = src.get("assumed", [])
    if not isinstance(ass, list):
        E.append("source.assumed: a list of keys is expected")
    else:
        E.extend(f"source.assumed: unknown key «{k}»" for k in ass if k not in DATA_KEYS)

    top = None
    if "power" in m:
        p = sec(m["power"], "power", {"topology", *_POWER}, ("topology", "dead_time_us", "min_pulse_us"))
        top = p.get("topology")
        if "topology" in p and top not in ("2L", "3L-NPC"):
            E.append(f"power.topology = «{top}»: 2L or 3L-NPC is expected")
            top = None
        for k, rule in _POWER.items():
            if k in p:
                num(p[k], f"power.{k}", rule)

    pats = sec(m.get("patterns") or {}, "patterns", m.get("patterns") or {})
    for name, d in pats.items():
        if not isinstance(name, str):
            E.append(f"patterns: the name «{name}» must be a text (write it between quotes)")
        E.extend(pp.check(d, f"patterns.{name}", top))

    rows = m.get("modulation")
    if "modulation" in m and (not isinstance(rows, list) or not rows):
        E.append("modulation: a list of ranges of fundamental frequency is expected")
        rows = None
    prev = 0.0
    for k, r in enumerate(rows or [], 1):
        p, last = f"modulation[{k}]", k == len(rows)
        r = sec(r, p, {"f0_to_Hz", "modulation", "f_sw_Hz", "pulses", "pattern", "hyst_Hz"}, ("modulation",))
        if not r:
            continue
        mod = r.get("modulation")
        if "modulation" in r and mod not in FILE_MODULATIONS:
            E.append(f"{p}.modulation = «{mod}»: one of {', '.join(FILE_MODULATIONS)} is expected")
        to = r.get("f0_to_Hz")
        if to is None:
            if not last:
                E.append(f"{p}.f0_to_Hz: missing (only the last range can be without it)")
        elif num(to, f"{p}.f0_to_Hz", _POS) is not None:
            if to <= prev:
                E.append(f"{p}.f0_to_Hz = {to:g}: it must be above that of the previous range")
            if last:
                E.append(f"{p}.f0_to_Hz: the last range has no upper frequency")
            prev = to
        if "hyst_Hz" in r and r["hyst_Hz"] is not None:
            num(r["hyst_Hz"], f"{p}.hyst_Hz", _NN)
        need = {"sync": "pulses", "pattern": "pattern", "sixstep": None}.get(mod, "f_sw_Hz") if mod in FILE_MODULATIONS else None
        for key in ("f_sw_Hz", "pulses", "pattern"):
            if key == need and r.get(key) in (None, ""):
                E.append(f"{p}.{key}: missing for the modulation {mod}")
            elif key != need and key in r and mod in FILE_MODULATIONS:
                E.append(f"{p}.{key}: not used by the modulation {mod}")
        if need == "f_sw_Hz" and r.get("f_sw_Hz") is not None:
            num(r["f_sw_Hz"], f"{p}.f_sw_Hz", _POS)
        if need == "pulses" and r.get("pulses") is not None and (isinstance(r["pulses"], bool) or not isinstance(r["pulses"], int)
                                                                  or r["pulses"] < 1):
            E.append(f"{p}.pulses = «{r['pulses']}»: a whole number of 1 or more is expected")
        if need == "pattern" and r.get("pattern") and r["pattern"] not in pats:
            E.append(f"{p}.pattern = «{r['pattern']}»: it is not in patterns")

    s = sec(m.get("sampling") or {}, "sampling", {"method", "delay"}, ("method",) if m.get("sampling") else ())
    if "method" in s and s["method"] not in SAMPLING:
        E.append(f"sampling.method = «{s['method']}»: one of {', '.join(SAMPLING)} is expected")
    if "delay" in s:
        num(s["delay"], "sampling.delay", (lambda x: 0 <= x <= 4, "between 0 and 4 updates"))
    c = sec(m.get("control") or {}, "control", {"dc_compensation", *_CONTROL})
    if "dc_compensation" in c and not isinstance(c["dc_compensation"], bool):
        E.append(f"control.dc_compensation = «{c['dc_compensation']}»: true or false is expected")
    for k, rule in _CONTROL.items():
        if k in c:
            num(c[k], f"control.{k}", rule)
    return E


def parse(data, filename: str = "model.simconv") -> dict:
    """The model of a file (bytes or text), checked completely: one ``ValueError`` that lists every problem."""
    m = strictyaml.load(data, filename)
    refuse_other(m, "converter", filename)
    E = check(m)
    if E:
        raise ValueError(f"«{filename}» is not a valid converter model:\n- " + "\n- ".join(E))
    m = copy.deepcopy(m)
    d = (m.get("source") or {}).get("date")
    if hasattr(d, "isoformat"):                          # YAML reads 2026-12-23 as a date: the project keeps a text
        m["source"]["date"] = d.isoformat()
    m["name"] = m["name"].strip()
    return m


class _Dumper(yaml.SafeDumper):
    pass


class _Flow(list):
    """A list written in one line."""


class _FlowMap(dict):
    """A section written in one line."""


_Dumper.add_representer(_Flow, lambda d, x: d.represent_sequence("tag:yaml.org,2002:seq", x, flow_style=True))
_Dumper.add_representer(_FlowMap, lambda d, x: d.represent_mapping("tag:yaml.org,2002:map", x.items(), flow_style=True))


def to_yaml(m: dict) -> str:
    """The file of a model: the rows of the modulation and of the patterns in one line each."""
    out = {k: copy.deepcopy(m[k]) for k in ("format", "name", "supplier", "source", "power", "modulation", "patterns", "sampling",
                                            "control") if m.get(k) not in (None, {}, [], "")}
    if "assumed" in out.get("source", {}):
        out["source"]["assumed"] = _Flow(out["source"]["assumed"])
    out["modulation"] = [_FlowMap(r) for r in out["modulation"]]
    for p in out.get("patterns", {}).values():
        p["rows"] = [_Flow(r) for r in p["rows"]]
    return yaml.dump(out, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000)


# =========================================================================== component ↔ model
def effective(params: dict) -> dict:
    """Parameters of a converter component as the calculations use them: with a model, its values win over the fields of the
    form and what it leaves out takes the generic value."""
    m = (params or {}).get("converter_model")
    if not m:
        return params
    out = dict(params)
    P, S, C = m.get("power") or {}, m.get("sampling") or {}, m.get("control") or {}
    for k in ("topology", *_POWER):
        out[k] = P.get(k, CONVERTER_DEFAULTS[k])
    for k in ("dc_compensation", *_CONTROL):
        out[k] = C.get(k, CONVERTER_DEFAULTS[k])
    out["sampling"] = S.get("method", "natural")
    out["sampling_delay"] = S.get("delay", CONVERTER_DEFAULTS["sampling_delay"])
    out["modulation_table"] = [{**r, "hyst_Hz": r.get("hyst_Hz") or 0} for r in m["modulation"]]
    out["pulse_patterns"] = m.get("patterns") or {}
    f = next((r["f_sw_Hz"] for r in m["modulation"] if r.get("f_sw_Hz")), None)
    if f:
        out["f_sw_Hz"] = f
    return out


def _tidy(x):
    return int(x) if isinstance(x, float) and x.is_integer() else x


def from_params(params: dict, name: str, supplier: str = "", source: dict | None = None) -> dict:
    """A model with the data typed in the form of a converter; ``ValueError`` when something is missing or wrong."""
    p = {**params}

    def val(k):
        v = p.get(k)
        return CONVERTER_DEFAULTS[k] if v in (None, "") else v

    def number(k):
        try:
            return _tidy(float(val(k)))
        except (TypeError, ValueError):
            raise ValueError(f"{k} = «{val(k)}»: a number is expected") from None
    pats = {n: {k: v for k, v in d.items() if k in ("origin", "start", "rows", "notes") and v not in (None, "")}
            for n, d in (p.get("pulse_patterns") or {}).items()}
    rows = parse_table(p.get("modulation_table"))
    out = []
    for k, r in enumerate(rows):
        row = {"modulation": r["modulation"]}
        if r["f0_to_Hz"] is not None and k < len(rows) - 1:
            row = {"f0_to_Hz": _tidy(r["f0_to_Hz"]), **row}
        if r["modulation"] == "she":                      # fixed angles: a pattern of one row
            n = f"Fixed {2 * len(r['angles_deg']) + 1}"
            while n in pats:
                n += "'"
            pats[n] = {"origin": "supplier", "start": "high",
                       "rows": [[round(pp.fundamental(r["angles_deg"]), 6), *r["angles_deg"]]]}
            row |= {"modulation": "pattern", "pattern": n}
        elif r["modulation"] == "pattern":
            row["pattern"] = r["pattern"]
        elif r["modulation"] == "sync":
            row["pulses"] = r["pulses"]
        elif r["modulation"] in CARRIER_BASED:
            row["f_sw_Hz"] = _tidy(r["f_sw_Hz"] or float(p.get("f_sw_Hz") or 1000))
        if r["hyst_Hz"]:
            row["hyst_Hz"] = _tidy(r["hyst_Hz"])
        out.append(row)
    power = {"topology": "3L-NPC" if str(val("topology")).upper().startswith("3") else "2L"}
    for k in _POWER:
        if k in ("C_dc_mF", "ESR_mohm", "ESL_nH") and not number(k):
            continue
        power[k] = number(k)
    control = {"dc_compensation": val("dc_compensation") not in (False, "false", "no", 0, "0"),
               "control_bw_Hz": number("control_bw_Hz"), "damping_S": number("damping_S")}
    if p.get("current_bw_Hz") not in (None, "", 0, "0"):
        control["current_bw_Hz"] = number("current_bw_Hz")
    m = {"format": FORMAT, "name": str(name or "").strip(), "supplier": str(supplier or "").strip(),
         "source": {k: v for k, v in (source or {}).items() if v not in (None, "", [])}, "power": power, "modulation": out,
         "patterns": pats, "sampling": {"method": str(val("sampling"))}, "control": control}
    if m["sampling"]["method"] != "natural":
        m["sampling"]["delay"] = number("sampling_delay")
    m = {k: v for k, v in m.items() if v not in ("", {})}
    E = check(m)
    if E:
        raise ValueError("The data of the converter do not make a model yet:\n- " + "\n- ".join(E))
    return m


def to_params(m: dict) -> dict:
    """The fields of the form with the values of a model («Edit as own data»)."""
    e = effective({"converter_model": m})
    e.pop("converter_model")
    return copy.deepcopy(e)


def summary(m: dict) -> dict:
    """Key figures of a model for the library picker."""
    f = [r["f_sw_Hz"] for r in m["modulation"] if r.get("f_sw_Hz")]
    return {"topology": m["power"]["topology"], "f_sw_min_Hz": min(f) if f else None, "f_sw_max_Hz": max(f) if f else None,
            "patterns": len(m.get("patterns") or {})}
