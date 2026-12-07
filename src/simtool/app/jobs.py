"""Long calculations in the background, with progress and cancel (REQ-GEN-049).

Any route of the API can run as a job: :func:`start` runs it in a thread and returns at once; the interface asks for
:func:`status` while it runs, so it stays usable. The calculations report how far they are with :func:`step` (a no-op
outside a job) and look at :func:`cancelled` between their steps: when the user cancels they stop at the next step and
return what is already finished (e.g. the cases already run), which the job returns marked ``cancelled``.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid

from ..core import progress
from ..core.progress import Cancelled, cancelled, step  # noqa: F401 - re-exported for the API

_jobs: dict[str, "Job"] = {}
_lock = threading.Lock()
KEEP_S = 600                     # finished jobs are forgotten after this time


class Job:
    def __init__(self, label: str):
        self.id = uuid.uuid4().hex[:12]
        self.label = label
        self.t0 = time.time()
        self.done, self.total, self.text = 0, 0, ""
        self.cancel = threading.Event()
        self.state = "running"   # running | done | error
        self.result = None
        self.error = None
        self.t_end = None
        self.file = None         # (content type, file name) when the result is a file

    def as_dict(self, with_result: bool = True) -> dict:
        now = self.t_end or time.time()
        d = {"id": self.id, "label": self.label, "state": self.state, "done": self.done, "total": self.total,
             "text": self.text, "elapsed_s": round(now - self.t0, 1), "cancelled": self.cancel.is_set(),
             "pct": round(100.0 * self.done / self.total, 1) if self.total else None, "eta_s": None}
        if self.state == "running" and self.total and 0 < self.done < self.total:
            rate = (time.time() - self.t0) / self.done
            d["eta_s"] = round(rate * (self.total - self.done), 0)
        if self.file is not None:
            d["file"] = True
        elif with_result and self.state == "done":
            d["result"] = self.result
        if self.state == "error":
            d["error"] = self.error
        return d


def start(label: str, fn, *args, lock=None, file=None) -> str:
    """Runs ``fn(*args)`` in a thread as a job (under ``lock`` if given); returns its id at once. ``file``: (content
    type, file name) when ``fn`` returns the bytes of a file, fetched afterwards with :func:`result_file`."""
    job = Job(label)
    job.file = file
    with _lock:
        _forget_old()
        _jobs[job.id] = job

    def run():
        progress._local.job = job
        try:
            if lock is not None:
                with lock:
                    job.result = fn(*args)
            else:
                job.result = fn(*args)
            job.state = "done"
        except Cancelled:
            job.state, job.error = "error", "Cancelled: nothing was changed"
        except (ValueError, KeyError) as exc:                 # the messages of the API for the user
            job.state, job.error = "error", str(exc)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            job.state, job.error = "error", f"Internal error: {exc}"
        finally:
            job.t_end = time.time()
            progress._local.job = None

    threading.Thread(target=run, name=f"job-{job.id}", daemon=True).start()
    return job.id


def status(job_id: str) -> dict:
    j = _jobs.get(job_id)
    if j is None:
        return {"id": job_id, "state": "error", "error": "This calculation is no longer known (it was too long ago)"}
    return j.as_dict()


def result_file(job_id: str) -> tuple[bytes, str, str]:
    """The file of a finished job: (bytes, content type, file name)."""
    j = _jobs.get(job_id)
    if j is None or j.file is None or j.state != "done":
        raise KeyError("job")
    return j.result, j.file[0], j.file[1]


def cancel(job_id: str) -> dict:
    j = _jobs.get(job_id)
    if j is not None:
        j.cancel.set()
        j.text = "Cancelling at the next step…"
    return {"id": job_id, "cancelling": j is not None and j.state == "running"}


def _forget_old() -> None:
    now = time.time()
    for k in [k for k, j in _jobs.items() if j.t_end and now - j.t_end > KEEP_S]:
        _jobs.pop(k, None)
