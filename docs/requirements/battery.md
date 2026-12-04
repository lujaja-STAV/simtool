# simtool requirements — Battery balance (BAT)

Conventions: see [`../REQUIREMENTS.md`](../REQUIREMENTS.md).

| ID | Requirement | Priority | Status |
|---|---|---|---|
| REQ-BAT-001 | Module visible as *On hold*; requirements to be defined by the author later. | — | Partly defined (BAT-002…007) |
| REQ-BAT-002 | Load type per load: constant power (P), constant impedance (Z) or constant current (I), evaluated at the actual bus voltage. Taken over from the auxiliary balance (withdrawn REQ-AUX-005), which works at nominal voltage only. | High | Planned (after 0.1.0) |
| REQ-BAT-003 | Balance evaluated at minimum, nominal and maximum bus voltage, using the load type of each load (REQ-BAT-002). Taken over from the auxiliary balance (withdrawn REQ-AUX-008). | High | Planned (after 0.1.0) |
| REQ-BAT-004 | Scope: the module evaluates the whole low-voltage DC network of the vehicle: low-voltage power supplies (LVPS), batteries and DC loads. | High | Planned (after 0.1.0) |
| REQ-BAT-005 | Installed-power check: DC load on each LVPS compared with its rating, with margin and a warning when it is exceeded (analogous to REQ-AUX-010 for the auxiliary converters). | High | Planned (after 0.1.0) |
| REQ-BAT-006 | Battery autonomy profiles: with the LVPS out of service, the batteries feed the DC loads following a load profile over time defined by the user. | High | Planned (after 0.1.0) |
| REQ-BAT-007 | For each autonomy profile (REQ-BAT-006) the tool states whether the battery withstands it or not (pass/fail). Pass criterion to be defined. | High | To be defined |
| REQ-BAT-008 | **Wiring resistance in the low-voltage network:** the resistance of the cabling between batteries, LVPS and battery distribution is an input of the balance (used in the minimum / nominal / maximum voltage evaluation, REQ-BAT-003). Estimated by default so the module works without schematics; replaced, when the user accepts it, by the value computed by the Schematics module (REQ-SCH-018), with its origin shown (*estimated*, *manual*, *schematic rev. X*). | Medium | Planned (after 0.1.0) |
| REQ-BAT-009 | **DC loads from the schematic:** the DC loads of the schematic device list can be taken into the load table of the balance (name, car from the device location, consumption if the list has it), proposed by the Schematics module (REQ-SCH-018) and confirmed by the user. Loads typed by hand are kept; each load shows its origin and its device tag. | Medium | Planned (after 0.1.0) |
| REQ-BAT-010 | **One source of truth with Schematics:** consumption, load type (REQ-BAT-002), utilisation per profile and the minimum / nominal / maximum battery voltages (REQ-BAT-003) are defined in the battery balance; the Schematics module reads them for the loads and sources linked to a device (REQ-SCH-011, REQ-SCH-013) instead of asking for them again. In return, when schematics exist, the balance shows per load the voltage reaching the device in each voltage scenario, computed by Schematics, with a warning below the minimum voltage of the device. | Medium | Planned (after 0.1.0) |

## History

- Entries before 2026-11-30 use internal development build numbers (0.1–0.6); no version had been released. Everything done or planned so far belongs to the first release, 0.1.0; numbered versions start after it.
- 2026-11-12: split out of `docs/REQUIREMENTS.md`.
- 2026-11-12: P/Z/I load type and minimum/nominal/maximum voltage analysis taken over from the auxiliary balance (BAT-002, BAT-003; see withdrawn REQ-AUX-005, REQ-AUX-008).
- 2026-11-12: scope is the whole low-voltage DC network; installed power against the LVPS; autonomy profiles with the LVPS out and battery pass/fail (BAT-004…007).
- 2026-11-17: link with the Schematics module (SCH): wiring resistance with its origin, DC loads taken from the device list, data shared with Schematics and device voltage shown in the balance (BAT-008…010; see REQ-SCH-011, 013, 018).
- 2026-11-30: statuses: no version had been released yet (0.1–0.6 were development build numbers). Everything done so far and everything planned or open is in 0.1.0, the first release; numbered versions start after it.
- 2026-12-01: the module is inhibited in 0.1.0 (REQ-GEN-042): its open requirements move to a later version.
