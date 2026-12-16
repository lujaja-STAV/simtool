"""EMC requirements in files: Excel export with the evaluation, and requirement sets (REQ-EMC-003, REQ-EMC-005).

A **requirement set** is a library file independent of any project (e.g. one
per standard or per track-circuit type). A project loads the sets that apply;
each requirement keeps the name of its set in ``set``. Set files are YAML::

    simtool_requirement_set: 1
    name: Example track circuit
    description: ...
    requirements: [{id, name, reference, quantity, target, unit, integration_ms, notes, bands: [...]}, ...]

or the Excel workbook exported here (sheet «Requirements»).
"""
from __future__ import annotations

import yaml

from .. import __version__
from ..core import xlsx
from .emc import FILTERS, QUANTITIES

REQ_HEADERS = ["set", "id", "name", "reference", "quantity", "elements", "unit", "integration_ms",
               "f_centre_Hz", "width_Hz", "filter", "order", "limit", "notes"]
#: Column names of workbooks exported by simtool 0.2 (Spanish), still accepted on import.
LEGACY = {"nombre": "name", "referencia": "reference", "magnitud": "quantity", "elementos": "elements",
          "unidad": "unit", "integracion_ms": "integration_ms", "f_central_Hz": "f_centre_Hz", "ancho_Hz": "width_Hz",
          "filtro": "filter", "orden": "order", "limite": "limit", "notas": "notes"}


def export(reqs: list[dict], model_eval: list[dict] | None, meas_eval: list[dict] | None,
           project: dict | str | None = None, meas_info: str = "") -> bytes:
    if isinstance(project, str):
        project = {"project": {"name": project}}
    book = xlsx.Book("EMC requirements and evaluation", project or {}, translate=False)  # read back by simtool (REQ-GEN-089)
    rows = []
    for r in reqs:
        for b in r.get("bands") or [{}]:
            rows.append([r.get("set", ""), r.get("id"), r.get("name"), r.get("reference"), r.get("quantity"),
                         r.get("target", "*"), r.get("unit"), r.get("integration_ms"), b.get("f_c_Hz"), b.get("bw_Hz"),
                         b.get("filter"), b.get("order"), b.get("limit"), r.get("notes")])
    book.table("Requirements", REQ_HEADERS, rows, kind="input", widths={1: 24, 3: 40, 4: 28, 14: 40},
               description="One row per band. Editable and importable again as a requirement set. Quantities: "
                           + ", ".join(QUANTITIES) + ". Filters: " + ", ".join(FILTERS) + ".")
    head = ["Id", "Name", "Element", "f centre (Hz)", "Width (Hz)", "Filter", "Value", "Limit", "Unit", "Margin (dB)",
            "Result"]
    if model_eval is not None:
        rows = []
        for e in model_eval:
            if e.get("error"):
                rows.append([e.get("id"), e.get("name"), "", "", "", "", "", "", "", "", e["error"]])
                continue
            for t in e["targets"]:
                for b in t["bands"]:
                    rows.append([e["id"], e["name"], t["target"], b["f_c_Hz"], b["bw_Hz"], b["filter"], b["value"],
                                 b["limit"], b["unit"], b["margin_dB"], "Pass" if b["pass"] else "Fail"])
        book.table("Model evaluation", head, rows, kind="summary", widths={2: 40}, status_col=11,
                   description="Every requirement evaluated on the network model, band by band.")
    if meas_eval is not None:
        rows = []
        for e in meas_eval:
            if e.get("error"):
                rows.append([e.get("id"), e.get("name"), "", "", "", "", "", "", "", "", e["error"]])
                continue
            for b in e["bands"]:
                rows.append([e["id"], e["name"], f"measurement (worst window at t = {b['t_worst_s']:.2f} s)", b["f_c_Hz"],
                             b["bw_Hz"], b["filter"], b["value"], b["limit"], b["unit"], b["margin_dB"],
                             "Pass" if b["pass"] else "Fail"])
        book.table("Measurement evaluation", head, rows, kind="summary", widths={2: 40, 3: 34}, status_col=11,
                   description=f"Every requirement evaluated on the measurement: {meas_info or '—'}.")
    return book.to_bytes()


def import_requirements(data: bytes, set_name: str = "") -> list[dict]:
    try:
        rows = xlsx.read_sheet(data, "Requirements", ("id", "quantity"))
    except ValueError:
        rows = xlsx.read_sheet(data, "Requisitos", ("id", "magnitud"))          # workbook from simtool 0.2
    reqs: dict[str, dict] = {}
    for n, raw in enumerate(rows, start=2):
        r = {LEGACY.get(k, k): v for k, v in raw.items()}
        rid = str(r.get("id") or "").strip()
        if not rid:
            raise ValueError(f"Requirements, row {n}: the id is missing")
        q = str(r.get("quantity") or "").strip()
        if q not in QUANTITIES:
            raise ValueError(f"Requirements, row {n}: unknown quantity «{q}»")
        req = reqs.setdefault(rid, {"id": rid, "name": r.get("name") or rid, "reference": r.get("reference") or "",
                                    "quantity": q, "target": r.get("elements") or "*", "unit": r.get("unit") or "A",
                                    "integration_ms": r.get("integration_ms") or 500, "notes": r.get("notes") or "",
                                    "set": str(r.get("set") or set_name or ""), "bands": []})
        if r.get("f_centre_Hz") is None:
            continue
        try:
            req["bands"].append({"f_c_Hz": float(r["f_centre_Hz"]), "bw_Hz": float(r["width_Hz"]),
                                 "filter": str(r.get("filter") or "rect"), "order": int(r.get("order") or 1),
                                 "limit": float(r["limit"])})
        except (TypeError, ValueError, KeyError):
            raise ValueError(f"Requirements, row {n}: incomplete band (frequency, width and limit)") from None
    return list(reqs.values())


def set_to_yaml(name: str, reqs: list[dict], description: str = "") -> str:
    clean = [{k: v for k, v in r.items() if k != "set"} for r in reqs]
    return yaml.safe_dump({"simtool_requirement_set": 1, "name": name, "description": description,
                           "requirements": clean}, allow_unicode=True, sort_keys=False, width=110)


def set_from_yaml(text: str, fallback_name: str = "") -> tuple[str, list[dict]]:
    try:
        d = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML: {exc}") from None
    if not isinstance(d, dict) or "requirements" not in d:
        raise ValueError("The file is not a requirement set (it needs a 'requirements' list)")
    name = str(d.get("name") or fallback_name or "Requirement set")
    out = []
    for r in d["requirements"] or []:
        if r.get("quantity") not in QUANTITIES:
            raise ValueError(f"Requirement {r.get('id')}: unknown quantity «{r.get('quantity')}»")
        out.append({**r, "set": name})
    return name, out
