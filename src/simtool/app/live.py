"""Project shared by the application page and the Claude bridge (REQ-AST-001, REQ-AST-006, REQ-AST-007).

The page keeps the project it shows here after every change; the bridge reads it and writes Claude's changes
back, stating the revision they were based on. The page polls for changes made by Claude and applies them.

At start-up the application writes a small discovery file in the user folder with the address of the local server
and a secret token; only a program that can read that file (the bridge, run by the same user) can change the
project through the bridge routes (REQ-AST-009).

Several instances (REQ-AST-017…021): each running simtool has an instance name («default» when none is given). The
default instance keeps its discovery file at ``claude_bridge.json``; a named one writes
``instances/<name>.json``. A headless instance (REQ-AST-018) holds the project here without any page, and saves
Claude's changes to its file itself.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from .. import __version__
from .branding import user_dir

DISCOVERY_NAME = "claude_bridge.json"
DEFAULT = "default"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
INSTANCE = DEFAULT


def check_name(name: str | None) -> str:
    """A valid instance name (letters, digits, «.», «_», «-», up to 40 characters); empty means the default."""
    n = (name or "").strip() or DEFAULT
    if not _NAME.match(n):
        raise ValueError(f"Instance name {name!r} not valid: use letters, digits, «.», «_» or «-» (up to 40)")
    return n


def set_instance(name: str | None) -> str:
    global INSTANCE
    INSTANCE = check_name(name)
    return INSTANCE


class Conflict(ValueError):
    """The project changed since the revision a change from Claude was based on."""


class LiveProject:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.rev = 0
        self.project: dict | None = None
        self.source = ""           # "ui" or "claude": who made the last change
        self.summary = ""          # description of the last change from Claude
        self.changed_at = 0.0
        self.bridge_seen = 0.0     # time of the last call from the bridge
        self.token = secrets.token_urlsafe(32)
        self.path: str | None = None   # project file of a headless instance (REQ-AST-018)
        self.name = ""
        self.headless = False
        self.saved_rev = 0         # revision last written to the project file by the server
        self.page_seen = 0.0       # time of the last poll from a page (someone is watching, REQ-AST-020)
        self.stop = threading.Event()

    @staticmethod
    def _copy(obj):
        return json.loads(json.dumps(obj))

    def push_ui(self, project: dict) -> int:
        """The page shows this project now (edit, open, undo): the user always wins (REQ-AST-007)."""
        with self._lock:
            self.project = self._copy(project)
            self.rev += 1
            self.source, self.summary, self.changed_at = "ui", "", time.time()
            return self.rev

    def poll(self, since: int) -> dict:
        """What changed since the revision the page knows; Claude's changes come with the project."""
        with self._lock:
            self.page_seen = time.time()
            out = {"rev": self.rev, "source": self.source, "bridge_seen_s": self._seen()}
            if self.rev > since and self.source == "claude":
                out.update(project=self._copy(self.project), summary=self.summary, changed_at=self.changed_at)
            return out

    def get(self) -> tuple[int, dict]:
        with self._lock:
            self.bridge_seen = time.time()
            if self.project is None:
                raise Conflict("No project is open in simtool yet.")
            return self.rev, self._copy(self.project)

    def set_from_claude(self, project: dict, base_rev: int, summary: str) -> int:
        with self._lock:
            self.bridge_seen = time.time()
            if base_rev != self.rev:
                raise Conflict(f"The project changed in simtool since revision {base_rev} (now {self.rev}). "
                               "Read it again and repeat the change on the current project.")
            self.project = self._copy(project)
            self.rev += 1
            self.source, self.summary, self.changed_at = "claude", summary, time.time()
            return self.rev

    def get_quiet(self) -> tuple[int, dict | None]:
        """The project and its revision, without counting as a call from the bridge."""
        with self._lock:
            return self.rev, self._copy(self.project) if self.project is not None else None

    def state(self) -> dict:
        """Everything a page needs to show the live project of this instance (REQ-AST-020)."""
        with self._lock:
            return {"rev": self.rev, "project": self._copy(self.project) if self.project is not None else None,
                    "path": self.path, "name": self.name, "headless": self.headless, "instance": INSTANCE,
                    "saved_rev": self.saved_rev}

    def page_active(self, within_s: float = 10.0) -> bool:
        return bool(self.page_seen) and time.time() - self.page_seen < within_s

    def _seen(self) -> float | None:
        return round(time.time() - self.bridge_seen, 1) if self.bridge_seen else None


LIVE = LiveProject()


def discovery_path(instance: str | None = None) -> Path:
    n = check_name(instance if instance is not None else INSTANCE)
    return user_dir() / DISCOVERY_NAME if n == DEFAULT else user_dir() / "instances" / f"{n}.json"


def _alive(pid) -> bool:
    """Whether a process with this id is running (Windows and POSIX)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32                       # type: ignore[attr-defined]
        h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259            # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def publish(url: str, project_file: str | None = None, headless: bool = False) -> Path:
    """Write the address and token of this application for the bridge (atomic, readable by the user only). A named
    instance that is already running elsewhere is refused (REQ-AST-017)."""
    p = discovery_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if INSTANCE != DEFAULT and p.is_file():
        try:
            other = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            other = {}
        if other.get("pid") not in (None, os.getpid()) and _alive(other.get("pid")):
            raise OSError(f"An instance called «{INSTANCE}» is already running (process {other.get('pid')}); "
                          "choose another name or stop it first")
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"instance": INSTANCE, "url": url, "token": LIVE.token, "version": __version__,
                               "pid": os.getpid(), "started": time.time(), "project_file": project_file,
                               "headless": headless}), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)
    return p


def update_project_file(path: str | None) -> None:
    """Keep the project file of the discovery file up to date (shown by ``simtool instances``)."""
    p = discovery_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("pid") != os.getpid():
            return
        d["project_file"] = path
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except (OSError, ValueError):
        pass


def withdraw() -> None:
    """Remove the discovery file when this application closes (only if it is still ours): only its own file."""
    p = discovery_path()
    try:
        if json.loads(p.read_text(encoding="utf-8")).get("pid") == os.getpid():
            p.unlink()
    except (OSError, ValueError):
        pass


def read_discovery(instance: str | None = None) -> dict | None:
    try:
        d = json.loads(discovery_path(instance).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("url") and d.get("token") else None


def instances() -> list[dict]:
    """Running instances (REQ-AST-021): name, project file, address, version, process; files left by instances
    that are no longer running are ignored (and removed)."""
    files = [user_dir() / DISCOVERY_NAME] + sorted((user_dir() / "instances").glob("*.json"))
    out = []
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not d.get("url"):
            continue
        if not _alive(d.get("pid")):
            try:
                f.unlink()
            except OSError:
                pass
            continue
        out.append({"instance": d.get("instance") or DEFAULT, "project_file": d.get("project_file"),
                    "url": d.get("url"), "version": d.get("version"), "pid": d.get("pid"),
                    "headless": bool(d.get("headless")), "started": d.get("started")})
    return out
