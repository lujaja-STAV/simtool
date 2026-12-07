"""Progress and cancel of the long calculations (REQ-GEN-049), without any dependence on the application.

A calculation reports how far it is with :func:`step` and looks at :func:`cancelled` between its steps; both do nothing
outside a job of the application (:mod:`simtool.app.jobs`), so the calculations run the same in tests and scripts.
A calculation whose partial result has no use (a report) raises :class:`Cancelled`; the others stop and return what
is finished.
"""
from __future__ import annotations

import threading

_local = threading.local()


class Cancelled(Exception):
    """The user cancelled the calculation and its partial result has no use."""

    def __init__(self, msg: str = "Cancelled by the user"):
        super().__init__(msg)


def current():
    return getattr(_local, "job", None)


def step(done: int, total: int, text: str = "") -> None:
    """How far the present calculation is: ``done`` of ``total`` steps, and what it is doing now."""
    j = current()
    if j is not None:
        j.done, j.total, j.text = int(done), int(total), str(text)


def cancelled() -> bool:
    """True when the user cancelled the present calculation: stop at this step."""
    j = current()
    return bool(j is not None and j.cancel.is_set())


def check() -> None:
    """Raises :class:`Cancelled` when the user cancelled (for a calculation whose partial result has no use)."""
    if cancelled():
        raise Cancelled()
