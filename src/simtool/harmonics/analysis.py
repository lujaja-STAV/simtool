"""Running a complete case: DC load flow → harmonics → scans → results."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import scipy.io

from . import plotting
from .components import Substation, TrackCircuitReceiver, Vehicle
from ..core.impedance import q
from .network import RailNetwork
from .solver import DCLoadFlow, DCSolution, HarmonicSolution, HarmonicSolver


@dataclass
class CaseResult:
    net: RailNetwork
    dc: DCSolution | None
    harmonic: HarmonicSolution
    scans: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        L = [self.net.describe(), ""]
        if self.dc is not None:
            L.append(f"DC load flow ({self.dc.iterations} iterations, "
                     f"{'converged' if self.dc.converged else 'NOT CONVERGED'}):")
            for s in self.net.of_type(Substation):
                r = self.dc.element(s.name)
                L.append(f"  {s.name}: {r['I_rectifier']:8.1f} A, U out {r['U_out']:6.1f} V"
                         f"{'' if r["conducting"] else '  (blocked: diodes not conducting)'}")
            for v in self.net.of_type(Vehicle):
                r = self.dc.element(v.name)
                L.append(f"  {v.name}: U pantograph {r['U_pantograph']:6.1f} V, I {r['I_pantograph']:8.1f} A,"
                         f" rail–earth {r['U_rail_earth']:6.1f} V")
            L.append("")
        h = self.harmonic
        L.append(f"Harmonic analysis: {len(h.freqs)} frequencies up to {h.freqs.max() if h.freqs.size else 0:g} Hz")
        for s in self.net.of_type(Substation):
            L.append(f"  {s.name}: " + (f"Id = {s.Id:.0f} A for the harmonics" if s._conducting
                                         else "blocked, no harmonic source"))
        for rx in self.net.of_type(TrackCircuitReceiver):
            i = np.abs(h.element(rx.name)["I_receiver"])
            if i.size:
                top = np.argsort(i)[::-1][:5]
                txt = ", ".join(f"{h.freqs[k]:g} Hz: {i[k] * 1e3:.2f} mA" for k in top)
                L.append(f"  Receiver {rx.name}: maxima → {txt}")
        return "\n".join(L)


def run_case(net: RailNetwork, cfg: dict, outdir: str | Path | None = None,
             plots: bool = True) -> CaseResult:
    f_max = q(cfg.get("f_max_Hz"), 5000.0)
    dc = None
    if cfg.get("dc_load_flow", True):
        dc = DCLoadFlow(net).solve()
        for s in net.of_type(Substation):
            if s.operating_current == "auto":
                r = dc.element(s.name)
                s.set_operating_current(r["I_rectifier"], conducting=bool(r["conducting"]))
    hs = HarmonicSolver(net)
    sol = hs.solve(f_max=f_max)
    res = CaseResult(net, dc, sol)
    for sc in cfg.get("impedance_scans") or []:
        # a scan that refers to a deleted or renamed element is skipped with a warning (REQ-HARM-010)
        name = sc.get("name") or str(sc.get("port"))
        try:
            f = np.logspace(np.log10(q(sc.get("f_start_Hz"), 10.0)), np.log10(q(sc.get("f_stop_Hz"), 1e4)),
                            int(sc.get("points", 200)))
            port = sc["port"] if isinstance(sc["port"], str) else tuple(sc["port"])
            res.scans[name] = (f, hs.impedance_scan(f, port))
        except (KeyError, ValueError, TypeError) as exc:
            msg = str(exc).strip("'\"")
            res.warnings.append(f"Impedance scan «{name}» skipped: {msg}. Fix or remove it in Network → Analysis.")
    if outdir is not None:
        write_outputs(res, cfg, Path(outdir), plots)
    return res


def write_outputs(res: CaseResult, cfg: dict, out: Path, plots: bool = True) -> None:
    out.mkdir(parents=True, exist_ok=True)
    net, h = res.net, res.harmonic
    (out / "summary.txt").write_text(res.summary() + "\n", encoding="utf-8")

    # Harmonic table of the main quantities
    with open(out / "harmonics.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["element", "quantity", "f_Hz", "magnitude_RMS", "phase_deg"])
        for e in net.elements:
            for k, arr in h.element(e.name).items():
                for f, v in zip(h.freqs, arr):
                    if abs(v) > 0:
                        w.writerow([e.name, k, f"{f:g}", f"{abs(v):.6g}", f"{np.degrees(np.angle(v)):.2f}"])

    mat = {"freqs_Hz": h.freqs}
    for e in net.elements:
        for k, arr in h.element(e.name).items():
            mat[_matname(f"{e.name}_{k}")] = arr
    for name, (f, Z) in res.scans.items():
        mat[_matname(f"scan_{name}_f")] = f
        mat[_matname(f"scan_{name}_Z")] = Z
    if res.dc is not None:
        for c in net.conductors.names:
            x, v, i = res.dc.profile(c)
            mat[_matname(f"dc_{c}_x")], mat[_matname(f"dc_{c}_U")], mat[_matname(f"dc_{c}_I")] = x, v, i
    scipy.io.savemat(out / "results.mat", mat, long_field_names=True)

    if not plots:
        return
    plotting.plot_schematic(net, out / "network_diagram.png")
    if res.dc is not None:
        plotting.plot_dc_profile(net, res.dc, out / "dc_profile.png")
    for s in net.of_type(Substation):
        if not s._ideal and s._conducting:
            plotting.plot_rectifier(s, out / f"rectifier_{s.name}.png")
            r = h.element(s.name)
            plotting.plot_spectrum(h.freqs, r["I_out"], f"Output current of {s.name}",
                                   "RMS current (A)", out / f"spectrum_{s.name}.png")
    for rx in net.of_type(TrackCircuitReceiver):
        plotting.plot_spectrum(h.freqs, h.element(rx.name)["I_receiver"] * 1e3,
                               f"Current in receiver {rx.name}", "RMS current (mA)",
                               out / f"spectrum_{rx.name}.png")
    for i, (name, (f, Z)) in enumerate(res.scans.items()):
        view = cfg.get("impedance_view") or {}
        plotting.plot_impedance(f, Z, name, out / f"impedance_{i + 1}.png", quantity=view.get("quantity", "impedance"),
                                scale=view.get("scale", "linear"))
    for p in cfg.get("profiles") or []:
        plotting.plot_harmonic_profile(h, p["conductor"], q(p["f_Hz"]),
                                       out / f"profile_{p['conductor']}_{q(p['f_Hz']):g}Hz.png")


def _matname(s: str) -> str:
    import re
    import unicodedata
    s = re.sub(r"\W", "_", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode())
    return s if s[0].isalpha() else "x" + s
