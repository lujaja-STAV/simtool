# simtool — requirements

Living list of what the author asks of the application, **one file per module** in `docs/requirements/`.
Read the relevant files before planning each version.

| Module | File |
|---|---|
| General (GEN) | [`requirements/general.md`](requirements/general.md) |
| Power architecture (ARCH) | [`requirements/architecture.md`](requirements/architecture.md) |
| Vehicle (VEH) | [`requirements/vehicle.md`](requirements/vehicle.md) |
| Performance (PERF) | [`requirements/performance.md`](requirements/performance.md) |
| Thermal validation (THERM) | [`requirements/thermal.md`](requirements/thermal.md) |
| Harmonics (HARM) | [`requirements/harmonics.md`](requirements/harmonics.md) |
| EMC (EMC) | [`requirements/emc.md`](requirements/emc.md) |
| Auxiliary balance (AUX) | [`requirements/auxiliaries.md`](requirements/auxiliaries.md) |
| Battery balance (BAT) | [`requirements/battery.md`](requirements/battery.md) |
| Schematics (SCH) | [`requirements/schematics.md`](requirements/schematics.md) |
| Claude assistant (AST) | [`requirements/assistant.md`](requirements/assistant.md) |

## Conventions

- **ID:** `REQ-<MODULE>-NNN` (GEN, ARCH, VEH, PERF, THERM, HARM, EMC, AUX, BAT, SCH). IDs are never reused or renumbered.
- **Priority:** High / Medium / Low.
- **Status:** *Open* (requested, not planned) · *Planned X.Y* · *Done X.Y* · *To be defined* (details pending from the author).
- New requirements go at the end of their module file with the next free number; if one changes, edit it and
  add a line to that file's "History".
- A requirement that affects another module is written in its own module file and cross-referenced by ID
  (e.g. "uses REQ-ARCH-010").

## How requirements are gathered

The author defines requirements in **parallel chats, one per module**. Those chats only edit their own file
in `docs/requirements/` (documentation only, no code) and push to `main`. **All code is written only from the
main engineering chat**, which reads these files when planning each version.

## History (before the split)

- 2026-11-11: document created with the requirements requested up to version 0.2.
- 2026-11-11: traction-simulation requirements (GEN-007, ARCH-004…011, PERF-003…015).
- 2026-11-11: translated to English (REQ-GEN-007); scheduled driving and friction/hydraulic brake clarified (PERF-006, PERF-008, PERF-015).
- 2026-11-11: harmonics/EMC from the architecture vehicle, catenary fields, identical extra vehicles, EMC requirement library (HARM-007…009, EMC-005…006).
- 2026-11-12: project backward compatibility, vehicle layout screen, auxiliary converters, track plots, per-mode speed limit, PDF export, catenary current limit, first auxiliary-balance requirements (GEN-008, ARCH-012…013, PERF-016…019, AUX-002…004).
- 2026-11-12: auxiliary balance: converters taken read-only from the architecture, load types, buses, load cases, voltage range, P/Q/S, margins, Excel export (AUX-002 clarified, AUX-005…011).
- 2026-11-12: auxiliary balance is per auxiliary converter, to check installed power (AUX-010).
