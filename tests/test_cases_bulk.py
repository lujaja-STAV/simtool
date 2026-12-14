"""Several simulation cases changed at once (REQ-PERF-097). The form of the selection is built by the interface
(`csBulkField` in m_perf.js); it is checked here with Node, and the clicks and Undo with screenshots."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from simtool.app import api

JS = Path(__file__).parents[1] / "src" / "simtool" / "app" / "static" / "js" / "m_perf.js"

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const [lib, cases, tracks, checks] = JSON.parse(fs.readFileSync(0, "utf8"));
const ctx = { console, page() {}, S: { ui: {}, lib, project: { performance: { cases, tracks } } }, esc: (x) => String(x ?? ""),
  helpBtn: () => "", vehLoads: () => ["AW0", "AW2"], vehModes: () => [{ id: "normal", name: "Normal" }], vehStrategies: () => [] };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const out = {};
for (const [name, ids, k] of checks) {
  ctx.S.ui.csMulti = ids;
  out[name] = vm.runInContext(`csBulkField(perfCases().filter((c) => ${JSON.stringify(ids)}.includes(c.id)), ${JSON.stringify(k)})`, ctx);
}
ctx.S.ui.csMulti = ["C-01"]; out.one = vm.runInContext("csMulti()", ctx);
ctx.S.ui.csMulti = ["C-01", "C-02", "gone"]; out.two = vm.runInContext("csMulti()", ctx);
console.log(JSON.stringify(out));
"""


def _run(cases, checks):
    lib = api.library()
    data = [{k: lib[k] for k in ("case_fields", "case_choices", "case_default")}, cases,
            [{"id": "A", "name": "Route A", "stops": [[0, "S1", "station"], [900, "S2", "station"]]},
             {"id": "B", "name": "Route B", "stops": []}], checks]
    r = subprocess.run(["node", "-e", HARNESS, str(JS)], input=json.dumps(data), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_form_of_several_cases():
    cases = [{"id": "C-01", "track": "A", "wheels": "new", "driving": "all_out"},
             {"id": "C-02", "track": "A", "wheels": "worn", "driving": "supplement", "time_supplement_pct": 5},
             {"id": "C-03", "track": "B", "wheels": "new", "driving": "all_out"}]
    o = _run(cases, [["mixed", ["C-01", "C-02"], "wheels"], ["same", ["C-01", "C-03"], "wheels"],
                     ["part", ["C-01", "C-02"], "time_supplement_pct"], ["none", ["C-01", "C-03"], "time_supplement_pct"],
                     ["routes", ["C-01", "C-03"], "from_station"], ["oneroute", ["C-01", "C-02"], "from_station"]])
    assert '<option value="__multi__" selected>(multiple)</option>' in o["mixed"]
    assert "(multiple)" not in o["same"] and '<option value="new" selected>' in o["same"]
    assert "1 of 2" in o["part"] and 'data-csb="time_supplement_pct"' in o["part"] and "disabled" not in o["part"]
    assert o["none"] == ""                         # no selected case uses the supplement: not shown
    assert "(different routes)" in o["routes"] and "disabled" in o["routes"]
    assert 'data-csb="from_station"' in o["oneroute"] and "S1" in o["oneroute"]
    assert o["one"] == [] and o["two"] == ["C-01", "C-02"]
