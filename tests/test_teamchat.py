"""Team chat (REQ-GEN-087) and the brand folder carried by the local build (REQ-GEN-088)."""
import datetime as dt
import json
import os
import re
from pathlib import Path

import pytest

from simtool.app import teamchat as tc

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setenv("SIMTOOL_COMPANY_BRANDING", str(tmp_path / "company"))
    monkeypatch.setenv("SIMTOOL_BRANDING", str(tmp_path / "next_to_exe"))
    tc._PARSED.clear()
    folder = tmp_path / "shared"
    folder.mkdir()
    return folder


def _put(folder, kind, user, author, text, when):
    name = tc.file_name(kind, when, user)
    (folder / name).write_text(tc.compose(kind, text, author, user, when, "0.1.0", "Example", "Vehicle → Layout"),
                               encoding="utf-8")
    return name


def test_file_name_sorts_in_time_and_carries_type_and_user():
    a = tc.file_name("bug", dt.datetime(2026, 12, 16, 9, 5, 7), "J.Doe ñ")
    b = tc.file_name("new", dt.datetime(2026, 12, 16, 10, 0, 0), "x")
    assert re.fullmatch(r"2026-12-16_090507_BUG_j.doe_[0-9a-f]{4}\.txt", a)
    assert a < b and tc.NAME_RE.match(a) and "_NEW_" in b
    # two messages in the same second never share a name
    names = {tc.file_name("bug", dt.datetime(2026, 1, 1), "u") for _ in range(50)}
    assert len(names) > 40


def test_compose_and_parse_round_trip():
    when = dt.datetime(2026, 12, 16, 11, 5, 14)
    text = tc.compose("improvement", "Line one\r\nline two\n", "Ann Smith", "asmith", when, "0.1.0", "Tram", "Page")
    assert text.splitlines()[:6] == ["Type:    Improvement", "From:    Ann Smith (asmith)", "Date:    2026-12-16 11:05:14",
                                     "Version: simtool 0.1.0", "Project: Tram", "Page:    Page"]
    m = tc.parse(tc.file_name("improvement", when, "asmith"), text)
    assert m["type"] == "improvement" and m["author"] == "Ann Smith" and m["user"] == "asmith"
    assert m["text"] == "Line one\nline two" and m["project"] == "Tram" and m["version"] == "0.1.0"
    assert tc.parse("notes.txt", text) is None                       # other files of the folder are ignored


def test_send_writes_one_file_and_poll_reads_it(chat):
    tc.save_settings({"folder": str(chat)})
    first = tc.poll()
    assert first["state"] == "online" and first["messages"] == [] and first["unread"] == 0
    r = tc.send("bug", "It hangs", "Example", "Performance → Simulations › Simulation cases")
    assert r["sent"] and not r["message"]["pending"]
    files = list(chat.iterdir())
    assert [f.name for f in files] == [r["message"]["id"]]          # no temporary file left behind
    body = files[0].read_text(encoding="utf-8")
    assert body.startswith("Type:    Bug\n") and body.endswith("\n\nIt hangs\n")
    p = tc.poll()
    assert [m["text"] for m in p["messages"]] == ["It hangs"] and p["unread"] == 0   # own messages are never unread


def test_type_is_required_and_text_limited(chat):
    tc.save_settings({"folder": str(chat)})
    with pytest.raises(ValueError, match="type"):
        tc.send("", "text")
    with pytest.raises(ValueError, match="empty"):
        tc.send("bug", "   ")
    with pytest.raises(ValueError, match="too long"):
        tc.send("new", "x" * (tc.MAX_TEXT + 1))


def test_unread_counts_messages_of_others_after_the_last_seen(chat):
    tc.save_settings({"folder": str(chat)})
    _put(chat, "bug", "other", "Other", "old", dt.datetime(2026, 1, 1, 8))
    assert tc.poll()["unread"] == 0                                    # nothing is unread the first time
    n2 = _put(chat, "new", "other", "Other", "new one", dt.datetime(2026, 1, 1, 9))
    _put(chat, "improvement", tc.windows_user(), "Me", "mine", dt.datetime(2026, 1, 1, 10))
    assert tc.poll()["unread"] == 1
    tc.mark_seen(n2)
    assert tc.poll()["unread"] == 0


def test_unreachable_folder_keeps_messages_waiting_and_sends_them_later(chat, tmp_path):
    tc.save_settings({"folder": str(chat)})
    _put(chat, "bug", "other", "Other", "seen before", dt.datetime(2026, 1, 1, 8))
    tc.poll()
    hidden = tmp_path / "hidden"
    chat.rename(hidden)                                               # the shared drive goes away
    r = tc.send("improvement", "Written offline")
    assert not r["sent"] and r["message"]["pending"]
    p = tc.poll()
    assert p["state"] == "offline" and p["pending"] == 1 and p["error"]
    assert [m["text"] for m in p["messages"]] == ["seen before", "Written offline"]   # last read + waiting
    hidden.rename(chat)                                               # back in the network
    p = tc.poll()
    assert p["state"] == "online" and p["pending"] == 0
    assert sorted(m["text"] for m in p["messages"]) == ["Written offline", "seen before"]
    assert r["message"]["id"] in os.listdir(chat)                     # written with its original name and time


def test_a_folder_that_hangs_does_not_block(chat, monkeypatch):
    import time
    tc.save_settings({"folder": str(chat)})
    monkeypatch.setattr(tc, "TIMEOUT_S", 0.2)
    monkeypatch.setattr(tc, "_scan", lambda folder: time.sleep(1.5) or [])
    t0 = time.monotonic()
    p = tc.poll()
    assert time.monotonic() - t0 < 1.0 and p["state"] == "offline"


def test_settings_company_default_and_own_folder(chat, tmp_path):
    assert tc.poll()["state"] == "unset"
    exe = tmp_path / "next_to_exe"
    exe.mkdir()
    (exe / "chat.json").write_text(json.dumps({"folder": str(chat)}), encoding="utf-8")
    s = tc.settings()
    assert s["folder"] == str(chat) and s["folder_from"] == "company" and s["own_folder"] == ""
    s = tc.save_settings({"folder": str(tmp_path), "interval_s": 7, "notify": False})
    assert s["folder"] == str(tmp_path) and s["folder_from"] == "settings"
    assert s["interval_s"] == tc.DEFAULTS["interval_s"] and s["notify"] is False   # only the offered intervals
    assert tc.save_settings({"enabled": False})["enabled"] is False
    assert tc.poll()["state"] == "off"
    with pytest.raises(ValueError, match="off"):
        tc.send("bug", "x")


def test_test_folder(chat, tmp_path):
    _put(chat, "bug", "u", "U", "a", dt.datetime(2026, 1, 1, 8))
    _put(chat, "new", "u", "U", "b", dt.datetime(2026, 1, 2, 8))
    (chat / "readme.txt").write_text("not a message", encoding="utf-8")
    t = tc.test(str(chat))
    assert t["ok"] and t["messages"] == 2 and t["counts"] == {"bug": 1, "improvement": 0, "new": 1}
    assert t["last"] == "2026-01-02 08:00" and len(os.listdir(chat)) == 3     # the probe file is removed
    assert not tc.test(str(tmp_path / "missing"))["ok"]
    assert not tc.test("")["ok"]


def test_routes_answer_outside_the_calculation_lock():
    from simtool.app import server
    for r in ("/api/chat/poll", "/api/chat/send", "/api/chat/seen", "/api/chat/settings", "/api/chat/test", "/api/chat/preview"):
        assert r in server.CHAT_ROUTES and r not in server.JSON_ROUTES


def test_page_parts_are_wired():
    static = ROOT / "src" / "simtool" / "app" / "static"
    assert '<script src="js/chat.js"></script>' in (static / "index.html").read_text(encoding="utf-8")
    core = (static / "js" / "core.js").read_text(encoding="utf-8")
    assert "chatButton()" in core and "chatStatusbar()" in core and '["settings.chat", "Team chat"]' in core
    assert '"settings.chat"' in (static / "js" / "guides.js").read_text(encoding="utf-8")


def test_local_build_carries_the_brand_folder():
    bat = (ROOT / "packaging" / "build_windows.bat").read_text(encoding="utf-8")
    copy, installer = bat.index('xcopy "branding" "dist\\simtool\\branding\\"'), bat.index("[6/7] Installer")
    assert bat.index("pyinstaller") < copy < installer                # after PyInstaller cleans dist, before the setup
    assert "/branding/" in (ROOT / ".gitignore").read_text(encoding="utf-8")   # never in the repository


def test_local_build_keeps_a_version_folder_and_zip():
    """REQ-GEN-090: after the setup, the build makes dist\\simtool-<version>\\ (source of the commit, program, setup,
    VERSION.txt) and its .zip, and copies them to the version-control folder without overwriting a version."""
    bat = (ROOT / "packaging" / "build_windows.bat").read_text(encoding="utf-8")
    assert bat.index("[6/7] Installer") < bat.index(":version") < bat.index("[7/7] Version folder")
    assert "goto :version" in bat and "exit /b 0\r\n)\r\n\"%ISCC%\"" not in bat   # no Inno Setup: still packed
    assert 'git archive --format=zip' in bat and '"%TAR%" -a -c -f "%REL%.zip" "%REL%"' in bat
    assert 'set "DEST=%SIMTOOL_RELEASE_DIR%"' in bat and 'set /p DEST=<"release_folder.txt"' in bat
    assert bat.index('goto :version_exists') < bat.index('xcopy "%RELDIR%" "%DEST%\\%REL%\\"')   # never overwritten
    assert "/release_folder.txt" in (ROOT / ".gitignore").read_text(encoding="utf-8")   # the server path stays local
