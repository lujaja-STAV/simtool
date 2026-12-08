"""Energy balance per component of a case and energy of a service profile (REQ-PERF-080/081; approach of EN 50591).

The balance of a run (``summary["energy_balance"]``, kWh, built in ``run._balance``): what enters from the sources
(line, batteries and diesel) and where it goes (line and batteries in regeneration, auxiliaries, losses of the motor
converters, motors and gearboxes, brake resistor, friction brake, running resistance and the potential energy of the
gradients and curves). Between two stops the kinetic energy is the same, so the balance closes; the residual is shown.
"""
from __future__ import annotations

import numpy as np

#: rows of the balance: key, label, side (in / out)
ROWS = [("line_in", "Line (taken)", "in"), ("other_in", "Batteries and diesel (given)", "in"),
        ("line_out", "Line (regenerated)", "out"), ("other_out", "Batteries (charged)", "out"),
        ("aux", "Auxiliaries", "out"), ("loss_converter", "Losses: motor converters", "out"),
        ("loss_motor", "Losses: traction motors", "out"), ("loss_gearbox", "Losses: gearboxes", "out"),
        ("rheostat", "Brake resistors (rheostatic)", "out"), ("friction", "Friction brake", "out"),
        ("resistance", "Running resistance", "out"), ("gradient", "Gradients and curves (net)", "out")]


def chain_split(drives, traction: bool = True) -> dict:
    """Share of the losses of the traction chain in the motor converter, the motor and the gearbox, from their mean
    efficiencies (traction: DC link → wheel; braking: wheel → DC link)."""
    if not drives:
        return {"converter": 1 / 3, "motor": 1 / 3, "gearbox": 1 / 3}
    ei = float(np.mean([d.eta_inv for d in drives]))
    em = float(np.mean([d.eta_motor for d in drives]))
    eg = float(np.mean([d.eta_gear for d in drives]))
    if traction:                                             # per W at the wheel
        g, m, i = 1 / eg - 1, (1 / em - 1) / eg, (1 / ei - 1) / (eg * em)
    else:                                                    # per W at the wheel in braking
        g, m, i = 1 - eg, eg * (1 - em), eg * em * (1 - ei)
    tot = g + m + i
    if tot <= 0:
        return {"converter": 0.0, "motor": 0.0, "gearbox": 0.0}
    return {"converter": i / tot, "motor": m / tot, "gearbox": g / tot}


def rows(bal: dict) -> list[list]:
    """Table of the balance: side, item, kWh, share of the energy in (%)."""
    tot = (bal.get("line_in") or 0) + (bal.get("other_in") or 0)
    out = []
    for k, lab, side in ROWS:
        v = float(bal.get(k) or 0)
        if abs(v) < 5e-4 and k in ("other_in", "other_out", "rheostat", "line_out"):
            continue
        out.append(["In" if side == "in" else "Out", lab, v, 100 * v / tot if tot else None])
    out.append(["", "Residual (in − out)", float(bal.get("residual") or 0),
                100 * float(bal.get("residual") or 0) / tot if tot else None])
    return out


def fig_sankey(bal: dict, title: str = ""):
    """Flow diagram of the balance: the sources on the left, the train in the middle, where the energy goes on the
    right (bands proportional to the energy). Negative items (gradients downhill) are drawn on the left."""
    from ..core import figstyle
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch, Rectangle
    from matplotlib.path import Path
    left, right = [], []
    for k, lab, side in ROWS:
        v = float(bal.get(k) or 0)
        if abs(v) < 1e-3:
            continue
        if (side == "in") == (v > 0):
            left.append((lab, abs(v)))
        else:
            right.append((lab if side == "out" else lab, abs(v)))
    tot = max(sum(v for _, v in left), sum(v for _, v in right), 1e-9)
    ser = figstyle.series()
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    H, gap = 1.0, 0.02
    def stack(items, x, w, colors, align):
        y = 0.0
        n = len(items)
        span = H + gap * (n - 1)
        top = (span - H) / 2
        pos = []
        y = span - top
        for (lab, v), c in zip(items, colors):
            h = v / tot * H
            ax.add_patch(Rectangle((x, y - h), w, h, color=c, lw=0))
            ax.text(x - 0.02 if align == "right" else x + w + 0.02, y - h / 2, f"{lab}  {v:.1f} kWh",
                    ha=align, va="center", fontsize=7.5)
            pos.append((y - h, y))
            y -= h + gap
        return pos
    cl = [ser[i % len(ser)] for i in range(len(left))]
    cr = [ser[(i + len(left)) % len(ser)] for i in range(len(right))]
    pl = stack(left, 0.30, 0.04, cl, "right")
    pr = stack(right, 0.66, 0.04, cr, "left")
    # the train in the middle
    ax.add_patch(Rectangle((0.48, 0.0), 0.04, H, color="#8C959F", lw=0))
    ax.text(0.50, H + 0.04, "Train", ha="center", va="bottom", fontsize=8, weight="bold")
    def band(x0, a, x1, b, c):
        (a0, a1), (b0, b1) = a, b
        xm = (x0 + x1) / 2
        verts = [(x0, a1), (xm, a1), (xm, b1), (x1, b1), (x1, b0), (xm, b0), (xm, a0), (x0, a0), (x0, a1)]
        codes = [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4, Path.LINETO, Path.CURVE4, Path.CURVE4, Path.CURVE4,
                 Path.CLOSEPOLY]
        ax.add_patch(PathPatch(Path(verts, codes), fc=c, ec="none", alpha=0.35))
    y = H
    for (lab, v), (a0, a1), c in zip(left, pl, cl):
        h = v / tot * H
        band(0.34, (a0, a1), 0.48, (y - h, y), c)
        y -= h
    y = H
    for (lab, v), (b0, b1), c in zip(right, pr, cr):
        h = v / tot * H
        band(0.52, (y - h, y), 0.66, (b0, b1), c)
        y -= h
    ax.set_xlim(0, 1)
    ax.set_ylim(-0.1, H + gap * max(len(left), len(right)) + 0.1)
    ax.axis("off")
    if title:
        ax.set_title(title, fontsize=9)
    fig.tight_layout()
    return fig


# ------------------------------------------------------------------ service profile (REQ-PERF-081)
def per_case(summary: dict) -> dict:
    """Specific energy of one case: net energy of the sources, kWh/km, Wh/(t·km) and shares."""
    km = (summary.get("distance_m") or 0) / 1000
    net = (summary.get("E_sources_in_kWh") or 0) - (summary.get("E_sources_out_kWh") or 0)
    m = summary.get("mass_t") or 0
    bal = summary.get("energy_balance") or {}
    losses = sum(bal.get(k) or 0 for k in ("loss_converter", "loss_motor", "loss_gearbox"))
    return {"km": km, "E_net_kWh": net, "kWh_per_km": net / km if km else None,
            "Wh_per_tkm": net * 1000 / (m * km) if km and m else None,
            "aux_pct": 100 * (summary.get("E_aux_kWh") or 0) / net if net > 0 else None,
            "losses_pct": 100 * losses / net if net > 0 else None}


def profile(results: list[dict], cfg: dict) -> dict:
    """Energy of a service profile: the cases with a weight (share of the yearly kilometres), the stabling time per
    day and the auxiliary power while stabled, and the yearly kilometres. The weights are those of the user."""
    w = {str(k): float(v) for k, v in (cfg.get("weights") or {}).items() if v not in (None, "") and float(v) > 0}
    rows, used = [], []
    for r in results:
        if "error" in r:
            continue
        cid = r["case"]["id"]
        pc = per_case(r["summary"])
        row = {"id": cid, "name": r["case"].get("name"), "weight": w.get(cid), **pc}
        rows.append(row)
        if cid in w and pc["kWh_per_km"] is not None:
            used.append(row)
    out = {"cases": rows, "n_used": len(used)}
    if used:
        W = sum(x["weight"] for x in used)
        out["kWh_per_km"] = sum(x["weight"] * x["kWh_per_km"] for x in used) / W
        wh = [x for x in used if x["Wh_per_tkm"] is not None]
        out["Wh_per_tkm"] = sum(x["weight"] * x["Wh_per_tkm"] for x in wh) / sum(x["weight"] for x in wh) if wh else None
    h, P = cfg.get("stabling_h"), cfg.get("stabling_kW")
    if h not in (None, "") and P not in (None, ""):
        out["stabling_kWh_day"] = float(h) * float(P)
        out["stabling_MWh_year"] = out["stabling_kWh_day"] * 365 / 1000
    km = cfg.get("yearly_km")
    if km not in (None, "") and "kWh_per_km" in out:
        out["running_MWh_year"] = out["kWh_per_km"] * float(km) / 1000
        out["total_MWh_year"] = out["running_MWh_year"] + out.get("stabling_MWh_year", 0.0)
    return out
