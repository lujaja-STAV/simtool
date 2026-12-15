"""Common PDF template (REQ-GEN-022): text wrapping and justification, table layout."""
from simtool.core import pdfreport as pr


def test_paragraphs_never_go_beyond_the_text_width():
    """REQ-GEN-032: long paragraphs built from data (many long route and mode names) are wrapped."""
    names = ", ".join(f"Very long route name number {i} outbound via the old industrial estate" for i in range(25))
    text = f"This report covers 25 cases on the routes {names}, with the modes {names.upper()}."
    lines = pr._wrap_lines(text, pr.TEXT_W, pr.BODY_FS)
    assert len(lines) > 5
    space = pr._width("a a", pr.BODY_FS) - pr._width("aa", pr.BODY_FS)
    for words in lines:
        assert sum(pr._width(w, pr.BODY_FS) for w in words) + space * (len(words) - 1) <= pr.TEXT_W + 1e-6
    assert " ".join(w for line in lines for w in line) == " ".join(text.split())
    long_word = "x" * 400
    assert all(pr._width(" ".join(w), pr.BODY_FS) <= pr.TEXT_W + 1e-6 for w in pr._wrap_lines(long_word, pr.TEXT_W, 9))


def test_table_alignment_is_per_column():
    """REQ-GEN-031: one alignment and typeface per column; transposed tables centre the item columns."""
    rep = pr.PdfReport("Test", {})
    rep.table(["Name", "Value (A)", "Mixed"], [["a", 1.5, "x"], ["b", 20.0, 3.0]], "Normal table")
    rep.table(["Setting", "C-01", "C-02"], [["Route", "Line 1 outbound with a very long name", "L2"],
                                            ["Voltage (V)", "750", "800"]], "Transposed", transposed=True)
    a = rep._table_layout(rep.items[0], pr.TEXT_W)
    assert a["align"] == ["left", "right", "left"] and a["mono"] == [False, True, False]
    b = rep._table_layout(rep.items[1], pr.TEXT_W)
    assert b["align"] == ["left", "center", "center"] and abs(b["widths"][1] - b["widths"][2]) < 1e-9
    assert abs(sum(b["widths"]) - pr.TEXT_W) < 1e-6
    rep.text(["A paragraph. " * 60, "Another one."])
    assert rep.build()[:4] == b"%PDF"


def test_pdf_bookmarks_contents_links_and_landscape_image():
    """REQ-GEN-034: every heading is a bookmark, nested by level, pointing at its page; the rows of the contents
    jump to their page. REQ-PERF-030: a raster image on its own landscape page."""
    import io
    import re
    import matplotlib.pyplot as plt
    from simtool.core.pdfreport import PdfReport
    from simtool.core.pdfoutline import _Objects, read_outline
    r = PdfReport("Test report", {"project": {"name": "P"}})
    r.section("Overview")
    r.text("Text of the overview.")
    fig = plt.figure(figsize=(12, 4))
    plt.plot([0, 1], [0, 1])
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    r.image(buf.getvalue(), "Power architecture — ñ")
    r.section("Vehicle")
    r.subsection("Layout")
    r.text("x")
    r.subsection("Motors")
    r.text("y")
    r.section("Results")
    pdf = r.build()
    assert read_outline(pdf) == [(1, "1  Overview", 3), (1, "2  Vehicle", 5), (2, "2.1  Layout", 5),
                                 (2, "2.2  Motors", 5), (1, "3  Results", 6)]
    assert b"/PageMode /UseOutlines" in pdf
    o = _Objects(pdf)
    links = [n for n in o.offsets if b"/Subtype /Link" in o[n]]
    assert len(links) == 5
    sizes = re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", pdf)
    assert (b"841.68", b"595.44") in sizes                 # the landscape page of the image


def test_subsection_on_a_new_page():
    """REQ-PERF-099 / REQ-THERM-053: a subsection with new_page starts a page, except right under its section title."""
    from simtool.core.pdfreport import PdfReport
    rep = PdfReport("Test", {})
    rep.section("Results")
    for k in range(3):
        rep.subsection(f"Case {k}", new_page=True)
        rep.text("Short text.")
    rep.subsection("Notes")
    rep.text("Stays with the previous case.")
    pages = rep._pages()
    titles = [[h["title"] for heads, _ in pg["blocks"] for h in heads] for pg in pages]
    assert titles == [["Results", "Case 0"], ["Case 1"], ["Case 2", "Notes"]]


def test_case_parts_and_plots_of_the_results(monkeypatch):
    """REQ-PERF-100: each case has Timetable, Energy calculation and Simulation plots, with the ten plots."""
    from simtool.app import api
    from simtool.core import pdfreport
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    seen = {}
    monkeypatch.setattr(pdfreport.PdfReport, "build", lambda self: seen.setdefault("items", self.items) and b"%PDF")
    res = batch.run_cases(p, ["C-01"])
    batch.pdf_report(p, res, {"thermal": False})
    heads = [(i["level"], i["title"]) for i in seen["items"] if i["kind"] == "heading"]
    k = heads.index((1, "Results"))
    assert [t for lv, t in heads[k + 2:k + 5]] == ["Timetable", "Energy calculation", "Simulation plots"]
    full, titles = batch.case_series(p, res[0])
    for key in ("F_net_kN", "x_km", "adh", "P_wheel_kW", "P_motor_kW", "P_line_kW", "I_line_A", "U_line_V"):
        assert len(full[key]) == len(full["t"])
    assert "RMS" in titles["I_line_A"]
    rows = batch.energy_rows(res[0]["summary"])
    share = {r[0]: r[2] for r in rows}
    assert share["Net energy from the line"] == "100.0 %"
    parts = sum(float(r[1]) for r in rows[:7])            # where the net energy goes adds up to the net energy
    assert abs(parts - float(dict((r[0], r[1]) for r in rows)["Net energy from the line"])) < 0.6


def test_company_font_for_reports_and_plots(tmp_path, monkeypatch):
    """REQ-GEN-084: an uploaded font is checked, used by the plots and removed again."""
    import base64
    import pytest
    from matplotlib import font_manager as fm
    from simtool.app import api
    from simtool.core import figstyle
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    with pytest.raises(api.UserError, match="not a TrueType"):
        api.settings_font("add", base64.b64encode(b"nothing").decode(), "bad.ttf")
    with pytest.raises(api.UserError, match=".ttf or .otf"):
        api.settings_font("add", base64.b64encode(b"nothing").decode(), "bad.woff")
    src = fm.findfont("DejaVu Serif")                       # any font file that is not the bundled one
    r = api.settings_font("add", base64.b64encode(open(src, "rb").read()).decode(), "Company.ttf")
    fam = r["font"]["family"]
    assert fam and r["font"]["files"] == ["Company.ttf"] and r["font"]["sample"].startswith("data:image/png")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.set_title("x")
    figstyle.finish(fig, keep_title=True)
    assert ax.title.get_fontfamily()[0] == fam
    plt.close(fig)
    r = api.settings_font("remove")
    assert r["font"]["family"] is None
    figstyle.use()
