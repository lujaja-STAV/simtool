"""Performance plots (matplotlib): vehicle curves, track data and simulation results."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ..vehicle.model import KMH  # noqa: E402

INK, GRID = "#14171C", "#D7DBE1"
C = ["#1F6FEB", "#D9622B", "#12866B", "#6150D6", "#B42318", "#3E7D21", "#5A6270", "#B8860B"]
from ..core import figstyle  # noqa: E402

figstyle.use()                       # plot style «C» and IBM Plex Sans (REQ-GEN-025)
plt.rcParams.update({"figure.dpi": 100})


def _fig(rows=1, h=3.2, w=7.6, sharex=True):
    fig, ax = plt.subplots(rows, 1, figsize=(w, h * rows), sharex=sharex, squeeze=False)
    fig.patch.set_facecolor("white")
    return fig, ax[:, 0]


def plot_effort(curves: dict, title: str, limited: dict | None = None):
    """Tractive and braking effort and power of the vehicle for one mode; ``limited``: {line voltage (V): traction
    effort limited by the line current} drawn dashed (REQ-PERF-062)."""
    fig, (a1, a2) = _fig(2, 2.8)
    v = curves["v_kmh"]
    for i, (k, lab) in enumerate((("traction", "Traction"), ("brake", "Electric brake"), ("friction", "Friction brake available"))):
        if k in curves:
            a1.plot(v, curves[k] / 1e3, color=C[i], label=lab + (" (no current limit)" if limited and i == 0 else ""))
            if k != "friction":
                a2.plot(v, curves[k] * v / KMH / 1e3, color=C[i], label=lab)
    for j, (U, F) in enumerate((limited or {}).items()):
        col = C[(3, 5, 7, 4, 2)[j % 5]]
        a1.plot(v, F / 1e3, color=col, ls="--", label=f"Traction at {U:g} V")
        a2.plot(v, F * v / KMH / 1e3, color=col, ls="--")
    a1.plot(v, curves["resistance"] / 1e3, color=C[6], ls="--", label="Running resistance")
    a1.set_ylabel("Effort at the wheel (kN)")
    a2.set_ylabel("Power at the wheel (kW)")
    a2.set_xlabel("Speed (km/h)")
    a1.set_title(title, loc="left", fontsize=10, color=INK)
    a1.legend(loc="upper right", fontsize=8)
    a1.set_xlim(0, v.max())
    fig.tight_layout()
    return fig


def plot_line_current(v_kmh, current: dict, I_lim: float = 0.0, title: str = ""):
    """Line current of the train against speed at full traction, one curve per line voltage (REQ-PERF-103);
    ``I_lim``: current limit of the train in traction (A, 0 = none) drawn as a horizontal line."""
    fig, (ax,) = _fig(1, 3.0)
    for j, (U, I) in enumerate(current.items()):
        ax.plot(v_kmh, I, color=C[(0, 3, 5, 7, 4, 2)[j % 6]], label=f"{U:g} V")
    if I_lim > 0:
        ax.axhline(I_lim, color=C[1], ls="--", lw=0.9, label=f"Current limit {I_lim:.0f} A")
    if title:
        ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.set_xlabel("Speed (km/h)")
    ax.set_ylabel("Line current (A)")
    ax.set_xlim(0, float(np.max(v_kmh)))
    ax.set_ylim(bottom=0)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def plot_motor(drive, title: str):
    fig, (ax,) = _fig(1, 3.2)
    n = np.linspace(0, drive.env["traction"].n_max * 1.02, 400)
    for i, (k, lab) in enumerate((("traction", "Traction"), ("brake", "Brake"), ("traction_boost", "Traction boost"),
                                  ("brake_boost", "Brake boost"))):
        if k.endswith("boost") and drive.env[k] is drive.env[k.replace("_boost", "")]:
            continue
        ax.plot(n, drive.env[k].torque(n), color=C[i], ls="-" if i < 2 else "--", label=lab)
    ax.set_xlabel("Motor speed (rpm)")
    ax.set_ylabel("Torque (N·m)")
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def plot_acceleration(series: list, title: str = "Acceleration on level track"):
    fig, (ax,) = _fig(1, 3.0)
    for i, (lab, v, a) in enumerate(series):
        ax.plot(v, a, color=C[i % len(C)], label=lab)
    ax.set_xlabel("Speed (km/h)")
    ax.set_ylabel("Acceleration (m/s²)")
    ax.axhline(0, color=INK, lw=0.6)
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def plot_requirement_acceleration(v_kmh, a, points: list, title: str = "", limited: list | None = None):
    """Acceleration against speed with the required values of static requirements marked (REQ-PERF-035);
    ``limited``: [(line voltage, acceleration limited by the line current)] drawn dashed (REQ-PERF-062)."""
    fig, (ax,) = _fig(1, 3.0)
    ax.plot(v_kmh, a, color=C[0], label="Acceleration of the vehicle" + (" (no current limit)" if limited else ""))
    for j, (U, al) in enumerate(limited or []):
        ax.plot(v_kmh, al, color=C[(3, 5, 7, 4, 2)[j % 5]], ls="--", label=f"At {U:g} V with the current limit")
    if title:
        ax.set_title(title, loc="left", fontsize=10, color=INK)
    for i, (x, y, rid) in enumerate(points):
        ax.plot([x], [y], "x", color=C[4], ms=8, mew=2, label="Required value" if i == 0 else None)
        ax.annotate(str(rid), (x, y), textcoords="offset points", xytext=(5, 5), fontsize=8)
    ax.axhline(0, color=INK, lw=0.6)
    ax.set_xlabel("Speed (km/h)")
    ax.set_ylabel("Acceleration (m/s²)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def _altitude(track):
    pts = sorted({s[0] for s in track["gradients"]} | {s[1] for s in track["gradients"]} |
                 {track["stops"][0][0], track["stops"][-1][0]})
    z, out = 0.0, []
    for a, b in zip(pts, pts[1:]):
        g = next((s[2] for s in track["gradients"] if s[0] <= a < s[1]), 0.0)
        out.append((a, z))
        z += g / 1000 * (b - a)
    out.append((pts[-1], z))
    return np.array(out)


def speed_limit_line(rows) -> tuple[np.ndarray, np.ndarray]:
    """The speed limits of a route as one continuous line (REQ-PERF-093): each section is horizontal and the change
    from one section to the next is a vertical step at its boundary, so the line never breaks."""
    xs, vs = [], []
    for x0, x1, v in sorted(rows, key=lambda r: (r[0], r[1])):
        xs += [x0, x1]
        vs += [v, v]
    return np.asarray(xs, float), np.asarray(vs, float)


def plot_track(track: dict, v_mode_kmh: float | None = None):
    """Line profile (altitude from the gradients), gradients, curves and speed limits (REQ-PERF-016)."""
    fig, (a1, a2, a3) = _fig(3, 2.1, 8.2)
    alt = _altitude(track)
    km = lambda x: np.asarray(x) / 1000
    a1.plot(km(alt[:, 0]), alt[:, 1], color=INK)
    a1.fill_between(km(alt[:, 0]), alt[:, 1], alt[:, 1].min() - 2, color=GRID, alpha=0.6)
    a1.set_ylabel("Altitude (m)")
    a1.margins(y=0.35 if len(track["stops"]) > 10 else 0.15)
    for s in track["stops"]:
        mk = {"traffic_light": "v", "crossing": "s"}.get(s[2], "o")
        z = np.interp(s[0], alt[:, 0], alt[:, 1])
        a1.plot(km(s[0]), z, mk, color={"traffic_light": C[1], "crossing": C[3]}.get(s[2], C[0]), ms=5)
        many = len(track["stops"]) > 10
        a1.annotate(s[1], (km(s[0]), z), textcoords="offset points", xytext=(2, 6), ha="left" if many else "center",
                    fontsize=6.5 if many else 7, rotation=50 if many else 0, rotation_mode="anchor")
    for x0, x1, g in track["gradients"]:
        a2.fill_between(km([x0, x1]), [g, g], color=C[2] if g >= 0 else C[3], alpha=0.5, step="post")
    a2.set_ylabel("Gradient (‰)")
    a2.axhline(0, color=INK, lw=0.6)
    for x0, x1, R in track["curves"]:
        a2.axvspan(km(x0), km(x1), color=C[1], alpha=0.12, lw=0)
    xs, vs = speed_limit_line(track["speed_limits"])
    if len(xs):
        a3.plot(km(xs), vs, color=C[4], lw=1.6)
    if v_mode_kmh:
        a3.axhline(v_mode_kmh, color=C[6], ls="--", lw=1, label=f"Mode limit {v_mode_kmh:.0f} km/h")
        a3.legend(fontsize=8, loc="lower right")
    a3.set_ylabel("Speed limit (km/h)")
    a3.set_xlabel("Distance (km)  ·  shaded: curves  ·  ● station  ▼ traffic light  ■ crossing")
    a3.set_ylim(0, max(v for *_, v in track["speed_limits"]) * 1.15)
    a1.set_title(track["name"], loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    return fig


def plot_speed_distance(results: list, track: dict, title: str = "Speed along the route"):
    fig, (ax,) = _fig(1, 3.4, 8.2)
    x = results[0][1]["x"] / 1000
    ax.plot(x, results[0][1]["vlim"] * KMH, color=GRID, lw=2.2, label="Speed limit")
    for i, (lab, r) in enumerate(results):
        ax.plot(r["x"] / 1000, r["v_kmh"], color=C[i % len(C)], lw=1.5, label=lab)
    for s in track["stops"]:
        ax.axvline(s[0] / 1000, color="#8A929E", lw=0.5, ls=":")
    ax.set_xlabel("Distance (km)")
    ax.set_ylabel("Speed (km/h)")
    ax.set_ylim(0, None)
    ax.set_xlim(x.min(), x.max())
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8, ncol=3, loc="lower center")
    fig.tight_layout()
    return fig


def plot_speed_time(results: list, title: str = "Speed against time", limit: bool = True):
    """Speed against time; with ``limit`` the speed limit as seen by the (first) vehicle at its position at each
    instant (REQ-PERF-029)."""
    fig, (ax,) = _fig(1, 3.2, 8.2)
    if limit and results:
        r0 = results[0][1]
        ax.plot(r0["t"], r0["vlim"] * KMH, color=GRID, lw=2.2, label="Speed limit", drawstyle="steps-post")
    for i, (lab, r) in enumerate(results):
        ax.plot(r["t"], r["v_kmh"], color=C[i % len(C)], lw=1.5, label=lab)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Speed (km/h)")
    ax.set_ylim(0, None)
    ax.set_xlim(0, None)
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def plot_efforts(r: dict, title: str, xaxis: str = "time"):
    """Efforts at the wheel over the run, against time (default, REQ-PERF-029) or distance."""
    fig, (ax,) = _fig(1, 3.2, 8.2)
    x = r["t"] if xaxis == "time" else r["x"] / 1000
    ax.fill_between(x, r["F_trac"] / 1e3, color=C[0], alpha=0.5, lw=0, label="Traction")
    ax.fill_between(x, -r["F_regen"] / 1e3, color=C[2], alpha=0.6, lw=0, label="Regenerative brake")
    ax.fill_between(x, -(r["F_regen"] + r["F_rheo"]) / 1e3, -r["F_regen"] / 1e3, color=C[1], alpha=0.6, lw=0,
                    label="Rheostatic brake")
    ax.fill_between(x, -(r["F_el"] + r["F_fric"]) / 1e3, -r["F_el"] / 1e3, color=C[4], alpha=0.6, lw=0, label="Friction brake")
    ax.axhline(0, color=INK, lw=0.6)
    ax.set_xlabel("Time (s)" if xaxis == "time" else "Distance (km)")
    ax.set_xlim(0 if xaxis == "time" else x.min(), x.max())
    ax.set_ylabel("Effort at the wheel (kN)")
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8, ncol=4, loc="lower center")
    fig.tight_layout()
    return fig


def plot_line(r: dict, title: str, I_limit: float | None, I_limit_regen: float | None = None):
    """Line power and current; the current limit in traction above and, in regeneration, that of the pantographs
    only (REQ-PERF-092) below."""
    fig, (a1, a2) = _fig(2, 2.6, 8.2)
    a1.plot(r["t"], r["P_line"] / 1e3, color=C[0], lw=1)
    a1.axhline(0, color=INK, lw=0.6)
    a1.set_ylabel("Line power (kW)")
    a2.plot(r["t"], r["I_line"], color=C[3], lw=1)
    if I_limit:
        a2.axhline(I_limit, color=C[4], ls="--", lw=1, label=f"Current limit in traction {I_limit:.0f} A")
    if I_limit_regen:
        a2.axhline(-I_limit_regen, color=C[4], ls=":", lw=1, label=f"Pantograph limit in regeneration {I_limit_regen:.0f} A")
    if I_limit or I_limit_regen:
        a2.legend(fontsize=8)
    a2.set_ylabel("Line current (A)")
    a2.set_xlabel("Time (s)")
    a2.set_xlim(0, float(np.max(r["t"])))
    a1.set_title(title, loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    return fig


def plot_battery(b: dict, title: str = ""):
    """Traction battery under a run (REQ-VEH-044): SOC, voltage and current, cell and coolant temperature."""
    fig, (a1, a2, a3) = _fig(3, 2.3, 8.2)
    t = np.asarray(b["t"], float)
    a1.plot(t, np.asarray(b["soc"]) * 100, color=C[0], lw=1)
    a1.set_ylabel("SOC (%)")
    a2.plot(t, b["U"], color=C[3], lw=1)
    a2.set_ylabel("Voltage (V)")
    a2b = a2.twinx()
    a2b.plot(t, b["I"], color=C[1], lw=0.9)
    a2b.set_ylabel("Current (A)")
    a3.plot(t, b["T"], color=C[4], lw=1, label="Cell")
    a3.plot(t, b["T_coolant"], color=C[6], lw=1, ls="--", label="Coolant or ambient")
    a3.set_ylabel("Temperature (°C)")
    a3.set_xlabel("Time (s)")
    a3.legend(fontsize=8)
    a3.set_xlim(0, float(t.max()))
    a1.set_title(title, loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    return fig


def plot_genset(g: dict, title: str = ""):
    """Diesel gensets under a run (REQ-VEH-058, REQ-PERF-065): notch, power at the DC link and fuel used."""
    fig, (a1, a2, a3) = _fig(3, 2.1, 8.2)
    t = np.asarray(g["t"], float)
    a1.step(t, g["notch"], where="post", color=C[7], lw=1)
    a1.set_ylabel("Notch")
    a2.plot(t, np.asarray(g["P_dc"], float) / 1e3, color=C[1], lw=1)
    a2.set_ylabel("Power at the DC link (kW)")
    a3.plot(t, g["fuel_L"], color=C[4], lw=1)
    a3.set_ylabel("Fuel used (L)")
    a3.set_xlabel("Time (s)")
    if len(t):
        a3.set_xlim(0, float(t.max()))
    a1.set_title(title, loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    return fig


def plot_energy(rows: list, title: str = "Energy per case"):
    """rows: (label, summary)."""
    fig, (ax,) = _fig(1, 3.2, 8.2, sharex=False)
    labs = [r[0] for r in rows]
    y = np.arange(len(rows))
    s = [r[1] for r in rows]
    parts = [("E_line_in_kWh", "From the line", C[0]), ("E_regenerated_kWh", "Returned to the line", C[2]),
             ("E_rheostatic_kWh", "Rheostatic", C[1]), ("E_friction_kWh", "Friction", C[4])]
    h = 0.8 / len(parts)
    for i, (k, lab, col) in enumerate(parts):
        ax.barh(y + i * h - 0.4 + h / 2, [x[k] for x in s], height=h, color=col, label=lab)
    ax.set_yticks(y, labs, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("Energy (kWh)")
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8, loc="lower right")
    fig.tight_layout()
    return fig


#: panels of each case of the PDF report (REQ-PERF-100): key of the series → (title, y label, scale)
CASE_PANELS = [("v_kmh", "Vehicle speed", "Speed (km/h)"), ("F_net_kN", "Tractive effort", "Effort (kN)"),
               ("x_km", "Travel distance", "Distance (km)"), ("adh", "Adhesion coefficient", "μ used (–)"),
               ("P_wheel_kW", "Power at the wheel", "Power (kW)"), ("P_motor_kW", "Mechanical power of one motor", "Power (kW)"),
               ("I_phase_A", "Motor phase current", "Current (A)"), ("P_line_kW", "Power from the line", "Power (kW)"),
               ("I_line_A", "Line current", "Current (A)"), ("U_line_V", "Line voltage", "Voltage (V)")]


def case_panels(rp: dict, titles: dict | None = None, per_page: int = 4) -> list:
    """The ten plots of one case against time (REQ-PERF-100), ``per_page`` panels per figure, each with its own
    title (``titles`` overrides a title, e.g. with the mean or RMS value). Series missing from ``rp`` (e.g. the
    phase current of a motor without loss data) are left out."""
    titles = titles or {}
    ser = figstyle.series()
    t = np.asarray(rp["t"], float)
    order = np.argsort(t, kind="stable")
    t = t[order]
    panels = [p for p in CASE_PANELS if rp.get(p[0]) is not None]
    figs = []
    for k in range(0, len(panels), per_page):
        chunk = panels[k:k + per_page]
        fig, axs = _fig(len(chunk), h=2.45, w=8.6, sharex=False)
        fig.simtool_keep_titles = True
        for ax, (key, title, ylab) in zip(axs, chunk):
            y = np.asarray(rp[key], float)[order]
            if key == "v_kmh" and rp.get("vlim") is not None:
                ax.plot(t, np.asarray(rp["vlim"], float)[order] * 3.6, color=ser[2 % len(ser)], lw=1.0, ls="--",
                        label="Speed limit")
                ax.plot(t, y, color=ser[0], lw=1.1, label="Speed")
            elif key == "P_wheel_kW" and rp.get("P_wheel_el_kW") is not None:
                ax.plot(t, np.asarray(rp["P_wheel_el_kW"], float)[order], color=ser[0], lw=1.1, label="Electric")
                ax.plot(t, y, color=ser[3 % len(ser)], lw=0.9, label="Total")
            else:
                ax.plot(t, y, color=ser[0], lw=1.1)
            ax.set_title(titles.get(key, title), loc="center", fontsize=10, fontweight="bold")
            ax.set_ylabel(ylab)
            ax.set_xlabel("Time (s)")
            if key in ("F_net_kN", "P_wheel_kW", "P_motor_kW", "P_line_kW", "I_line_A", "adh"):
                ax.axhline(0, color=figstyle.AXES, lw=0.6, alpha=0.6)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(loc="upper right", fontsize=8)
        fig.tight_layout(h_pad=1.6)
        figs.append(fig)
    return figs
