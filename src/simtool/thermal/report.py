"""Outputs of the thermal validation (REQ-THERM-015): temperature–time plots per node, maximum temperatures per
simulation, the section of the Performance PDF report (REQ-PERF-018) and the Excel export."""
from __future__ import annotations

import numpy as np

from .. import i18n

from .run import LIMIT_KEYS, RESULTS, check_limits


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def fig_temperatures(r: dict, nodes: bool = False, limits: dict | None = None):
    from ..core import figstyle
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.6, 3.9))
    t = r["time"] / 60
    series = figstyle.series()
    if nodes:
        for k, name in enumerate(r["node_names"]):
            ax.plot(t, r["nodes"][:, r["node_index"][name]], lw=1.0, color=series[k % len(series)], label=r["node_labels"][name],
                    ls="-" if k < len(series) else "--")
    else:
        for k, (key, lab) in enumerate(RESULTS.items()):
            ax.plot(t, r["results"][key], lw=1.3, color=series[k % len(series)], label=lab)
            if limits and key in limits:                       # limit as a dashed line (REQ-THERM-026)
                ax.axhline(limits[key], color=series[k % len(series)], ls="--", lw=1.0, label=f"{lab} limit")
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Temperature (°C)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7.5, ncol=2 if nodes else 1)
    fig.tight_layout()
    return fig


def fig_losses(r: dict):
    from ..core import figstyle
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.6, 3.2))
    t = r["time"][1:] / 60
    series = figstyle.series()
    labels = {"P_cu1": "Stator copper", "P_cu2": "Rotor copper", "P_fe": "Iron", "P_h": "Harmonic",
              "P_add": "Additional", "P_fw": "Friction and windage"}
    # mean losses over blocks of at least 1 s (REQ-PERF-058): no aliasing, the energy of each block is kept
    tt = r["time"][1:]
    dt = float(np.median(np.diff(tt))) if len(tt) > 1 else 1.0
    blk = max(1, int(round(max(1.0, (tt[-1] - tt[0]) / 4000) / max(dt, 1e-9)))) if len(tt) > 1 else 1
    nb = len(t) // blk * blk

    def mean(y):
        y = np.asarray(y, float)
        return y[:nb].reshape(-1, blk).mean(axis=1) if blk > 1 and nb else y
    tm = mean(t)
    ax.stackplot(tm, *[mean(r["losses"][k]) / 1e3 for k in labels], labels=list(labels.values()),
                 colors=series[:len(labels)], alpha=0.85)
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Losses of one motor (kW)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7.5, ncol=3)
    fig.tight_layout()
    return fig


def fig_efficiency(motor, n_max: float, T_max: float, T_min: float, u_brake=None, pattern=None, ksat=0.0, temp=120.0):
    """Efficiency map of the loss model (check of the data, REQ-VEH-011)."""
    plt = _plt()
    n = np.linspace(n_max * 0.02, n_max, 46)
    T = np.linspace(T_min, T_max, 41)
    NN, TT = np.meshgrid(n, T)
    L = motor.total_losses(TT.ravel(), NN.ravel(), u_brake, pattern, temp, ksat)
    Pm = np.abs(TT) * NN * 2 * np.pi / 60
    eta = np.where(np.abs(TT) > 1, Pm / (Pm + L["P_total"].reshape(TT.shape)), np.nan)
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    lv = [0.70, 0.80, 0.85, 0.88, 0.90, 0.92, 0.93, 0.94, 0.95, 0.96, 0.97]
    cs = ax.contourf(NN, TT, eta, levels=[0.5] + lv + [1.0], cmap="viridis")
    c2 = ax.contour(NN, TT, eta, levels=lv, colors="white", linewidths=0.6)
    ax.clabel(c2, fmt=lambda v: f"{v:.2f}", fontsize=7)
    fig.colorbar(cs, ax=ax, label="Efficiency")
    ax.axhline(0, color="#444", lw=0.8)
    ax.set_xlabel("Motor speed (rpm)")
    ax.set_ylabel("Torque (N·m)")
    fig.tight_layout()
    return fig


def max_rows(runs: list[dict], limits: dict | None = None) -> list[list]:
    """Maximum temperatures per simulation; with limits, a first row «Limit» (REQ-THERM-026)."""
    rows = [[r["name"], r["pattern"] or "—", round(r["ambient_C"], 1), r.get("repeat_label") or "—",
             r.get("initial_label") or "—"] + [round(r["max"][k]["max_C"], 1) for k in RESULTS] +
            [round(r["P_mean_kW"], 2)] for r in runs]
    if limits:
        rows.insert(0, ["Limit", "", "", "", ""] + [limits.get(k, "—") for k in RESULTS] + [""])
    return rows


def red_cells(runs: list[dict], limits: dict | None) -> set:
    """(row, column) of the maxima above their limit, for the table of max_rows (row 0 = the limits)."""
    if not limits:
        return set()
    cols = {k: 5 + i for i, k in enumerate(RESULTS)}
    return {(i + 1, cols[k]) for i, r in enumerate(runs) for k, v in limits.items() if r["max"][k]["max_C"] > v}


PDF_MAX_HEAD = ["Simulation", "Repetition", "Ambient (°C)", "Winding (average) max (°C)", "Rotor max (°C)"]


def pdf_max_rows(runs: list[dict], limits: dict | None = None) -> tuple[list[list], set]:
    """Five-column table of the PDF report (REQ-THERM-030) and its cells above the limit (row 0 = the limits)."""
    rows = [[r["name"], r.get("repeat_label") or "—", round(r["ambient_C"], 1), round(r["max"]["winding"]["max_C"], 1),
             round(r["max"]["rotor_avg"]["max_C"], 1)] for r in runs]
    red = set()
    if limits:
        rows.insert(0, ["Limit", "", "", limits.get("winding", "—"), limits.get("rotor_avg", "—")])
        for i, r in enumerate(runs):
            for col, k in ((3, "winding"), (4, "rotor_avg")):
                if k in limits and r["max"][k]["max_C"] > limits[k]:
                    red.add((i + 1, col))
    return rows, red


MAX_HEAD = ["Simulation", "Pulse pattern", "Ambient (°C)", "Repetition", "Initial state"] + \
    [f"{v} max (°C)" for v in RESULTS.values()] + ["Mean losses (kW)"]


def pdf_section(rep, project: dict, runs: list[dict], st: dict, origin: str, limits: dict | None = None):
    """Section «Thermal validation of the traction motor» of the Performance report."""
    rep.section("Thermal validation of the traction motor")
    if not runs:
        rep.text("No thermal simulation: the traction motor has no loss data.")
        return
    r0 = runs[0]
    from .network import NODES
    nm, names = r0["n_mass"], r0["node_names"]
    own = ", declared in its model (A.7)" if list(names) != NODES else ""
    start = "cold start at the ambient" if st["initial"] == "ambient" else "given start temperatures"
    rep.text([i18n.fmt("Thermal network of {} ({} nodes with mass and {} air nodes without mass{}) driven by the losses "
                       "of the motor along each simulation: the efforts of the run shared out over the motors that pull "
                       "or brake.", str(r0["motor"]), nm, len(names) - nm, own)
              + " " + i18n.fmt("Step {} s. Repetition of the load cycle and initial state per simulation as in the table "
                               "(project default: {}, load cycle one time).", f"{st['step_s']:g}", start),
              f"Network parameters: {origin}."])
    rows, red = pdf_max_rows(runs, limits)
    rep.table(PDF_MAX_HEAD, rows, "Maximum temperatures of the traction motor per simulation"
              + (" (values above the limit in red)" if limits else ""), red_cells=red)
    if limits:
        rep.text(check_limits(runs, limits)["text"] + ".")
    for r in runs:
        cid = str(r["name"]).split(" · ")[0]                    # REQ-THERM-029: short title, the rest as text
        rep.subsection(f"Motor temperatures {cid}", new_page=True)   # REQ-THERM-053
        rep.text([i18n.fmt("Simulation {}. Pulse pattern {}; ambient {} °C; repetition of the load cycle: {}; initial "
                           "state: {}; mean losses of one motor {} kW.", str(r["name"]), r.get("pattern") or "—",
                           f"{float(r['ambient_C']):.1f}", r.get("repeat_label") or "—", r.get("initial_label") or "—",
                           f"{float(r['P_mean_kW']):.2f}")])
        rep.figure(fig_temperatures(r, limits=limits), f"{r['name']}: winding, rotor, yoke and outlet air temperatures")
        rep.figure(fig_losses(r), f"{r['name']}: losses of one motor by type")


def excel(project: dict, runs: list[dict], theme: dict | None = None, battery_runs: list[dict] | None = None) -> bytes:
    from ..core import xlsx
    book = xlsx.Book("Thermal validation", project, theme)
    from .run import limits as _limits, motor_node, settings
    try:
        lim = _limits(motor_node(project, settings(project).get("motor") or None))
    except ValueError:
        lim = {}
    if runs:
        book.table("Maximum temperatures", MAX_HEAD, max_rows(runs, lim), kind="summary",
                   description="Maximum temperatures of the traction motor in every simulation.")
    for r in runs:
        step = max(1, len(r["time"]) // 20000)
        head = ["Time (s)"] + list(RESULTS.values()) + [r["node_labels"][k] for k in r["node_names"]] + \
            ["Speed (rpm)", "Torque (N·m)", "Losses (kW)"]
        rows = []
        for i in range(0, len(r["time"]), step):
            j = max(i - 1, 0)
            rows.append([round(float(r["time"][i]), 2)] + [round(float(r["results"][k][i]), 2) for k in RESULTS] +
                        [round(float(r["nodes"][i, r["node_index"][k]]), 2) for k in r["node_names"]] +
                        [round(float(r["speed"][j]), 1), round(float(r["torque"][j]), 1),
                         round(float(r["P_total"][j]) / 1e3, 3)])
        book.table(str(r["name"])[:28], head, rows, description=f"Temperatures of {r['motor']} along {r['name']}.")
    if battery_runs:                                    # second family (REQ-THERM-037, REQ-THERM-042)
        from .battery import excel_sheets
        excel_sheets(book, battery_runs)
    return book.to_bytes()
