"""Launcher: if the own window cannot start, the application opens in the browser instead of failing."""
import sys
import types

from simtool import __main__ as launcher


def test_falls_back_to_browser_when_window_fails(monkeypatch):
    fake = types.ModuleType("webview")
    fake.settings = {}
    fake.create_window = lambda *a, **k: None

    def boom():
        raise RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize")
    fake.start = boom
    monkeypatch.setitem(sys.modules, "webview", fake)
    opened = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda u: opened.append(u))

    def stop(_):
        raise KeyboardInterrupt
    monkeypatch.setattr(launcher.time, "sleep", stop)
    launcher._app(False, 0)
    assert opened and opened[0].startswith("http://")
