"""Readers: turn the source files of a schematic into the internal **dataset** (REQ-SCH-036).

Everything after the reader (network, view, corrections, cable types, calculation, results) works only on the
dataset and does not know where it came from. Today there is one reader, the Excel device and wire lists
(:mod:`lists`, REQ-SCH-003); the E3 reader (REQ-SCH-037) and the PDF reader (REQ-SCH-029) will be further readers
giving the same dataset.

Dataset::

    devices:  {(car, tag): {car, tag, zone, type, description, reference, row, file, parts: [...],
                            parent, system}}          # parent: nearest listed ancestor tag (REQ-SCH-024)
    wires:    [{car, name, cable_type, section, shielded, length_mm, length_text, signal, id_cable, harness, color,
                a: (car, tag, pin), b: (car, tag, pin), zone_a, zone_b, row, file}]
    cables:   {(car, id_cable): {car, id_cable, cable_type, wires: [names], shielded}}   # physical cables
    report:   [problems found while joining the cars]
    cars:     [cars with lists], cars_with_devices: {cars with a device list}, zones_bad: [zones of no car]
    source:   name of the reader
"""
from __future__ import annotations

from .lists import cable_section, car_of_zone

def build(files: list[dict], letters: list[str]) -> dict:
    """Devices and wires of the whole vehicle from the imported files (each with its ``car`` letter)."""
    devices: dict[tuple, dict] = {}
    wires: list[dict] = []
    report = []
    cars_with_devices = {f["car"] for f in files if f["kind"] == "devices"}
    for f in files:
        car = f["car"]
        if f["kind"] == "devices":
            for r in f["rows"]:
                tag = r.get("NAME", "")
                if not tag:
                    continue
                d = devices.setdefault((car, tag), {"car": car, "tag": tag, "zone": r.get("ZONE", ""),
                                                    "type": r.get("TYPE", ""), "description": r.get("DESCRIPTION", ""),
                                                    "reference": r.get("REFERENCE", ""), "row": r["_row"],
                                                    "file": f["name"], "parts": []})
                d["parts"].append({k: v for k, v in r.items() if k not in ("NAME",)})
                for k in ("zone", "type", "description", "reference"):
                    if not d[k]:
                        d[k] = r.get(k.upper(), "")
    seen_inter = {}
    for f in files:
        if f["kind"] != "wires":
            continue
        car = f["car"]
        for r in f["rows"]:
            sec, shielded = cable_section(r.get("CABLE TYPE", ""))
            ln = r.get("LENGTH", "")
            try:
                length = float(ln.replace(",", ".")) if ln else None
            except ValueError:
                length = None
            ca = car_of_zone(r.get("ZONE LOC ORIG", "")) or car
            cb = car_of_zone(r.get("ZONE LOC DEST", "")) or car
            w = {"car": car, "name": r.get("NAME", ""), "cable_type": r.get("CABLE TYPE", ""), "section": sec,
                 "shielded": shielded, "length_mm": length, "length_text": ln, "signal": r.get("SIGNAL", ""),
                 "id_cable": r.get("ID.CABLE", ""), "harness": r.get("HARNESS", ""), "color": r.get("COLOR", ""),
                 "a": (ca, r.get("DEVICE ORIG", ""), r.get("PIN ORIG", "")),
                 "b": (cb, r.get("DEVICE DEST", ""), r.get("PIN DEST", "")),
                 "zone_a": r.get("ZONE LOC ORIG", ""), "zone_b": r.get("ZONE LOC DEST", ""), "row": r["_row"],
                 "file": f["name"]}
            if ca != cb:                       # inter-car wire: counted once if listed in both cars (REQ-SCH-028)
                key = tuple(sorted([w["a"], w["b"]]))
                if key in seen_inter:
                    o = seen_inter[key]
                    if (o["length_mm"], o["section"]) != (w["length_mm"], w["section"]):
                        report.append({"level": "warning", "kind": "inter-car difference", "ref": w["name"],
                                       "car": car, "row": w["row"], "file": w["file"],
                                       "detail": f"listed in cars {o['car']} and {car} with different length or "
                                                 f"cross-section"})
                    continue
                seen_inter[key] = w
            wires.append(w)
    # tag hierarchy (REQ-SCH-024): the parent is the nearest ancestor present in the device list
    for (car, tag), d in devices.items():
        parts = tag.split("-")
        d["parent"] = next(("-".join(parts[:k]) for k in range(len(parts) - 1, 0, -1)
                            if (car, "-".join(parts[:k])) in devices), None)
        d["system"] = parts[0] if parts else ""
    zones_bad = sorted({z for w in wires for z in (w["zone_a"], w["zone_b"]) if z and car_of_zone(z) not in letters}
                       | {d["zone"] for d in devices.values() if d["zone"] and car_of_zone(d["zone"]) not in letters})
    # physical cables: cores and shield wires with the same ID.CABLE (REQ-SCH-027)
    cables: dict[tuple, dict] = {}
    for w in wires:
        if w["id_cable"]:
            c = cables.setdefault((w["car"], w["id_cable"]), {"car": w["car"], "id_cable": w["id_cable"],
                                                              "cable_type": w["cable_type"], "wires": [],
                                                              "shielded": False})
            c["wires"].append(w["name"])
            if w["shielded"] or w["signal"] == "BL" or str(w["a"][2]).upper().startswith("SH"):
                c["shielded"] = True
    for w in wires:
        c = cables.get((w["car"], w["id_cable"])) if w["id_cable"] else None
        if c and c["shielded"]:
            w["shielded"] = True
    return {"devices": devices, "wires": wires, "cables": cables, "report": report,
            "cars": sorted({f["car"] for f in files}), "cars_with_devices": cars_with_devices,
            "zones_bad": zones_bad, "source": "Excel lists"}


#: available readers (REQ-SCH-036): name → function(files, car letters) → dataset
READERS = {"excel_lists": build}
