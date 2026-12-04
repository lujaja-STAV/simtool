"""Invented device and wire lists with the structure of the real ones (REQ-SCH-007, REQ-SCH-044): for the tests, the
example project and to try the module. Cars A and B (car C not imported: its wire is an open end), a 110 V battery,
a main breaker, terminal boards, lamps, a relay, sockets, a sensor with its own shielded cable and inter-car wires.
Device classes in the plural, as in the real lists (REQ-SCH-033). Deliberate problems so the warnings and their fixes
can be tried: two wires without length (one corrected in the example project), a cable type without cross-section
(completed in the cable type library of the project) and an island (a reading lamp wired to a terminal board that is
not connected to anything). Every cell is text, as in the source files."""
from __future__ import annotations

import io

from .lists import DEVICE_COLUMNS, WIRE_COLUMNS

DEVICES = {
    "A": [("BT-G01", "A12", "", "Battery 110 V", "1", "APPARATUS"),
          ("BT-F01", "A12", "", "Main breaker 63 A", "1", "CIRCUIT BREAKERS"),
          ("BT-F01", "A12", "", "Auxiliary contact", "1", "CIRCUIT BREAKERS"),
          ("XX-X01", "A14", "", "Terminal board", "1", "TERMINAL BOARDS"),
          ("XX-X01-01", "A14", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("XX-X01-02", "A14", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("LT-E01", "A20", "", "Saloon lamp", "1", "APPARATUS"), ("LT-E02", "A21", "", "Saloon lamp", "1", "APPARATUS"),
          ("XX-K01", "A14", "", "Lighting relay", "1", "RELAYS"),
          ("CB-A01", "A40", "", "Cab desk", "1", "APPARATUS"), ("CB-A01-X1", "A40", "", "Desk connector", "1", "CONNECTORS"),
          ("SN-B10", "A30", "", "Speed sensor", "1", "APPARATUS"),
          ("SN-B10-XP1", "A30", "H1", "Sensor plug", "1", "CONNECTORS")],
    "B": [("LT-E11", "B20", "", "Saloon lamp", "1", "APPARATUS"),
          ("XX-X11", "B14", "", "Terminal board", "1", "TERMINAL BOARDS"),
          ("XX-X11-01", "B14", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("XX-X11-02", "B14", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("PS-X21", "B22", "", "Service socket", "1", "APPARATUS"),
          ("XX-X12", "B15", "", "Terminal board", "1", "TERMINAL BOARDS"),
          ("XX-X12-01", "B15", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("XX-X12-02", "B15", "", "Terminal", "1", "TERMINAL BOARDS"),
          ("LT-E12", "B23", "", "Reading lamp", "1", "APPARATUS")],
}
#            name, cable type, length mm, signal, id cable, dev orig, pin, zone, dev dest, pin, zone
WIRES = {
    "A": [("W001", "SINGLE CORE 1.8/3kV 16 MM", "2500", "03", "", "BT-G01", "+", "A12", "BT-F01", "1", "A12"),
          ("W002", "SINGLE CORE 600V 6 M", "6000", "03", "", "BT-F01", "2", "A12", "XX-X01-01", "1A", "A14"),
          ("W003", "SINGLE CORE 600V 2.5 M", "9000", "03", "", "XX-X01-01", "1B", "A14", "XX-K01", "11", "A14"),
          ("W004", "SINGLE CORE 600V 1.5 M", "12000", "03", "", "XX-K01", "14", "A14", "LT-E01", "+", "A20"),
          ("W005", "SINGLE CORE 600V 1.5 M", "3000", "03", "", "LT-E01", "+", "A20", "LT-E02", "+", "A21"),
          ("W006", "SINGLE CORE 600V 1.5 M", "14000", "03", "", "LT-E01", "-", "A20", "XX-X01-02", "1A", "A14"),
          ("W007", "SINGLE CORE 600V 1.5 M", "3000", "03", "", "LT-E02", "-", "A21", "LT-E01", "-", "A20"),
          ("W008", "SINGLE CORE 600V 6 M", "6500", "03", "", "XX-X01-02", "1B", "A14", "BT-G01", "-", "A12"),
          ("W009", "SINGLE CORE 600V 2.5 M", "21000", "03", "", "XX-X01-01", "1B", "A14", "XX-X11-01", "1A", "B14"),
          ("W010", "SINGLE CORE 600V 2.5 M", "21000", "03", "", "XX-X01-02", "1B", "A14", "XX-X11-02", "1A", "B14"),
          ("W011", "SINGLE CORE 600V 2.5 M", "", "03", "", "XX-X01-01", "1C", "A14", "CB-A01-X1", "1", "A40"),
          ("W012", "SINGLE CORE 600V 2.5 M", "18000", "03", "", "CB-A01-X1", "2", "A40", "XX-X01-02", "1C", "A14"),
          ("W013", "SINGLE CORE 600V 1.5 M", "4000", "02", "", "BT-G01", "PE", "A12", "XX-X01-02", "PE", "A14"),
          ("W020", "DATA 4x(2x24AWG)+P", "0", "04", "C20", "SN-B10", "1", "A30", "SN-B10-XP1", "1", "A30"),
          ("W021", "DATA 4x(2x24AWG)+P", "0", "BL", "C20", "SN-B10", "SH1", "A30", "SN-B10-XP1", "SH1", "A30")],
    "B": [("W101", "SINGLE CORE 600V 2.5 M", "8000", "03", "", "XX-X11-01", "1B", "B14", "LT-E11", "+", "B20"),
          ("W102", "SINGLE CORE 600V 2.5 M", "8000", "03", "", "LT-E11", "-", "B20", "XX-X11-02", "1B", "B14"),
          ("W009", "SINGLE CORE 600V 2.5 M", "21000", "03", "", "XX-X01-01", "1B", "A14", "XX-X11-01", "1A", "B14"),
          ("W103", "SPECIAL CABLE FLEX", "5000", "03", "", "XX-X11-01", "1C", "B14", "PS-X21", "L+", "B22"),
          ("W104", "SPECIAL CABLE FLEX", "", "03", "", "PS-X21", "M", "B22", "XX-X11-02", "1C", "B14"),
          ("W105", "SINGLE CORE 600V 1.5 M", "2000", "03", "", "XX-X12-01", "1B", "B15", "LT-E12", "+", "B23"),
          ("W106", "SINGLE CORE 600V 1.5 M", "2000", "03", "", "LT-E12", "-", "B23", "XX-X12-02", "1B", "B15"),
          ("W110", "SINGLE CORE 600V 2.5 M", "22000", "03", "", "XX-X11-01", "1D", "B14", "XX-X31-01", "1A", "C14")],
}


def _book(head, rows) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(list(head))
    for r in rows:
        ws.append([str(x) for x in r])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def file_names() -> dict[str, tuple[str, str]]:
    """File name → (car, kind) of the example lists."""
    out = {f"EX0001_{car}_B0_device_list.xlsx": (car, "devices") for car in DEVICES}
    out.update({f"EX0002_{car}_B0_wire_list.xlsx": (car, "wires") for car in WIRES})
    return out


def workbooks() -> dict[str, bytes]:
    """File name → workbook bytes, two per car (device list and wire list)."""
    out = {}
    for car, rows in DEVICES.items():
        full = [(n, z, h, d, q, "Example", "Example", f"REF-{t[:3]}", t) for n, z, h, d, q, t in rows]
        out[f"EX0001_{car}_B0_device_list.xlsx"] = _book(DEVICE_COLUMNS, full)
    for car, rows in WIRES.items():
        full = [(n, ct, ln, "", sig, "", cid, "", "", da, pa, za, za, "", db, pb, zb, zb, "")
                for n, ct, ln, sig, cid, da, pa, za, db, pb, zb in rows]
        out[f"EX0002_{car}_B0_wire_list.xlsx"] = _book(WIRE_COLUMNS, full)
    return out


#: fixed handles of the example lists in the example project: regenerated on any computer (REQ-SCH-044)
def example_hash(name: str) -> str:
    return "example-" + name.rsplit(".", 1)[0].lower()


#: sources and loads of the example (REQ-SCH-011, 043)
SOURCES = [{"id": "S1", "name": "Battery", "car": "A", "device": "BT-G01", "pin_pos": "+", "pin_neg": "-",
            "U_min_V": 77, "U_nom_V": 110, "U_max_V": 137.5, "R_int_mohm": 20}]
LOADS = [{"id": "D1", "name": "Lamp E01", "car": "A", "device": "LT-E01", "pin_pos": "+", "pin_neg": "-", "P_W": 220,
          "type": "P", "U_min_V": 77},
         {"id": "D2", "name": "Lamp E02", "car": "A", "device": "LT-E02", "pin_pos": "+", "pin_neg": "-", "P_W": 220,
          "type": "P", "U_min_V": 77},
         {"id": "D3", "name": "Lamp E11", "car": "B", "device": "LT-E11", "pin_pos": "+", "pin_neg": "-", "P_W": 330,
          "type": "Z", "U_min_V": 77},
         {"id": "D4", "name": "Cab desk", "car": "A", "device": "CB-A01-X1", "pin_pos": "1", "pin_neg": "2", "P_W": 450,
          "type": "P", "U_min_V": 77},
         {"id": "D5", "name": "Service socket", "car": "B", "device": "PS-X21", "pin_pos": "L+", "pin_neg": "M",
          "P_W": 300, "type": "I", "U_min_V": 77},
         {"id": "D6", "name": "Reading lamp", "car": "B", "device": "LT-E12", "pin_pos": "+", "pin_neg": "-",
          "P_W": 25, "type": "Z", "U_min_V": 77}]
SCENARIOS = [{"id": "nom", "name": "Nominal voltage", "level": "nom", "load_factor": 1.0},
             {"id": "min", "name": "Minimum battery voltage", "level": "min", "load_factor": 1.0}]
#: the cable type completed by hand (the type text has no cross-section)
CABLE_TYPES = {"SPECIAL CABLE FLEX": {"section_mm2": 4.0, "shielded": False, "material": "Cu"}}
#: one correction as an example: the length of the cab desk feeder, empty in the list
CORRECTIONS = [{"item": "wire", "car": "A", "name": "W011", "field": "length_mm", "value": 17500.0, "original": "",
                "date": "2026-11-17 12:00", "note": "Measured on the routing drawing (example)"}]
ZONES = {"12": "Battery box", "14": "Low-voltage cabinet", "15": "Low-voltage cabinet 2", "20": "Saloon ceiling", "21": "Saloon ceiling",
         "22": "Saloon", "23": "Saloon", "30": "Bogie", "40": "Cab"}


def project_section() -> dict:
    """The ``schematics`` section of the example project."""
    files = [{"name": n, "hash": example_hash(n), "kind": k, "car": c} for n, (c, k) in file_names().items()]
    return {"revisions": [{"id": "R1", "label": "B0", "date": "2026-11-17 12:00", "files": files}],
            "rho_ohm_mm2_per_m": 0.0175, "U_nom_V": 110.0, "zones": ZONES, "signals": {},
            "sources": SOURCES, "loads": LOADS, "scenarios": SCENARIOS, "corrections": CORRECTIONS,
            "cable_types": CABLE_TYPES, "acknowledged": []}


def wiring_model_text() -> str:
    """The example lists and the example network model as one wiring model file (REQ-SCH-069, Appendix B)."""
    import yaml
    from pathlib import Path
    cars = []
    for car in DEVICES:
        devs = [{"NAME": n, "ZONE": z, "HARNESS": h, "DESCRIPTION": d, "CANT": q, "SUPPLIER": "Example",
                 "MANUFACTURER": "Example", "REFERENCE": f"REF-{t[:3]}", "TYPE": t} for n, z, h, d, q, t in DEVICES[car]]
        wires = [{"NAME": n, "CABLE TYPE": ct, "LENGTH": ln, "SIGNAL": sig, "ID.CABLE": cid, "DEVICE ORIG": da,
                  "PIN ORIG": pa, "ZONE LOC ORIG": za, "DEVICE DEST": db, "PIN DEST": pb, "ZONE LOC DEST": zb}
                 for n, ct, ln, sig, cid, da, pa, za, db, pb, zb in WIRES.get(car, [])]
        cars.append({"letter": car, "devices": devs, "wires": wires})
    net = yaml.safe_load(Path(__file__).with_name("network_example.yaml").read_text(encoding="utf-8"))
    body = {"format": 2, "header": {**net["header"], "name": "Example wiring model"}, "cars": cars,
            "entries": net["entries"]}
    return "# Invented example of a wiring model (REQ-SCH-069): no company data.\n" + \
        yaml.safe_dump(body, allow_unicode=True, sort_keys=False, default_flow_style=None, width=120)
