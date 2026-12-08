"""Window frame in the company colours (REQ-GEN-050). The Windows call itself is checked on Windows by hand."""
from simtool.app import window_frame as wf


def test_colorref_is_bgr():
    assert wf.colorref("#0B3F75") == 0x753F0B
    assert wf.colorref("#FF0000") == 0x0000FF


def test_company_navy_gets_white_text_and_a_light_colour_gets_dark_text():
    assert wf.frame_colours({"colors": {"primary": "#0B3F75"}}) == {"caption": "#0B3F75", "border": "#0B3F75", "text": "#FFFFFF"}
    assert wf.text_for("#A8AD00") == "#161B22"
    assert wf.text_for("#F4F5F7") == "#161B22"


def test_missing_or_bad_colour_falls_back_to_the_company_navy():
    assert wf.frame_colours({})["caption"] == "#0B3F75"
    assert wf.frame_colours({"colors": {"primary": "navy"}})["caption"] == "#0B3F75"


def test_paint_does_nothing_outside_windows():
    assert wf.paint(object(), {}) is False
