"""Vehicle layout: cars, bogies and axles, and the per-axle mass table.

Project data (section ``vehicle``)::

    layout:
      cars:
      - {name: Car A, bogies: [2]}          # one bogie with two axles
      - {name: Car B, bogies: [2, 2]}       # two bogies with two axles each
    load_cases: [AW0, AW1, AW2, AW3]
    axles:
      "1.1.1": {mass_t: {AW0: 6.5, AW1: 7.1, ...}, rotating_mass_t: 0.45}

Identifiers are ``car.bogie.axle`` (1-based); bogies are ``car.bogie``.
``rotating_mass_t`` is the dynamic mass of the axle: the rotating inertia
(wheels, gears, motor rotor) expressed as an equivalent translating mass.
"""
from __future__ import annotations

from dataclasses import dataclass

G = 9.81


@dataclass(frozen=True)
class Axle:
    id: str
    car: int
    bogie: int
    index: int

    @property
    def bogie_id(self) -> str:
        return f"{self.car}.{self.bogie}"


def axles_of(layout: dict) -> list[Axle]:
    out = []
    for c, car in enumerate((layout or {}).get("cars") or [], start=1):
        for b, n in enumerate(car.get("bogies") or [], start=1):
            for a in range(1, int(n) + 1):
                out.append(Axle(f"{c}.{b}.{a}", c, b, a))
    return out


def bogies_of(layout: dict) -> list[str]:
    return [f"{c}.{b}" for c, car in enumerate((layout or {}).get("cars") or [], start=1)
            for b in range(1, len(car.get("bogies") or []) + 1)]


def car_names(layout: dict) -> list[str]:
    return [str(car.get("name") or f"Car {i}") for i, car in enumerate((layout or {}).get("cars") or [], start=1)]


def sync_axles(vehicle: dict) -> dict:
    """Make the axle table match the layout and load cases, keeping existing values.

    New axles take the average mass of the existing ones (or 5 t per axle)."""
    axles = vehicle.setdefault("axles", {})
    loads = list(vehicle.get("load_cases") or ["AW0"])
    ids = [a.id for a in axles_of(vehicle.get("layout"))]
    known = [axles[i] for i in ids if i in axles]
    for i in ids:
        if i not in axles:
            avg = {}
            for L in loads:
                vals = [float((k.get("mass_t") or {}).get(L, 0)) for k in known]
                avg[L] = round(sum(vals) / len(vals), 3) if vals else 5.0
            rot = [float(k.get("rotating_mass_t") or 0) for k in known]
            axles[i] = {"mass_t": avg, "rotating_mass_t": round(sum(rot) / len(rot), 3) if rot else 0.3}
        m = axles[i].setdefault("mass_t", {})
        for L in loads:
            m.setdefault(L, 0.0)
        for L in [k for k in m if k not in loads]:
            del m[L]
        axles[i].setdefault("rotating_mass_t", 0.0)
    for i in [k for k in axles if k not in ids]:
        del axles[i]
    return vehicle


def axle_mass(vehicle: dict, axle_id: str, load: str) -> float:
    """Static mass on an axle in kg."""
    a = (vehicle.get("axles") or {}).get(axle_id)
    if a is None:
        raise ValueError(f"Axle {axle_id} is not in the vehicle layout")
    m = a.get("mass_t") or {}
    if load not in m:
        raise ValueError(f"Unknown load case {load} (defined: {', '.join(vehicle.get('load_cases') or [])})")
    return float(m[load]) * 1e3


#: mass on which the adhesion of an axle is calculated (REQ-VEH-096): value → label
ADHESION_BASES = {"static": "Static mass", "dynamic": "Dynamic mass (static + rotating)"}


def adhesion_basis(vehicle: dict) -> str:
    """«static» (default) or «dynamic»: the mass of the adhesion limits of the project (REQ-VEH-096)."""
    b = str(((vehicle.get("adhesion") or {}).get("mass") or "static")).strip().lower()
    if b not in ADHESION_BASES:
        raise ValueError(f"Adhesion mass «{b}» is not known (static or dynamic)")
    return b


def adhesion_mass(vehicle: dict, axle_id: str, load: str) -> float:
    """Mass of an axle (kg) that its adhesion limit μ·m·g uses: the static mass, or the static plus the rotating mass
    when the project calculates adhesion on the dynamic mass (REQ-VEH-096)."""
    m = axle_mass(vehicle, axle_id, load)
    if adhesion_basis(vehicle) == "dynamic":
        m += float((vehicle["axles"][axle_id].get("rotating_mass_t") or 0)) * 1e3
    return m


def masses(vehicle: dict, load: str) -> tuple[float, float]:
    """(static mass, equivalent mass with rotating inertia) of the vehicle in kg."""
    ids = [a.id for a in axles_of(vehicle.get("layout"))]
    if not ids:
        raise ValueError("The vehicle layout has no axles")
    m = sum(axle_mass(vehicle, i, load) for i in ids)
    rot = sum(float((vehicle["axles"][i].get("rotating_mass_t") or 0)) * 1e3 for i in ids)
    return m, m + rot
