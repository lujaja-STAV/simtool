# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased] - 0.0.1 (in progress)

### Added
- **Model library picker grouped by supplier** (REQ-VEH-102): in the traction battery and traction motor forms, «From
  the library of this computer» opens a list with a search box, filter chips (packs / cells), foldable sections per
  supplier, natural order and the key figures of each model (battery: voltage, energy, peak C-rate or capacity; motor:
  pole pairs, traction voltage, pulse patterns). The supplier is the optional key `supplier` of the model file or the
  sub-folder of the library that holds it.
- **MATLAB v7.3 measurement files** (REQ-EMC-012): Measurements opens .mat files of every version, v7.3 (HDF5) included,
  with no conversion in MATLAB (also .h5/.hdf5 files). The same variables as for v7 are offered (vectors, matrix columns,
  structure fields, structure arrays, cells; logical, integer and complex values) and only the chosen ones are read.
  MATLAB objects (timeseries, table…) are named in a warning with how to convert them.
- **More MATLAB files for measurements** (REQ-EMC-013): structure arrays and the 1×1×N values of Simulink (scope
  «Structure with time») in every .mat version, text files written by `save -ascii` (spaces as separator, also named
  .mat) and MATLAB figures (.fig: the X and Y data of each plotted line).
- **Line Harmonics Report** (module in development): summation factor k_i at 95 % or 99.5 % for independent converters
  (REQ-HARM-037) and «Cables: ideal» by default (REQ-HARM-039).

- **EMC model of each motor converter, `.simemc`** (module in development, REQ-HARM-040): a file with the power stage, the
  modulation by fundamental frequency, the pulse patterns, the sampling, the control and the source of the data. It is
  checked completely, kept in the library of the computer and copied into the project. The converter has its own form,
  with its modulation ranges drawn against the fundamental frequency; «Save as .simemc…» makes the file.
- **Pulse patterns as tables of angles against the modulation index** (REQ-HARM-041): paste the table of the supplier
  (degrees or radians, any reference of M) or let simtool calculate the pattern with the least current distortion;
  waveform, spectrum and distortion at every index.
- **Sampling of the references** (REQ-HARM-042): natural, regular symmetrical or asymmetrical, with the calculation delay.
- **Line Harmonics Report at every operating point** (REQ-HARM-043): the whole traction and braking envelope as a cloud of
  points coloured by modulation, with the tolerance of the filter capacitances, the worst case of every band and where it
  happens; then the most critical point in detail. Also in the PDF and Excel reports.

### Fixed
- **Line Harmonics Report, braking at high speed** (REQ-HARM-044): the motor model could take a false operating point beyond
  the pull-out torque, with a stator frequency near zero.
- **Line Harmonics Report, high fidelity** (REQ-HARM-038): exact switching instants (the rounding gave false line currents
  near the resonance of the input filter), programmed patterns and six-step with the right power, and converters, motors
  and input filter solved together to convergence. Checked against the exact solution of the switched circuit; also
  several times faster.

## [0.0.0] - 2026-12-17

### Changed
- The first version is numbered **0.0.0** (was 0.1.0 during development).

### Added
- **Line voltage diagram** (REQ-VEH-101, REQ-PERF-104, REQ-PERF-105): new tab Vehicle → Line voltage with the EN 50163
  thresholds (Umin2…Umax2), the reference (peak traction power at the wheel, calculated or by hand) and four curves in %
  against the line voltage: traction, electric brake to the line, brake chopper and auxiliaries; live diagram with hover,
  checks, typical diagram and paste from Excel. Simulation cases follow it at their line voltages (what the line cannot
  take goes to the chopper, then to the friction brake; the case form shows the %; Case analysis shows where the braking
  energy went). Static requirements have a line voltage each and a view «At every voltage» (also a sheet of the Excel).
  The table «Traction against line voltage» becomes the traction curve (project format 14).
- **Each local build kept as a version** (REQ-GEN-090): `build_windows.bat` also makes `dist\simtool-<version>\` (source code of the
  commit, program folder, setup and VERSION.txt) and its `.zip`, ready to be
  moved by hand to the version-control folder.
- **Language of the interface and of the reports** (REQ-GEN-089): Settings → Language chooses the interface language
  (English by default, Español, Valencià) and, separately, the language of reports and plots (PDF, Excel, PowerPoint,
  plots in the application and saved pictures), or «Same as the interface». The interface changes at once, without
  restarting. Names the user types, units, numbers (decimal point) and project files are never translated.
- **Team chat** (REQ-GEN-087): «Chat» in the top bar (Ctrl+M) opens a side panel to write bugs, improvements and new
  functionality, each message typed and saved as a text file in a shared folder (one .txt per message, named with date,
  time, type and user); unread count, notice of new messages, filters by type, search, project and page attached. When
  the folder is not reachable nothing waits: messages are kept on this computer and sent by themselves later.
  Settings → Team chat chooses the folder (Browse…, Test); a `chat.json` in the company brand folder gives it to everyone.
- **Brand folder inside the installer** (REQ-GEN-088): `build_windows.bat` copies a git-ignored `branding\` folder at
  the root of the working copy next to simtool.exe, so the portable folder and the setup carry the company theme, font
  and team chat folder.
- **Traction against line voltage** (REQ-VEH-100): table of power and effort factors against the line voltage in
  Vehicle → Axles and masses; the motors pull with their maximum power and torque times the factors interpolated at the
  voltage, in the effort curves and in the simulation cases (at the line voltage of the case); empty = no change.
- **Detailed analysis at several line voltages** (REQ-PERF-103): the curves of Static requirements can also be limited by
  the maximum acceleration, show the line current against speed for each voltage and list the factors, the maximum
  line current and the effort, acceleration and current at fixed speeds.
- **Order of the cars** (REQ-VEH-099): ↑ ↓ on each row of Cars (or Alt+↑ / Alt+↓) and «Reverse order» (articulated
  vehicles too, shared bogies kept between the same cars); axle identifiers and every reference follow (wheelsets,
  brakes, components, architecture columns, auxiliaries). The first row is drawn on the right in every drawing
  (side view, 3D, start screen, recent projects, reports, playback, power architecture, auxiliaries, schematics).
- **Plots closer to MATLAB** (REQ-GEN-086): thinner lines, centred bold panel titles, axis limits rounded to ticks.
- **Lighter tables in the PDF reports** (REQ-GEN-085): no coloured header or row shading; black rules above and under
  the header and under the last row.
- **Traction batteries in the 3D train** (REQ-PERF-101): a box per battery on its car; in the 3D playback «by temperature»
  colours them by the cell temperature of the case, with a label.
- **Compare the traction battery with another software** (REQ-PERF-102): Compare › «With another software» accepts
  pasted battery columns (time · power · cell temperature · SOC) and compares them with the battery thermal run of a case.
- **The traction battery wherever the traction motor is** (REQ-PERF-098): own check box «Thermal validation of the
  traction battery» in Simulations › Report; «Battery temperatures» in the parameter sweeps (cell and coolant maxima) and
  the battery parameters that change them can be swept; coolant column and limits on hover in Summary; the start screen
  shows the motor winding or battery cell temperature, whichever is closer to its limit.
- **Each case of the PDF results with the parts of a reference report** (REQ-PERF-100): Timetable (arrivals, running
  times, average speed), Energy calculation (where the net energy goes: wheel, friction brake, gearboxes, motors,
  converters, brake resistors, auxiliaries; net and gross energy per source, regenerated energy, Wh/(t·km); energy flow)
  and Simulation plots: ten plots against time, four per page (speed, tractive effort, travel distance, adhesion
  coefficient, power at the wheel, power of one motor, motor phase current, line power, current and voltage).
- **Company font for the reports and plots** (REQ-GEN-084): Settings › Company theme › «Font of reports and plots»
  takes the .ttf/.otf files of a font, kept on this computer; every PDF report and every plot uses it.
- **Each case on a new page of the PDF report** (REQ-PERF-099, REQ-THERM-053): every case of «Results» and every
  motor or battery thermal case starts at the top of a page, so it is no longer cut across pages.
- **Thermal network of the motor defined in its model file** (REQ-THERM-051): a motor thermal model may hold a section
  `topology` that declares its nodes with mass, its air nodes, the conduction and convection links, the share of each
  loss type in each node, the result temperatures and the initial state (Appendix A.7). The model checker checks it
  completely; results, plots, the Excel, the report, the initial state «every node given» and the advanced settings
  list the nodes and parameters of that model. Without `topology` nothing changes (base network of A.1).
- **Share of the harmonic losses in the rotor versus the stator frequency** (REQ-THERM-052): optional curve
  `rotor_share` ([f1, share]) next to the harmonic loss curves of each pulse pattern; replaces the constant K_HR.
- **Change several simulation cases at once** (REQ-PERF-097): in Simulations › Simulation cases, Ctrl+click,
  Shift+click or Ctrl+A select several cases; the form below then changes all of them in one go (e.g. «Wheels» → New
  in every case). Settings that differ show «(multiple)»; a setting only some cases use («n of m») is written only into
  those. Simulate, do not simulate or delete the selection; one change is one step of Undo; Esc goes back to one case.
- **Choice of the running resistance formula** (REQ-VEH-098): Vehicle › Axles and masses › Running resistance ›
  «Formula»: Davis (A + B·v + C·v², default, as before) or Extended, R = C + C₀·m·g + C₁·m·g·v + C₂·(v+v₀)² +
  C₃·m·g·(v+v₀)² + (Kb/r)·m·g (mass, head wind and curve terms). The card writes the formula out and lists the
  equivalent A, B, C per load case. The Kb/r term replaces the Röckl curve resistance (never both; Röckl can be kept).
  Cases, static requirements, stopping distances, energy balance, sweeps and the report follow the formula; new
  formulas are one entry of `vehicle/resistance.py`.
- **Adhesion on the static or the dynamic mass** (REQ-VEH-096): Vehicle › Axles and masses › Adhesion › «Calculated
  on» chooses, for the whole project, whether the adhesion limit of each axle uses its static mass (default, as before)
  or its dynamic mass (static + rotating): traction, electric and friction brake, cases, static requirements, stopping
  distances and sweeps. The report names the choice.
- **Compare with another software by pasting columns** (REQ-PERF-095): Simulations › Compare › «With another
  software»: copy in Excel the columns of a motor cycle (time · rpm · torque) or a vehicle-level cycle (time · km/h ·
  effort) and press Ctrl+V; headers, units and decimal comma are recognised and can be changed. A motor cycle is turned
  into vehicle speed and effort with the gear ratio, gear efficiency, wheel diameter and motors of the other software.
  Plotted on top of a SimTool case with a table of key figures and differences; the cycles are kept in the project.
- **Several components selected at once in the power architecture** (REQ-VEH-093): Ctrl or Shift + click, Shift +
  drag for a box, Ctrl+A; they move, rotate and are deleted together, and the panel moves them to another car.
- **Car boxes follow their components** (REQ-VEH-094): a component whose car changes goes into that car's column and
  the boxes fit their new components; the cars on the right move along.
- **Several batteries on one ESC** (REQ-VEH-092): each one takes an equal share of the ESC (power and current limit,
  or resistance of the connection box); the thermal validation of the batteries no longer refuses it.
- **Driving «All-out, coasting before braking»** (REQ-PERF-091): give only the speed to coast down to (e.g. 70 km/h);
  the vehicle runs all-out and, before each stop or lower limit, cuts the traction where it can coast down to that
  speed, then brakes normally. The case form draws it with the value typed and shows only the fields of the chosen
  driving; Case analysis and the PDF give the distance coasted, the extra time and the energy saved against all-out;
  the speed can be swept.
- **A welcome screen with life** (REQ-GEN-082): the welcome images fill a band across the whole width, blended into
  the primary colour and slowly drifting (several images take turns); without images the band shows the 3D train of
  the last project. The three actions are cards with icons over the band and the recent projects are cards with their
  3D picture.
- **Vehicle type chosen when the project is created** (REQ-VEH-087…089): Locomotive (single cab, double cab, central
  cab), EMU (metro, single-deck regional, double-deck regional) and LRV (tram-train, low-floor tram), as cards with a
  3D picture; each starts with its typical layout. The layout can now share a bogie between two cars and have modules
  without running gear. Older projects ask for the type once (project format 13).
- **The vehicle in 3D** (REQ-VEH-090, 091, REQ-GEN-080): *Vehicle → Layout* shows a live 3D twin of the vehicle
  (hover details, click a car to select it, motors isolated in a degraded mode, exploded view) and its colours, chosen
  with pickers, presets or found from a side photo on this computer. three.js is bundled; nothing uses the network.
- **3D playback of a simulation case** (REQ-PERF-084): energy flow from the line to the motors and back, motors by
  load or winding temperature, isolated motors, speed curve with a cursor, and another case on the next track.
  The track follows the elevation of the route from its gradients (vertical scale ×1, ×5, ×10) and every stop is
  shown with its platform and name or its signal; the elevation profile is drawn under the speed curve (REQ-PERF-085).
  «Compare with» offers only cases on the same route and shows both on the part where they coincide (REQ-PERF-086).
- **The project's own train** on the start screen, in recent projects and on the cover of PDF reports and the title
  slide of PowerPoint (REQ-GEN-078, 079).
- **Energy strategies edited in the application** (REQ-VEH-079…084): *Vehicle → Energy management* is now an editor in
  four steps, with no file text to write: states as cards with their energy flow (who feeds traction and auxiliaries,
  battery gives / charges / idle), named conditions built from lists («SOC of Traction battery 1 below 80 %», held for a
  time), transitions as a table with priority, protections first and «Return» with hysteresis, and an editable state
  diagram with the check of the strategy (states without exit, switching back and forth, unused conditions; fixes in
  one click) and «Try it». «New strategy…» starts from typical strategies that fit the sources of the vehicle.
- **One state machine for the whole vehicle** (REQ-VEH-085, 086): all the traction batteries run together under one
  state and the conditions read each battery by name; a case can give the line voltage by section (signal `u_line`);
  each state says who feeds the auxiliaries (with traction, line, battery or diesel). With one battery the results are
  those of before.

### Changed
- **The catenary current limit applies to traction only** (REQ-PERF-092): the regenerative braking is limited only by
  the pantographs; the field reads «… in traction» and the report plot shows both limits.
- **Masses per car are read-only** (REQ-VEH-095): calculated from the masses per axle, marked «calculated».
- **Speed limit of a route as one continuous line** (REQ-PERF-093).
- **Sweeps of the running-time supplement or the coasting speed** grey out the cases whose driving does not use them
  (REQ-PERF-094).
- **Thermal is now part of Performance** (REQ-GEN-083, REQ-PERF-087…090, REQ-THERM-050): Performance has tabs and
  sub-tabs: Static requirements (Requirements · Effort curves · Stopping distances), Simulations (Routes · Simulation
  cases · Summary · Case analysis · Compare · Report), Sweeps and Thermal (Settings · External profile). The thermal
  settings of each case are in the case; the temperatures of a case are calculated by themselves in Case analysis, and
  those of all the cases are added to the Summary. The Thermal module and its start-screen card are gone.
- **The guide no longer unfolds when changing page or tab** (REQ-GEN-081): folded or unfolded is one choice for the
  whole application, kept after closing simtool, as are the other settings of this computer (theme, zoom…).
- **Progress bar of the loading screen** (REQ-GEN-071): a thin accent-colour bar that moves smoothly, with a glint
  and the percentage.
- The local build script (`packaging\build_windows.bat`) no longer runs the tests, which GitHub runs on every push;
  `build_windows.bat --tests` runs them first (REQ-GEN-071).
- **Load cycle only per case** (REQ-THERM-049): Thermal → Simulations no longer has a default load cycle; each
  simulation case sets it (default one time, new choice «up to steady state»), and the External profile of the motor
  chooses its own. Older projects copy their Thermal setting into the cases (project format 12).
- **The motor is defined only in the power architecture** (REQ-THERM-047, REQ-VEH-076): the pulse pattern and the
  braking voltage are set in the form of the traction motor (section «Converter and braking»), no longer in Thermal;
  the Thermal tab «Component data» is gone and Simulations keeps only the conditions of the simulation (ambient,
  start, load cycle, step; per case ambient and initial state), with the data of the motor read-only. Older projects
  move their Thermal values into the motors when opened (project format 11).
- Recent projects show the folder of each file under its name, and «×» takes a project off the list (with «Undo»;
  the file itself is not deleted) (REQ-GEN-076).
- The datasheet torque curves of the traction motor are removed: the envelope of three regions is the only torque
  curve (a datasheet table of an older project is dropped at opening, with a note). With a motor model loaded, the
  equivalent circuit for the harmonics comes from the model and its fields are read-only (REQ-VEH-072).
- **Thermal laid out the same for motor and battery** (REQ-THERM-044): the tabs Component data, Simulations and
  External profile have a switch Traction motor · Traction battery at the top; the traction battery uses the same
  layout as the motor and its separate tab is gone. Component data shows the thermal data of the battery model.
- The key-figure strips (route, case, battery and schematics summaries) have their padding again, the value with its
  unit on one line and the same font as the rest (REQ-GEN-073).
- **Wider blue band and simtool icon** (REQ-GEN-074): the menu bar takes the primary colour under the blue title bar;
  the window shows the train icon of simtool, also when started with `python -m simtool`.
- A page that cannot be drawn now says what failed instead of leaving the window blank; errors of the page are shown
  as a notice, and `SIMTOOL_DEBUG=1` allows the developer tools in the window (REQ-GEN-072).
- **Loading screen** (REQ-GEN-071): opening simtool.exe shows a loading screen at once (banner style with the train,
  the version and what is loading) until the application page has loaded in its window.
- **Stopping distances (EN 14531-1)** (REQ-PERF-076/077): static requirement «Stopping distance» (emergency: friction
  brake only; service: electric + friction at the service deceleration) with delay and build-up times; card «Stopping
  distances by mode» in Static requirements: every mode × each speed, limits in red, also in the PDF.
- **Energy-efficient driving (UIC 451-1)** (REQ-PERF-078/079): driving «Running-time supplement» (%): the supplement is
  spent per section where it saves most energy (cruising speed and coasting point); scheduled strategy «Energy-optimal»;
  the supplement can be swept («Energy against supplement…» in the results).
- **Energy balance and service profile (EN 50591 approach)** (REQ-PERF-080/081): per case, where the energy of the
  sources goes (auxiliaries, losses of motor converters, motors and gearboxes, brake resistors, friction brake,
  running resistance, gradients), as a flow diagram and a table with its residual; card «Service profile» with weights
  per case, stabling and yearly kilometres; in the PDF and the Excel.
- **Thermal validation of the traction battery** (REQ-THERM-037…043, REQ-VEH-071): Thermal → «Traction battery»:
  cell and coolant temperatures of every traction battery along the Performance cases (the battery result of each case
  as first cycle) or along an external time – power Excel (template generated); repetition one time, N cycles, up to a
  duration or up to steady state with SOC, cell and coolant carried over and a warning when the SOC is not
  charge-sustaining; per-case ambient and initial cell temperature; temperature limits in the battery form (cell limit
  from the model when empty), red values and «n of N within the limits»; PDF section and Excel sheets after the motor.
- Live field checks: efficiencies in percent (`_pct`) are no longer flagged as per unit (REQ-GEN-062).
- **New start screen** (REQ-GEN-068…070): the project at a glance, with a banner in the theme colour showing the
  vehicle drawing, the key figures and «Continue» to the last page used. Each module has a large card with its state,
  its latest results (requirements met, highest energy and line current, a small chart of the energy per case,
  winding temperature) and links to its pages. Pages fade in when you change page, and the recent projects show a
  drawing of their vehicle.
- **Sweeps, field help, check before issuing, split view and tour** (REQ-GEN-065…067, REQ-PERF-074/075):
  - Performance → «Sweeps»: one parameter (masses or running resistance in %, a datum of the cases or of a component)
    between two values, up to 15 values, on the chosen cases; running time, net line energy, maximum line current and
    winding temperature against the parameter, as plots and a table. The project is not changed.
  - Resting the mouse on a field shows what it means, its unit, its usual range and the standard it comes from.
  - «Generate revision…» first lists what would make the revision wrong (wrong values, cases without route or load,
    requirements without a value, failed or out-of-date results) and what is worth a look, each with «Go to».
  - Split view (View → «Split view», Ctrl+\): the results of the cases, the static requirements or the vehicle
    summary on the right while editing on the left, with «Run again» when they are out of date.
  - Welcome tour of five steps on the example project, offered on the welcome screen and in Help.
- **Checks, history, dark theme, faster runs and PowerPoint** (REQ-GEN-062…064, REQ-PERF-072/073):
  - Every field checks its value as it is typed: red with one line saying what is wrong (negative mass, efficiency
    above 1, comma as decimal separator, not a whole number of vehicles…), amber when unusual. «N values to check» in
    the status bar lists them for the whole project and goes to each one; a run warns first when a value is wrong.
  - History of the changes of the project, kept in the project file: date, user and what changed at each save
    (one entry per working session), with notes. File → «Project history…» shows it with the revisions of the report
    between the entries and «Changes since revision …». Your name for the history in Settings. Project format 10.
  - Dark theme (View → Theme: light, dark, as Windows) and zoom 80–200 % (View → Zoom, Ctrl+= / Ctrl+− / Ctrl+0).
  - Running the cases again simulates only the cases whose data changed; the others are reused (Run → «Run all cases
    again» runs everything). Reports, exports and revisions reuse them too.
  - «PowerPoint…» in Results: a 16:9 deck with the key results and the static requirements as editable tables and the
    speed, energy and effort plots, in the colours of the theme.
- **Daily-use improvements** (REQ-GEN-059…061, REQ-PERF-069…071):
  - Preview of the simulation report as a draft («DRAFT» on every page, nothing stored), shown inside the
    application, with «Generate revision…» from the preview.
  - «Copy» on every table (and Ctrl+C on the table under the mouse) for Excel and Word, and on every plot as an image
    for Word and PowerPoint.
  - A dot on each tab and module card with the state of its calculation: green calculated, amber out of date, red errors.
  - Notes on static requirements and simulation cases, listed in the PDF report and the Excel export.
  - Drag a project, a motor or battery model, or a track data workbook onto the window.
  - «Compare…» in Results: two to four cases side by side with their plots on the same axes, or the results now
    against a stored revision with what changed in the data.
- **Menu bar at the top left** (REQ-GEN-058): File (with the recent projects), Edit (undo / redo with what they
  change, find, preferences), View (start screen, modules, guide), Run and Help (guide, shortcuts, Claude, about), with
  shortcuts, greyed-out items and keyboard access (Alt+letter, arrows, Enter, Escape). Search box in the menu bar.
  Replaces the «File» button of the top bar.
- **User experience review** (REQ-GEN-051…057, REQ-PERF-068):
  - One colour of interaction (the primary colour); green, amber, red and grey always mean passed, warning, error
    and not available. Notices are light cards with an icon by kind; the end of a calculation with failed items is a
    warning, not an error. Evaluations that a page runs by itself no longer show a notice.
  - «Connect to Claude» is a secondary button and the Claude card uses the colours and fonts of the application.
  - Top bar: a «File» menu (New, Open, Open example, Save, Save as, Close project, Settings, shortcuts); «Save» is the
    only filled button. The duplicated «New project» / «Example project» buttons of the start screen are gone.
  - Status bar: one save state with a coloured dot (saved, unsaved changes, not saved to a file yet with «Save…»,
    autosave failed).
  - The guide of a page opens the first time it is visited and is folded afterwards («? Guide» opens it again).
  - Start screen: vehicle name under the project name, key figures on one row, later modules as one line of labels.
  - Static requirements: one readable line per requirement (name, conditions, criterion, value, margin, result);
    click a line to edit it. Simulation cases: read-only rows, everything edited in the card of the selected case.
  - Hover on table rows, short transitions, thin scroll bars, clearer focus on fields.

### Added
- Power architecture: the cars can be resized by dragging the handle on their right edge, and a component dropped or moved into a car takes that car (REQ-VEH-077, REQ-VEH-078).
- **Windows installer** (REQ-GEN-077): every build also gives `simtool-<version>-setup.exe`, which installs simtool
  for the current user without administrator rights, with Start menu and desktop shortcuts and an uninstaller in
  Settings → Apps; running the setup of a newer version updates it in place and keeps the user folder. The release
  attaches it next to the .zip; the local build makes it when Inno Setup 6 is on the computer.
- **Choose which cases are simulated** (REQ-PERF-082, REQ-THERM-046): a «Simulate» check box per case in Simulation
  cases; a case switched off is kept but left out of the runs, results, reports, sweeps and thermal validation.
- **Sweep of the maximum speed of a mode** (REQ-PERF-083): the speed limit of each mode is a sweep parameter (group
  «Modes»), and the sweep shows the maximum speed reached.
- The sweeps plot the maximum rotor temperature next to the winding one; the check box is «Motor temperatures»
  (REQ-PERF-074).
- **Quick build of the power architecture** (REQ-VEH-063): «Quick build» on the Power architecture page (prominent
  while the diagram is empty) draws a complete, connected, typical architecture from the layout in one step: DC or AC
  supply, motored bogies, motor converters per bogie / motor / car, one traction unit or one per motored car, brake
  chopper, auxiliary converters and friction brakes; every component in its car, the same kinds made identical, and
  a live summary of what will be drawn. It replaces the current architecture after a warning and can be undone.
- **Find a component** in the palette of the Power architecture (REQ-VEH-064); families can be folded.
- **Masses per car** (REQ-VEH-067): table car × load case; a car total is spread over its axles; the axle table shows
  the total of each car; «Add load case» says which one it copies.
- **Modes at a glance** (REQ-VEH-068): each mode is a compact row with what fails and what remains (motors in
  traction, regenerative and rheostatic brake, friction brakes, «n of N» in green, amber or red); click to edit.
- **Typical degraded modes in one click** (REQ-VEH-069): one mode per single failure of each motor converter, brake
  chopper, line converter and pantograph, without repeating those already there.
- **Curves in the motor form** (REQ-VEH-070): torque against motor speed and effort at the wheel against vehicle speed,
  with the same model as the calculations, redrawn at each change; the performance data come before the model file.
- **Duplicate a car** in the layout, with its axle masses (REQ-VEH-066).
- **Window frame in the company colours** (REQ-GEN-050): on Windows 11 the title bar and border of the own window
  take the primary colour of the theme (navy by default, white text) and follow changes in Settings; no white flash
  before the page loads.
- **Undo and redo** of every change of the project (REQ-GEN-047): Ctrl+Z / Ctrl+Y and buttons in the top bar whose
  tooltip says what they undo («Undo: delete Motor 2»); typing in a field is one step; 100 steps per session.
- **Command palette and shortcuts** (REQ-GEN-048): Ctrl+K finds pages, components, cases, routes, strategies,
  requirements and actions and goes straight to them; Ctrl+O, Ctrl+Enter (run the page), «?» lists every shortcut.
- **Progress and cancel** of the long calculations (REQ-GEN-049): a panel shows what is being calculated, how far it
  is and the time left, with «Cancel» (the cases already run are kept; a report or an export writes nothing); the
  interface stays usable meanwhile and a notice at the end says how many items have errors.
- **Own file extensions** (REQ-GEN-044): `.simtool` project (self-contained: every model copied in), `.simmot` traction
  motor model, `.simbat` traction battery model, `.simsys` energy strategy. Every file starts with its identifier
  (`format: simtool-project`, `simtool-motor-1`, `simtool-battery-1`, `simtool-strategy-1`) and the type is checked
  from the content: a file of another type gives one error naming both types. Dialogs filter by the extension
  (`.yaml`/`.yml` of earlier versions still accepted); new files, exports and library copies get the new extension.
  Project file format 9. YAML highlighting on GitHub (`.gitattributes`) and in VS Code (`.vscode/settings.json`).
- **Diesel gensets** (REQ-VEH-055…057): new components *Diesel engine* (table of notches: speed, power at the shaft and
  fuel; notch 0 = idle), *Traction generator* (rated power, fixed efficiency) and *Generator converter* (AC/DC,
  efficiency and rating), always chained engine → generator → converter → DC link; the vehicle check reports an
  incomplete chain. The notch table is edited as a table in the form and checked as it is typed.
- **Diesel in the energy management state machine** (REQ-VEH-058): a state runs the diesel off, idle, in a fixed notch
  or following the demand, with a power limit, the order of the sources (line, diesel, battery) and charging the
  battery from the diesel; new signals notch, p_diesel, diesel_on and fuel_l. Braking energy never goes to the diesel.
  A strategy can run without a traction battery (line + diesel). The results, the PDF and the Excel show the notch, the
  power, the fuel and the energy per source; «Export requirements» writes the diesel commands.
- **Power source condition of every simulation case and static requirement** (REQ-PERF-065, 066): Hybrid (the energy
  strategy combines line, diesel and batteries), Electric (line only), ESS (batteries only) or Diesel (gensets only).
  It is a condition of the simulation, not a vehicle mode: the motors pull and brake from the sources of the condition
  and the tractive effort is limited by their power at the DC link (e.g. the maximum acceleration in ESS only).
  Column «Source» in Static requirements and in the cases; shown in the results, the PDF and the Excel.
- **Catenary along the route** (REQ-PERF-067): column `catenary` (yes / no) in the route sheets of the track data
  template; the line gives no power in the sections without catenary (Electric: no line power there; Hybrid: the
  strategy sees `line_available` false). Old files have catenary everywhere.
- **Rotating components and IN/OUT on the ports** (REQ-VEH-059, 060): «Rotate 90°» or the key R; components can be
  connected top to bottom, right to left, bottom to top or left to right, with orthogonal links; every port shows IN or
  OUT in the direction of the power in traction. The ESC (battery IN, DC link OUT) and the traction battery now start
  rotated 180°; projects of format 7 open in format 8 with them rotated, so they look as before.

- **Energy management as state machines** (REQ-VEH-052…054): new page *Vehicle → Energy management* with any number
  of strategies of the vehicle control unit (YAML `simtool-strategy-1`, Appendix B of the vehicle requirements): states
  (line limit, battery discharge/charge/idle, line or battery first, where the braking energy goes) and transitions
  (text formula of the signals SOC, cell temperature, demand, catenary available, speed, position, time, and of the
  parameters; priority). Every state and transition carries its SysFD reference; the file is checked completely and
  nothing changes while any problem is left. Each Performance case chooses a strategy and gives its sections without
  catenary (km); the state machine runs step by step with the battery and the results and the PDF show the state
  along the run, the transitions with their SysFD reference and the energies per state. «Export requirements» writes
  one functional requirement per initial state, state and transition (Markdown and CSV). New from an illustrative
  example or imported from a file.
- **ESC block and batteries in series/parallel** (REQ-VEH-048, 049): new «ESC» component (ESC chopper or connection box) between the battery and the DC link, with its efficiency, rated power, current and voltage limits (the chopper cuts the power over its rating); «Batteries in parallel» and «Batteries in series» per ESC; the icon shows the arrangement (stacked batteries and a «3p × 2s» badge). The DC/DC efficiency of the battery is replaced by that of the ESC. REQ-VEH-050 (strategy) is defined by phases, not coded yet.
- **Traction motor model loaded like the traction battery** (REQ-VEH-046): the form of the *Traction motor* component has
  «Load .yaml model» (thermal network, motor data and harmonic curves). The file is checked completely before anything
  changes (UTF-8, YAML, duplicated and unknown keys, numbers and ranges, curves, the old `f1_Hz`/`patterns` layout) and
  every problem is listed together; the model is copied into the component and the identical motors, kept in the
  library of the user folder (asks before replacing a name), and can be exported or removed. The Thermal page uses the
  same checks. Network parameters missing in the file take the generic values and are reported.
- **Built-in model library** (REQ-VEH-047, REQ-GEN-043): the executable can carry a read-only library of battery and
  motor models (`library/`), listed in the model lists marked «built-in». `packaging/bundle_library.py` fills it at
  build time from the company workspace (git-ignored; stops if any model is unreadable or a name is repeated) and
  `build_windows.bat` runs it. The executable built on GitHub has no models; a build with the library is internal.
- **Towed load for locomotive cases** (REQ-PERF-064): «Towed static mass (t)» and «Towed dynamic mass (t)» in the simulation cases, the static requirements and the settings of the effort curves; the load has its own running resistance (A, B, C in N/kN, multiplied by its weight) in Vehicle → Axles and masses, and is pulled by all the vehicles in multiple traction. No adhesion or braking of the towed stock yet.
- **Traction battery** (REQ-VEH-040…044): new architecture component with «Load .yaml model» (cell or pack,
  format `simtool-battery-1`, Appendix A of the vehicle requirements). The file is checked completely before
  anything changes and every problem is listed together; the model is copied into the component, kept in a library of
  the user folder and can be exported. Inputs outside the file: packs in parallel (Ns, Np for a cell), ageing state,
  initial SOC and temperatures, cables outside the packs, DC/DC efficiency and the cooling (none, ambient or liquid;
  the cooling power has no default and an empty value stops the simulation). After every Performance case the
  battery is calculated with the power of the train (or a share): SOC, voltage, current, losses, temperatures,
  energy, power not served or rejected and warnings; shown in the results and in the PDF report. It does not limit the
  tractive effort yet (REQ-VEH-045).
- Multiple traction: «Vehicles» in the static requirements and in the simulation cases; the motion is that of one vehicle and efforts, line current, power and energies are those of the train; the catenary current limit is of the whole train (REQ-PERF-056).
- Effort curves in Performance → Static requirements, with the acceleration requirements marked, a catenary current limit and one curve per line voltage to check (REQ-PERF-061, REQ-PERF-062).
- **Welcome screen** (REQ-GEN-039): the application opens on a central screen with the version and three choices —
  open an existing project, open the example project, create a new project — and the recent projects; «Close
  project» on the start screen returns to it.
- **Company images on the welcome screen** (REQ-GEN-041): uploaded in Settings (or in «branding/welcome» next to the
  executable), shown large above the product name; never stored in the repository.

- **Bogies in the power architecture** (REQ-VEH-039): a dashed box groups the wheelsets, gearboxes, motors and
  friction brakes of each bogie, from the axle and bogie of the components; double-click its name to rename it.

- **Part of a route** (REQ-PERF-044): «From» and «To» stations per case; the run goes from standstill at «From» to
  the stop at «To», with the timetable counted from the departure at «From».
- **Thermal settings per case** (REQ-THERM-025, REQ-THERM-027): repetition (one time, N cycles, up to a duration) and
  initial state (cold, given winding·yoke·rotor, the 8 nodes) per simulation; shown in the tables, titles and report.
- **Temperature limits of the motor** (REQ-THERM-026, REQ-PERF-046): winding and rotor limits (optional yoke and
  outlet air) stored with the motor; values above them in red, limits as dashed lines, «n of N within the limits».
- **Motor cycles export** (REQ-PERF-047) and **full results export** (REQ-PERF-049): Excel files with one sheet per
  case (time, speed and torque of one motor; every quantity of the run versus time).
- **Revisions of the simulation report** (REQ-PERF-048): every report is a new revision (--, A0, B0…) stored with its
  motor cycles and full results next to the project file; the PDF carries the revision table and the full history
  of changes; revisions can be opened and deleted from the results page.

- **Network model of Schematics** (REQ-SCH-053…061, 063, 064, 066, 067): new page «Network model» to import the file of
  internal connections (validated, previewed and merged), see its coverage against the lists, confirm entries and
  export a review workbook; devices without internal connections listed independently of the sources; «Pins /
  internal connections…» on any device; results state the model used and its unconfirmed entries; a whole vehicle
  (8000 devices, 20000 wires) is handled in seconds.

### Fixed
- Thermal → Simulations: the column «Initial state» is compact, its temperatures inside the cell, and every column of
  the tables «Per simulation» takes the width of its content (REQ-THERM-048).
- Choosing one case in Thermal → Simulations started a run of every case, once per earlier display of the page,
  with a stack of notices: a click now starts its action once, and the same task is never started twice at the
  same time (REQ-GEN-075).
- The columns of the notch table of the diesel engine are aligned with their headers (REQ-VEH-075).
- The outputs of the auxiliary converter are optional and say what they are for (to the battery charger, or the
  battery for an APS with a built-in charger); free, they are no longer listed as unconnected ports (REQ-VEH-074).
- The component palette of the Power architecture was blank (grey bars without icon or name) since the command
  palette shared its style names (REQ-VEH-062).
- Removing a car no longer leaves the components, axles and masses of the next cars pointing to the wrong car: it
  asks first, renumbers every reference and leaves the components of the removed car without car (REQ-VEH-066).
- Masses can be typed on the axles of a newly added car straight away (the axle table follows the layout at once).
- Welcome screen: with many recent projects the logo or the images at the top were cut off and could not be scrolled
  to; the screen now scrolls from the top (REQ-GEN-046).
- The library list of the traction battery (and of the traction motor) went back to «—» after choosing a model, so the
  model looked lost; it now shows the model loaded (REQ-VEH-061).
- «Traction» of the static requirements above 1 p.u. (used as a number of vehicles) doubled the acceleration; it is now refused, use «Vehicles» (REQ-PERF-056).
- **Report revisions in the browser** (REQ-PERF-050): «Export report» no longer asks again and again to save the
  project when simtool runs in the browser; the revisions then go to the user folder (report_revisions).
- **Faster report revision** (REQ-PERF-051): «Generate revision» returns once the PDF and the motor cycles are written;
  the full results workbook is written afterwards in the background («Results: writing…») and faster.
- **Choose the files of a revision** (REQ-PERF-053): the PDF is always written; motor cycles and full results only
  when ticked in the confirmation (off by default, last choice remembered).
- **One folder per revision** (REQ-PERF-054): «Rev --», «Rev A0»… inside the folder of the revisions, with the files
  chosen for each.
- **Thermal repetition in the simulation cases** (REQ-PERF-057, REQ-THERM-028): group «Thermal» of each case in
  Performance → Simulation cases; Thermal → Simulations shows it read-only, with the settings and the per-simulation
  table side by side.
- **Faster PDF report** (REQ-PERF-058): the plots of each case are drawn from one point per second (peaks kept) and
  the figures are drawn in parallel on several cores.
- **Thermal section of the report** (REQ-THERM-029, REQ-THERM-030): short subsection titles («Motor temperatures
  C-01») with the data of the simulation as text; the table of maximum temperatures has five columns.
- **Report: axle masses and overview** (REQ-PERF-059, REQ-PERF-060): a table with the mass of each axle per load
  case (and its rotating mass); the overview table of the cases defines them (route, load, mode, driving, electric
  brake) without results.
- **Fixed time step of the Excel exports** (REQ-PERF-052): full results one row every 4 s, motor cycles every 2 s
  (values interpolated); about 20 times smaller files.

### Changed
- The guide of the Power architecture page has the four steps needed to build a vehicle; the details moved to «How
  it works» (REQ-VEH-065).
- Thermal → Motor data no longer chooses, imports, exports or removes motor models: the model of every motor is
  defined only in its form in the power architecture; the thermal page shows it read-only with «Edit in the power
  architecture» (REQ-THERM-035).
- Thermal → Motor data is read-only for the motor: the Excel loss-data template, its import, the default data and
  their removal are gone (the `.simmot` model holds the same data and the thermal network); the temperature limits
  are entered in the form of the traction motor in the power architecture, shared by the identical motors
  (REQ-THERM-036).
- **Unused components removed from the power architecture** (REQ-VEH-051): main circuit breaker (HSCB), fuse,
  disconnector / switch, main contactor, pre-charge contactor, pre-charge block, control unit and energy storage
  (supercapacitors) are no longer in the component palette. None of them changed any result. Projects that still
  contain them open normally: the components are dropped, a series component (breaker, fuse, contactor…) is replaced
  by a direct connection so the circuit stays connected (the cable of its connection is kept), and the opening notes
  list what was removed. The file on disk is not changed until the project is saved.
- Layout of the effort curves: settings in a two-column card, compact table of line voltages, distinct colours per voltage (REQ-PERF-063).
- The page «Effort curves» of Vehicle is removed (now in Static requirements, without motor envelopes) (REQ-PERF-061).
- **First release: Vehicle, Performance and Thermal** (REQ-GEN-042): the modules are shown in this order; Auxiliaries,
  Battery, Schematics and Harmonics & EMC are inhibited («Coming in later versions» on the start screen), usable only
  as a preview with «Show modules in development» in Settings.
- **Schematics imports only the wiring model** (REQ-SCH-069): one YAML file with the cars, devices, wires and internal
  connections, produced from the schematics and the lists outside simtool; checked before import, it creates a
  revision of the lists and merges its internal connections into the network model. The Excel lists are no longer
  imported in the application.
- **Editing in a window** (REQ-GEN-040): the right panels of the power architecture, the auxiliary single-line diagram
  and the harmonics network show the selection read-only with an «Edit» button; «Edit» or a double-click opens a
  window with the fields, which apply as before.

### Fixed
- **Car columns of the power architecture** (REQ-VEH-037): the diagram always shows one column per car of the
  layout (drawn again when the cars change, renamed when a car is renamed); components with no car and no
  connection go to a marked «No car» column.

## Development before the first release

Notes kept from development builds made before any version was released. The numbers were internal
build numbers, not released versions; the first released version is 0.0.0.

### Development build 0.5.0 (2026-11-23)

#### Added
- **High-fidelity motor converters in the harmonics and EMC analyses** (REQ-HARM-025…036): every motor converter is a
  source of its own, through its own path of the input circuit (its line filter, capacitors with ESR and ESL, cables,
  shared elements), with its own operating point. Its DC current is synthesised in the time domain: modulation table
  by fundamental frequency (asynchronous SVPWM, sinusoidal PWM with or without third harmonic, DPWM0/1/2/MAX,
  synchronous PWM, programmed patterns, six-step; two-level and three-level NPC), dead time, semiconductor drops,
  minimum pulse, and the real motor currents with their ripple from the equivalent circuit of the induction motor
  (slip per spectral line), with the current control. The operating point comes from the motor model (field
  weakening, voltage limit, traction and braking). Converters combine at the pantograph by carrier relationship
  (independent, carrier groups with interleaving, worst case). The converters are also constant-power loads within
  their control bandwidth, with a stability check of the input filter; the converter–DC-link interaction can be
  iterated. Checked against analytic solutions (double Fourier for six modulations, six-step ripple, dead-time
  lines, transfer per converter, constant-power damping).
- Line Harmonics Report on that model: per-converter source, H(f) and contribution; converters out of service; voltage-
  source representation (REQ-HARM-013); **worst case over the traction and braking envelope**; **line current along a
  Performance case** (spectrogram); **validation against a measurement per band and fitting** of the uncertain
  parameters, kept as a named set. The earlier model stays as «manual operating point».
- Vehicles of the harmonic network can inject the emission of their motor converters (Norton equivalent).
- Converter data in the motor converter form (section «Harmonics: converter», with the modulation table) and the
  equivalent circuit of the motors (section «Harmonics: equivalent circuit»; empty fields from the thermal motor data).
- **Identical components** (REQ-VEH-036): components of one type declared identical are edited once; name, car, axle,
  tags and position stay per component; marked «=» in the diagram; made consistent at opening.
- **Several simtool instances**, one project each (REQ-AST-017…021): `simtool app --headless --instance <name>
  --project <file>`, `simtool instances --json` (or `simtool-mcp.exe --list-instances`), `simtool stop --instance
  <name>`, bridge per instance (`--instance` or `SIMTOOL_INSTANCE`); a headless instance saves Claude's changes to its
  file and can be watched in the browser at its address.
- **Schematics: complete the network** (REQ-SCH-047…052): role of every device (pass-through, load, source, black box,
  ignore) with generic pin-pair rules (poles, auxiliary and changeover contacts, coils never, terminals, mating
  connectors), blocking devices ranked by what they cut off and taught by click for the device, its part number or
  its class, circuits from the sources with a simplified view, guided steps with the coverage, loads proposed.
- **Schematics ↔ vehicle model** (REQ-SCH-016…018, 022, 023; REQ-VEH-025…027, 029, 032): link proposals, consistency
  check with «add to the vehicle model», wiring resistance of the connections with its origin, AC loads for the
  auxiliary balance (REQ-AUX-033), power cables linked to physical cables or wires of the wire list (picker «same as
  schematic cable…», proposals, update on every revision, broken links keep their last values). Schematics PDF report
  (REQ-SCH-020).
- Complete power schematic (REQ-VEH-023/024): fuse, disconnector, main contactor, pre-charge contactor and resistor,
  battery distribution and control unit; switching components are ideal connections and pre-charge components have
  no electrical effect.
- Performance report (REQ-PERF-039…043): coloured timetable differences, track data section with only the plots and
  the stations, traffic-light and crossing tables only when a case stops at them, cases moved up and down.

#### Changed
- The shield capacitance of power cables enters the harmonics vehicle model, half at each end (REQ-HARM-023).
- Thermal section of the report without the table of every node (REQ-PERF-039).

#### Fixed
- Terminal boards no longer short-circuit different potentials: only the pins of the same terminal are joined
  (REQ-SCH-046). The example lists always offer their sources and loads (replace, add or keep, REQ-SCH-045).

### Development build 0.4.0 (2026-11-20)

#### Added
- **Claude assistant** (REQ-AST-001…016): simtool can be connected to Claude Desktop or to Claude Code (VS Code
  extension or command line) through a local MCP bridge (`python -m simtool.mcp`, `simtool-mcp.exe` in the executable
  folder). Claude works on the project open in simtool, the same one the user sees: it reads it, changes values in
  one validated step and runs simtool's own calculations (vehicle, performance cases, auxiliary balance).
- Changes made by Claude appear in simtool within a couple of seconds with a notice and an **Undo** button, and follow
  the normal save and autosave. Changes based on an outdated revision of the project are refused; the user's edits
  always win.
- **Connect to Claude** on the start screen (header button, «Claude assistant» card, optional step in «Getting
  started»): finds Claude Desktop and Claude Code, adds or removes only the `simtool` entry of their configuration
  file with a backup copy, and keeps it up to date when a new version is unzipped elsewhere. The status bar shows
  when Claude is connected.
- Optional dependency `claude` (`pip install -e ".[claude]"`) for the bridge when running from the source code.

#### Changed
- The executable carries version information (product, version, description), the release workflow compiles the
  PyInstaller bootloader instead of using the prebuilt one, and each release zip comes with its SHA-256
  (REQ-GEN-029): fewer antivirus false positives. Code signing still needs a certificate.
- Roadmap: 0.4 is dedicated to the Claude assistant; the former 0.4 and 0.5 contents move to 0.5 and 0.6.

### Development build 0.3.5 (2026-11-19)

#### Fixed
- **The executable no longer closes with «Failed to resolve Python.Runtime.Loader.Initialize»** when the own window
  cannot start on Windows (pythonnet / .NET runtime blocked or missing): the application opens in the browser instead.

### Development build 0.3.4 (2026-11-18)

#### Fixed
- **Vehicle input circuit follows the topology drawn in the power architecture** (REQ-HARM-024). Line filters,
  DC links and line-side cables are no longer added by type: the circuit between the pantograph and the DC bus is
  solved as a network from the actual connections (series, parallel, mixed). Two identical 3 mH / 9 mF filters drawn
  in parallel now give 1.5 mH, 18 mF and a resonance of about 30.6 Hz (before: 6 mH, 18 mF, 15.2 Hz).
- The impedance of the vehicle, the transfer function and the resonance used by the Line Harmonics Report and by the
  network analysis come from the same circuit; DC-side cables are included as series branches.

#### Added
- The Vehicle impedance page lists how the equivalent values were obtained (series/parallel steps) and warns about
  elements not connected to the pantograph and about circuits that do not reduce to a single stage (values are then
  indicative; the impedance is still exact).
- Tests against analytical solutions for series, parallel and mixed arrangements (`tests/test_input_circuit.py`).

### Development build 0.3.3 (2026-11-18)

#### Added
- **Stop type «crossing»** in the track Excel (REQ-PERF-038): own default standstill in the Settings sheet («Default
  standstill at crossings (s)», equal to the traffic-light one when absent), `dwell_s` per row, marker in the route
  figure; any other `stop_type` is still an error and the message lists the three valid types. The example route has a
  crossing.
- **Stop at traffic lights and at crossings, per case** (REQ-PERF-037): two check boxes in the case table and in the
  case settings. Unchecked, the vehicle runs through the stops of that type with no braking and no standstill. Both are
  checked by default, also for projects of earlier versions; they appear in the «Simulation overview» of the report.
- **Static requirements in the simulation report** (REQ-PERF-035): a section of its own after «Vehicle performance»
  with every requirement (type, conditions, required and achieved value, margin, pass/fail in colour), the number of
  requirements met and acceleration curves with the required points marked. Always included.
- **Schematic device tags** on the components of the power architecture (REQ-VEH-025): optional list in the component
  form, a small dot with the tags in its tooltip on the diagram. Project file format 7 (older files open with empty tags).

#### Changed
- **Timetable tables list stations only** (REQ-PERF-034), on the results page, in the PDF and in the Excel export: no
  «Type» column; a row goes from one station to the next and its actual time includes any standstill at traffic lights
  or crossings in between. The target is always the timetable one (scheduled arrival at the destination minus scheduled
  departure from the origin), also when the case drives all-out; a station without a scheduled time does not end a row.
- **Times as hh:mm:ss everywhere** (REQ-PERF-036): results page, PDF report and Excel exports; differences keep their
  sign (`+00:14:50`, `-00:00:03`). Inputs in seconds are unchanged.

### Development build 0.3.2 (2026-11-18)

#### Added
- **Library of motor thermal models** (REQ-THERM-024): a whole motor thermal model (thermal network and motor data
  with the harmonic curves) is imported from a YAML file in Thermal → Motor data, kept in the user folder and chosen
  per motor (and the identical ones); its data are copied into the project. The model of a motor can be exported to
  the same file. The advanced network settings apply on top of the chosen model.

#### Fixed
- Thermal: a load cycle repeated up to a duration is cut at the last point within it, without an interpolated
  end point (Appendix A.4).

### Development build 0.3.1 (2026-11-18)

#### Added
- Static requirement «Time to reach a distance»: time to cover a given distance at full effort, from standstill or
  from a given speed, per load case, gradient and mode (REQ-PERF-033); example requirement P-08.
- Timetable tables of every case: scheduled arrival, actual arrival and difference at each stop (REQ-PERF-032).

#### Changed
- **Thermal model of the traction motor: exactly the earlier model of the author (Appendix A of the thermal
  requirements)** (REQ-THERM-016, 017, 018, 020): 8 nodes with mass and 2 air nodes without mass, no frame-to-ambient
  path, yoke–outer air, heat exchanger and rotor core–frame links, ventilation 2·W·(T_AE − T_a), outlet air
  2·T_AE − T_a; field-oriented losses with minimum-loss flux among 71 candidates, field weakening by frequency ratio
  (braking voltage per simulation), copper losses with the temperature of their node at the start of each step;
  losses on a 0.25 s grid averaged over the integration step (default 2 s); initial temperatures from winding, yoke
  and rotor, or the eight nodes given. Parameters with the names of the model; new motor data template; the
  defaults file has a `network` and a `motor` section and the example project takes its motor from it when present.
  The loss-map and voltage-limit alternatives are withdrawn.
- **Routes: the scheduled time of a stop is the timetable arrival counted from the departure at the first stop,
  dwells included** (REQ-PERF-032; column `scheduled_time_from_start_s`). Scheduled driving aims at the absolute
  timetable: a late arrival leaves less time to the next sections, which recover the delay; a section without a
  target shares the time to the next stop with a target. Track Excel files and projects of earlier versions are
  converted (cumulative running times and dwells) with a notice.
- Project file format 6 (timetable times from the start; thermal settings and motor data of the new model; the motor
  data of 0.3.0 are removed with a notice).

#### Fixed
- Scheduled times of the track Excel were read as running times from the previous stop (REQ-PERF-032).

### Development build 0.3.0 (2026-11-17)

#### Added
- **Thermal validation of the traction motor** (REQ-THERM-001…022): thermal network of a self-ventilated motor (8
  nodes with mass, inner and outer air, outlet air temperature) driven by the losses of the motor along every
  Performance case (the efforts of the run shared out over the motors that pull or brake in that mode) or along an
  external time–speed–torque profile from Excel. Ambient and pulse pattern per simulation, cold or given start,
  cycles or a duration, integration step. Results: maximum temperatures per case, curves of every node, losses by
  type; a section in the Performance PDF report (check box) and an Excel export.
- Motor loss data in the traction motor component, saved with the project (REQ-VEH-011, REQ-VEH-035): Excel template
  of the application (equivalent circuit, magnetising curve, iron, friction, additional and harmonic losses per pulse
  pattern, or a loss map), import into one motor or all the identical ones, efficiency map and losses along the torque
  envelope as a check. Losses from the equivalent circuit with minimum-loss flux and field weakening (traction and
  braking voltage), copper losses at the temperature of their nodes, overload correction of the harmonic losses.
- Thermal-network parameters preconfigured from a local defaults file outside the repository (generic illustrative
  values without it), changed only in a hidden advanced page with «restore defaults» (REQ-THERM-018, 021).
- **Save in the project's own file** (REQ-GEN-036): Save (Ctrl+S) writes back to the file the project was opened
  from or saved to; Save as… (Ctrl+Shift+S) chooses another file; native dialogs in the desktop application; the
  file is written whole or not at all, with one backup `<file>.bak` of the state before the first overwrite of each
  session; recent projects reopen their own file.
- **Autosave** (REQ-GEN-037): the project is saved to its file a few seconds after each change (check box in the
  status bar, remembered on this computer); a project without a file keeps a recovery copy, offered at the next
  start after a crash or a closed window.
- Schematics, usable in one version (REQ-SCH-035):
  - network view unfolding train → car → zone or SIGNAL group → device, lines coloured by SIGNAL group with a legend
    and filter, islands and open ends marked, search by tag or wire name, voltages and currents after a calculation
    (REQ-SCH-038);
  - warnings grouped by kind, errors first, with where each one is fixed (in simtool, with a button to the place, or
    in the schematic), acknowledgement of items or kinds with a note, filter to the calculated network, Excel for the
    schematic team (REQ-SCH-034);
  - corrections of single wires and devices kept in the project, never in the lists (REQ-SCH-039), and the cable type
    library keyed by the full CABLE TYPE text, shared with the vehicle model (REQ-SCH-040);
  - sources and loads chosen by device with their + and − pins proposed from the wire list, from the table or the
    network view; pins not in the wire list are errors (REQ-SCH-032, 043);
  - changes of a new revision against the previous one (wires and devices added, removed, changed; corrections
    discarded when the Excel brings a value) (REQ-SCH-019);
  - voltage at every device of the calculated network (REQ-SCH-042); device classes found in the lists without a
    library entry, added in one step (REQ-SCH-033);
  - reader separated from the rest: the Excel lists become one dataset (REQ-SCH-036);
  - the example project has Schematics data: two cars, inter-car wires, a cable type completed by hand, a source,
    six loads, two scenarios, a correction and deliberate problems to try the warnings (REQ-SCH-044).
- Measurement FFT: maximum frequency shown in the spectrum plot (REQ-EMC-011).

#### Changed
- Project file format 5 (thermal settings, motor loss data, Schematics without contact states); older files are
  converted when opened.
- Schematics: every contact, relay, contactor, switch and fuse is closed (no states per scenario, REQ-SCH-041); no
  fuse or ampacity check, the current of every wire is for information (REQ-SCH-042). Device classes match the library
  ignoring case, spaces and a final plural S; the example library uses the plural classes of the real lists
  (REQ-SCH-033). Shield wires mark their cable as shielded (REQ-SCH-027).

#### Fixed
- Schematics: the headers of the sources and loads tables are aligned with their values (REQ-SCH-031).
- The executable ships the example component library of Schematics.

### Development build 0.2.0 (2026-11-17)

#### Fixed
- A new project draws the power architecture top to bottom, like every other project; projects saved without the
  drawing mode open top to bottom too (REQ-VEH-021).
- Measurement import (REQ-EMC-010): CSV files with CR-only line endings, a UTF-8 BOM, tab separators or decimal comma
  load correctly; a .mat file never goes to the CSV reader; every error names the file, its size and the reason.

#### Changed
- Project file format 4 (car letters, cable settings); older files are converted when opened.
- Figures in the PDF reports are embedded at their full resolution.
- Default theme with the company palette: accent #A8AD00 and plot series in the company colours.
- Measurement files of any size: the file is loaded once (in the desktop application it is read in place, without
  copying it) and only the variables chosen as time vector and channel are read; progress is shown while loading.

#### Added
- Catenary capacitance to earth C' per km on the network page, distributed along the line (REQ-HARM-014).
- Icon of `simtool.exe`: a generic train in the company palette; the company logo uploaded in Settings is also the
  icon of the page in the browser (REQ-GEN-035).
- Auxiliary balance report (PDF) on the common template: converters, single-line diagram, loads, modes and cases,
  results of every mode × case with a chart against the rating, warnings and conclusion (REQ-AUX-031).
- Power architecture diagram in the simulation report, on its own landscape page after the overview, with the full
  names of the components; a check box leaves it out (REQ-PERF-030).
- **Schematics** module (part 1): import of the device list and the wire list of every car (Excel, recognised by
  their headers), cars joined into one vehicle (inter-car wires counted once), import report, revisions, validation
  (lengths, cross-sections, unknown devices, floating nodes, islands, library), SIGNAL classes and zones, component
  library of internal connections, sources, loads (P / Z / I) and scenarios, DC nodal analysis of the low-voltage
  network, devices by voltage drop, wires by current, path from a device to its source with the drop of every wire,
  Excel export. The imported lists stay in the user folder, never in the project file (REQ-SCH-001…015, 020, 024…028).
- Schematic car letter of every car (A, B, C…), unique, editable on the Layout page (REQ-VEH-034).
- Power cables in the power architecture: a connection can be a cable (type from the cable library, length,
  conductors in parallel, poles, return conductor), labelled on the diagram, with its equivalent R, L and C per pole
  and of the loop; R' corrected to the operating temperature, one average L' for the project. Line-side cables enter
  the vehicle input impedance of the harmonics module (REQ-VEH-028, 029 b, 030, 031, 033).
- Cable library in Settings: generic example types plus your own types, kept on this computer (REQ-VEH-030).
- K_AUX contactors anywhere in the auxiliary network: between two buses, on a main bus between two cars, or on the
  feeder of a sub-bus, a load or a group. Loads cut by an open K_AUX are *disconnected* (on purpose, greyed out,
  information only); loads that reach only converters out of service are *unfed* (warning) (REQ-AUX-021, REQ-AUX-024).
- Bookmarks in every PDF report (sections and subsections, nested), and clickable entries in the table of contents
  (REQ-GEN-034).

### Development build 0.1.0 (2026-11-17)

First release. It consolidates all the development done before the repository was reset (pre-release
numbering 0.1–0.5.1, no longer used).

#### Added
- **Vehicle:** layout (cars, bogies, axles) drawn on the first screen; masses and dynamic masses per axle and load
  case; power architecture as a drag-and-drop diagram with typed ports, laid out top to bottom by car; traction
  motors with constant torque, constant power and breakdown regions (traction, brake and boost curves); friction
  brakes per bogie; auxiliary converters; normal, degraded and boost modes derived from the architecture; effort
  curves.
- **Performance:** static requirements per mode; routes from an Excel workbook (one sheet per route, stations,
  traffic lights, dwell times and customer times); batch of simulation cases with all-out or scheduled driving
  (coasting or reduced effort), regenerative or rheostatic braking, brake blending, line voltage, current,
  acceleration, deceleration and jerk limits, constant or variable auxiliaries; results page with interactive
  plots and timetables; simulation report in PDF with fixed contents; Excel export.
- **Auxiliary balance:** single-line diagram from the auxiliary converters of the architecture (buses across the
  cars, K_AUX couplers, groups, sub-buses and transformers); load table; modes × cases; load on every converter
  against its rating; Excel with a summary and one sheet per combination.
- **Harmonics and EMC:** DC network by distance, DC load flow, harmonic analysis and impedance scans (impedance or
  admittance, log-log or dB); vehicles on the network share the project architecture; EMC requirement sets loaded
  from library files; evaluation of the model and of measurements (FFT of CSV or MATLAB .mat files); Excel export;
  **Line Harmonics Report** of the propulsion inverters (SVPWM spectrum through the input filter of the vehicle,
  against the line-current limits, with a measurement overlaid; PDF and Excel).
- **Platform:** one YAML project file with a versioned format and automatic migration; start screen; company logo
  and colours set in Settings and used in every plot and report; guidance inside the application; common template
  for every PDF report and every Excel export; plot style with the logo as watermark; local web interface in its
  own window; Windows executable built by GitHub Actions when a version tag is created.
