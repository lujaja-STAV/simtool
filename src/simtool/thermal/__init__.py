"""Thermal validation (REQ-THERM-001…022): thermal models of the components along the route.

Traction motor only: exactly the model of Appendix A of ``docs/requirements/thermal.md`` (8 nodes with mass and 2
massless air nodes, or the network declared in the motor model, A.7; field-oriented losses with minimum-loss flux),
driven by the Performance runs or by an external
load profile. Motor converter, brake
chopper, brake resistor and friction brake later.
"""
from __future__ import annotations

from . import defaults, losses, motor_data, network, run  # noqa: F401
from .run import motors, settings, simulate  # noqa: F401
