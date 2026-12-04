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
