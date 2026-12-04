"""Reading the device list and the wire list of one car (REQ-SCH-003, 005, 006, 025).

Each list is its own Excel workbook: one sheet, a column header row (searched in the first rows, row 1 today) and one
row per wire or per device part; every cell is text (numbers included, codes with leading zeros). A file is
recognised as a wire list or a device list by its header row, never by its name.
"""
from __future__ import annotations

import io
import math
import re
from collections import Counter

WIRE_COLUMNS = ("NAME", "CABLE TYPE", "LENGTH", "COLOR", "SIGNAL", "LABEL", "ID.CABLE", "HARNESS", "BUNDLES",
                "DEVICE ORIG", "PIN ORIG", "ZONE LOC ORIG", "ZONE WORK ORIG", "TERMINAL ORIG",
                "DEVICE DEST", "PIN DEST", "ZONE LOC DEST", "ZONE WORK DEST", "TERMINAL DEST")
WIRE_REQUIRED = ("NAME", "DEVICE ORIG", "PIN ORIG", "DEVICE DEST", "PIN DEST")
DEVICE_COLUMNS = ("NAME", "ZONE", "HARNESS", "DESCRIPTION", "CANT", "SUPPLIER", "MANUFACTURER", "REFERENCE", "TYPE")
DEVICE_REQUIRED = ("NAME",)
HEADER_SEARCH_ROWS = 15
#: mm² of the AWG sizes that appear in data and sensor cables
AWG_MM2 = {30: 0.051, 28: 0.081, 26: 0.129, 24: 0.205, 22: 0.326, 20: 0.518, 18: 0.823, 16: 1.31, 14: 2.08,
           12: 3.31, 10: 5.26}


def _norm(h) -> str:
    return re.sub(r"\s+", " ", str(h or "").strip().upper().replace("_", " "))


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def classify(header: list[str]) -> str | None:
    """'wires', 'devices' or None, from a normalised header row."""
    h = set(header)
    if {"DEVICE ORIG", "DEVICE DEST"} <= h and "NAME" in h:
        return "wires"
    if "NAME" in h and ({"DESCRIPTION", "TYPE"} & h or {"ZONE", "REFERENCE"} <= h) and "DEVICE ORIG" not in h:
        return "devices"
    return None


def cable_section(cable_type: str) -> tuple[float | None, bool]:
    """(cross-section in mm², shielded) from the free text of CABLE TYPE (REQ-SCH-005)."""
    t = str(cable_type or "").strip().upper()
    shielded = bool(re.search(r"(?:^|\s)S$", t))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:MM2?|M)(?:\s+S)?\s*$", t)
    if m:
        return float(m.group(1).replace(",", ".")), shielded
    m = re.search(r"\(?\s*(\d+)\s*[Xx×]\s*(\d+)\s*AWG", t) or re.search(r"(\d+)\s*AWG", t)
    if m:
        awg = int(m.group(m.lastindex))
        return AWG_MM2.get(awg), shielded
    return None, shielded


def car_of_zone(zone: str) -> str | None:
    """The car letter that starts a zone code (``A14`` → A, ``C01.1`` → C)."""
    m = re.match(r"\s*([A-Za-z])", str(zone or ""))
    return m.group(1).upper() if m else None


def revision_from_name(name: str) -> str:
    """Revision proposed from the file name (``…_B0_…`` → B0)."""
    m = re.search(r"(?:^|[_\-\s])([A-Z]\d{1,2})(?=[_\-\s.]|$)", str(name or ""))
    return m.group(1) if m else ""


def read(raw: bytes, name: str) -> dict:
    """One workbook → {kind, name, header, rows: [{col: text, "_row": n}], car (proposed), revision, report}."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - openpyxl raises several kinds for a bad file
        raise ValueError(f"«{name}» is not an Excel workbook that can be read ({exc})") from None
    ws = wb.worksheets[0]
    head, kind, hrow = None, None, 0
    rows_iter = ws.iter_rows(values_only=True)
    buffered = []
    for i, r in enumerate(rows_iter, start=1):
        buffered.append(r)
        h = [_norm(x) for x in r]
        k = classify(h)
        if k:
            head, kind, hrow = h, k, i
            break
        if i >= HEADER_SEARCH_ROWS:
            break
    if not kind:
        wb.close()
        raise ValueError(f"«{name}»: no header row of a device list or a wire list in the first {HEADER_SEARCH_ROWS} "
                         f"rows. A wire list needs the columns {', '.join(WIRE_REQUIRED)}; a device list NAME, ZONE, "
                         f"DESCRIPTION, TYPE, REFERENCE…")
    rows = []
    for i, r in enumerate(rows_iter, start=hrow + 1):
        vals = [_text(x) for x in r]
        if not any(vals):
            continue
        d = {h: (vals[j] if j < len(vals) else "") for j, h in enumerate(head) if h}
        d["_row"] = i
        rows.append(d)
    wb.close()
    required = WIRE_REQUIRED if kind == "wires" else DEVICE_REQUIRED
    report = {"rows": len(rows), "empty": [], "bad": [], "duplicates": [], "info": []}
    missing_cols = [c for c in required if c not in head]
    if missing_cols:
        raise ValueError(f"«{name}»: the {kind[:-1]} list has no column {', '.join(missing_cols)}")
    for r in rows:
        empty = [c for c in required if not r.get(c)]
        if empty:
            report["empty"].append({"row": r["_row"], "name": r.get("NAME", ""), "fields": empty})
    zones = []
    if kind == "wires":
        seen = Counter()
        for r in rows:
            ln = r.get("LENGTH", "")
            if ln:
                try:
                    v = float(ln.replace(",", "."))
                    if not math.isfinite(v) or v < 0:
                        raise ValueError
                except ValueError:
                    report["bad"].append({"row": r["_row"], "name": r.get("NAME", ""),
                                          "detail": f"length «{ln}» is not a number"})
            ct = r.get("CABLE TYPE", "")
            sec, _ = cable_section(ct)
            if ct and sec is None:
                report["info"].append({"row": r["_row"], "name": r.get("NAME", ""),
                                       "detail": f"no cross-section in the cable type «{ct}»"})
            seen[r.get("NAME", "")] += 1
            zones += [r.get("ZONE LOC ORIG", ""), r.get("ZONE LOC DEST", "")]
        report["duplicates"] = [{"name": n, "count": c} for n, c in seen.items() if n and c > 1]
    else:
        zones = [r.get("ZONE", "") for r in rows]
        full = Counter(tuple(sorted((k, v) for k, v in r.items() if k != "_row")) for r in rows)
        report["duplicates"] = [{"name": dict(k).get("NAME", ""), "count": c} for k, c in full.items() if c > 1]
    letters = Counter(c for c in (car_of_zone(z) for z in zones if z) if c)
    return {"kind": kind, "name": name, "header": [h for h in head if h], "header_row": hrow, "rows": rows,
            "car": letters.most_common(1)[0][0] if letters else "", "cars_seen": dict(letters),
            "revision": revision_from_name(name), "report": report}
