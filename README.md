# simtool

Platform for electrical modelling of railway vehicles: one model of the vehicle and of the network, defined once,
and analysis modules that work on it.

**Version 0.1.0 (in development, not released yet).** One vehicle from the power architecture (layout, car letters, axle masses, motors, brakes,
modes, power cables), performance simulation of many cases in batch with interactive results and a full simulation
report, **thermal validation of the traction motor** along every simulation, auxiliary balance per converter for
every mode and case with its PDF report, harmonics with the project vehicle, EMC requirement sets, the Line Harmonics
Report of the propulsion inverters, and **Schematics**: the device and wire lists of every car turned into a network
you can see, correct and calculate, with the voltage at every device and the wire that causes the drop. Projects are
saved in their own file, with autosave. Battery balance on hold. The company logo is uploaded in the application and
appears in every plot and report.

![Start screen](docs/img/home.png)

## What it does today

- **Vehicle:** layout (cars, bogies, axles) drawn on the first screen; masses and dynamic masses per axle and load
  case; power architecture as a drag-and-drop diagram with typed ports; traction motors with constant torque,
  constant power and breakdown regions (traction, brake and boost curves, optional datasheet table); friction
  brakes per bogie; auxiliary converters; normal, degraded and boost modes derived from the architecture; power
  cables on the connections (cable library, equivalent R, L, C; line-side cables in the harmonics input impedance).
- **Performance:** static requirements per mode; routes from an Excel workbook (one sheet per route, stations,
  traffic lights, dwell times and customer times); batch of simulation cases with all-out or scheduled driving
  (coasting or reduced effort), regenerative or rheostatic braking, brake blending, line voltages, current limits,
  acceleration, deceleration and jerk limits, constant or variable auxiliaries; results page with an interactive plot and timetables (arrival at each stop,
  target vs actual running time); simulation report in PDF with fixed contents; Excel export.
- **Auxiliary balance:** single-line diagram top to bottom from the auxiliary converters of the architecture
  (buses across the cars, K_AUX contactors anywhere in the network, groups, sub-buses and transformers); load table
  with units per car, P, cos φ, S, Q and utilisation factors per car; modes (converters out, K_AUX states) × cases;
  fed, disconnected and unfed loads; load on every converter against its rating; Excel and PDF report.
- **Harmonics and EMC:** DC network by distance with simple line fields, DC load flow, harmonic analysis, impedance
  scans; the vehicles on the network share the project architecture; EMC requirement sets loaded from library
  files; evaluation of the model and of measurements (FFT of CSV or MATLAB .mat files); Excel export. **Line Harmonics
  Report:** SVPWM spectrum of the propulsion inverters through the input filter of the vehicle, against the
  line-current limits, with a measurement overlaid; PDF and Excel.
- **Thermal validation:** loss data of the traction motor imported from the Excel template of the application
  (equivalent circuit or loss map, harmonic losses per pulse pattern) with an efficiency map as a check; thermal
  network of the motor (8 nodes with mass, inner and outer air) driven by every Performance case or by an external
  time–speed–torque profile; ambient and pulse pattern per simulation, cycles or a duration; maximum temperatures,
  curves of every node and losses; a section in the simulation report and an Excel export.
- **Schematics:** device list and wire list of every car (Excel), joined into one vehicle; revisions with the
  changes between them; network view from the train down to every device, coloured by SIGNAL group, with islands
  and open ends marked; warnings grouped with where each one is fixed, accepted with a note, exported for the
  schematic team; corrections and cable types completed in the application; sources and loads chosen by device with
  their pins proposed; DC nodal analysis of the low-voltage network; voltage at every device, wires by current, path
  from a device to its source with the drop of every wire; Excel export. The lists stay on the user's computer.
- **Reports:** every PDF on one template, with bookmarks and clickable contents; diagrams drawn by the application
  on their own landscape page.
- **Project:** one YAML file, versioned; projects saved with earlier versions open with automatic conversion.
  Save writes back to the project's own file (whole or nothing, one backup); autosave a few seconds after each
  change, and a recovery copy for projects not yet saved.

| Auxiliary diagram | Auxiliary results |
|---|---|
| ![Auxiliary diagram](docs/img/aux_diagram.png) | ![Auxiliary results](docs/img/aux_results.png) |
| **Power architecture** | **Effort curves** |
| ![Architecture](docs/img/architecture.png) | ![Effort curves](docs/img/effort_curves.png) |
| **Routes** | **Simulation cases** |
| ![Routes](docs/img/routes.png) | ![Cases](docs/img/cases.png) |
| **Simulation results** | **Harmonics and EMC requirements** |
| ![Results](docs/img/results.png) | ![Harmonics](docs/img/harmonics.png) |
| **Schematics: path to the source** | **Schematics: network view** |
| ![Schematics results](docs/img/schematics_results.png) | ![Schematics network](docs/img/schematics_network.png) |
| **Thermal: motor loss data** | **Thermal: motor temperatures** |
| ![Thermal motor](docs/img/thermal_motor.png) | ![Thermal results](docs/img/thermal_results.png) |

## Use

### Windows executable

Download `simtool-X.Y.Z-windows.zip` from the **Releases** section of the repository, unzip it and open
`simtool.exe`. It does not need Python. The folder also holds `simtool-mcp.exe`, the bridge started by the Claude
applications (see Claude assistant below); it is not opened by hand.

### With Python (3.10 or later)

```bash
pip install -e .            # or: pip install -e ".[app]" for an own window (pywebview)
simtool                     # opens the application
simtool app --browser       # opens it in the browser
simtool run case.yaml       # harmonics case from the command line, results in results_<case>/
```

On Windows with only Python and the dependencies installed: `packaging\simtool.bat`.

### Claude assistant

simtool can be connected to Claude (Claude Desktop, or Claude Code in VS Code): Claude then reads and changes the
project open in simtool and runs simtool's own calculations, and every change it makes appears in simtool with an
**Undo** button. Use **Connect to Claude** on the start screen, then restart the Claude application. simtool must be
open while Claude works with it. Running from the source code, the bridge needs the optional `mcp` package:
`pip install -e ".[claude]"`. Use it only with data your company allows to be sent to Claude. Details:
[docs/requirements/assistant.md](docs/requirements/assistant.md).

Several instances can run at the same time, one project each, for example one Claude agent per project:

```bash
simtool app --headless --instance p1 --project p1.yaml   # no window; prints its address (open it to watch)
simtool instances --json                                 # running instances: name, project, address, version
simtool mcp --instance p1                                # bridge of that instance (or SIMTOOL_INSTANCE=p1)
simtool stop --instance p1                               # stops it; its project is saved
```

With the executable, the list is printed by `simtool-mcp.exe --list-instances` (it has a console; `simtool.exe` has
none).

### Company theme (logo and colours)

The colours of the company palette are the default theme. The company logo is uploaded in **Settings** (start
screen), where the company name and the colours can be changed too; it appears in the application, every plot, the
PDF reports and the Excel exports. Logos are never stored in the repository. They are stored on the computer (`%APPDATA%\simtool` on Windows, `~/.config/simtool` elsewhere), not
in the projects, and the theme can be exported to a file and imported on another computer. A `branding/` folder next
to the executable still works, as in [branding.example/README.md](branding.example/README.md).

## Development

```bash
pip install -e ".[dev]"
pytest                                   # tests
pyinstaller packaging/simtool.spec       # local executable (on Windows: packaging\build_windows.bat)
```

Versions: see [CHANGELOG.md](CHANGELOG.md). When a `vX.Y.Z` tag is created, GitHub Actions builds the Windows
executable and attaches it to the release.

Documentation: [platform and plan](docs/PLATFORM.md) · [requirements](docs/REQUIREMENTS.md) ·
[harmonics module](docs/ARCHITECTURE_harmonics.md).

## Structure

```
src/simtool/
  core/        project file (versioned), component library, units, impedances, Excel
  vehicle/     the vehicle from the architecture: layout, motors, powertrain graph, capability per mode
  performance/ static requirements, track Excel, route simulation, batch of cases, reports
  harmonics/   network, substations, vehicle, harmonic and DC solvers, EMC requirements, measurements
  app/         local server, API and the user interface (static/)
  examples/    example project
tests/         tests against analytical solutions, application tests and files of earlier versions
packaging/     PyInstaller and Windows scripts
```

---

© 2026 the author. All rights reserved. See [NOTICE](NOTICE).
