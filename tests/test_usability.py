"""Long calculations in the background with progress and cancel (REQ-GEN-049). Undo and redo (REQ-GEN-047) and the
command palette (REQ-GEN-048) live in the interface and are checked with screenshots."""
import threading
import time

import pytest

from simtool.app import api, jobs
from simtool.core import progress


def wait(job_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = jobs.status(job_id)
        if st["state"] != "running":
            return st
        time.sleep(0.02)
    raise AssertionError("the job did not end")


def test_progress_does_nothing_outside_a_job():
    progress.step(1, 2, "x")
    assert progress.cancelled() is False
    progress.check()                                   # no exception


def test_job_reports_progress_and_returns_the_result():
    gate = threading.Event()

    def calc(n):
        for i in range(n):
            progress.step(i, n, f"step {i + 1}")
            if i == 1:
                gate.wait(5)
        return {"sum": n}

    jid = jobs.start("Counting", calc, 4)
    time.sleep(0.1)
    st = jobs.status(jid)
    assert st["state"] == "running" and st["done"] == 1 and st["total"] == 4 and st["pct"] == 25.0
    assert st["text"] == "step 2"
    gate.set()
    st = wait(jid)
    assert st["state"] == "done" and st["result"] == {"sum": 4} and not st["cancelled"]


def test_cancel_stops_at_the_next_step_and_keeps_what_is_finished():
    gate = threading.Event()

    def calc():
        out = []
        for i in range(100):
            if progress.cancelled():
                break
            progress.step(i, 100)
            out.append(i)
            if i == 2:
                gate.wait(5)
        return {"rows": out, **({"cancelled": True} if progress.cancelled() else {})}

    jid = jobs.start("Steps", calc)
    time.sleep(0.1)
    assert jobs.cancel(jid)["cancelling"]
    gate.set()
    st = wait(jid)
    assert st["state"] == "done" and st["cancelled"] and st["result"]["rows"] == [0, 1, 2]


def test_a_cancelled_report_writes_nothing():
    def report():
        for _ in range(100):
            progress.check()
            time.sleep(0.01)
        return b"%PDF"

    jid = jobs.start("Report", report, file=("application/pdf", "r.pdf"))
    time.sleep(0.05)
    jobs.cancel(jid)
    st = wait(jid)
    assert st["state"] == "error" and st["error"].startswith("Cancelled")
    with pytest.raises(KeyError):
        jobs.result_file(jid)


def test_errors_of_the_calculation_reach_the_interface():
    def bad():
        raise api.UserError("Case C9 not found")

    st = wait(jobs.start("Bad", bad))
    assert st == {**st, "state": "error", "error": "Case C9 not found"}


def test_cancelled_run_of_the_cases_returns_the_cases_already_run():
    """REQ-GEN-049 on the real Performance batch: cancelled after the second case."""
    project = api.load_example("example_project.yaml")["project"]
    project["performance"]["cases"] = project["performance"]["cases"] * 3
    for i, c in enumerate(project["performance"]["cases"]):
        project["performance"]["cases"][i] = {**c, "id": f"K{i}"}
    seen = []
    orig = progress.step

    def spy(done, total, text=""):
        orig(done, total, text)
        seen.append(done)
        if done == 2:
            progress.current().cancel.set()            # the user presses «Cancel» during the third case

    progress.step = spy
    try:
        st = wait(jobs.start("Cases", api.perf_run, project))
    finally:
        progress.step = orig
    r = st["result"]
    assert r["cancelled"] and len(r["cases"]) == 3 and seen[:3] == [0, 1, 2]
    assert api._PERF_LAST.get("res") is None or len(api._PERF_LAST["res"]) != 3   # not kept as the last full run
