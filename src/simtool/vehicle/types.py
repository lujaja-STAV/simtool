"""Vehicle types (REQ-VEH-087/088): the family and variant chosen when a project is created, and the typical layout
each one starts with. Names are generic (no product names). The 3D shape of each type is drawn by
``static/js/train3d.js`` from the same keys.

A car of the layout may share its last bogie with the next car (``shared_next``, articulated joint) and may have no
running gear at all (``bogies: []``, a module suspended between its neighbours) — REQ-VEH-089.
"""
from __future__ import annotations

import copy


def _car(name: str, letter: str, bogies: list[int], shared: bool = False) -> dict:
    c = {"name": name, "letter": letter, "bogies": list(bogies)}
    if shared:
        c["shared_next"] = True
    return c


#: key → family, variant, short description and typical layout
TYPES: dict[str, dict] = {
    "loco-single": {"family": "Locomotive", "variant": "Single cab", "text": "Cab at one end",
                    "cars": [_car("Locomotive", "A", [2, 2])]},
    "loco-double": {"family": "Locomotive", "variant": "Double cab", "text": "A cab at each end",
                    "cars": [_car("Locomotive", "A", [3, 3])]},
    "loco-central": {"family": "Locomotive", "variant": "Central cab", "text": "Shunting, hoods on each side",
                     "cars": [_car("Locomotive", "A", [2, 2])]},
    "emu-metro": {"family": "EMU", "variant": "Metro", "text": "Wide body, many doors, third rail",
                  "cars": [_car(f"Car {L}", L, [2, 2]) for L in "ABCD"]},
    "emu-single": {"family": "EMU", "variant": "Single-deck regional", "text": "Articulated, bogies shared between cars",
                   "cars": [_car("Car A", "A", [2, 2], True), _car("Car B", "B", [2], True), _car("Car C", "C", [2])]},
    "emu-double": {"family": "EMU", "variant": "Double-deck regional", "text": "Two decks, conventional bogies",
                   "cars": [_car(f"Car {L}", L, [2, 2]) for L in "ABCD"]},
    "lrv-tramtrain": {"family": "LRV", "variant": "Tram-train", "text": "Street and main line",
                      "cars": [_car("Section 1", "A", [2]), _car("Section 2", "B", [2]), _car("Section 3", "C", [2])]},
    "lrv-tram": {"family": "LRV", "variant": "Low-floor tram", "text": "100 % low floor, suspended modules",
                 "cars": [_car("Module 1", "A", [2]), _car("Module 2", "B", []), _car("Module 3", "C", [2]),
                          _car("Module 4", "D", []), _car("Module 5", "E", [2])]},
}
FAMILIES = ("Locomotive", "EMU", "LRV")


def name(key: str | None) -> str:
    """«EMU · Metro»; «not set» for a project without a type."""
    t = TYPES.get(key or "")
    return f"{t['family']} · {t['variant']}" if t else "not set"


def layout(key: str) -> dict:
    """The typical layout of a type (a copy)."""
    if key not in TYPES:
        raise ValueError(f"Unknown vehicle type «{key}»")
    return {"cars": copy.deepcopy(TYPES[key]["cars"])}


def listing() -> list[dict]:
    """The types for the «New project» window, in the order of the families."""
    return [{"key": k, "family": t["family"], "variant": t["variant"], "text": t["text"],
             "layout": layout(k)} for f in FAMILIES for k, t in TYPES.items() if t["family"] == f]


def guess(layout_: dict | None) -> str:
    """The type that best fits a layout of an older project (REQ-VEH-087), offered when the type is asked for."""
    cars = (layout_ or {}).get("cars") or []
    n = len(cars)
    if any(c.get("shared_next") for c in cars):
        return "emu-single"
    if any(not (c.get("bogies") or []) for c in cars):
        return "lrv-tram"
    if n == 1:
        return "loco-double" if any(int(b) >= 3 for b in cars[0].get("bogies") or []) else "loco-single"
    if n >= 4:
        return "emu-metro"
    if all(len(c.get("bogies") or []) == 1 for c in cars):
        return "lrv-tramtrain"
    return "emu-single"
