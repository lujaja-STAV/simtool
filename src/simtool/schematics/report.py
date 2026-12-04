"""Excel exports of Schematics on the common template (REQ-SCH-020, REQ-SCH-034): the warnings list for the schematic
team, and the full export: import, changes, corrections, warnings and the results of every scenario."""
from __future__ import annotations

from ..core import xlsx


WHERE = {"simtool": "in simtool", "schematic": "in the schematic", "both": "in the schematic (or corrected in simtool)"}


def _warning_rows(validation):
    return [[v["level"], v["kind"], WHERE.get(v["fix"]["where"], v["fix"]["where"]), v.get("car", ""), v.get("ref", ""),
             v.get("row", ""), v.get("file", ""), v["detail"], "calculated" if v.get("calc") else "other",
             ("accepted: " + (v["ack"].get("note") or "—")) if v.get("ack") else ""] for v in validation]


WARN_HEAD = ["Level", "Kind", "Where it is fixed", "Car", "Item", "Row", "File", "Detail", "Network", "Accepted"]


def warnings_book(project: dict, st: dict, validation: list[dict], theme: dict | None = None) -> bytes:
    """The warnings of the schematic, to send to the schematic team (REQ-SCH-034)."""
    book = xlsx.Book("Schematics warnings", project, theme)
    rev = st["revisions"][-1] if st.get("revisions") else {}
    fix = [v for v in validation if v["fix"]["where"] in ("schematic", "both") and not v.get("ack")]
    book.table("To fix in the schematic", WARN_HEAD, _warning_rows(fix), widths={5: 22, 8: 70},
               description=f"Revision {rev.get('label', '—')} ({rev.get('date', '')}): data of the lists to be checked "
                           f"or corrected by the schematic team. Accepted items are left out.")
    book.table("All warnings", WARN_HEAD, _warning_rows(validation), widths={5: 22, 8: 70},
               description="Every warning, including the ones fixed in simtool and the accepted ones.")
    return book.to_bytes()


def export(project: dict, ds: dict, st: dict, lib: list, results: list[dict], validation: list[dict],
           theme: dict | None = None) -> bytes:
    book = xlsx.Book("Schematics", project, theme)
    rev = st["revisions"][-1] if st.get("revisions") else {}
    book.table("Import", ["Car", "List", "File"], [[f["car"], f["kind"], f["name"]] for f in rev.get("files", [])],
               kind="summary", description=f"Lists of revision {rev.get('label', '—')} ({rev.get('date', '')}): "
                                           f"{len(ds['devices'])} devices, {len(ds['wires'])} wires."
                                           + (" " + _model_line(st["model_used"]) if st.get("model_used") else ""))
    ch = (rev.get("changes") or {})
    if ch.get("items"):
        book.table("Changes", ["Change", "Car", "Item", "Detail"],
                   [[i["what"], i["car"], i["ref"], i["detail"]] for i in ch["items"]], widths={4: 80},
                   description=f"Changes of revision {rev.get('label')} against {rev.get('previous') or '—'}.")
    corr = st.get("corrections") or []
    gone = rev.get("discarded") or []
    if corr or gone:
        book.table("Corrections", ["State", "Item", "Car", "Name", "Field", "Original", "Corrected", "Date", "Note"],
                   [["kept", c["item"], c["car"], c["name"], c["field"], c.get("original", ""), c["value"],
                     c.get("date", ""), c.get("note", "")] for c in corr] +
                   [[f"discarded: {c.get('reason', '')}", c["item"], c["car"], c["name"], c["field"],
                     c.get("original", ""), c["value"], c.get("date", ""), c.get("note", "")] for c in gone],
                   description="Corrections of the user (REQ-SCH-039); the lists are never changed.")
    book.table("Warnings", WARN_HEAD, _warning_rows(validation), widths={5: 22, 8: 70},
               description="Problems found before calculating; errors stop the calculation.")
    for r in results:
        name = str(r["scenario"])[:24]
        book.table(f"{name} devices", ["Load", "Car", "Device", "Type", "P (W)", "Voltage (V)", "Drop (V)",
                                       "Current (A)", "Source"],
                   [[l.get("name") or l["device"], l.get("car"), l["device"], l["type"], l["P"],
                     round(l["U_V"], 2) if l["fed"] else "not fed", round(l["drop_V"], 3) if l["fed"] else "",
                     round(l.get("I_A", 0), 3) if l["fed"] else "", l.get("source", "")] for l in
                    sorted(r["loads"], key=lambda x: -(x.get("drop_V") or 0))],
                   description=f"Scenario {r['scenario']}: devices by voltage drop from the terminals of the source.")
        book.table(f"{name} wires", ["Wire", "Car", "Kind", "From", "To", "Section (mm²)", "Length (mm)", "R (mΩ)",
                                     "Current (A)", "Drop (V)", "Loss (W)", "Row"],
                   [[b["name"], b.get("car"), b["kind"], b["a"], b["b"], b.get("section") or "",
                     b.get("length_mm") if b.get("length_mm") is not None else "", round(b["R"] * 1e3, 3),
                     round(abs(b["I_A"]), 3), round(abs(b["dV_V"]), 4), round(b["P_W"], 3), b.get("row") or ""]
                    for b in sorted(r["branches"], key=lambda x: -abs(x["I_A"]))],
                   description=f"Scenario {r['scenario']}: wires and internal connections by current.")
        if r["warnings"]:
            book.table(f"{name} warnings", ["Kind", "Car", "Item", "Detail"],
                       [[w["kind"], w.get("car", ""), w["ref"], w["detail"]] for w in r["warnings"]])
    return book.to_bytes()


def _model_line(m: dict) -> str:
    """Which network model the results use (REQ-SCH-063)."""
    return (f"Network model: {m.get('name') or '—'}" + (f", {m['date']}" if m.get("date") else "")
            + (f", lists revision {m['lists_revision']}" if m.get("lists_revision") else "")
            + (f"; {m['unconfirmed']} unconfirmed entries: results that use them are an unconfirmed model."
               if m.get("unconfirmed") else "; every entry confirmed."))


def pdf(project: dict, ds: dict, st: dict, validation: list[dict], results: list[dict], net: dict | None,
        links: dict | None, theme: dict | None = None) -> bytes:
    """PDF report of Schematics on the common template (REQ-SCH-020): import, network completion, warnings, results
    of every scenario and the links with the vehicle model."""
    from collections import Counter

    from ..core.pdfreport import PdfReport
    rev = st["revisions"][-1] if st.get("revisions") else {}
    rep = PdfReport("Schematics report", project, theme,
                    description="Low-voltage DC network of the vehicle built from the device and wire lists: "
                                "completeness, problems found and voltage at every device.")
    rep.section("Lists imported")
    rep.text([f"Revision {rev.get('label', '—')} ({rev.get('date', '')}): {len(ds['cars'])} cars, "
              f"{len(ds['devices'])} devices and {len(ds['wires'])} wires. Every contact is considered closed; the "
              f"lists are never changed, corrections of the user are applied on top of them."]
             + ([_model_line(st["model_used"])] if st.get("model_used") else []))
    rep.table(["Car", "Devices", "Wires"],
              [[c, sum(1 for k in ds["devices"] if k[0] == c), sum(1 for w in ds["wires"] if w["car"] == c)]
               for c in ds["cars"]], "Devices and wires per car")
    if net:
        rep.section("Completeness of the network")
        rep.text([f"{net['coverage'] * 100:.0f} % of the devices of the calculated network are reachable from a source "
                  f"({net['reached']} of {net['devices']}). Devices where the walk from the sources stops are listed "
                  f"below, ranked by the devices they cut off; their role is taught on the page «Complete the "
                  f"network»."])
        if net["blocking"]:
            rep.table(["Device", "Class", "Circuit", "Cut off", "Pins (reached)"],
                      [[f"{b['car']} · {b['tag']}", b["type"] or "—", b["circuit"], b["cut_off"],
                        ", ".join(b["pins"]) + f" ({', '.join(b['reached_pins'])})"] for b in net["blocking"][:60]],
                      "Blocking devices")
    rep.section("Warnings")
    cnt = Counter((v["level"], v["kind"]) for v in validation if not v.get("ack"))
    rep.table(["Level", "Kind", "Number"], [[a, b, n] for (a, b), n in sorted(cnt.items())],
              "Warnings by kind (accepted ones left out)")
    fix = [v for v in validation if v["fix"]["where"] in ("schematic", "both") and not v.get("ack")][:60]
    if fix:
        rep.table(["Kind", "Car", "Item", "Detail"], [[v["kind"], v.get("car", ""), v.get("ref", ""), v["detail"]]
                                                       for v in fix], "To fix in the schematic (first 60)")
    rep.section("Results")
    if not results:
        rep.text(["No scenario could be calculated: a source is needed (Sources and loads)."])
    for r in results:
        rep.subsection(f"Scenario {r['scenario']}")
        loads = sorted(r["loads"], key=lambda x: -(x.get("drop_V") or 0))
        rep.table(["Load", "Device", "P (W)", "Voltage (V)", "Drop (V)", "Current (A)"],
                  [[l.get("name") or l["device"], f"{l.get('car')} · {l['device']}", l["P"],
                    round(l["U_V"], 2) if l["fed"] else "not fed", round(l["drop_V"], 3) if l["fed"] else "—",
                    round(l.get("I_A", 0), 3) if l["fed"] else "—"] for l in loads],
                  f"Voltage at every load, scenario {r['scenario']}, by voltage drop")
    if links:
        rep.section("Links with the vehicle model")
        c = links["consistency"]
        rep.text([f"{len(links['proposals'])} links proposed and not yet confirmed; {len(c['no_device'])} components "
                  f"of the vehicle model without a device; {len(c['missing'])} relevant devices without a component; "
                  f"{len(c['wrong_car'])} components in another car than their devices."])
        if c["missing"]:
            rep.table(["Device", "Description", "Would be"], [[f"{x['car']} · {x['device']}", x["description"],
                                                               x["type_label"]] for x in c["missing"]],
                      "Devices without a component in the vehicle model")
    return rep.build()
