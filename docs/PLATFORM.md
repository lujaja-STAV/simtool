# simtool — platform and plan

## Idea

One **common model** of the vehicle (its power architecture, layout and masses) and of the network, defined once,
and **analysis modules** that read it. Changing a motor, a converter or an axle mass updates every analysis.

| Module | What it does | Type of calculation | Status |
|---|---|---|---|
| Vehicle and power architecture | Layout (cars, bogies, axles), masses per axle, components and connections (visual editor), modes | Data model | 0.0.0 |
| `performance` | Static requirements, routes, batch of simulation cases, energy, PDF and Excel reports | Static and time-domain | 0.0.0 |
| `thermal` | Traction motor: loss data (equivalent circuit or loss map, harmonic losses per pulse pattern), thermal network of 8 nodes with mass and 2 air nodes driven by every Performance case or by an external profile, temperatures in the Performance PDF and Excel. Converter, chopper, resistor and friction brake later | Time-domain | 0.0.0 (traction motor) |
| `harmonics` | DC network + vehicles with the project architecture, EMC requirement sets, FFT of measurements (CSV, .mat of any version, .fig), Line Harmonics Report of the motor converters (EMC model `.simemc`, pulse patterns, every operating point, PDF and Excel) | Frequency, snapshots | 0.0.0 |
| `auxiliaries` | Single-line diagram, load table, modes × cases, load on each converter against its rating, Excel | Balance | 0.0.0 |
| Battery balance | Low-voltage DC network, P/Z/I loads, LVPS rating, autonomy profiles | Balance | planned 0.0.0 |
| `schematics` | Device and wire lists of every car (Excel reader, dataset independent of the source), revisions with the changes between them, network view train → car → group → device, grouped warnings, corrections and cable types, sources and loads with their pins proposed, low-voltage DC network (all contacts closed), voltage at every device and path to the source | DC nodal analysis | 0.0.0 |
| Claude assistant (`mcp`) | Local MCP bridge: Claude (Claude Desktop, Claude Code) reads and changes the open project and runs simtool's own calculations; «Connect to Claude» on the start screen | Uses the other modules | 0.0.0 |

The modules feed each other: a simulation gives the operating points for harmonics and the load profile for the
thermal models; the auxiliary converters of the architecture are the ones of the auxiliary balance.

The requirements of the author are in [`REQUIREMENTS.md`](REQUIREMENTS.md) and `requirements/`, one file per module.

## Roadmap

The first release, **0.0.0** (2026-12-17), covers **Vehicle, Performance and Thermal**
(REQ-GEN-042); Auxiliaries, Battery, Schematics and Harmonics & EMC are inhibited in it (visible as «coming in later
versions», usable only with «Show modules in development» in Settings) and their open requirements go to later
versions.

| Version | Contents |
|---|---|
| 0.0.1 | In progress. **Done:** model library picker grouped by supplier (REQ-VEH-102). |
| 0.0.0 | First release. **Done:** vehicle from the power architecture (layout, car letters, axle masses, motors, brakes, auxiliary converters, modes, power cables); performance (static requirements, routes from Excel, batch of simulation cases, interactive results, PDF and Excel reports); thermal validation of the traction motor coupled with the simulations; auxiliary balance (single-line diagram, load table, modes × cases, Excel and PDF); harmonics and EMC (DC network, vehicles from the architecture, requirement sets, FFT of measurements, Line Harmonics Report, high-fidelity motor converters); Schematics (device and wire lists, network view, corrections, cable types, warnings, revisions, pins proposed, PDF report); Claude assistant (local MCP bridge, «Connect to Claude»); start screen, company theme, guidance inside the app, common PDF and Excel templates, save in the project's own file and autosave, several instances, Windows executable. **Still to do:** every requirement marked «Planned 0.0.0» in `requirements/` (among them: battery balance; transformer and AC networks; L(I) and L(f) of the filters; the summation rule of EN 50728; part of a route, per-case thermal settings, temperature limits, motor cycles, report revisions and full results export in Performance; the open Schematics items) |

Not scheduled yet (requirements still to be defined or not written): thermal models of the converters, chopper,
resistor and friction brake; nonlinear transformer and 4QC with the same fidelity as the motor converters;
time-domain solver (transients, inrush, intermodulation through saturation).

## Decisions

- **Python without licences**, with export to MATLAB (`.mat`) for the existing post-processing.
- **Local web interface** (server on 127.0.0.1 + HTML/JS without external dependencies), in its own window with
  pywebview or in the browser. It works offline.
- **Project files in YAML**, readable and version-controllable; versioned (`format_version`) with automatic
  migration so that files from any earlier version open.
- **Harmonics by snapshots** (fixed operating points), not along the run.
- **Performance by sections between stops** on a distance mesh; scheduled driving by bisection per section.
- **External visual theme:** colours and logo are set in Settings or loaded from `branding/`.
- **3D views with three.js, bundled** (REQ-GEN-080): one file `static/vendor/three3d.js`, loaded the first time a 3D
  view is shown; no network. The vehicle is drawn by `static/js/train3d.js` from its type, layout, architecture and
  livery; where WebGL is missing every view falls back to the 2D drawing.

### 3D library

`static/vendor/three3d.js` is three.js (npm package `three`, r187) with `OrbitControls` and `RoomEnvironment`,
bundled as one classic script that sets `window.THREE`. To rebuild it (only when updating three.js), with Node and
the npm packages `three` and `esbuild`, from an entry file

```js
import * as THREE_ from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
window.THREE = Object.assign({}, THREE_, { OrbitControls, RoomEnvironment });
```

run `esbuild entry.js --bundle --minify --format=iife --outfile=three3d.js`, put back the licence comment at the top
and update the version in `NOTICE` and `vendor/LICENSE-three.txt`.
