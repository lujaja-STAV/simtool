"""«Connect to Claude»: register the simtool bridge in the Claude applications (REQ-AST-010…013).

Two targets, each with its own configuration file:

- **Claude Desktop**: ``claude_desktop_config.json`` in the Claude folder of the user (on Windows
  ``%APPDATA%\\Claude``, or the folder of the Microsoft Store package).
- **Claude Code** (VS Code extension and command line): ``.claude.json`` in the home folder, user scope.

Only the ``simtool`` entry of ``mcpServers`` is written or removed; everything else in the file is kept, a backup
copy is saved next to it first, and a file that is not valid JSON is never touched.
``SIMTOOL_CLAUDE_DESKTOP_CONFIG`` and ``SIMTOOL_CLAUDE_CODE_CONFIG`` point to other files (tests).
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ENTRY = "simtool"
TARGETS = {"desktop": "Claude Desktop", "code": "Claude Code (VS Code or command line)"}
INSTALL_HINT = "py -m pip install mcp" if os.name == "nt" else "python -m pip install mcp"
_UPDATED_AT_START: list[str] = []


# ------------------------------------------------------------------ what to run
def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bridge_ready() -> bool:
    """The bridge can run: inside the executable, or with the optional ``mcp`` package installed."""
    return frozen() or importlib.util.find_spec("mcp") is not None


def bridge_command() -> dict:
    """How a Claude application starts the bridge of THIS simtool (executable or source code)."""
    if frozen():
        exe = Path(sys.executable).with_name("simtool-mcp.exe" if os.name == "nt" else "simtool-mcp")
        return {"command": str(exe), "args": []}
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").is_file():
        py = py.with_name("python.exe")
    src = Path(__file__).resolve().parents[2]          # folder that holds the simtool package
    return {"command": str(py), "args": ["-m", "simtool.mcp"], "env": {"PYTHONPATH": str(src)}}


def _entry(target: str) -> dict:
    e = bridge_command()
    return {"type": "stdio", **e} if target == "code" else e


# ------------------------------------------------------------------ where the Claude applications keep it
def _home() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) if os.name == "nt" else Path.home()


def config_path(target: str) -> tuple[Path, bool]:
    """(configuration file, whether the application looks installed)."""
    if target == "desktop":
        env = os.environ.get("SIMTOOL_CLAUDE_DESKTOP_CONFIG")
        if env:
            p = Path(env)
            return p, p.parent.is_dir()
        dirs = []
        if os.name == "nt":
            if os.environ.get("APPDATA"):
                dirs.append(Path(os.environ["APPDATA"]) / "Claude")
            if os.environ.get("LOCALAPPDATA"):     # Microsoft Store package: its own copy of AppData
                dirs += sorted((Path(os.environ["LOCALAPPDATA"]) / "Packages").glob("*Claude*/LocalCache/Roaming/Claude"))
        elif sys.platform == "darwin":
            dirs.append(Path.home() / "Library" / "Application Support" / "Claude")
        else:
            dirs.append(Path.home() / ".config" / "Claude")
        found = [d for d in dirs if d.is_dir()]
        d = found[-1] if found else (dirs[0] if dirs else Path.home() / "Claude")
        return d / "claude_desktop_config.json", bool(found)
    if target == "code":
        env = os.environ.get("SIMTOOL_CLAUDE_CODE_CONFIG")
        if env:
            p = Path(env)
            return p, p.is_file() or p.parent.is_dir()
        home = _home()
        p = home / ".claude.json"
        ext = any((home / ".vscode" / "extensions").glob("anthropic.claude-code-*"))
        return p, p.is_file() or (home / ".claude").is_dir() or ext
    raise ValueError(f"Unknown Claude application {target}")


def _read(p: Path) -> dict:
    if not p.is_file():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8") or "{}")
    except ValueError:
        raise ValueError(f"{p} is not valid JSON: it was not changed. Fix or remove it and try again.") from None
    if not isinstance(d, dict):
        raise ValueError(f"{p} does not hold a JSON object: it was not changed.")
    return d


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_file():
        shutil.copy2(p, p.with_name(p.name + ".simtool-backup"))
    tmp = p.with_name(p.name + ".simtool-tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _claude_cli() -> str | None:
    """The Claude Code command, if installed: it edits its own file safely while Claude Code is running."""
    if os.environ.get("SIMTOOL_CLAUDE_CODE_CONFIG"):
        return None
    return shutil.which("claude")


def _cli(*args: str) -> bool:
    exe = _claude_cli()
    if not exe:
        return False
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


# ------------------------------------------------------------------ state and actions
def _state(target: str) -> dict:
    p, installed = config_path(target)
    out = {"id": target, "name": TARGETS[target], "file": str(p), "installed": installed}
    try:
        cur = (_read(p).get("mcpServers") or {}).get(ENTRY)
    except ValueError as exc:
        return {**out, "state": "unreadable", "error": str(exc)}
    if cur is None:
        out["state"] = "found" if installed else "not_found"
    else:
        want = _entry(target)
        same = all(cur.get(k) == v for k, v in want.items())
        out["state"] = "connected" if same else "outdated"
    return out


def status() -> dict:
    targets = [_state(t) for t in TARGETS]
    return {"targets": targets, "connected": any(t["state"] in ("connected", "outdated") for t in targets),
            "bridge_ready": bridge_ready(), "install_hint": None if bridge_ready() else INSTALL_HINT,
            "frozen": frozen(), "updated_at_start": list(_UPDATED_AT_START)}


def connect(targets: list[str]) -> dict:
    if not bridge_ready():
        raise ValueError(f"The Claude bridge needs the «mcp» package. Install it with «{INSTALL_HINT}» and "
                         "restart simtool.")
    changed = []
    for t in targets:
        p, _ = config_path(t)
        if t == "code":
            _cli("mcp", "remove", ENTRY, "--scope", "user")
            if _cli("mcp", "add-json", ENTRY, json.dumps(_entry(t)), "--scope", "user"):
                changed.append({"id": t, "name": TARGETS[t], "file": str(p)})
                continue
        d = _read(p)
        servers = d.get("mcpServers")
        if not isinstance(servers, dict):
            servers = d["mcpServers"] = {}
        servers[ENTRY] = _entry(t)
        _write(p, d)
        changed.append({"id": t, "name": TARGETS[t], "file": str(p)})
    return {**status(), "changed": changed}


def disconnect(targets: list[str] | None = None) -> dict:
    changed = []
    for t in targets or list(TARGETS):
        p, _ = config_path(t)
        if t == "code" and _cli("mcp", "remove", ENTRY, "--scope", "user"):
            changed.append({"id": t, "name": TARGETS[t], "file": str(p)})
            continue
        try:
            d = _read(p)
        except ValueError:
            continue
        servers = d.get("mcpServers")
        if isinstance(servers, dict) and ENTRY in servers:
            del servers[ENTRY]
            _write(p, d)
            changed.append({"id": t, "name": TARGETS[t], "file": str(p)})
    return {**status(), "changed": changed}


def refresh_on_start() -> list[str]:
    """Point existing entries to this simtool (e.g. a new version unzipped elsewhere) (REQ-AST-012)."""
    _UPDATED_AT_START.clear()
    if not bridge_ready():
        return []
    for t in TARGETS:
        try:
            if _state(t)["state"] == "outdated":
                connect([t])
                _UPDATED_AT_START.append(TARGETS[t])
        except (OSError, ValueError):
            pass
    return list(_UPDATED_AT_START)
