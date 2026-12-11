"""Energy management strategy file ``simtool-strategy-1`` (REQ-VEH-052, Appendix B of the vehicle requirements).

The file is checked completely before it is used: every problem is listed together and nothing is half loaded. The
result of :func:`parse` / :func:`check` is a plain dict (JSON and YAML friendly) that the project keeps; the formulas
are compiled again when the strategy runs (:mod:`.engine`)."""
from __future__ import annotations

import ast
import math

import yaml

FORMAT = "simtool-strategy-1"

#: signals the simulation gives to the state machine at every step (name: (unit, description))
SIGNALS = {
    "soc": ("%", "State of charge of the battery"),
    "t_batt": ("°C", "Cell temperature"),
    "p_demand": ("kW", "Power demanded from the sources by this battery's share of the train (> 0 traction)"),
    "line_available": ("", "Catenary available (false in the sections without catenary of the case)"),
    "v_kmh": ("km/h", "Speed"),
    "x_km": ("km", "Position on the route"),
    "t_s": ("s", "Time from the start of the run"),
    "time_in_state_s": ("s", "Time spent in the present state"),
    # diesel gensets (REQ-VEH-058); the values of the previous step
    "notch": ("", "Notch of the diesel gensets (-1 when stopped, 0 idle)"),
    "p_diesel": ("kW", "Power of the diesel gensets at the DC link"),
    "diesel_on": ("", "Diesel running (true unless stopped)"),
    "fuel_l": ("L", "Fuel used from the start of the run"),
    # one state machine for the vehicle (REQ-VEH-085, 086)
    "p_batt": ("kW", "Power of the batteries in the previous step (> 0 discharge)"),
    "u_line": ("V", "Voltage of the line at the position of the train"),
    "p_aux": ("kW", "Auxiliary power covered by the batteries' share"),
}
#: signals that can point to one traction battery (``of`` in a condition, REQ-VEH-081)
BATTERY_SIGNALS = ("soc", "t_batt", "p_batt")
#: signals that are true or false
BOOL_SIGNALS = ("line_available", "diesel_on")
OPS = ("<", "<=", ">", ">=", "==", "!=")
AUX_FROM = ("traction", "line", "battery", "diesel")
BATTERY_MODES = ("discharge", "charge", "idle")
PRIORITIES = ("line", "battery")
REGEN = ("battery", "line", "battery_then_line", "line_then_battery", "none")
DIESEL_MODES = ("off", "idle", "notch", "follow")
SOURCE_NAMES = ("line", "diesel", "battery")
CHARGE_FROM = ("line", "diesel")
STATE_KEYS = {"description", "sysfd", "line", "line_limit_kW", "battery", "priority", "battery_limit_kW", "charge_kW", "regen",
              "diesel", "diesel_notch", "diesel_limit_kW", "sources", "charge_from", "aux_from"}


def uses_diesel(strategy: dict) -> bool:
    """True when some state of the strategy runs the diesel (REQ-VEH-058)."""
    return any((v.get("diesel") or "off") != "off" for v in (strategy.get("states") or {}).values())


def source_order(state: dict) -> list[str]:
    """Order in which the sources of a state give traction power (REQ-VEH-058): ``sources`` when given, otherwise the
    ``priority`` of the battery with the diesel last when it runs."""
    order = list(state.get("sources") or [])
    if not order:
        order = ["battery", "line"] if state.get("priority") == "battery" else ["line", "battery"]
    if (state.get("diesel") or "off") != "off" and "diesel" not in order:
        order.append("diesel")
    return [x for x in order if x in SOURCE_NAMES]
TRANSITION_KEYS = {"id", "from", "to", "when", "sysfd", "priority", "note", "returns"}
TOP_KEYS = {"format", "name", "description", "sysfd", "parameters", "initial", "states", "transitions", "conditions", "layout"}
CONDITION_KEYS = {"name", "match", "items", "hold_s"}
RESERVED = {"true", "false", "and", "or", "not"}

_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.UAdd, ast.Compare,
            ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
            ast.Name, ast.Load, ast.Constant)


class StrategyError(ValueError):
    """The strategy cannot be used; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("The strategy is not valid:\n - " + "\n - ".join(self.problems))


def _formula(text: str, names: set[str]) -> tuple[ast.Expression | None, list[str]]:
    """Parse a formula and list what is not allowed in it."""
    src = str(text).strip()
    py = " ".join({"true": "True", "false": "False"}.get(w, w) for w in src.replace("(", " ( ").replace(")", " ) ").split())
    try:
        tree = ast.parse(py, mode="eval")
    except SyntaxError:
        return None, [f"«{src}» is not a valid formula"]
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            bad.append(f"«{src}»: {type(node).__name__.lower()} not allowed (only numbers, names, + - * /, comparisons, and, or, not)")
        elif isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, bool)):
            bad.append(f"«{src}»: only numbers, true and false can be written")
        elif isinstance(node, ast.Name) and node.id not in names:
            bad.append(f"«{src}»: «{node.id}» is not a signal, a parameter or a condition")
    return tree, sorted(set(bad))


def compile_formula(text: str, names: set[str]):
    """Code object of a checked formula (raises ``StrategyError`` if it is not allowed)."""
    tree, bad = _formula(text, names)
    if bad or tree is None:
        raise StrategyError(bad or [f"«{text}» is not a valid formula"])
    return compile(tree, "<strategy>", "eval")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def check(d) -> dict:
    """The strategy normalised (defaults filled in), or ``StrategyError`` with every problem."""
    P: list[str] = []
    if not isinstance(d, dict):
        raise StrategyError(["The file is not a YAML mapping (key: value)"])
    if d.get("format") != FORMAT:
        P.append(f"format must be «{FORMAT}» (found «{d.get('format')}»)")
    P += [f"unknown key «{k}» at the top of the file" for k in d if k not in TOP_KEYS]
    name = d.get("name")
    if not isinstance(name, str) or not name.strip():
        P.append("name is missing")
    sysfd = d.get("sysfd") or {}
    if not isinstance(sysfd, dict):
        P.append("sysfd must be a mapping (document, version)")
        sysfd = {}
    params = d.get("parameters") or {}
    if not isinstance(params, dict):
        P.append("parameters must be a mapping")
        params = {}
    par = {}
    for k, v in params.items():
        k = str(k)
        if not k.isidentifier() or k in RESERVED:
            P.append(f"parameter «{k}»: the name must be letters, digits and _ (not starting with a digit)")
        elif k in SIGNALS:
            P.append(f"parameter «{k}»: it is the name of a signal")
        v = v if isinstance(v, dict) else {"value": v}
        if not _num(v.get("value")):
            P.append(f"parameter «{k}»: value «{v.get('value')}» is not a number")
        par[k] = {"value": v.get("value"), "unit": str(v.get("unit") or ""), "description": str(v.get("description") or "")}
    conds, P_c = _conditions(d.get("conditions"), par)
    P += P_c
    names = set(SIGNALS) | set(par) | set(conds)

    def limit(where, key, v):
        if v in (None, ""):
            return None
        if _num(v):
            if v < 0:
                P.append(f"{where}: {key} must be 0 or more")
            return v
        if isinstance(v, str) and v in par:
            return v
        P.append(f"{where}: {key} = «{v}» is not a number or a parameter")
        return None

    states = d.get("states") or {}
    if not isinstance(states, dict) or not states:
        P.append("states: at least one state is needed")
        states = {}
    st = {}
    for k, v in states.items():
        k, w = str(k), f"state {k}"
        if not isinstance(v, dict):
            P.append(f"{w}: must be a mapping")
            continue
        P += [f"{w}: unknown key «{x}»" for x in v if x not in STATE_KEYS]
        if not str(v.get("sysfd") or "").strip():
            P.append(f"{w}: the SysFD reference (sysfd) is missing")
        mode = v.get("battery", "idle")
        if mode not in BATTERY_MODES:
            P.append(f"{w}: battery must be one of {', '.join(BATTERY_MODES)}")
        pr = v.get("priority", "line")
        if pr not in PRIORITIES:
            P.append(f"{w}: priority must be line or battery")
        rg = v.get("regen", "battery_then_line")
        if rg not in REGEN:
            P.append(f"{w}: regen must be one of {', '.join(REGEN)}")
        line = v.get("line", True)
        if not isinstance(line, bool):
            P.append(f"{w}: line must be true or false")
        dm = v.get("diesel", "off")
        if dm not in DIESEL_MODES:
            P.append(f"{w}: diesel must be one of {', '.join(DIESEL_MODES)}")
            dm = "off"
        notch = v.get("diesel_notch")
        if dm == "notch":
            if notch in (None, ""):
                P.append(f"{w}: diesel_notch is needed when the diesel runs in a fixed notch")
            elif not ((_num(notch) and notch >= 0 and float(notch) == int(notch)) or (isinstance(notch, str) and notch in par)):
                P.append(f"{w}: diesel_notch = «{notch}» is not a whole number of 0 or more or a parameter")
        elif notch not in (None, ""):
            P.append(f"{w}: diesel_notch is only used with diesel: notch")
        order = v.get("sources")
        if order is not None:
            if not isinstance(order, list) or not order or any(x not in SOURCE_NAMES for x in order) or len(set(order)) != len(order):
                P.append(f"{w}: sources must be a list of line, diesel and battery, each one once")
                order = None
        cf = v.get("charge_from", "line")
        if cf not in CHARGE_FROM:
            P.append(f"{w}: charge_from must be line or diesel")
            cf = "line"
        aux = v.get("aux_from", "traction")
        if aux not in AUX_FROM:
            P.append(f"{w}: aux_from must be one of {', '.join(AUX_FROM)}")
            aux = "traction"
        if cf == "diesel" and dm == "off" and mode == "charge":
            P.append(f"{w}: the battery charges from the diesel but the diesel is off")
        s = {"description": str(v.get("description") or ""), "sysfd": str(v.get("sysfd") or "").strip(),
             "line": line is not False, "line_limit_kW": limit(w, "line_limit_kW", v.get("line_limit_kW")),
             "battery": mode, "priority": pr, "battery_limit_kW": limit(w, "battery_limit_kW", v.get("battery_limit_kW")),
             "charge_kW": limit(w, "charge_kW", v.get("charge_kW")), "regen": rg,
             "diesel": dm, "diesel_notch": notch if dm == "notch" else None,
             "diesel_limit_kW": limit(w, "diesel_limit_kW", v.get("diesel_limit_kW")),
             "sources": list(order) if order else None, "charge_from": cf, "aux_from": aux}
        if mode == "charge" and s["charge_kW"] is None:
            P.append(f"{w}: charge_kW is needed when the battery charges")
        st[k] = s
    init = d.get("initial")
    if init not in st:
        P.append(f"initial state «{init}» is not one of the states")

    trs = d.get("transitions") or []
    if not isinstance(trs, list):
        P.append("transitions must be a list")
        trs = []
    tr, ids = [], set()
    for n, t in enumerate(trs, 1):
        if not isinstance(t, dict):
            P.append(f"transition {n}: must be a mapping")
            continue
        tid = str(t.get("id") or f"T{n:02d}")
        w = f"transition {tid}"
        if tid in ids:
            P.append(f"{w}: the id is repeated")
        ids.add(tid)
        P += [f"{w}: unknown key «{x}»" for x in t if x not in TRANSITION_KEYS]
        fr = t.get("from")
        fr = ["*"] if fr == "*" else [fr] if isinstance(fr, str) else fr
        if not isinstance(fr, list) or not fr:
            P.append(f"{w}: from must be a state, a list of states or \"*\"")
            fr = []
        fr = [str(x) for x in fr]
        P += [f"{w}: state «{x}» does not exist" for x in fr if x != "*" and x not in st]
        to = str(t.get("to"))
        if to not in st:
            P.append(f"{w}: state «{to}» (to) does not exist")
        if not str(t.get("sysfd") or "").strip():
            P.append(f"{w}: the SysFD reference (sysfd) is missing")
        when = t.get("when")
        if when in (None, ""):
            P.append(f"{w}: the condition (when) is missing")
        else:
            P += [f"{w}: {x}" for x in _formula(str(when), names)[1]]
        prio = t.get("priority", 10)
        if not _num(prio):
            P.append(f"{w}: priority must be a number")
            prio = 10
        tr.append({"id": tid, "from": fr, "to": to, "when": str(when if when is not None else "").strip(),
                   "sysfd": str(t.get("sysfd") or "").strip(), "priority": prio, "note": str(t.get("note") or ""),
                   "returns": str(t.get("returns") or "")})
    for t in tr:
        if t["returns"] and t["returns"] not in ids:
            P.append(f"transition {t['id']}: returns «{t['returns']}» is not a transition")
    if st and init in st:               # every state must be reachable from the initial one
        reach, grow = {init}, True
        while grow:
            grow = False
            for t in tr:
                if t["to"] in st and t["to"] not in reach and ("*" in t["from"] or reach & set(t["from"])):
                    reach.add(t["to"])
                    grow = True
        P += [f"state {k} cannot be reached from the initial state" for k in st if k not in reach]
    layout = d.get("layout") or {}
    if not isinstance(layout, dict):
        P.append("layout must be a mapping (state: [x, y])")
        layout = {}
    lay = {}
    for k, v in layout.items():
        if str(k) in st and isinstance(v, (list, tuple)) and len(v) == 2 and all(_num(x) for x in v):
            lay[str(k)] = [float(v[0]), float(v[1])]
    if P:
        raise StrategyError(P)
    return {"format": FORMAT, "name": name.strip(), "description": str(d.get("description") or ""),
            "sysfd": {"document": str(sysfd.get("document") or ""), "version": str(sysfd.get("version") or "")},
            "parameters": par, "initial": init, "states": st, "transitions": tr, "conditions": conds, "layout": lay}


def problems(d) -> list[str]:
    """Every problem of a strategy (empty list when it is valid): what the editor lists (REQ-VEH-079)."""
    try:
        check(d)
    except StrategyError as exc:
        return exc.problems
    return []


def _conditions(raw, par: dict) -> tuple[dict, list[str]]:
    """Named conditions (REQ-VEH-081, Appendix B «Conditions and vehicle signals»): normalised, and their problems."""
    P: list[str] = []
    if raw in (None, ""):
        return {}, P
    if not isinstance(raw, dict):
        return {}, ["conditions must be a mapping (id: condition)"]
    out = {}
    for cid, c in raw.items():
        cid, w = str(cid), f"condition {cid}"
        if not cid.isidentifier() or cid in RESERVED:
            P.append(f"{w}: the id must be letters, digits and _ (not starting with a digit)")
        elif cid in SIGNALS or cid in par:
            P.append(f"{w}: the id is the name of a signal or a parameter")
        if not isinstance(c, dict):
            P.append(f"{w}: must be a mapping")
            continue
        P += [f"{w}: unknown key «{x}»" for x in c if x not in CONDITION_KEYS]
        match = c.get("match", "all")
        if match not in ("all", "any"):
            P.append(f"{w}: match must be all or any")
            match = "all"
        hold = c.get("hold_s", 0) or 0
        if not _num(hold) or hold < 0:
            P.append(f"{w}: hold_s must be a number of seconds, 0 or more")
            hold = 0
        items = c.get("items") or []
        if not isinstance(items, list) or not items:
            P.append(f"{w}: at least one check (items) is needed")
            items = []
        its = []
        for n, it in enumerate(items, 1):
            wi = f"{w}, check {n}"
            if not isinstance(it, dict):
                P.append(f"{wi}: must be a mapping (signal, op, value)")
                continue
            sig, op, val, of = it.get("signal"), it.get("op"), it.get("value"), it.get("of")
            if sig not in SIGNALS:
                P.append(f"{wi}: «{sig}» is not a signal")
            if op not in OPS:
                P.append(f"{wi}: the comparison «{op}» is not one of {' '.join(OPS)}")
            if of not in (None, ""):
                if sig not in BATTERY_SIGNALS:
                    P.append(f"{wi}: «of» is only for the signals of a battery ({', '.join(BATTERY_SIGNALS)})")
                of = str(of)
            else:
                of = None
                if sig == "p_batt":
                    pass                                      # the batteries together
            if sig in BOOL_SIGNALS:
                if not isinstance(val, bool) or op not in ("==", "!="):
                    P.append(f"{wi}: «{sig}» is yes or no: use «==» or «!=» with true or false")
            elif not (_num(val) or (isinstance(val, str) and val in par)):
                P.append(f"{wi}: the value «{val}» is not a number or a parameter")
            its.append({"signal": sig, "op": op, "value": val, **({"of": of} if of else {})})
        out[cid] = {"name": str(c.get("name") or cid), "match": match, "items": its, "hold_s": float(hold)}
    return out, P


class _Loader(yaml.SafeLoader):
    pass


def _no_dupes(loader, node, deep=False):
    keys = set()
    for k, _ in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in keys:
            raise yaml.constructor.ConstructorError(None, None, f"key «{key}» is repeated", k.start_mark)
        keys.add(key)
    return loader.construct_mapping(node, deep)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dupes)


def parse(text: str | bytes) -> dict:
    """Read and check a strategy YAML (``StrategyError`` with every problem)."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise StrategyError(["The file is not UTF-8 text"]) from None
    try:
        d = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as exc:
        raise StrategyError([f"YAML: {str(exc).splitlines()[0] if str(exc) else exc}"]) from None
    from ..core.filetypes import refuse_other
    try:
        refuse_other(d, "strategy")                    # REQ-GEN-044: a motor or battery file says so
    except ValueError as exc:
        raise StrategyError([str(exc)]) from None
    return check(d)


def dump(s: dict) -> str:
    """The strategy as YAML text (what «Export» writes and the text editor shows)."""
    out = {"format": FORMAT, "name": s["name"]}
    if s.get("description"):
        out["description"] = s["description"]
    if any((s.get("sysfd") or {}).values()):
        out["sysfd"] = s["sysfd"]
    if s.get("parameters"):
        out["parameters"] = {k: {kk: vv for kk, vv in v.items() if vv not in ("", None)} for k, v in s["parameters"].items()}
    if s.get("conditions"):
        out["conditions"] = {k: {"name": c["name"], **({"match": c["match"]} if c.get("match", "all") != "all" else {}),
                                 "items": [dict(i) for i in c["items"]], **({"hold_s": c["hold_s"]} if c.get("hold_s") else {})}
                             for k, c in s["conditions"].items()}
    out["initial"] = s["initial"]
    out["states"] = {}
    for k, v in s["states"].items():
        x = {"description": v["description"], "sysfd": v["sysfd"], "line": v["line"], "line_limit_kW": v["line_limit_kW"],
             "battery": v["battery"], "priority": v["priority"], "battery_limit_kW": v["battery_limit_kW"],
             "charge_kW": v["charge_kW"], "regen": v["regen"]}
        if v["battery"] != "discharge":
            x.pop("priority")
        if v["battery"] != "charge":
            x.pop("charge_kW")
        dm = v.get("diesel") or "off"                    # REQ-VEH-058: written only when the diesel is used
        if dm != "off":
            x.update({"diesel": dm, "diesel_notch": v.get("diesel_notch"), "diesel_limit_kW": v.get("diesel_limit_kW")})
        if v.get("sources"):
            x["sources"] = list(v["sources"])
        if v["battery"] == "charge" and (v.get("charge_from") or "line") != "line":
            x["charge_from"] = v["charge_from"]
        if (v.get("aux_from") or "traction") != "traction":
            x["aux_from"] = v["aux_from"]
        out["states"][k] = {kk: vv for kk, vv in x.items() if vv not in (None, "")}
    out["transitions"] = []
    for t in s["transitions"]:
        x = {"id": t["id"], "from": t["from"][0] if len(t["from"]) == 1 else t["from"], "to": t["to"], "when": t["when"],
             "sysfd": t["sysfd"], "priority": t["priority"]}
        if t.get("note"):
            x["note"] = t["note"]
        if t.get("returns"):
            x["returns"] = t["returns"]
        out["transitions"].append(x)
    if s.get("layout"):
        out["layout"] = {k: [round(float(v[0]), 1), round(float(v[1]), 1)] for k, v in s["layout"].items()}
    return yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=120)
