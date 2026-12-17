"""Languages of the interface and of the reports (REQ-GEN-089)."""
import json
import re

import pytest

from simtool import i18n
from simtool.i18n import Catalog, catalog, forced, tr


@pytest.fixture
def user_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("lang", ["es", "va"])
def test_catalogues_are_valid(lang):
    """Every entry keeps the fields of its English text, and numbers keep the decimal point."""
    d = json.loads((i18n._DIR / f"{lang}.json").read_text(encoding="utf-8"))
    assert len(d) > 3000
    for k, v in d.items():
        assert isinstance(v, str) and v, k
        assert len(re.findall(r"\{\d*\}", v)) == k.count("{}"), k
        assert not re.search(r"\d,\d", v) or re.search(r"\d,\d", k), k


def test_exact_and_template_lookup():
    c = Catalog({"Speed": "Velocidad", "Key results of {}": "Resultados clave de {}",
                 "Figure {} — {}": "Figura {} — {}", "{} of {}": "{1} ({0})"})
    assert c("Speed") == "Velocidad"
    assert c("  Speed ") == "  Velocidad "                # the spaces around a text are kept
    assert c("Key results of C-01") == "Resultados clave de C-01"
    assert c("Figure 3 — Speed") == "Figura 3 — Velocidad"  # the captured parts are translated again
    assert c("1 of 4") == "4 (1)"                         # numbered fields
    assert c("Unknown text") == "Unknown text"            # missing: stays in English
    assert c("Speed\nSpeed") == "Velocidad\nVelocidad"    # line by line
    assert c(12.5) == 12.5 and c("12.5") == "12.5"


def test_english_needs_no_catalogue():
    assert catalog("en") is None and tr("Speed", "en") == "Speed"


def test_real_catalogues_translate_report_texts():
    with forced("es"):
        assert tr("Simulation report") == "Informe de simulación"
        assert tr("Page 3 of 12") == "Página 3 de 12"
        assert tr("Key results of C-01") == "Resultados clave de C-01"
    with forced("va"):
        assert tr("Simulation report") == "Informe de simulació"
        assert tr("Contents") == "Índex"


def test_choice_is_kept_in_the_user_folder(user_dir):
    assert i18n.choice() == {"ui": "en", "reports": "same"}
    assert tr("Speed") == "Speed"
    i18n.save(ui="es")
    assert i18n.ui_lang() == "es" and i18n.report_lang() == "es"
    assert tr("Speed") == "Velocidad"
    i18n.save(reports="va")
    assert i18n.report_lang() == "va" and i18n.ui_lang() == "es"
    i18n.save(reports="en")
    assert tr("Speed") == "Speed"
    i18n.save(ui="xx", reports="yy")                     # unknown languages are ignored
    assert i18n.choice() == {"ui": "es", "reports": "en"}
    assert json.loads((user_dir / "branding" / "language.json").read_text())["ui"] == "es"


def test_settings_language_route(user_dir):
    from simtool.app import api
    r = api.settings_language("va", "same")
    assert r["ui"] == "va" and r["reports"] == "same" and r["plots"] == "va"
    r = api.settings_language(None, "es")
    assert r["ui"] == "va" and r["plots"] == "es"


def test_figures_are_translated():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from simtool.core import figstyle
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1], label="Speed")
    ax.set_xlabel("Time (s)")
    ax.set_title("Speed against time")
    ax.legend()
    with forced("es"):
        figstyle.finish(fig)
    texts = {t.get_text() for t in fig.findobj(matplotlib.text.Text)}
    assert "Tiempo (s)" in texts and "Velocidad" in texts
    assert ax.lines[0].get_label() == "Velocidad"
    plt.close(fig)


def test_pdf_report_in_spanish():
    from simtool.core.pdfreport import PdfReport, TEXT_W
    with forced("es"):
        rep = PdfReport("Simulation report", {"project": {"name": "Line 1 outbound"}})
        rep.section("Track data")
        rep.table(["Route", "Running time"], [["Line 1 outbound", "Pass"]], "Key results of C-01")
        lay = rep._table_layout(rep.items[-1], TEXT_W)
        assert rep.title == "Informe de simulación"
        assert any(i.get("title") == "Datos de vía" for i in rep.items if isinstance(i, dict))
        assert lay["heads"] == ["Recorrido", "Tiempo de marcha"] or lay["heads"][0] == "Recorrido"
        assert lay["raw"][0][1] == "Pass"                # the colours of a status still read the English value
        assert rep.meta["project"] == "Line 1 outbound"  # names typed by the user are never translated
        assert rep.build()[:4] == b"%PDF"


def test_excel_book_translates_and_templates_stay_english():
    import io
    from openpyxl import load_workbook
    from simtool.core import xlsx
    with forced("es"):
        b = xlsx.Book("Simulation results", {})
        b.table("Summary", ["Route", "Running time"], [["Line", 1.0]])
        wb = load_workbook(io.BytesIO(b.to_bytes()))
        assert "Portada" in wb.sheetnames and "Resumen" in wb.sheetnames
        t = xlsx.Book("Motor cycles", {}, translate=False)
        t.table("Summary", ["Route"], [["Line"]])
        wb = load_workbook(io.BytesIO(t.to_bytes()))
        assert "Summary" in wb.sheetnames and "Cover" in wb.sheetnames


def test_dotted_texts_are_split_before_loose_templates():
    """«a · b» is translated part by part, so a loose template such as «{} {} kWh» cannot cut a label in two."""
    from simtool.i18n import Catalog
    c = Catalog({"Line (regenerated)": "Línea (regenerada)", "{} {} kWh": "{} {} kWh", "Hybrid": "Híbrido",
                 "Page {} of {}": "Página {} de {}"})
    assert c("Line (regenerated) · 10.9 kWh") == "Línea (regenerada) · 10.9 kWh"
    assert c("Route 1 · Hybrid · 52.2 t") == "Route 1 · Híbrido · 52.2 t"
    assert c("Page 2 of 5") == "Página 2 de 5"


def test_a_new_choice_is_seen_even_with_the_same_time_stamp(user_dir, monkeypatch):
    """Windows keeps the time stamp of a file written twice in the same tick: the second choice must still count."""
    import os
    from pathlib import Path
    write = Path.write_text

    def same_tick(self, *a, **k):                        # the clock does not move between two saves
        stamp = self.stat().st_mtime_ns if self.exists() else None
        n = write(self, *a, **k)
        if stamp is not None:
            os.utime(self, ns=(stamp, stamp))
        return n

    i18n.save(ui="es", reports="va")
    assert tr("Speed") == "Velocitat"
    monkeypatch.setattr(Path, "write_text", same_tick)
    i18n.save(reports="en")
    assert tr("Speed") == "Speed"
