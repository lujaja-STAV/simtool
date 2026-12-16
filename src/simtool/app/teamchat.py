"""Team chat (REQ-GEN-087): bugs, improvements and new functionality written from simtool, one text file per message
in a shared folder (e.g. on a network drive).

Every message is a plain UTF-8 file ``YYYY-MM-DD_HHMMSS_TYPE_user_xxxx.txt`` written under a temporary name and then
renamed, so readers never see half a message. Files are never changed or deleted. When the folder cannot be reached
(out of the network, drive not mapped), messages wait in the user folder (``chat/outbox``) and are written, in order
and with their original time, as soon as it is back; the last messages read are kept (``chat/cache.json``) so the
panel still shows them. A look at the folder never blocks the application: it gives up after ``TIMEOUT_S`` seconds.

Settings are kept on this computer (``branding/chat.json`` of the user folder); a ``chat.json`` in the company brand
folder next to the executable (or installed with the package) gives the default folder to everyone (REQ-GEN-088).
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import getpass
import json
import os
import re
import secrets
import threading
from pathlib import Path

from .. import __version__
from . import branding

TYPES = {"bug": "BUG", "improvement": "IMPROVEMENT", "new": "NEW"}
LABELS = {"bug": "Bug", "improvement": "Improvement", "new": "New functionality"}
_FROM_LABEL = {v.lower(): k for k, v in LABELS.items()} | {v.lower(): k for k, v in TYPES.items()}
INTERVALS = (10, 15, 30, 60, 300)
DEFAULTS = {"enabled": True, "folder": "", "interval_s": 15, "notify": True, "attach": True}
MAX_TEXT = 4000
MAX_SHOWN = 1000
TIMEOUT_S = 4.0
NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{6})_([A-Z]+)_([^_]+)_([0-9a-z]{4})\.txt$")

_LOCK = threading.RLock()
_POOL = cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix="teamchat")
_BUSY = {"n": 0}                       # looks at the folder still running (a hung network drive keeps one)
_PARSED: dict[str, dict] = {}          # file name → message (files never change, so read once)


# ------------------------------------------------------------------ settings
def _user_file() -> Path:
    return branding.settings_dir() / "chat.json"


def _read_json(f: Path) -> dict:
    try:
        v = json.loads(f.read_text(encoding="utf-8-sig")) if f.is_file() else {}
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def company_folder() -> tuple[str, str]:
    """(folder, where it comes from) given by a company brand folder, or ("", "")."""
    dirs = [d for d in branding.candidate_dirs() if d != branding.settings_dir()] + [branding.company_dir()]
    for d in dirs:
        folder = str(_read_json(d / "chat.json").get("folder") or "").strip()
        if folder:
            return folder, str(d)
    return "", ""


def settings() -> dict:
    """The chat settings of this computer, with the folder in use and where it comes from."""
    own = _read_json(_user_file())
    s = {**DEFAULTS, **{k: own[k] for k in DEFAULTS if k in own}}
    s["interval_s"] = int(s["interval_s"]) if int(s.get("interval_s") or 0) in INTERVALS else DEFAULTS["interval_s"]
    company, source = company_folder()
    s["company_folder"], s["company_source"] = company, source
    s["own_folder"] = str(s["folder"] or "").strip()
    s["folder"] = s["own_folder"] or company
    s["folder_from"] = "settings" if s["own_folder"] else ("company" if company else "")
    s["user"] = windows_user()
    s["name"] = display_name()
    return s


def save_settings(values: dict) -> dict:
    own = _read_json(_user_file())
    for k in DEFAULTS:
        if k in values:
            own[k] = values[k]
    own["folder"] = str(own.get("folder") or "").strip()
    own["enabled"], own["notify"], own["attach"] = (bool(own.get(k, DEFAULTS[k])) for k in ("enabled", "notify", "attach"))
    if int(own.get("interval_s") or 0) not in INTERVALS:
        own["interval_s"] = DEFAULTS["interval_s"]
    f = _user_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(own, indent=2, ensure_ascii=False), encoding="utf-8")
    return settings()


def windows_user() -> str:
    try:
        return getpass.getuser() or "user"
    except Exception:                                   # noqa: BLE001 - no user name on this system
        return "user"


def display_name() -> str:
    return branding.user_name() or windows_user()


def _safe_user(u: str) -> str:
    u = re.sub(r"[^A-Za-z0-9.-]+", "-", u).strip("-.").lower()
    return (u or "user")[:30]


# ------------------------------------------------------------------ local state (outbox, cache, last seen)
def _local() -> Path:
    return branding.user_dir() / "chat"


def _outbox() -> Path:
    return _local() / "outbox"


def _state() -> dict:
    return _read_json(_local() / "state.json")


def _save_state(st: dict) -> None:
    d = _local()
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")


def _cache_write(msgs: list[dict], folder: str) -> None:
    d = _local()
    d.mkdir(parents=True, exist_ok=True)
    (d / "cache.json").write_text(json.dumps({"folder": folder, "messages": msgs[-MAX_SHOWN:]}, ensure_ascii=False),
                                  encoding="utf-8")


def _cache_read(folder: str) -> list[dict]:
    c = _read_json(_local() / "cache.json")
    return c.get("messages") or [] if c.get("folder") == folder else []


# ------------------------------------------------------------------ files
def _one_line(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:200]


def file_name(kind: str, when: dt.datetime, user: str, rand: str | None = None) -> str:
    return f"{when:%Y-%m-%d_%H%M%S}_{TYPES[kind]}_{_safe_user(user)}_{rand or secrets.token_hex(2)}.txt"


def compose(kind: str, text: str, name: str, user: str, when: dt.datetime, version: str,
            project: str = "", page: str = "") -> str:
    lines = [f"Type:    {LABELS[kind]}", f"From:    {_one_line(name)} ({_one_line(user)})",
             f"Date:    {when:%Y-%m-%d %H:%M:%S}", f"Version: simtool {_one_line(version)}"]
    if project:
        lines.append(f"Project: {_one_line(project)}")
    if page:
        lines.append(f"Page:    {_one_line(page)}")
    body = str(text).replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    return "\n".join(lines) + "\n\n" + body + "\n"


def parse(name: str, content: str) -> dict | None:
    """A message from its file name and text, or None when the file is not a chat message."""
    m = NAME_RE.match(name)
    if not m:
        return None
    head, _, body = content.replace("\r\n", "\n").partition("\n\n")
    fields = {}
    for line in head.split("\n"):
        k, sep, v = line.partition(":")
        if sep:
            fields[k.strip().lower()] = v.strip()
    kind = _FROM_LABEL.get(fields.get("type", "").lower()) or _FROM_LABEL.get(m.group(3).lower())
    if kind is None:
        return None
    who = fields.get("from", "")
    wm = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", who)
    author, user = (wm.group(1), wm.group(2)) if wm else (who, m.group(4))
    date = fields.get("date") or f"{m.group(1)} {m.group(2)[:2]}:{m.group(2)[2:4]}:{m.group(2)[4:]}"
    return {"id": name, "type": kind, "author": author or user or m.group(4), "user": user or m.group(4),
            "date": date, "version": fields.get("version", "").removeprefix("simtool ").strip(),
            "project": fields.get("project", ""), "page": fields.get("page", ""), "text": body.strip("\n")}


def _write_atomic(folder: Path, name: str, content: str) -> None:
    tmp = folder / f".{name}.{secrets.token_hex(3)}.tmp"
    tmp.write_text(content, encoding="utf-8")
    try:
        if not (folder / name).exists():                 # already written by an earlier try: keep that one
            os.replace(tmp, folder / name)
    finally:
        if tmp.exists():
            tmp.unlink()


def _scan(folder: str) -> list[dict]:
    """Reads the messages of the folder (newest MAX_SHOWN); raises OSError when it cannot be reached."""
    p = Path(folder)
    if not p.is_dir():
        raise FileNotFoundError(f"The folder {folder} does not exist or cannot be reached")
    names = sorted(n for n in os.listdir(p) if NAME_RE.match(n))[-MAX_SHOWN:]
    out = []
    for n in names:
        msg = _PARSED.get(n)
        if msg is None:
            try:
                msg = parse(n, (p / n).read_text(encoding="utf-8-sig", errors="replace"))
            except OSError:
                continue                                  # a file that cannot be read is skipped
            if msg is None:
                continue
            _PARSED[n] = msg
        out.append(msg)
    return out


def _flush(folder: str) -> int:
    """Writes the waiting messages to the folder, oldest first; returns how many are still waiting."""
    ob = _outbox()
    if not ob.is_dir():
        return 0
    target = Path(folder)
    left = 0
    for f in sorted(ob.glob("*.txt")):
        try:
            _write_atomic(target, f.name, f.read_text(encoding="utf-8"))
            f.unlink()
        except OSError:
            left += 1
    return left


def _pending() -> list[dict]:
    ob = _outbox()
    out = []
    for f in sorted(ob.glob("*.txt")) if ob.is_dir() else []:
        try:
            m = parse(f.name, f.read_text(encoding="utf-8"))
        except OSError:
            m = None
        if m:
            out.append({**m, "pending": True})
    return out


def _timed(fn, *a):
    """Runs a look at the folder with a time limit: a hung network drive never blocks the application."""
    if _BUSY["n"] >= 2:
        raise TimeoutError("The folder does not answer")
    _BUSY["n"] += 1
    fut = _POOL.submit(fn, *a)
    fut.add_done_callback(lambda _f: _BUSY.__setitem__("n", _BUSY["n"] - 1))
    try:
        return fut.result(timeout=TIMEOUT_S)
    except cf.TimeoutError:
        raise TimeoutError("The folder does not answer") from None


# ------------------------------------------------------------------ public functions (routes)
def _unread(msgs: list[dict], seen: str, me: str) -> int:
    return sum(1 for m in msgs if m["id"] > seen and m["user"] != me and not m.get("pending"))


def poll() -> dict:
    """The messages to show: those of the folder (or the last ones read when it cannot be reached) and those waiting."""
    with _LOCK:
        s = settings()
        base = {"enabled": s["enabled"], "folder": s["folder"], "folder_from": s["folder_from"], "me": s["user"],
                "name": s["name"], "interval_s": s["interval_s"], "notify": s["notify"], "attach": s["attach"]}
        if not s["enabled"]:
            return {**base, "state": "off", "messages": [], "pending": 0, "unread": 0}
        if not s["folder"]:
            return {**base, "state": "unset", "messages": _pending(), "pending": len(_pending()), "unread": 0}
        error, reachable = "", True
        try:
            _timed(_flush, s["folder"])
            msgs = _timed(_scan, s["folder"])
            _cache_write(msgs, s["folder"])
        except (OSError, TimeoutError) as exc:
            reachable, error = False, str(exc) or "The folder cannot be reached"
            msgs = _cache_read(s["folder"])
        pend = _pending()
        st = _state()
        if "seen" not in st or st.get("folder") != s["folder"]:
            if not reachable:                             # first look: wait until the folder answers
                return {**base, "state": "offline", "error": error, "messages": msgs + pend, "pending": len(pend),
                        "unread": 0, "seen": ""}
            st = {"seen": msgs[-1]["id"] if msgs else "", "folder": s["folder"]}   # nothing unread at first
            _save_state(st)
        return {**base, "state": "online" if reachable else "offline", "error": error, "messages": msgs + pend,
                "pending": len(pend), "unread": _unread(msgs, st["seen"], s["user"]), "seen": st["seen"]}


def mark_seen(last: str) -> dict:
    with _LOCK:
        st = _state()
        if str(last or "") > str(st.get("seen") or ""):
            st["seen"] = str(last)
            st.setdefault("folder", settings()["folder"])
            _save_state(st)
        return {"seen": st.get("seen", "")}


def send(kind: str, text: str, project: str = "", page: str = "", version: str = "") -> dict:
    """Writes one message to the folder, or keeps it waiting on this computer when the folder cannot be reached."""
    kind = str(kind or "").lower()
    if kind not in TYPES:
        raise ValueError("Choose the type of the message: Bug, Improvement or New functionality")
    text = str(text or "").strip()
    if not text:
        raise ValueError("The message is empty")
    if len(text) > MAX_TEXT:
        raise ValueError(f"The message is too long ({len(text)} characters, at most {MAX_TEXT})")
    with _LOCK:
        s = settings()
        if not s["enabled"]:
            raise ValueError("The team chat is off (Settings → Team chat)")
        now = dt.datetime.now()
        name = file_name(kind, now, s["user"])
        content = compose(kind, text, s["name"], s["user"], now, version or __version__, project, page)
        ob = _outbox()
        ob.mkdir(parents=True, exist_ok=True)
        (ob / name).write_text(content, encoding="utf-8")         # kept first: never lost if the folder fails
        sent = False
        if s["folder"]:
            try:
                sent = _timed(_flush, s["folder"]) == 0 and not (ob / name).exists()
            except (OSError, TimeoutError):
                sent = False
        if sent:
            mark_seen(name)
        return {"sent": sent, "message": {**parse(name, content), "pending": not sent}}


def test(folder: str) -> dict:
    """Checks a folder at once: it exists, a file can be written and removed; counts the messages of each type."""
    folder = str(folder or "").strip()
    if not folder:
        return {"ok": False, "error": "Give the folder of the team chat"}

    def check():
        p = Path(folder)
        if not p.is_dir():
            return {"ok": False, "error": "The folder does not exist or cannot be reached"}
        probe = p / f".simtool-test-{secrets.token_hex(3)}.tmp"
        try:
            probe.write_text("simtool", encoding="utf-8")
            probe.unlink()
        except OSError:
            return {"ok": False, "error": "The folder can be read but not written (no permission)"}
        names = [n for n in os.listdir(p) if NAME_RE.match(n)]
        counts = {k: 0 for k in TYPES}
        for n in names:
            kind = _FROM_LABEL.get(NAME_RE.match(n).group(3).lower())
            if kind:
                counts[kind] += 1
        last = max(names) if names else ""
        return {"ok": True, "messages": len(names), "counts": counts,
                "last": f"{last[:10]} {last[11:13]}:{last[13:15]}" if last else ""}
    try:
        return _timed(check)
    except (OSError, TimeoutError) as exc:
        return {"ok": False, "error": str(exc) or "The folder cannot be reached"}


def preview(kind: str = "bug", text: str = "", project: str = "", page: str = "", version: str = "") -> dict:
    """File name and text a message would give (Settings preview)."""
    s = settings()
    now = dt.datetime.now().replace(microsecond=0)
    kind = kind if kind in TYPES else "bug"
    return {"name": file_name(kind, now, s["user"], "7f3a"),
            "text": compose(kind, text or "Text of the message.", s["name"], s["user"], now, version or __version__,
                            project, page)}
