"""Motor loss data in the simtool format (REQ-THERM-004, REQ-THERM-017, REQ-VEH-011, REQ-VEH-035).

The application generates an Excel template; the data of the motor manufacturer are written into it (by hand, or
converted from the manufacturer's own workbook) and imported into the traction motor component of the power
architecture, where they are stored in the project file (``params.loss_data``). The parameters are those of
Appendix A.6 of ``docs/requirements/thermal.md``. Sheets:

    Motor             parameter · value · unit · meaning
    Harmonic losses   pattern · mode (traction|braking) · f1_Hz · P_W
"""
from __future__ import annotations

import io

from .defaults import EXAMPLE_LOSS_DATA

PARAMETERS = [
    ("ZP", "", "Number of pole pairs"),
    ("RS_150", "Ω", "Stator resistance per phase at 150 °C"),
    ("RR_150", "Ω", "Rotor resistance per phase, referred to the stator, at 150 °C"),
    ("TC_CU", "1/K", "Temperature coefficient of the copper resistance (copper 0.00393)"),
    ("LH", "H", "Magnetising inductance"),
    ("LSIG_R", "H", "Rotor leakage inductance"),
    ("PSIH_REF", "V·s", "Reference main flux (the flux of the magnetising and iron laws is g = ψ/PSIH_REF)"),
    ("PSIH_WP", "V·s", "Main flux at the working point (constant-flux region)"),
    ("IM_LIN", "A", "Magnetising current, linear term: IM_LIN·g + IM_SAT·g^MEXP_IM"),
    ("IM_SAT", "A", "Magnetising current, saturation term"),
    ("MEXP_IM", "", "Exponent of the saturation term of the magnetising current"),
    ("F_REF", "Hz", "Base frequency: end of the constant-flux region and reference of the iron losses"),
    ("P_FEC", "W", "Iron losses, constant part, at the reference frequency"),
    ("P_FEE", "W", "Iron losses, flux-dependent part: P_FEE·g^MEXP_FE"),
    ("MEXP_FE", "", "Exponent of the flux in the iron losses"),
    ("ALPHA_FE", "", "Hysteresis share of the iron losses: ALPHA_FE + (1 − ALPHA_FE)·f/F_REF"),
    ("P_FRIC0", "W", "Friction and windage losses at the reference speed"),
    ("N_REF", "rpm", "Reference speed of the friction and windage losses"),
    ("MEXP_FR", "", "Exponent of the speed in the friction and windage losses"),
    ("P_ADD", "", "Additional losses: fraction of the mechanical power (W per W)"),
    ("PSI_MIN_PU", "p.u.", "Lowest flux of the minimum-loss search, in p.u. of the maximum flux"),
    ("I_WP", "A", "Stator current of the working point: reference of the overload factor of the harmonic losses"),
    ("U_TRAC", "V", "Voltage of traction; the field weakening in braking scales the base frequency with u_brake/U_TRAC"),
    ("F_ASYNC", "Hz", "Frequency parameter of the asynchronous pulse pattern (stored with the motor data)"),
]


def template(project: dict | None, theme: dict | None = None, data: dict | None = None) -> bytes:
    """Excel template of the motor loss data, filled with ``data`` (default: the generic example)."""
    from ..core import xlsx
    d = data or EXAMPLE_LOSS_DATA
    m = d.get("motor") or {}
    book = xlsx.Book("Motor loss data", project, theme, translate=False)  # read back by simtool (REQ-GEN-089)
    book.table("Motor", ["Parameter", "Value", "Unit", "Meaning"],
               [[k, m.get(k, ""), u, txt] for k, u, txt in PARAMETERS], widths={1: 20, 2: 14, 3: 8, 4: 90},
               description="Parameters of the motor loss model (field-oriented induction motor). Replace the generic "
                           "example values with the data of the motor.")
    rows = [[name, mode, f, P] for name, h in (d.get("harmonic") or {}).items() for mode, pts in h.items()
            for f, P in pts]
    book.table("Harmonic losses", ["pattern", "mode", "f1_Hz", "P_W"], rows,
               description="Harmonic losses of the motor (W) against the stator frequency, for every pulse pattern of "
                           "the motor converter, in traction and in braking (one frequency grid). The pattern is "
                           "chosen per simulation.")
    return book.to_bytes()


def _rows(ws, need: tuple[str, ...]):
    rows = list(ws.iter_rows(values_only=True))
    for h, r in enumerate(rows[:40]):
        head = [str(x or "").strip() for x in r]
        low = [x.lower() for x in head]
        if all(n.lower() in low for n in need):
            idx = {n: low.index(n.lower()) for n in need}
            extra = {x: i for i, x in enumerate(head) if x}
            return [(k + h + 2, {n: row[idx[n]] if idx[n] < len(row) else None for n in need},
                     {x: (row[i] if i < len(row) else None) for x, i in extra.items()})
                    for k, row in enumerate(rows[h + 1:]) if row and any(v not in (None, "") for v in row)]
    return None


def _num(v, where):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{where}: «{v}» is not a number") from None


def read(raw: bytes, name: str = "motor.xlsx") -> dict:
    """The loss data from a filled template."""
    from openpyxl import load_workbook
    from .losses import check
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"«{name}» is not an Excel workbook that can be read ({exc})") from None
    sheets = {ws.title.lower(): ws for ws in wb.worksheets}

    def sheet(title):
        ws = sheets.get(title.lower())
        if ws is None:
            raise ValueError(f"«{name}»: no sheet «{title}» (use the template of the application)")
        return ws
    data = {"motor": {}, "harmonic": {}, "source": name}
    known = {k for k, _, _ in PARAMETERS}
    for row, v, _ in _rows(sheet("Motor"), ("Parameter", "Value")) or []:
        k = str(v["Parameter"] or "").strip()
        if not k:
            continue
        if k not in known:
            raise ValueError(f"«{name}», Motor row {row}: unknown parameter «{k}»")
        if v["Value"] not in (None, ""):
            data["motor"][k] = _num(v["Value"], f"«{name}», Motor row {row} ({k})")
    for row, v, _ in _rows(sheet("Harmonic losses"), ("pattern", "mode", "f1_Hz", "P_W")) or []:
        pat = str(v["pattern"] or "").strip()
        mode = str(v["mode"] or "").strip().lower()
        if not pat or mode not in ("traction", "braking"):
            raise ValueError(f"«{name}», Harmonic losses row {row}: a pattern name and the mode traction or braking")
        data["harmonic"].setdefault(pat, {}).setdefault(mode, []).append(
            [_num(v["f1_Hz"], f"Harmonic losses row {row}"), _num(v["P_W"], f"Harmonic losses row {row}")])
    wb.close()
    for h in data["harmonic"].values():
        for k in h:
            h[k] = sorted(h[k])
    problems = check(data)
    if problems:
        raise ValueError(f"«{name}»: " + "; ".join(problems))
    return data
