"""Claude assistant: shared project, bridge tools, bridge routes and «Connect to Claude» (REQ-AST)."""
import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from simtool.app import api, assistant, claude_connect, live
from simtool.app.live import Conflict, LiveProject

AXLE = 'vehicle.axles["1.1.1"].mass_t.AW0'


@pytest.fixture()
def shared(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    lp = LiveProject()
    monkeypatch.setattr(live, "LIVE", lp)
    monkeypatch.setattr(assistant, "LIVE", lp)
    lp.push_ui(api.load_example("example_project.yaml")["project"])
    return lp


# ------------------------------------------------------------------ shared project
def test_paths():
    assert assistant._steps('vehicle.axles["1.1.1"].mass_t.AW0') == ["vehicle", "axles", "1.1.1", "mass_t", "AW0"]
    assert assistant._steps("performance.cases[2].load") == ["performance", "cases", 2, "load"]
    assert assistant._steps("") == []


def test_live_revisions_and_conflict():
    lp = LiveProject()
    assert lp.push_ui({"a": 1}) == 1
    assert "project" not in lp.poll(0)                      # the page's own change is not sent back
    assert lp.set_from_claude({"a": 2}, 1, "a → 2") == 2
    got = lp.poll(1)
    assert got["project"] == {"a": 2} and got["summary"] == "a → 2"
    with pytest.raises(Conflict):
        lp.set_from_claude({"a": 3}, 1, "stale")            # based on an old revision (REQ-AST-007)
    lp.push_ui({"a": 9})                                     # the user always wins
    assert lp.get() == (3, {"a": 9})


def test_summary_and_get(shared):
    s = assistant.project_summary()
    assert s["revision"] == 1 and s["project"]["name"]
    assert len(s["vehicle"]["motors"]) == 4 and s["performance"]["cases"]
    assert assistant.get_value(AXLE)["value"] == 6.7
    with pytest.raises(api.UserError):
        assistant.get_value("vehicle.nothing")


def test_set_values_applied_and_visible_to_page(shared):
    r = assistant.set_values([{"path": AXLE, "value": 7.0}], "Mass AW0 of axle 1.1.1: 6.7 t → 7.0 t", 1)
    assert r["revision"] == 2 and r["changes"][0] == {"path": AXLE, "old": 6.7, "new": 7.0}
    got = shared.poll(1)
    assert got["project"]["vehicle"]["axles"]["1.1.1"]["mass_t"]["AW0"] == 7.0
    assert got["source"] == "claude" and "7.0 t" in got["summary"]


def test_set_values_validated(shared):
    with pytest.raises(api.UserError, match="whole section"):
        assistant.set_values([{"path": "architecture", "value": None}], "x", 1)
    with pytest.raises(api.UserError, match="would not build"):
        assistant.set_values([{"path": "architecture.nodes", "value": []}], "remove all", 1)
    with pytest.raises(api.UserError):
        assistant.set_values([{"path": AXLE, "value": "abc"}], "bad", 1)
    with pytest.raises(api.UserError, match="description"):
        assistant.set_values([{"path": AXLE, "value": 7}], "", 1)
    with pytest.raises(Conflict):
        assistant.set_values([{"path": AXLE, "value": 7}], "stale", 0)
    assert shared.rev == 1                                   # nothing was changed


def test_calculations_lean(shared):
    run = assistant.performance_run(["C-01"])
    assert [c["id"] for c in run["cases"]] == ["C-01"] and run["cases"][0]["E_line_net_kWh"] > 0
    case = assistant.performance_case("C-01")
    assert "series_length" in json.dumps(case)             # long series summarised, no figures
    aux = assistant.auxiliary_balance()
    assert aux["evaluation"]["converters"]
    assert not any(k.endswith("svg") for k in json.dumps(aux))
    assert assistant.vehicle()["masses"]


# ------------------------------------------------------------------ bridge routes (REQ-AST-009)
def _post(url, path, body, token=None):
    req = urllib.request.Request(url + path.lstrip("/"), data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"X-Simtool-Token": token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_bridge_routes_need_the_token(shared, monkeypatch):
    from simtool.app import server
    monkeypatch.setattr(server, "LIVE", shared)
    srv, url = server.start(0)
    try:
        assert _post(url, "/api/bridge/project_summary", {})[0] == 403
        assert _post(url, "/api/bridge/project_summary", {}, "wrong")[0] == 403
        code, out = _post(url, "/api/bridge/project_summary", {}, shared.token)
        assert code == 200 and out["revision"] == 1
        code, out = _post(url, "/api/bridge/set_values", {"changes": [{"path": AXLE, "value": 7}], "summary": "s",
                                                          "base_revision": 0}, shared.token)
        assert code == 409
        code, out = _post(url, "/api/live/poll", {"since": 0})
        assert code == 200 and out["rev"] == 1
    finally:
        srv.shutdown()


def test_discovery_file(shared):
    p = live.publish("http://127.0.0.1:1/")
    d = live.read_discovery()
    assert d["url"] == "http://127.0.0.1:1/" and d["token"] == live.LIVE.token and d["pid"] == os.getpid()
    live.withdraw()
    assert not p.exists()


def test_bridge_end_to_end(shared, monkeypatch):
    """Claude's side: an MCP client starts the bridge, which reaches the running simtool."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from simtool.app import server
    monkeypatch.setattr(server, "LIVE", shared)
    srv, url = server.start(0)
    live.publish(url)
    src = str(Path(__file__).resolve().parents[1] / "src")

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "simtool.mcp"],
                                       env={**os.environ, "PYTHONPATH": src})
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                res = await s.call_tool("set_values", {"changes": [{"path": AXLE, "value": 7.5}],
                                                       "summary": "axle 1.1.1 AW0 → 7.5 t", "base_revision": 1})
                return names, json.loads(res.content[0].text)

    try:
        names, out = asyncio.run(go())
    finally:
        srv.shutdown()
    assert {"project_summary", "get_value", "set_values", "performance_run", "auxiliary_balance"} <= names
    assert out["revision"] == 2
    assert shared.get()[1]["vehicle"]["axles"]["1.1.1"]["mass_t"]["AW0"] == 7.5


def test_bridge_without_simtool(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    from simtool import mcp as bridge
    with pytest.raises(bridge.BridgeError, match="not open"):
        bridge.call("project_summary")


# ------------------------------------------------------------------ Connect to Claude (REQ-AST-010…013)
@pytest.fixture()
def configs(monkeypatch, tmp_path):
    desk = tmp_path / "Claude" / "claude_desktop_config.json"
    code = tmp_path / "home" / ".claude.json"
    desk.parent.mkdir()
    code.parent.mkdir()
    monkeypatch.setenv("SIMTOOL_CLAUDE_DESKTOP_CONFIG", str(desk))
    monkeypatch.setenv("SIMTOOL_CLAUDE_CODE_CONFIG", str(code))
    monkeypatch.setattr(claude_connect, "bridge_ready", lambda: True)
    return desk, code


def test_connect_keeps_other_entries_and_backs_up(configs):
    desk, code = configs
    desk.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    code.write_text(json.dumps({"numStartups": 5, "projects": {"a": {}}}))
    st = claude_connect.status()
    assert [t["state"] for t in st["targets"]] == ["found", "found"] and not st["connected"]
    out = claude_connect.connect(["desktop", "code"])
    assert {c["id"] for c in out["changed"]} == {"desktop", "code"}
    d = json.loads(desk.read_text())
    assert d["theme"] == "dark" and d["mcpServers"]["other"] == {"command": "x"}
    assert d["mcpServers"]["simtool"]["args"] == ["-m", "simtool.mcp"]
    c = json.loads(code.read_text())
    assert c["numStartups"] == 5 and c["mcpServers"]["simtool"]["type"] == "stdio"
    assert Path(str(desk) + ".simtool-backup").is_file() and Path(str(code) + ".simtool-backup").is_file()
    assert [t["state"] for t in claude_connect.status()["targets"]] == ["connected", "connected"]
    claude_connect.disconnect()
    assert json.loads(desk.read_text())["mcpServers"] == {"other": {"command": "x"}}
    assert "simtool" not in json.loads(code.read_text())["mcpServers"]


def test_invalid_json_never_touched(configs):
    desk, _ = configs
    desk.write_text("{ not json")
    st = {t["id"]: t for t in claude_connect.status()["targets"]}
    assert st["desktop"]["state"] == "unreadable"
    with pytest.raises(ValueError, match="not valid JSON"):
        claude_connect.connect(["desktop"])
    assert desk.read_text() == "{ not json"


def test_outdated_entry_fixed_at_start(configs):
    desk, _ = configs
    desk.write_text(json.dumps({"mcpServers": {"simtool": {"command": "C:/old/simtool-mcp.exe", "args": []}}}))
    assert claude_connect.status()["targets"][0]["state"] == "outdated"
    assert claude_connect.refresh_on_start() == ["Claude Desktop"]
    assert claude_connect.status()["targets"][0]["state"] == "connected"
    assert claude_connect.refresh_on_start() == []


def test_connect_needs_the_bridge(configs, monkeypatch):
    monkeypatch.setattr(claude_connect, "bridge_ready", lambda: False)
    with pytest.raises(ValueError, match="mcp"):
        claude_connect.connect(["desktop"])


def test_frozen_command(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "simtool" / "simtool.exe"))
    cmd = claude_connect.bridge_command()
    assert Path(cmd["command"]).parent == tmp_path / "simtool" and Path(cmd["command"]).name.startswith("simtool-mcp")
    assert cmd["args"] == []


# ------------------------------------------------------------------ several instances (REQ-AST-017…021)
def _wait(pred, timeout=30.0):
    import time
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = pred()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("timed out")


def test_instance_names_and_files(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    monkeypatch.setattr(live, "INSTANCE", live.DEFAULT)
    assert live.discovery_path().name == "claude_bridge.json"                 # default: as in earlier versions
    assert live.discovery_path("p1") == tmp_path / "instances" / "p1.json"
    for bad in ("../x", "a b", "x" * 41, "-a"):
        with pytest.raises(ValueError):
            live.check_name(bad)
    live.set_instance("p1")
    try:
        live.publish("http://127.0.0.1:1/", project_file="/x/p1.yaml")
        dead = tmp_path / "instances" / "gone.json"                             # left by a crashed instance
        dead.write_text(json.dumps({"instance": "gone", "url": "http://127.0.0.1:2/", "pid": 999999999}))
        rows = live.instances()
        assert [r["instance"] for r in rows] == ["p1"] and rows[0]["project_file"] == "/x/p1.yaml"
        assert not dead.exists()
        live.withdraw()
        assert live.instances() == []
    finally:
        live.set_instance(None)


def test_headless_instance_end_to_end(tmp_path):
    """Two headless instances with their own project; the bridge of each talks only to its own; a page can watch;
    a change from Claude is saved to the file; stop saves and removes only its own discovery file."""
    import subprocess
    user = tmp_path / "user"
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src, "SIMTOOL_USER_DIR": str(user)}
    text = api.dump_yaml(api.load_example("example_project.yaml")["project"])
    files_ = {}
    procs = []
    for name in ("pa", "pb"):
        f = tmp_path / f"{name}.yaml"
        f.write_text(text.replace("Example 750 V tram", f"Project {name}"), encoding="utf-8")
        files_[name] = f
        procs.append(subprocess.Popen([sys.executable, "-m", "simtool", "app", "--headless", "--instance", name,
                                       "--project", str(f)], env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True))
    try:
        def listed():
            out = subprocess.run([sys.executable, "-m", "simtool", "instances", "--json"], env=env,
                                 capture_output=True, text=True).stdout
            rows = json.loads(out or "[]")
            return rows if len(rows) == 2 else None
        rows = {r["instance"]: r for r in _wait(listed)}
        assert rows["pa"]["headless"] and rows["pa"]["project_file"].endswith("pa.yaml")
        # the page of an instance shows the same live project (REQ-AST-020)
        st = json.loads(urllib.request.urlopen(urllib.request.Request(
            rows["pb"]["url"] + "api/live/state", data=b"{}", headers={"Content-Type": "application/json"}),
            timeout=10).read())
        assert st["project"]["project"]["name"] == "Project pb" and st["instance"] == "pb"
        # the bridge of instance pa (REQ-AST-019)
        bridge = [sys.executable, "-c", "import sys, json; from simtool import mcp; mcp.INSTANCE = sys.argv[1]; "
                  "print(json.dumps(mcp.call(sys.argv[2], json.loads(sys.argv[3]))))"]

        def call(inst, tool, args):
            r = subprocess.run(bridge + [inst, tool, json.dumps(args)], env=env, capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
            return json.loads(r.stdout)
        s = call("pa", "project_summary", {})
        assert "Project pa" in json.dumps(s)
        call("pa", "set_values", {"changes": [{"path": "project.name", "value": "Changed by Claude"}],
                                  "summary": "rename", "base_revision": s.get("revision", 1)})
        _wait(lambda: "Changed by Claude" in files_["pa"].read_text(encoding="utf-8"))   # saved by the instance
        assert "Project pb" in files_["pb"].read_text(encoding="utf-8")
        r = subprocess.run(bridge + ["nope", "project_summary", "{}"], env=env, capture_output=True, text=True)
        assert "nope" in (r.stderr + r.stdout)
        # stop cleanly: only its own discovery file goes
        subprocess.run([sys.executable, "-m", "simtool", "stop", "--instance", "pa"], env=env, check=True,
                       capture_output=True, timeout=30)
        procs[0].wait(timeout=30)
        assert not (user / "instances" / "pa.json").exists() and (user / "instances" / "pb.json").exists()
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=30)
