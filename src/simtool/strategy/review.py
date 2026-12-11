"""What the editor of the energy strategies shows besides the forms (REQ-VEH-081…083): conditions written as sentences,
the check of the strategy (errors, warnings with their fix, how the transitions of a state are tried) and «Try it» (the
transition that holds for the signals the user moves)."""
from __future__ import annotations

import math

from .file import BATTERY_SIGNALS, BOOL_SIGNALS, SIGNALS, StrategyError, check

#: names of the signals for people (REQ-VEH-081); the signals of one battery read «SOC of Traction battery 1»
LABELS = {"soc": "SOC", "t_batt": "cell temperature", "p_batt": "battery power", "p_demand": "power demand",
          "line_available": "catenary available", "u_line": "line voltage", "p_aux": "auxiliary power", "v_kmh": "speed",
          "x_km": "position", "t_s": "time from the start", "time_in_state_s": "time in the state", "notch": "diesel notch",
          "p_diesel": "diesel power", "diesel_on": "diesel running", "fuel_l": "fuel used"}
ALL_LABELS = {"soc": "lowest SOC of the batteries", "t_batt": "highest cell temperature of the batteries",
              "p_batt": "power of the batteries"}
OP_WORDS = {"<": "below", "<=": "at most", ">": "above", ">=": "at least", "==": "is", "!=": "is not"}


def signal_text(sig: str, of: str | None = None, names: dict | None = None) -> str:
    if of:
        return f"{LABELS.get(sig, sig)} of {(names or {}).get(of, of)}"
    return ALL_LABELS.get(sig, LABELS.get(sig, sig))


def item_text(it: dict, s: dict, names: dict | None = None) -> str:
    """One check of a condition as a sentence: «SOC of Traction battery 1 below 80 %»."""
    sig, op, v = it["signal"], it["op"], it["value"]
    lab = signal_text(sig, it.get("of"), names)
    lab = lab[:1].upper() + lab[1:]
    if sig in BOOL_SIGNALS:
        yes = (v is True) == (op == "==")
        return f"{lab}: {'yes' if yes else 'no'}"
    unit = SIGNALS.get(sig, ("", ""))[0]
    if isinstance(v, str):
        p = (s.get("parameters") or {}).get(v) or {}
        val = f"{v} ({p.get('value', '?'):g} {p.get('unit') or unit})".replace(" )", ")") if isinstance(p.get("value"), (int, float)) else v
    else:
        val = f"{v:g} {unit}".strip()
    return f"{lab} {OP_WORDS.get(op, op)} {val}"


def sentence(c: dict, s: dict, names: dict | None = None) -> str:
    """A named condition as a sentence (its checks joined by «and» or «or», and the time it must hold)."""
    join = " and " if c.get("match", "all") == "all" else " or "
    txt = join.join(item_text(it, s, names) for it in c.get("items") or [])
    if c.get("hold_s"):
        txt += f", held for {c['hold_s']:g} s"
    return txt


def _outgoing(s: dict, state: str) -> list[dict]:
    return [t for t in s["transitions"] if state in t["from"] or ("*" in t["from"] and t["to"] != state)]


def _simple(s: dict, when: str):
    """(condition id, negated) when a formula is one condition or its opposite, else None."""
    w = when.split()
    if len(w) == 1 and w[0] in s["conditions"]:
        return w[0], False
    if len(w) == 2 and w[0] == "not" and w[1] in s["conditions"]:
        return w[1], True
    return None


def _num(s: dict, v):
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        p = s["parameters"].get(v)
        return float(p["value"]) if p else None
    return float(v)


def _gap(s: dict, a, b) -> float | None:
    """Gap between two single-check conditions on the same numeric signal that go opposite ways (A→B on one, B→A on the
    other): 0 when nothing separates them (switching back and forth), None when they cannot be compared."""
    (ca, na), (cb, nb) = a, b
    A, B = s["conditions"][ca], s["conditions"][cb]
    if len(A["items"]) != 1 or len(B["items"]) != 1:
        return None
    ia, ib = A["items"][0], B["items"][0]
    if ia["signal"] != ib["signal"] or ia.get("of") != ib.get("of") or ia["signal"] in BOOL_SIGNALS:
        return None
    flip = {"<": ">=", "<=": ">", ">": "<=", ">=": "<"}
    oa = flip.get(ia["op"]) if na else ia["op"]
    ob = flip.get(ib["op"]) if nb else ib["op"]
    va, vb = _num(s, ia["value"]), _num(s, ib["value"])
    if None in (oa, ob, va, vb) or oa in ("==", "!=") or ob in ("==", "!="):
        return None
    up_a, up_b = oa in (">", ">="), ob in (">", ">=")
    if up_a == up_b:
        return None
    hi, lo = (va, vb) if up_a else (vb, va)
    return hi - lo


def review(raw: dict, batteries: dict | None = None) -> dict:
    """The check of a strategy for the editor (REQ-VEH-083): ``errors`` (what stops a case: problems of the file and
    conditions on batteries the architecture does not have), ``warnings`` (each with ``fix`` when the editor can fix
    it), ``infos`` and the conditions as sentences. ``batteries``: id → name of the traction batteries."""
    names = dict(batteries or {})
    try:
        s = check(raw)
        errors = []
    except StrategyError as exc:
        return {"errors": exc.problems, "warnings": [], "infos": [], "sentences": {}}
    sentences = {k: sentence(c, s, names) for k, c in s["conditions"].items()}
    for cid, c in s["conditions"].items():
        for it in c["items"]:
            if it.get("of") and batteries is not None and it["of"] not in names:
                errors.append(f"Condition {cid} ({c['name']}): the traction battery «{it['of']}» is not in the architecture")
    warnings, infos = [], []
    for st in s["states"]:
        if len(s["states"]) > 1 and not _outgoing(s, st):
            warnings.append({"text": f"State «{st}» has no exit: once there, the vehicle stays in it until the end of the run",
                             "state": st})
    text_all = " ".join(t["when"] for t in s["transitions"]).replace("(", " ").replace(")", " ").split()
    used = set(text_all)
    for cid, c in s["conditions"].items():
        if cid not in used:
            warnings.append({"text": f"Condition {cid} «{c['name']}» is not used by any transition", "condition": cid,
                             "fix": {"kind": "delete_condition", "condition": cid}})
    pused = set(used)
    for c in s["conditions"].values():
        pused |= {it["value"] for it in c["items"] if isinstance(it["value"], str)}
    for st in s["states"].values():
        pused |= {v for v in st.values() if isinstance(v, str)}
    for p in s["parameters"]:
        if p not in pused:
            infos.append({"text": f"Parameter «{p}» is not used"})
    seen = set()
    for t1 in s["transitions"]:
        a = _simple(s, t1["when"])
        if a is None:
            continue
        for t2 in s["transitions"]:
            if t2 is t1 or (t2["id"], t1["id"]) in seen:
                continue
            if not (t1["to"] in t2["from"] and t2["to"] in t1["from"]):
                continue
            b = _simple(s, t2["when"])
            if b is None:
                continue
            seen.add((t1["id"], t2["id"]))
            if s["conditions"][a[0]].get("hold_s") or s["conditions"][b[0]].get("hold_s"):
                continue                                      # the «held for» time already separates them
            g = 0.0 if a[0] == b[0] and a[1] != b[1] else _gap(s, a, b)
            if g is not None and g <= 0:
                cid = b[0]
                it = s["conditions"][cid]["items"][0]
                sig = it["signal"]
                step = 5.0 if sig == "soc" else 5.0 if sig == "t_batt" else 0.0
                warnings.append({"text": f"«{t2['to']}» and «{t1['to']}» may switch "
                                         f"back and forth: {t1['id']} and {t2['id']} have no gap between their values",
                                 "transitions": [t1["id"], t2["id"]],
                                 "fix": {"kind": "hysteresis", "transition": t2["id"], "condition": cid, "step": step or None}})
    for st in s["states"]:
        out = sorted(_outgoing(s, st), key=lambda t: t["priority"])
        if len(out) > 1:
            infos.append({"text": f"From «{st}», when several hold, the first wins: " + ", ".join(t["id"] for t in out),
                          "state": st})
    return {"errors": errors, "warnings": warnings, "infos": infos, "sentences": sentences}


def try_step(raw: dict, state: str, signals: dict, batteries: list | None = None) -> dict:
    """«Try it» (REQ-VEH-083): from ``state``, with the signals given (``soc`` and ``t_batt`` may be a mapping battery id →
    value), which transition holds and where the vehicle goes. The «held for» times are taken as already held."""
    from .engine import Controller
    s = check(raw)
    if state not in s["states"]:
        state = s["initial"]
    s = {**s, "conditions": {k: {**c, "hold_s": 0.0} for k, c in s["conditions"].items()}}
    ids = list(batteries or [])
    sig = dict(signals or {})

    def per(name, default):
        v = sig.get(name, default)
        return {b: float(v.get(b, default) if isinstance(v, dict) else v) for b in ids} if ids else {}
    socs = {b: v / 100.0 for b, v in per("soc", 50.0).items()}
    Ts = per("t_batt", 25.0)
    D = float(sig.get("p_demand", 0.0))
    avail = bool(sig.get("line_available", True))
    ctrl = Controller(s, [0.0, 1.0], [D * 1e3] * 2, [float(sig.get("v_kmh", 0.0))] * 2, [float(sig.get("x_km", 0.0)) * 1e3] * 2,
                      [] if avail else [(-1e12, 1e12)], (), battery=bool(ids), batteries=ids or None,
                      aux_W=[float(sig.get("p_aux", 0.0)) * 1e3] * 2, u_nominal=float(sig.get("u_line", math.nan)))
    ctrl.state = state
    ctrl.t_in = -float(sig.get("time_in_state_s", 0.0))
    ctrl.p_prev = {b: float(sig.get("p_batt", 0.0)) / max(len(ids), 1) for b in ids}
    for k in ("notch", "p_diesel", "fuel_l"):
        if k in sig:
            ctrl.diesel[k] = float(sig[k])
    if "diesel_on" in sig:
        ctrl.diesel["diesel_on"] = bool(sig["diesel_on"])
    ctrl.step(0, 0.0, socs, Ts)
    held = {cid: bool(ctrl.since.get(cid) is not None) for cid in s["conditions"]}
    hit = ctrl.log[0] if ctrl.log else None
    return {"from": state, "to": hit["to"] if hit else state, "transition": hit["id"] if hit else None,
            "conditions": held, "soc_lowest": (min(socs.values()) * 100.0) if socs else None}
