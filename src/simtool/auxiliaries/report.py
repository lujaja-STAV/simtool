"""Excel export of the auxiliary balance (REQ-AUX-011, REQ-AUX-026, REQ-AUX-028).

Sheets: «Summary» with the load on every converter for every mode × case,
then one sheet per combination with the full load table (sections by system,
units per car, P, cos φ, S, Q, source, network per car, utilisation factor per
car, total P), on the common Excel template (REQ-GEN-023) with its cover sheet.
"""
from __future__ import annotations

from ..core import xlsx
from .model import evaluate_all


def export(project: dict, theme: dict | None = None, logo_png=None) -> bytes:
    if theme is not None and logo_png and not theme.get("logo_png"):
        theme = {**theme, "logo_png": logo_png}
    book = xlsx.Book("Auxiliary balance", project, theme)
    res = evaluate_all(project)
    rows = []
    for r in res:
        for c in r["converters"]:
            rows.append([r["mode"]["name"], r["case"]["name"], c["name"], round(c["P_W"] / 1e3, 2), round(c["Q_var"] / 1e3, 2),
                         round(c["S_VA"] / 1e3, 2), round(c["cos_phi"], 3), round(c["S_rated_VA"] / 1e3, 1),
                         round(c["P_rated_W"] / 1e3, 1), round(c["utilisation"] * 100, 1),
                         "Out of service" if c["out"] else ("Pass" if c["pass"] else "Fail"), "; ".join(c["warnings"])])
    book.table("Summary", ["Mode", "Case", "Converter", "P (kW)", "Q (kvar)", "S (kVA)", "cos φ", "Rating S (kVA)",
                           "P max (kW)", "Utilisation (%)", "Result", "Warnings"], rows, kind="summary",
               widths={1: 24, 2: 16, 3: 24, 12: 60}, status_col=11,
               description="Load of every auxiliary converter for every mode × case against its rating.")
    cars = res[0]["cars"] if res else []
    groups = {l["id"]: l for l in (project.get("auxiliaries") or {}).get("loads") or [] if l.get("group")}
    for r in res:
        name = f"{r['mode']['name']} - {r['case']['name']}"
        head = (["Load"] + [f"Units car {c}" for c in cars] + ["P (W)", "cos φ", "S (VA)", "Q (var)", "Source"]
                + [f"Network car {c}" for c in cars] + [f"Factor car {c}" for c in cars] + ["P total (W)", "Q total (var)"])
        body = []
        systems = list(dict.fromkeys([x for x in (project.get("auxiliaries") or {}).get("systems") or []] +
                                     [row["system"] for row in r["rows"]]))
        totP = totQ = 0.0
        for sys_ in systems:
            sel = [row for row in r["rows"] if row["system"] == sys_ or
                   (row["parent"] and (groups.get(row["parent"]) or {}).get("system") == sys_ and not row["system"])]
            if not sel:
                continue
            body.append(xlsx.Section([sys_ or "Other"]))
            for row in sel:
                nm = row["name"]
                if row["parent"] and row["parent"] in groups:
                    nm = f"{groups[row['parent']]['name']} › {row['name']}"
                c = row["cars"]
                body.append([nm] + [x["units"] or xlsx.NA for x in c]
                            + [round(row["P_W"], 1), round(row["cos_phi"], 3), round(row["S_VA"], 1), round(row["Q_var"], 1),
                               row["source"]]
                            + [(x["network"] or "") if x["units"] else xlsx.NA for x in c]
                            + [x["factor"] if x["units"] and x["factor"] is not None else xlsx.NA for x in c]
                            + [round(row["P_total_W"], 1), round(row["Q_total_var"], 1)])
                totP += row["P_total_W"]
                totQ += row["Q_total_var"]
        body.append(xlsx.Total(["Total"] + [""] * (len(head) - 3) + [round(totP, 1), round(totQ, 1)]))
        ws = book.table(name, head, body, title=f"{r['mode']['name']} × {r['case']['name']}",
                        description="Load table of this combination; the network column names the converter feeding "
                                    "each car.", widths={1: 40})
        conv = [[c["name"], round(c["P_W"] / 1e3, 2), round(c["Q_var"] / 1e3, 2), round(c["S_VA"] / 1e3, 2),
                 round(c["S_rated_VA"] / 1e3, 1), round(c["utilisation"] * 100, 1),
                 "Out of service" if c["out"] else ("Pass" if c["pass"] else "Fail"), "; ".join(c["warnings"])]
                for c in r["converters"]]
        book.table(name, ["Converter", "P (kW)", "Q (kvar)", "S (kVA)", "Rating (kVA)", "Utilisation (%)", "Result",
                          "Warnings"], conv, title="Converters", ws=ws, status_col=7)
        for u in r["unfed"]:
            book.note(ws, f"Not fed: {u['load']} in car {u['car']} ({u['reason']})")
        for grp in r.get("parallel") or []:
            book.note(ws, f"Converters in parallel: {', '.join(grp)} (closed K_AUX)")
    return book.to_bytes()


# ====================================================================== PDF report (REQ-AUX-031)
def _kw(v: float) -> float:
    return round(v / 1e3, 1)


def _chart(r: dict):
    """Apparent power of every converter against its rating, for one mode × case."""
    import matplotlib.pyplot as plt
    from ..core import figstyle
    convs = r["converters"]
    col = figstyle.series()
    fig, ax = plt.subplots(figsize=(7.2, 0.55 * len(convs) + 1.1))
    y = list(range(len(convs)))[::-1]
    S = [c["S_VA"] / 1e3 for c in convs]
    rated = [c["S_rated_VA"] / 1e3 for c in convs]
    colours = ["#B0B6BE" if c["out"] else ("#C62828" if not c["pass"] else col[0]) for c in convs]
    ax.barh(y, rated, height=0.62, color="none", edgecolor="#8A93A0", lw=1.0)
    ax.barh(y, S, height=0.42, color=colours)
    for yy, c, s, rt in zip(y, convs, S, rated):
        txt = "out of service" if c["out"] else f"{c['utilisation'] * 100:.0f} %"
        ax.text(max(s, rt) * 1.01 + 0.5, yy, txt, va="center", fontsize=8)
    ax.set_yticks(y, [c["name"] for c in convs])
    ax.set_xlabel("Apparent power (kVA)")
    ax.set_xlim(0, max(rated + S + [1]) * 1.18)
    return fig


def pdf(project: dict, theme: dict | None = None, diagram_png: bytes | None = None, logo_png=None) -> bytes:
    """Auxiliary balance report on the common PDF template (REQ-GEN-022), sections in the order of REQ-AUX-031.
    ``diagram_png`` is the single-line diagram drawn by the application; without it the figure is replaced by a
    note."""
    from ..core.pdfreport import PdfReport
    from .model import converters, leaves
    if theme is not None and logo_png and not theme.get("logo_png"):
        theme = {**theme, "logo_png": logo_png}
    aux = project.get("auxiliaries") or {}
    convs = converters(project)
    if not convs:
        raise ValueError("The architecture has no auxiliary converters")
    res = evaluate_all(project)
    if not res:
        raise ValueError("Define at least one mode and one case of the auxiliary balance")
    cars = res[0]["cars"]
    loads = leaves(aux)
    modes, cases = aux.get("modes") or [], aux.get("cases") or []
    cnames = {c["id"]: c["name"] for c in convs}
    kaux = {k["id"]: k for k in aux.get("couplers") or []}
    veh = (project.get("vehicle") or {}).get("name") or "the vehicle"
    rep = PdfReport("Auxiliary balance report", project, theme,
                    description="Check that the installed auxiliary power is sufficient in every mode and case.")

    # 1 ------------------------------------------------------------------ overview
    rep.section("Overview")
    rep.text([f"This report checks that the auxiliary converters of {veh} can feed the auxiliary loads in every "
              f"operating mode and every load case: {len(convs)} auxiliary converter{'s' if len(convs) != 1 else ''}, "
              f"{len(loads)} loads in {len(cars)} car{'s' if len(cars) != 1 else ''}, {len(modes)} "
              f"mode{'s' if len(modes) != 1 else ''} × {len(cases)} case{'s' if len(cases) != 1 else ''}.",
              "Each load has its power and cos φ per unit, its number of units per car and a utilisation factor per "
              "mode and case. The load of every bus goes to the converter that feeds it in that mode (through the "
              "K_AUX couplers that are closed); the apparent and active power of each converter are compared with "
              "its rating."])

    # 2 ------------------------------------------------------------------ converters
    rep.section("Auxiliary converters")
    rep.text("The auxiliary converters come from the power architecture of the vehicle.")
    bus_of = {b.get("converter"): b for b in aux.get("buses") or [] if b.get("converter")}
    rep.table(["Converter", "Car", "Output", "Rated S (kVA)", "Max P (kW)", "Rated cos φ", "Main bus", "Battery charger"],
              [[c["name"], c["car"], f"{c['U_V']:.0f} V", _kw(c["S_VA"]), _kw(c["P_W"]), round(c["cos_phi"], 2),
                (bus_of.get(c["id"]) or {}).get("name", "—"),
                ", ".join(f"{h['name']} ({h['P_W'] / 1e3:.1f} kW)" for h in c["chargers"]) or "—"] for c in convs],
              "Auxiliary converters and their ratings")

    # 3 ------------------------------------------------------------------ network
    rep.section("Auxiliary network")
    if diagram_png:
        rep.image(diagram_png, "Single-line diagram of the auxiliary network")
    else:
        rep.text("The single-line diagram is added when the report is generated from the application.")
    rep.table(["Bus", "Converter", "Voltage", "Cars fed"],
              [[b.get("name", b["id"]), cnames.get(b.get("converter"), "—" if not b.get("parent") else "sub-bus"),
                f"{b.get('phases', 3)}× {b.get('voltage_V', '')} V" if b.get("voltage_V") else "—",
                ", ".join(str(x) for x in b.get("cars") or []) or "—"] for b in aux.get("buses") or []],
              "Buses of the auxiliary network")
    if kaux:
        from .model import coupler_kind
        bnames = {b["id"]: b.get("name", b["id"]) for b in aux.get("buses") or []}
        lnames = {l["id"]: l.get("name", l["id"]) for l in aux.get("loads") or []}

        def where(k):
            kind = coupler_kind(k)
            if kind == "couple":
                return f"Between {bnames.get(k.get('a'), k.get('a'))} and {bnames.get(k.get('b'), k.get('b'))}"
            if kind == "bus":
                cs = k.get("between") or ["?", "?"]
                return f"On {bnames.get(k.get('bus'), k.get('bus'))}, between cars {cs[0]} and {cs[-1]}"
            if kind == "feeder":
                return f"On the feeder of {bnames.get(k.get('bus'), k.get('bus'))}"
            return (f"On the feeder of {lnames.get(k.get('load'), k.get('load'))}"
                    + (f" in car {k['car']}" if k.get("car") not in (None, "") else ""))
        rep.table(["K_AUX", "Position"], [[k.get("name", k["id"]), where(k)] for k in kaux.values()],
                  "K_AUX contactors")

    # 4 ------------------------------------------------------------------ loads
    rep.section("Load list")
    rep.text("Loads grouped by system; power and cos φ per unit, units per car.")
    order = {s: i for i, s in enumerate(aux.get("systems") or [])}
    groups = {l["id"]: l for l in aux.get("loads") or [] if l.get("group")}
    rows = []
    for l in sorted(loads, key=lambda x: (order.get(x.get("system") or (groups.get(x.get("parent")) or {}).get("system"), 99))):
        sys_ = l.get("system") or (groups.get(l.get("parent")) or {}).get("system") or "Other"
        nm = f"{groups[l['parent']]['name']} › {l['name']}" if l.get("parent") in groups else l["name"]
        u = next(r for r in res[0]["rows"] if r["id"] == l["id"])
        rows.append([sys_, nm] + [(int(x["units"]) if float(x["units"]).is_integer() else x["units"]) if x["units"]
                                   else "—" for x in u["cars"]]
                    + [round(u["P_W"]), round(u["cos_phi"], 2), round(u["S_VA"]), u["source"] or "—"])
    rep.table(["System", "Load"] + [f"Units car {c}" for c in cars] + ["P per unit (W)", "cos φ", "S per unit (VA)", "Source"],
              rows, "Auxiliary loads", landscape=len(cars) > 3)

    # 5 ------------------------------------------------------------------ modes and cases
    rep.section("Modes and cases")
    from .model import coupler_closed
    rep.table(["Mode", "Converters out of service", "K_AUX closed", "K_AUX open"],
              [[m["name"], ", ".join(cnames.get(x, x) for x in m.get("converters_out") or []) or "none",
                ", ".join(k.get("name", k["id"]) for k in kaux.values() if coupler_closed(m, k)) or "none",
                ", ".join(k.get("name", k["id"]) for k in kaux.values() if not coupler_closed(m, k)) or "none"]
               for m in modes], "Operating modes")
    rep.table(["Case", "Description"], [[c["name"], c.get("description") or "—"] for c in cases],
              "Load cases (each one sets the utilisation factor of every load)")

    # 6 ------------------------------------------------------------------ results
    rep.section("Results")
    rep.table(["Mode", "Case", "Converter", "P (kW)", "Q (kvar)", "S (kVA)", "Rating S (kVA)", "Utilisation (%)",
               "Margin (%)", "Result"],
              [[r["mode"]["name"], r["case"]["name"], c["name"], _kw(c["P_W"]), _kw(c["Q_var"]), _kw(c["S_VA"]),
                _kw(c["S_rated_VA"]), "—" if c["out"] else round(c["utilisation"] * 100, 1),
                "—" if c["out"] else round(c["margin_pct"], 1),
                "Out of service" if c["out"] else ("Pass" if c["pass"] else "Fail")]
               for r in res for c in r["converters"]], "Load on every converter, every mode × case", status_col=9)
    for r in res:
        rep.subsection(f"{r['mode']['name']} × {r['case']['name']}")
        rep.figure(_chart(r), f"Apparent power of the auxiliary converters against their rating — "
                              f"{r['mode']['name']} × {r['case']['name']} (outlined bar: rating; filled bar: load, "
                              f"red above the rating; utilisation at the right)")

    # 7 ------------------------------------------------------------------ warnings
    rep.section("Warnings and notes")
    notes = []
    for r in res:
        combo = f"{r['mode']['name']} × {r['case']['name']}"
        for c in r["converters"]:
            if not c["out"] and not c["pass"]:
                notes.append([combo, "Overload", f"{c['name']}: " + "; ".join(w for w in c["warnings"]
                                                                               if "parallel" not in w)])
        for grp in r.get("parallel") or []:
            notes.append([combo, "Converters in parallel", f"{', '.join(grp)} (closed K_AUX)"])
        for u in r["unfed"]:
            notes.append([combo, "Load not fed", f"{u['load']} in car {u['car']} ({u['reason']})"])
        off = sorted({row["name"] for row in r["rows"] for x in row["cars"] if x["units"] and x["factor"] == 0})
        if off:
            notes.append([combo, "Switched off (factor 0)", ", ".join(off)])
        for d in r.get("disconnected") or []:
            notes.append([combo, "Disconnected on purpose", f"{d['load']} in car {d['car']} (open {d['coupler']})"])
    if notes:
        rep.table(["Mode × case", "Type", "Detail"], notes, "Warnings and notes of every combination")
    else:
        rep.text("No warnings: no converter is overloaded, none runs in parallel and every load is fed.")

    # 8 ------------------------------------------------------------------ conclusion
    rep.section("Conclusion")
    worst = []
    for c in convs:
        cand = [(r, x) for r in res for x in r["converters"] if x["id"] == c["id"] and not x["out"]]
        if not cand:
            worst.append([c["name"], "—", "—", "—", "Out of service in every mode"])
            continue
        r, x = max(cand, key=lambda t: t[1]["utilisation"])
        worst.append([c["name"], f"{r['mode']['name']} × {r['case']['name']}", _kw(x["S_VA"]),
                      round(x["utilisation"] * 100, 1), "Pass" if all(y["pass"] for _, y in cand) else "Fail"])
    ok = all(w[-1] in ("Pass", "Out of service in every mode") for w in worst)
    rep.table(["Converter", "Worst mode × case", "S (kVA)", "Utilisation (%)", "Result"], worst,
              "Worst case of every converter", status_col=4)
    rep.text("The installed auxiliary power is sufficient: every converter stays within its rating in every mode and "
             "case." if ok else
             "The installed auxiliary power is not sufficient in every mode and case: see the converters marked "
             "«Fail» and the warnings of section 7.")
    return rep.build()
