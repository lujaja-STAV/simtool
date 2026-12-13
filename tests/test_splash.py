"""Loading screen of the executable (REQ-GEN-071)."""
import importlib.util
import os
import threading
import sys
import types
from pathlib import Path

import pytest

from simtool import __main__ as launcher
from simtool.app import splash

ROOT = Path(__file__).resolve().parents[1]


class FakeSplash(types.ModuleType):
    """Stands for the ``pyi_splash`` module the bootloader provides inside the executable."""

    def __init__(self):
        super().__init__("pyi_splash")
        self.texts, self.closed = [], 0

    def is_alive(self):
        return not self.closed

    def update_text(self, text):
        self.texts.append(text)
        os.environ.pop("_PYI_SPLASH_IPC", None)     # the real module removes it when imported: later calls must work

    def close(self):
        self.closed += 1


@pytest.fixture
def fake_splash(monkeypatch):
    m = FakeSplash()
    monkeypatch.setitem(sys.modules, "pyi_splash", m)
    monkeypatch.setenv("_PYI_SPLASH_IPC", "1234")
    monkeypatch.setattr(splash, "_closed", False)
    monkeypatch.setattr(splash, "_mod", None)
    monkeypatch.setattr(splash, "SAFETY_S", 3600)
    monkeypatch.setattr(splash, "_target", 0.0)
    monkeypatch.setenv("SIMTOOL_SPLASH_LOG", "1")
    monkeypatch.delenv("PYINSTALLER_SUPPRESS_SPLASH_SCREEN", raising=False)   # restored after main() sets it
    return m


class Event(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self

    def fire(self):
        for fn in self:
            fn()


def fake_webview(monkeypatch, on_start):
    wv = types.ModuleType("webview")
    wv.settings = {}
    win = types.SimpleNamespace(events=types.SimpleNamespace(shown=Event(), loaded=Event()), native=None)
    wv.create_window = lambda *a, **k: win
    def start(**kw):                                # webview.start(debug=…, icon=…), REQ-GEN-072/073
        win.start_kw = kw
        on_start(win)
    wv.start = start
    wv.windows = [win]
    monkeypatch.setitem(sys.modules, "webview", wv)
    return win


def test_does_nothing_outside_the_executable(monkeypatch):
    monkeypatch.delenv("_PYI_SPLASH_IPC", raising=False)
    monkeypatch.setattr(splash, "_closed", False)
    monkeypatch.setattr(splash, "_mod", None)
    splash.update("Loading")       # no pyi_splash module, no error
    splash.close()


def test_not_imported_when_the_bootloader_shows_no_screen(monkeypatch):
    """Without the bootloader's variable the module is never imported (it would print an error)."""
    monkeypatch.delenv("_PYI_SPLASH_IPC", raising=False)
    monkeypatch.setattr(splash, "_closed", False)
    monkeypatch.setattr(splash, "_mod", None)
    m = FakeSplash()
    monkeypatch.setitem(sys.modules, "pyi_splash", m)
    splash.update("Loading")
    assert m.texts == []


def test_worker_processes_never_show_it(monkeypatch):
    monkeypatch.delenv("PYINSTALLER_SUPPRESS_SPLASH_SCREEN", raising=False)
    splash.start()
    assert os.environ["PYINSTALLER_SUPPRESS_SPLASH_SCREEN"] == "1"


def test_progress_then_closed_when_the_page_has_loaded(fake_splash, monkeypatch):
    seen = {}

    def run(win):
        seen["before"] = fake_splash.closed
        win.events.shown.fire()                   # closed as soon as the window shows
        seen["after"] = fake_splash.closed
    monkeypatch.setattr(launcher, "_claude_link", lambda url: None)
    monkeypatch.setattr(splash, "close_later", lambda s: seen.setdefault("later", []).append(s))
    fake_webview(monkeypatch, run)
    launcher._app(False, 0)
    assert fake_splash.texts == ["65|Loading the calculation libraries\u2026", "75|Starting the local server\u2026",
                                 "100|Opening the window\u2026"]
    assert seen["before"] == 0 and seen["after"] == 1
    assert seen["later"] == [splash.SAFETY_S]           # safety close armed when the screen is first reached
    splash.close()
    assert fake_splash.closed == 1           # closing twice does nothing more


def test_closed_before_the_browser_opens(fake_splash, monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", None)          # no pywebview: browser
    monkeypatch.setattr(launcher, "_claude_link", lambda url: None)
    state = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda u: state.append(fake_splash.closed))

    def stop(_):
        raise KeyboardInterrupt
    monkeypatch.setattr(launcher.time, "sleep", stop)
    launcher._app(False, 0)
    assert state == [1]


def test_closed_when_the_start_fails(fake_splash, monkeypatch):
    def boom(port):
        raise OSError("port in use")
    monkeypatch.setattr("simtool.app.server.start", boom)
    with pytest.raises(OSError):
        launcher._app(False, 0)
    assert fake_splash.closed == 1


def test_closed_at_once_for_command_line_use(fake_splash, capsys):
    launcher.main(["instances", "--json"])
    assert fake_splash.closed == 1


def _make_splash_module():
    spec = importlib.util.spec_from_file_location("make_splash", ROOT / "packaging" / "make_splash.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_loading_screen_image(tmp_path):
    ms = _make_splash_module()
    out = ms.make_splash(tmp_path / "splash.png", version="9.8.7")
    from PIL import Image
    im = Image.open(out).convert("RGB")
    assert im.size == ms.SIZE
    colours = {c for _, c in im.getcolors(im.size[0] * im.size[1])}
    assert (255, 0, 255) not in colours                       # magenta is the transparent colour on Windows
    assert (255, 255, 255) in colours                         # the white train and name
    assert im.getpixel((20, 20))[2] > im.getpixel((20, 20))[0]   # blue background (primary colour)
    x, y = ms.TEXT_POS
    assert 0 < x < im.size[0] and 0 < y < im.size[1]


def test_loading_screen_script_runs_in_tcl_tk():
    """The Tcl/Tk script PyInstaller makes with our options must run: an error in it (e.g. a font name with spaces)
    leaves an empty «tk» window on screen instead of the loading screen. Runs where Tk and a display exist (Windows)."""
    templates = pytest.importorskip("PyInstaller.building.splash_templates")
    tkinter = pytest.importorskip("tkinter")
    import base64
    ms = _make_splash_module()
    try:
        tcl = tkinter.Tcl()
        tcl.eval("package require Tk")
    except tkinter.TclError as exc:
        pytest.skip(f"no Tk display: {exc}")
    png = (ROOT / "packaging" / "_test_splash.png")
    try:
        ms.make_splash(png, version="1.2.3")
        tcl.eval("set _image_data [binary decode base64 {%s}]" % base64.b64encode(png.read_bytes()).decode())
    finally:
        png.unlink(missing_ok=True)
    script = templates.build_script(text_options={
        "pad_x": ms.TEXT_POS[0], "pad_y": ms.TEXT_POS[1], "color": ms.TEXT_COLOR, "font": "TkDefaultFont",
        "font_size": ms.TEXT_SIZE, "default_text": ms.TEXT_DEFAULT}, always_on_top=True)
    try:
        tcl.eval(script)
        tcl.eval("update")
        assert tcl.eval(".root.canvas itemcget vartext -text") == ms.TEXT_DEFAULT
        tcl.eval("set status_text {Loading the calculation libraries…}")
        assert tcl.eval("image width splash_image") == str(ms.SIZE[0])
    finally:
        tcl.eval("catch {unset env(_PYI_SPLASH_IPC)}; catch {close $server_socket}; destroy .")


def test_no_font_name_in_the_splash_options():
    spec = (ROOT / "packaging" / "simtool.spec").read_text(encoding="utf-8")
    assert "text_font" not in spec          # unquoted in PyInstaller's Tcl script: see the test above
    assert _make_splash_module().TEXT_DEFAULT.isascii()


def test_window_gets_the_train_icon(monkeypatch, tmp_path):
    """REQ-GEN-074: the window shows the simtool icon, also from python -m simtool (drawn into the user folder)."""
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    monkeypatch.setattr(launcher, "_claude_link", lambda url: None)
    win = fake_webview(monkeypatch, lambda w: None)
    launcher._app(False, 0)
    icon = Path(win.start_kw["icon"])
    assert icon.parent == tmp_path and icon.is_file()
    from PIL import Image
    im = Image.open(icon)
    assert im.format == "ICO" and im.size == (256, 256)


def test_safety_close(fake_splash, monkeypatch):
    """Whatever happens after it opens, the loading screen closes by itself after SAFETY_S."""
    import time
    monkeypatch.setattr(splash, "SAFETY_S", 0.05)
    splash.update("Loading")
    time.sleep(0.3)
    assert fake_splash.closed == 1


def test_every_step_is_logged(fake_splash, monkeypatch, tmp_path):
    """splash.log in the user folder tells what happened on the computer where the screen did not close."""
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    monkeypatch.setattr(launcher, "_claude_link", lambda url: None)
    monkeypatch.setattr(splash, "close_later", lambda s: None)
    fake_webview(monkeypatch, lambda w: w.events.shown.fire())
    splash.start()
    launcher._app(False, 0)
    log = (tmp_path / "logs" / "splash.log").read_text(encoding="utf-8")
    for step in ("start: simtool", "pyi_splash imported", "Loading the calculation libraries", "Starting the local server",
                 "Opening the window", "close (window shown): done"):
        assert step in log, (step, log)


def test_progress_bar_is_drawn_and_moves_in_tcl_tk():
    """REQ-GEN-071: the bar is drawn by the loading screen's own Tcl/Tk script and eases towards the percentage it is
    sent, with the text and the percentage shown. Runs where Tk and a display exist (Windows)."""
    templates = pytest.importorskip("PyInstaller.building.splash_templates")
    tkinter = pytest.importorskip("tkinter")
    import base64
    import time
    ms = _make_splash_module()
    try:
        tcl = tkinter.Tcl()
        tcl.eval("package require Tk")
    except tkinter.TclError as exc:
        pytest.skip(f"no Tk display: {exc}")
    original = templates.build_script
    try:
        ms.install_progress_bar(templates)
        png = ROOT / "packaging" / "_test_splash_bar.png"
        try:
            ms.make_splash(png, version="1.2.3")
            tcl.eval("set _image_data [binary decode base64 {%s}]" % base64.b64encode(png.read_bytes()).decode())
        finally:
            png.unlink(missing_ok=True)
        script = templates.build_script(text_options={
            "pad_x": ms.TEXT_POS[0], "pad_y": ms.TEXT_POS[1], "color": ms.TEXT_COLOR, "font": "TkDefaultFont",
            "font_size": ms.TEXT_SIZE, "default_text": ms.TEXT_DEFAULT}, always_on_top=True)
        # the same minification as PyInstaller: stripped lines, no comment lines, single spaces
        import re
        script = re.sub(" +", " ", "\n".join(x.strip() for x in script.splitlines() if x.strip() and not x.strip().startswith("#")))
        tcl.eval(script)
        tcl.eval("set status_text {%s}" % splash.message("Loading the calculation libraries\u2026", 0.65))
        assert tcl.eval(".root.canvas itemcget vartext -text") == "Loading the calculation libraries\u2026"
        widths = []
        for _ in range(4):
            t = time.monotonic()
            while time.monotonic() - t < 0.25:
                tcl.eval("update")
            x = [float(v) for v in tcl.eval(".root.canvas coords sp_fill").split()]
            widths.append(x[2] - x[0])
        assert widths == sorted(widths) and widths[-1] > widths[0] > 0          # it moves, forwards
        assert widths[-1] <= 0.65 * (ms.BAR["x1"] - ms.BAR["x0"]) + 1          # never past the step
        assert tcl.eval(".root.canvas itemcget sp_pct -text").endswith("%")
        tcl.eval("set status_text {Plain text}")                                 # text without percentage still works
        assert tcl.eval(".root.canvas itemcget vartext -text") == "Plain text"
    finally:
        templates.build_script = original
        tcl.eval("catch {unset env(_PYI_SPLASH_IPC)}; catch {close $server_socket}; destroy .")


def test_message():
    assert splash.message("Loading", 0.654) == "65|Loading"
    assert splash.message("Done", 2) == "100|Done"
