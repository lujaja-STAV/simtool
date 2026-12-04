"""Plots of the network model (matplotlib, no global state)."""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ..core import figstyle  # noqa: E402
from .components import (ImpedanceBond, InsulatedJoint, Substation, TrackCircuitReceiver,  # noqa: E402
                         TrackCircuitTransmitter, Vehicle)

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#8a8984"
GRID = "#e6e5e0"
SURFACE = "#ffffff"
figstyle.use()                       # plot style «C» and IBM Plex Sans (REQ-GEN-025)


def _style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left", "bottom"):
        ax.spines[s].set_visible(True)
        ax.spines[s].set_color(figstyle.AXES)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.xaxis.label.set_color(INK2)
    ax.yaxis.label.set_color(INK2)
    ax.title.set_color(INK)


def _fig(nrows=1, h=3.6, w=10, sharex=True):
    fig, axes = plt.subplots(nrows, 1, figsize=(w, h * nrows), sharex=sharex, squeeze=False)
    fig.patch.set_facecolor(SURFACE)
    for ax in axes[:, 0]:
        _style(ax)
    return fig, axes[:, 0]


# --------------------------------------------------------------------- diagram
def plot_schematic(net, path=None):
    """Line diagram of the network: conductors, substations, vehicles and track."""
    names = net.conductors.names
    ys = {c: len(names) - 1 - i for i, c in enumerate(names)}
    fig, (ax,) = _fig(1, h=1.0 + 0.9 * len(names), w=12)
    ax.grid(False)
    km = 1e-3
    splits = {}
    for (c, x) in net.splits:
        splits.setdefault(c, []).append(x)
    gap = (net.x_end - net.x_start) * 0.004
    for c in names:
        cuts = sorted(splits.get(c, []))
        xs = [net.x_start] + [v for x in cuts for v in (x - gap, x + gap)] + [net.x_end]
        for a, b in zip(xs[::2], xs[1::2]):
            ax.plot([a * km, b * km], [ys[c]] * 2, color=INK2 if c.startswith("rail") else INK,
                    linewidth=1.6, solid_capstyle="butt")
        ax.text(net.x_start * km, ys[c] + 0.12, c, fontsize=8, color=INK2)
    top = max(ys.values())
    rails = [c for c in names if c.startswith("r")]
    ybot = min(ys[c] for c in rails) if rails else 0
    for e in net.elements:
        if e.x is None:
            continue
        x = e.x * km
        if isinstance(e, Substation):
            ax.add_patch(plt.Rectangle((x - 0.09, top + 0.45), 0.18, 0.45, color=SERIES[0], zorder=3))
            ax.plot([x, x], [top, top + 0.45], color=SERIES[0], linewidth=1.2)
            ax.text(x, top + 1.05, e.name, ha="center", fontsize=9, color=INK)
        elif isinstance(e, Vehicle):
            ax.add_patch(plt.Rectangle((x - 0.14, ybot - 0.75), 0.28, 0.35, color=SERIES[1], zorder=3))
            ax.plot([x, x], [ybot - 0.4, top], color=SERIES[1], linewidth=1.0, linestyle=(0, (3, 2)))
            ax.text(x, ybot - 1.05, f"{e.name}  {e.P_total / 1e3:.0f} kW", ha="center", fontsize=8, color=INK)
        elif isinstance(e, InsulatedJoint):
            for c in e.conductors:
                ax.plot([x, x], [ys[c] - 0.15, ys[c] + 0.15], color=INK, linewidth=1.4)
        elif isinstance(e, ImpedanceBond):
            ax.plot([x], [(ybot + top - 1) / 2 if top > 1 else 0.5], marker="o", markersize=7,
                    markerfacecolor=SURFACE, markeredgecolor=SERIES[2], markeredgewidth=1.6)
        elif isinstance(e, (TrackCircuitReceiver, TrackCircuitTransmitter)):
            lab = "RX" if isinstance(e, TrackCircuitReceiver) else "TX"
            ax.text(x, ybot - 0.35, f"{lab} {e.name}", ha="center", fontsize=8, color=SERIES[6])
    ax.set_ylim(ybot - 1.3, top + 1.4)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Position (km)")
    ax.set_title(f"Network diagram — {net.name}", fontsize=11, loc="left")
    fig.tight_layout()
    return _save(fig, path)


# --------------------------------------------------------------------- DC
def plot_dc_profile(net, dc, path=None):
    """Catenary voltage and rail potential along the track (DC load flow)."""
    fig, (a1, a2) = _fig(2, h=2.8)
    ocl = net.conductors.names[0]
    x, v, _ = dc.profile(ocl)
    a1.plot(x / 1e3, v, color=SERIES[0], linewidth=2)
    a1.set_ylabel("Catenary–earth (V)")
    a1.set_title("DC load flow", fontsize=11, loc="left")
    for i, c in enumerate(n for n in net.conductors.names[1:]):
        x, v, _ = dc.profile(c)
        a2.plot(x / 1e3, v, color=SERIES[1 + i], linewidth=2, label=c)
    a2.axhline(0, color=MUTED, linewidth=0.8)
    a2.set_ylabel("Rail–earth (V)")
    a2.set_xlabel("Position (km)")
    a2.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout()
    return _save(fig, path)


# --------------------------------------------------------------------- harmonics
def plot_spectrum(freqs, values, title, ylabel, path=None, floor=None, log: bool = True):
    """Line spectrum. Logarithmic Y axis by default (REQ-EMC-008): on a linear axis the DC and low-order components
    hide the small high-frequency harmonics that are compared with the limits."""
    fig, (ax,) = _fig(1, h=3.4)
    mag = np.abs(values)
    ok = mag > (floor if floor is not None else mag.max() * 1e-6 if mag.size else 0)
    base = 0.0
    if log and ok.any():
        base = max(mag[ok].min() / 3, mag[ok].max() * 1e-7)
        ax.set_yscale("log")
    ax.vlines(freqs[ok], base, mag[ok], color=SERIES[0], linewidth=2)
    ax.plot(freqs[ok], mag[ok], "o", color=SERIES[0], markersize=4)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    ax.set_ylim(bottom=base if log and ok.any() else 0)
    fig.tight_layout()
    return _save(fig, path)


def plot_impedance(freqs, Z, title, path=None, quantity: str = "impedance", scale: str = "linear"):
    """Magnitude and phase of an impedance, or of the admittance Y = 1/Z (REQ-HARM-011); log-log, or the magnitude
    in dB (dBΩ for impedance, dBS for admittance) against a logarithmic frequency axis."""
    Z = np.asarray(Z, complex)
    adm = quantity == "admittance"
    X = 1.0 / np.where(Z == 0, np.nan, Z) if adm else Z
    sym, unit = ("Y", "S") if adm else ("Z", "Ω")
    fig, (a1, a2) = _fig(2, h=2.8)
    mag = np.abs(X)
    if scale == "dB":
        a1.semilogx(freqs, 20 * np.log10(mag), color=SERIES[0], linewidth=2)
        a1.set_ylabel(f"|{sym}| (dB{unit})")
    else:
        a1.loglog(freqs, mag, color=SERIES[0], linewidth=2)
        a1.set_ylabel(f"|{sym}| ({unit})")
    a1.set_title(title, fontsize=11, loc="left")
    a2.semilogx(freqs, np.degrees(np.angle(X)), color=SERIES[0], linewidth=2)
    a2.set_ylabel(f"Phase of {sym} (°)")
    a2.set_xlabel("Frequency (Hz)")
    a2.set_ylim(-95, 95)
    fig.tight_layout()
    return _save(fig, path)


def plot_harmonic_profile(sol, cond, f, path=None):
    x, v, i = sol.profile(cond, f)
    fig, (a1, a2) = _fig(2, h=2.6)
    a1.plot(x / 1e3, np.abs(i), color=SERIES[0], linewidth=2)
    a1.set_ylabel("|I| (A)")
    a1.set_title(f"Current and voltage in {cond} at {f:g} Hz", fontsize=11, loc="left")
    a2.plot(x / 1e3, np.abs(v), color=SERIES[1], linewidth=2)
    a2.set_ylabel("|U| to earth (V)")
    a2.set_xlabel("Position (km)")
    fig.tight_layout()
    return _save(fig, path)


def plot_rectifier(ss, path=None):
    """DC voltage of each bridge and the output voltage over one grid period."""
    th, vb, vo = ss.rectifier.waveform(ss.Id)
    k = max(1, len(th) // 2400)               # downsampling for the plot
    th, vb, vo = th[::k], vb[:, ::k], vo[::k]
    t = th / (2 * np.pi * ss.rectifier.grid.f_Hz) * 1e3
    fig, (ax,) = _fig(1, h=3.2)
    for i, v in enumerate(vb):
        ax.plot(t, v, color=SERIES[1 + i], linewidth=1.2, label=f"puente {i + 1}")
    ax.plot(t, vo, color=SERIES[0], linewidth=2, label="output")
    ax.set_xlabel("Time (ms)")
    ax.set_ylabel("DC voltage (V)")
    ax.set_title(f"{ss.name}: {ss.rectifier.describe()}, Id = {ss.Id:.0f} A", fontsize=11, loc="left")
    if len(vb) > 1:
        ax.legend(frameon=False, fontsize=8, labelcolor=INK2, ncol=len(vb) + 1)
    fig.tight_layout()
    return _save(fig, path)


def _save(fig, path):
    if path is not None:
        fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
        plt.close(fig)
        return path
    return fig


# --------------------------------------------------------------------- EMC
LIMIT = "#B42318"


def _limit_bands(ax, req):
    for b in req.get("bands") or []:
        fc, bw, lim = float(b["f_c_Hz"]), float(b["bw_Hz"]), float(b["limit"])
        ax.axvspan(fc - bw / 2, fc + bw / 2, color=LIMIT, alpha=0.08, lw=0)
        ax.hlines(lim, fc - bw / 2, fc + bw / 2, colors=LIMIT, lw=2.2)


def plot_spectrum_limits(freqs, values, req, title, ylabel, path=None):
    """Model lines (log scale) with the bands and limits of a requirement."""
    fig, (ax,) = _fig(1, h=3.6)
    v = np.asarray(values, float)
    ok = v > 0
    ax.vlines(freqs[ok], 1e-30, v[ok], color=SERIES[0], linewidth=1.8)
    ax.plot(freqs[ok], v[ok], "o", color=SERIES[0], markersize=3.5, label="Model")
    _limit_bands(ax, req)
    ax.plot([], [], color=LIMIT, lw=2.2, label="Limit per band")
    ax.set_yscale("log")
    lims = [float(b["limit"]) for b in req.get("bands") or []]
    top = max([*(v[ok] if ok.any() else [1.0]), *lims]) * 3
    bottom = max(min([*(v[ok] if ok.any() else [1.0]), *lims]) / 1e3, top / 1e7)
    ax.set_ylim(bottom, top)
    fmax = max([freqs.max() if len(freqs) else 1] + [float(b["f_c_Hz"]) + float(b["bw_Hz"]) for b in req.get("bands") or []])
    ax.set_xlim(0, fmax * 1.05)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="upper right")
    fig.tight_layout()
    return _save(fig, path)


def plot_measured_spectrum(f, mean, maxhold, title, ylabel, req=None, scale=1.0, path=None, f_max=None):
    """``f_max``: maximum frequency shown (REQ-EMC-011); only the plot is cut, never the evaluation."""
    if f_max and 0 < f_max < f.max():
        keep = f <= f_max
        f, mean, maxhold = f[keep], mean[keep], maxhold[keep]
    fig, (ax,) = _fig(1, h=3.8)
    ax.semilogy(f, np.maximum(maxhold * scale, 1e-12), color=SERIES[1], lw=0.7, label="Maximum over windows")
    ax.semilogy(f, np.maximum(mean * scale, 1e-12), color=SERIES[0], lw=0.8, label="Mean over windows")
    if req is not None:
        _limit_bands(ax, req)
        ax.plot([], [], color=LIMIT, lw=2.2, label=f"Limit {req.get('id', '')}")
    pos = (mean * scale)[f > 0]
    if pos.size:
        ax.set_ylim(max(np.percentile(pos, 5) / 3, pos.max() / 1e8), (maxhold * scale).max() * 3)
    ax.set_xlim(0, f.max())
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="upper right")
    fig.tight_layout()
    return _save(fig, path)


def plot_signal(t, x, title, ylabel, path=None, max_points=6000):
    step = max(1, len(t) // max_points)
    fig, (ax,) = _fig(1, h=2.6)
    ax.plot(t[::step], x[::step], color=SERIES[0], lw=0.8)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    fig.tight_layout()
    return _save(fig, path)


def plot_waveform_from_harmonics(dc, freqs, phasors, f0, title, ylabel, path=None, periods=2):
    """Reconstructed waveform: DC + Σ √2·|X|·cos(2πft + φ)."""
    T = periods / f0
    t = np.linspace(0, T, 4000)
    y = np.full_like(t, float(dc))
    for f, X in zip(freqs, phasors):
        y += np.sqrt(2) * abs(X) * np.cos(2 * np.pi * f * t + np.angle(X))
    fig, (ax,) = _fig(1, h=2.8)
    ax.plot(t * 1e3, y, color=SERIES[0], lw=1.6)
    ax.set_xlabel("Time (ms)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    fig.tight_layout()
    return _save(fig, path)


# --------------------------------------------------------------------- Line Harmonics Report
def plot_line_spectrum(freqs, values, title, ylabel, req=None, meas=None, label="Model", path=None, f_max=None,
                       db: bool = False):
    """Lines of the model (log scale), optionally with the bands of a requirement and a measured spectrum
    overlaid (REQ-HARM-016, HARM-020)."""
    fig, (ax,) = _fig(1, h=3.6)
    v = np.asarray(values, float)
    ok = ((v > 0) | db) & (np.asarray(freqs) > 0)
    vals = list(v[ok])
    if meas is not None:
        mf, mv = np.asarray(meas["f"], float), np.asarray(meas["v"], float)
        keep = (mf > 0) & (mf <= (f_max or mf.max()))
        ax.plot(mf[keep], mv[keep] if db else np.maximum(mv[keep], 1e-12), color=SERIES[1], lw=0.8, label=meas.get("label", "Measurement"),
                zorder=2)
        if keep.any():
            vals += [float(np.percentile(mv[keep], 5))]
    lims = [float(b["limit"]) for b in (req or {}).get("bands") or []]
    if db:
        allv = vals + lims or [0.0]
        lo, hi = max(min(allv), max(allv) - 120) - 5, max(allv) + 10
        v = np.maximum(v, lo)
    else:
        allv = [x for x in vals + lims if x > 0] or [1.0]
        hi = max(allv) * 3
        lo = max(min(allv) / 3, hi / 1e7)
    ax.vlines(freqs[ok], lo, v[ok], color=SERIES[0], linewidth=1.8, zorder=3)
    ax.plot(freqs[ok], v[ok], "o", color=SERIES[0], markersize=3.5, label=label, zorder=3)
    if req is not None:
        _limit_bands(ax, req)
        ax.plot([], [], color=LIMIT, lw=2.2, label=f"Limit {req.get('id', '')}".strip())
    if not db:
        ax.set_yscale("log")
    ax.set_ylim(lo, hi)
    ax.set_xlim(0, f_max or (freqs.max() * 1.05 if len(freqs) else 1))
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="upper right")
    fig.tight_layout()
    return _save(fig, path)


def plot_transfer(freqs, H, f_res=None, title="Transfer function of the input circuit", path=None):
    """|H(f)| = |I_line / I_converter| and its phase (REQ-HARM-018)."""
    fig, (a1, a2) = _fig(2, h=2.6)
    H = np.asarray(H, complex)
    a1.loglog(freqs, np.maximum(np.abs(H), 1e-9), color=SERIES[0], linewidth=2, label="|H(f)|")
    a1.set_ylabel("|I_line / I_conv|")
    if f_res:
        for a in (a1, a2):
            a.axvline(f_res, color=SERIES[3], lw=1, ls="--")
        a1.plot([], [], color=SERIES[3], lw=1, ls="--", label=f"LC resonance {f_res:.0f} Hz")
        a1.legend(frameon=False, fontsize=8, labelcolor=INK2)
    a1.set_title(title, fontsize=11, loc="left")
    a2.semilogx(freqs, np.degrees(np.angle(H)), color=SERIES[0], linewidth=2)
    a2.set_ylabel("Phase (°)")
    a2.set_xlabel("Frequency (Hz)")
    a2.set_ylim(-185, 185)
    a2.set_yticks([-180, -90, 0, 90, 180])
    fig.tight_layout()
    return _save(fig, path)
