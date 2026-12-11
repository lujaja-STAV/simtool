"""A strategy exported as functional requirements (REQ-VEH-054): one per initial state, state and transition, with the
signals and parameters, as Markdown and CSV. The strategy file is the single source of the requirements."""
from __future__ import annotations

import csv
import io
import re

from .file import SIGNALS

REGEN_TEXT = {"battery": "to the battery", "line": "to the line", "battery_then_line": "to the battery, then to the line",
              "line_then_battery": "to the line, then to the battery", "none": "to the rheostat"}


def _v(s: dict, v) -> str:
    if isinstance(v, str):
        p = s["parameters"][v]
        return f"{v} ({p['value']:g} {p['unit']})".replace(" )", ")")
    return f"{v:g} kW"


def _when(s: dict, expr: str) -> str:
    """The condition with the values of the parameters, written for people."""
    def one(m):
        w = m.group(0)
        if w in (s.get("conditions") or {}):                # named condition (REQ-VEH-081): its sentence
            from .review import sentence
            return f"«{s['conditions'][w]['name']}» ({sentence(s['conditions'][w], s)})"
        if w in s["parameters"]:
            p = s["parameters"][w]
            return f"{w} ({p['value']:g} {p['unit']})".replace(" )", ")")
        return w
    e = expr.replace(">=", "≥").replace("<=", "≤").replace("!=", "≠").replace("==", "=")
    return re.sub(r"[A-Za-z_][A-Za-z_0-9]*", one, e)


def _state_text(s: dict, k: str) -> str:
    st = s["states"][k]
    desc = f" ({st['description'].rstrip('.')})" if st["description"] else ""
    if not st["line"]:
        line = "take no power from the line"
    elif st["line_limit_kW"] is None:
        line = "take from the line the power it needs"
    else:
        line = f"take from the line up to {_v(s, st['line_limit_kW'])}"
    b = st["battery"]
    lim = f", up to {_v(s, st['battery_limit_kW'])}" if st["battery_limit_kW"] is not None else ""
    if b == "discharge":
        bat = ("the battery shall give first" if st["priority"] == "battery" else "the battery shall give the power above the line") + lim
    elif b == "charge":
        bat = f"the battery shall be charged from the line with {_v(s, st['charge_kW'])}{lim}"
    else:
        bat = "the battery shall give no traction power"
    if b == "charge" and st.get("charge_from") == "diesel":
        bat = bat.replace("charged from the line", "charged from the diesel")
    dm = st.get("diesel") or "off"                       # REQ-VEH-058
    dl = f", up to {_v(s, st['diesel_limit_kW'])} at the DC link" if st.get("diesel_limit_kW") is not None else ""
    if dm == "notch":
        diesel = f"; the diesel shall run in notch {_n(s, st.get('diesel_notch'))}{dl}"
    else:
        diesel = {"off": "", "idle": "; the diesel shall run at idle (notch 0) and give no power",
                  "follow": f"; the diesel shall run in the lowest notch that covers the power asked from it{dl}"}[dm]
    order = ""
    if st.get("sources"):
        order = "; the sources shall give the traction power in this order: " + ", ".join(st["sources"])
    elif dm != "off":
        order = "; the diesel shall give the traction power the line and the battery do not give"
    return (f"In state {k}{desc} the vehicle shall {line}; {bat}{diesel}{order}; the braking energy shall go "
            f"{REGEN_TEXT[st['regen']]}.")


def _n(s: dict, v) -> str:
    if isinstance(v, str):
        return f"{v} ({s['parameters'][v]['value']:g})"
    return f"{int(v)}"


def rows(s: dict, prefix: str = "FUN-ENE") -> list[dict]:
    out = []

    def add(kind, text, ref, src):
        out.append({"id": f"{prefix}-{len(out) + 1:03d}", "type": kind, "text": text, "sysfd": ref or "—", "source": src})
    add("Initial state", f"At start-up the energy management shall be in state {s['initial']}.", s["states"][s["initial"]]["sysfd"], "initial")
    for k in s["states"]:
        add("State", _state_text(s, k), s["states"][k]["sysfd"], f"state:{k}")
    for t in sorted(s["transitions"], key=lambda t: t["priority"]):
        fr = "any state" if t["from"] == ["*"] else " or ".join(t["from"])
        note = f" ({t['note']})" if t.get("note") else ""
        add("Transition", f"The energy management shall change from {fr} to {t['to']} when {_when(s, t['when'])}{note}.",
            t["sysfd"], f"transition:{t['id']}")
    return out


def to_csv(s: dict, prefix: str = "FUN-ENE") -> str:
    f = io.StringIO()
    w = csv.DictWriter(f, ["id", "type", "text", "sysfd", "source"], delimiter=";", lineterminator="\n")
    w.writeheader()
    w.writerows(rows(s, prefix))
    return "﻿" + f.getvalue()


def to_markdown(s: dict, prefix: str = "FUN-ENE") -> str:
    doc = s.get("sysfd") or {}
    ref = f"Reference document: {doc.get('document')}" + (f", version {doc['version']}" if doc.get("version") else "") + "." if doc.get("document") else ""
    cell = lambda x: str(x).replace("|", "\\|")
    md = [f"# Functional requirements of the energy management: {s['name']}", "",
          f"Generated by simtool from the strategy «{s['name']}» (format simtool-strategy-1). {ref}".rstrip(), ""]
    if s.get("description"):
        md += [s["description"], ""]
    md += ["## Signals and parameters", "", "| Name | Kind | Unit | Value | Description |", "|---|---|---|---|---|"]
    md += [f"| {k} | signal | {u} | — | {cell(d)} |" for k, (u, d) in SIGNALS.items()]
    md += [f"| {k} | parameter | {v['unit']} | {v['value']:g} | {cell(v['description'])} |" for k, v in s["parameters"].items()]
    md += ["", "## Requirements", "", "| ID | Type | Requirement | SysFD | Source |", "|---|---|---|---|---|"]
    md += [f"| {r['id']} | {r['type']} | {cell(r['text'])} | {cell(r['sysfd'])} | `{r['source']}` |" for r in rows(s, prefix)]
    return "\n".join(md) + "\n"
