"""Claude bridge: an MCP server on stdin/stdout that lets Claude work on the project open in simtool (REQ-AST-002).

The Claude application (Claude Desktop, Claude Code) starts it with ``python -m simtool.mcp`` or
``simtool-mcp.exe``. It does not calculate anything: each tool call is forwarded to the running simtool through
its local server (``/api/bridge/<tool>``), using the address and token simtool writes in the user folder at start.
It needs the optional ``mcp`` package (``pip install -e .[claude]``); the executable includes it.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from typing import Any

from .. import __version__

INSTRUCTIONS = """\
simtool is the user's engineering application for the electrical modelling of railway vehicles (vehicle and power
architecture, performance and route simulation, auxiliary balance, harmonics and EMC, schematics, thermal
validation). These tools work on the project that is OPEN in simtool right now, the same one the user sees.

Rules:
- Every number about the vehicle, the simulations or the balances must come from these tools, which run simtool's
  own validated calculations. Never compute such results yourself or estimate them.
- Start with project_summary. Read before you change: use get_value on the part you need.
- set_values changes the open project in one step. Give a short, clear summary: the user sees it in simtool with
  an Undo button. Use the revision you last read; if it was refused because the project changed, read again.
- Keep the units and formats of the project file (e.g. "4 mH", masses in t when the key ends in _t).
- Before large or many changes, tell the user what you are going to change.
"""


class BridgeError(RuntimeError):
    pass


#: instance this bridge talks to (REQ-AST-019): ``--instance`` or ``SIMTOOL_INSTANCE``; the default one otherwise
INSTANCE = ""


def _discovery() -> dict:
    from ..app.live import DEFAULT, _alive, check_name, read_discovery
    name = check_name(INSTANCE)
    d = read_discovery(name)
    if not d or (d.get("pid") and not _alive(d.get("pid"))):
        if name != DEFAULT:
            raise BridgeError(f"The simtool instance «{name}» is not running. Start it (simtool app --headless "
                              f"--instance {name} --project <file>) or ask the user to, then try again.")
        raise BridgeError("simtool is not open. Ask the user to open simtool with the project, then try again.")
    return d


def call(tool: str, args: dict | None = None, timeout: float = 900) -> dict:
    """Forward one tool call to the running simtool."""
    d = _discovery()
    req = urllib.request.Request(d["url"].rstrip("/") + "/api/bridge/" + tool,
                                 data=json.dumps(args or {}).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "X-Simtool-Token": d["token"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            msg = json.loads(exc.read().decode("utf-8")).get("error") or str(exc)
        except ValueError:
            msg = str(exc)
        if exc.code == 403:
            msg = "simtool refused the bridge (it was restarted?). Ask the user to restart the Claude application."
        raise BridgeError(msg) from None
    except (urllib.error.URLError, OSError):
        who = f"The simtool instance «{INSTANCE}»" if INSTANCE and INSTANCE != "default" else "simtool"
        raise BridgeError(f"{who} is not open (or was closed). Ask the user to open simtool with the project, "
                          "then try again.") from None
    if d.get("version") and d["version"] != __version__:
        out["warning"] = (f"simtool {d['version']} is open but this bridge is version {__version__}. "
                          "Ask the user to reconnect Claude from simtool (Connect to Claude) and restart Claude.")
    return out


def build():
    """The MCP server with simtool's tools."""
    try:                                    # mcp 2.x
        from mcp.server.mcpserver import MCPServer as Server
    except ImportError:                     # mcp 1.x
        from mcp.server.fastmcp import FastMCP as Server

    srv = Server("simtool", instructions=INSTRUCTIONS)

    def _go(tool: str, **args) -> dict:
        try:
            return call(tool, {k: v for k, v in args.items() if v is not None})
        except BridgeError as exc:
            return {"error": str(exc)}

    @srv.tool()
    def project_summary() -> dict:
        """Overview of the project open in simtool: name, sections, vehicle (cars, axles, masses per load case,
        motors, errors), performance cases and tracks, auxiliary modes and load cases, and the current revision.
        Call it first."""
        return _go("project_summary")

    @srv.tool()
    def get_value(path: str = "") -> dict:
        """Read part of the project file (the same data as the YAML file). path uses dots, [index] for lists and
        ["key"] for keys with dots, e.g. 'vehicle.layout', 'performance.cases[2]', 'vehicle.axles["1.1.1"]'.
        An empty path returns the whole project (refused if too large: ask for a section)."""
        return _go("get_value", path=path)

    @srv.tool()
    def set_values(changes: list[dict[str, Any]], summary: str, base_revision: int) -> dict:
        """Change one or several values of the open project in one step. changes = [{"path": ..., "value": ...}]
        with the same paths as get_value (an index one past the end of a list appends). summary = one short line
        the user sees in simtool, e.g. "Mass AW0 of axle 1.1.1: 6.7 t → 7.0 t". base_revision = the revision you
        last read. The change is validated (the project must load and the vehicle must build) or nothing changes."""
        return _go("set_values", changes=changes, summary=summary, base_revision=base_revision)

    @srv.tool()
    def vehicle() -> dict:
        """Vehicle as simtool builds it: cars, bogies, axles, motors and their inverters, masses per load case
        (total, equivalent with rotating masses, on motored axles) and any error of the architecture."""
        return _go("vehicle")

    @srv.tool()
    def performance_run(case_ids: list[str] | None = None) -> dict:
        """Run the performance simulation cases with simtool (all, or the ids given) and return their results:
        running and total times, commercial speed, energies (traction, regenerated, line, per km), line power and
        current peaks, RMS effort, masses. Units are in the names (_s, _kmh, _kWh, _kW, _A, _kN, _t)."""
        return _go("performance_run", case_ids=case_ids)

    @srv.tool()
    def performance_case(case_id: str) -> dict:
        """Detail of one performance case: sections between stops (times, delays, speeds), arrivals against the
        timetable, and a summary of each time series."""
        return _go("performance_case", case_id=case_id)

    @srv.tool()
    def auxiliary_balance(mode: str | None = None, case: str | None = None) -> dict:
        """Auxiliary balance for one operating mode and load case (defaults: the first ones): loads, load on each
        auxiliary converter against its rating (utilisation, margin, pass/fail), buses, unfed loads, and a summary
        of every mode × case."""
        return _go("auxiliary_balance", mode=mode, case=case)

    return srv


def main(argv: list[str] | None = None) -> None:
    import argparse
    import os
    global INSTANCE
    ap = argparse.ArgumentParser(prog="simtool-mcp", description="Claude bridge of simtool (MCP on stdin/stdout)")
    ap.add_argument("--instance", default=os.environ.get("SIMTOOL_INSTANCE", ""),
                    help="instance to talk to (default: the default instance)")
    ap.add_argument("--list-instances", action="store_true",
                    help="print the running instances as JSON and exit (for launchers: this executable has a console)")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    from ..app.live import check_name
    if args.list_instances:
        from ..app.live import instances
        print(json.dumps(instances(), indent=1))
        return
    try:
        INSTANCE = check_name(args.instance)
    except ValueError as exc:
        ap.error(str(exc))
    try:
        srv = build()
    except ImportError:
        print("The Claude bridge needs the «mcp» package: pip install mcp", file=sys.stderr)
        sys.exit(1)
    srv.run()   # stdio
