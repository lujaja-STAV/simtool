# simtool — instructions for Claude

Company platform for electrical modelling of railway vehicles. Read
`docs/REQUIREMENTS.md` and the module files in `docs/requirements/` (what the author asks for; read them before
planning each version), `docs/PLATFORM.md`
(vision, modules, roadmap) and `docs/ARCHITECTURE_harmonics.md` (network model).

## Content rules (important)

- **No customer or project data in the repository:** no names of real vehicles or projects, and no parameters,
  measurements, schematics, reports or limits taken from internal documents. Examples and test data are always
  generic and illustrative; standards only if public.
- **No logos in Git:** the company logo is uploaded by each user in Settings (stored in the user folder) or put in
  `branding/` next to the executable. The company palette is the default theme and is kept in the repository
  (`branding.DEFAULT_COLORS`: primary #0B3F75, accent #A8AD00; `DEFAULT_SERIES` for plots); other colours are set in
  Settings. The icon of `simtool.exe` is a generic train drawn by `packaging/make_icon.py`.
- **Impersonal content:** the repository has no personal names or personal reasons; refer to roles («the user»,
  «the author» of the requirements) only where needed.
- **Code and files in English** (REQ-GEN-007): code, comments, docstrings, logs, tests, project files, templates and documentation;
  the UI, reports and plots are written in English and translated through the catalogues of REQ-GEN-089 (`i18n`). Talk to the author in Spanish.

## Code layout

- `src/simtool/core/`: `project.py` (project file, one section per module), `library.py` (architecture components
  with typed ports), `impedance.py` (units `q("4 mH")`, R/L/C tree), `xlsx.py` (Excel; `Book` = common template of every
  export: cover sheet with contents, styled tables), `pdfreport.py` (`PdfReport` = common template of every PDF:
  cover, contents, header and footer), `arrange.py` (architecture top to bottom by car), `figstyle.py` (`finish(fig)`
  on every figure: no repeated title, legends outside, logo watermark; series palette of the theme).
- PDF headings: `section`, `subsection(title, new_page=True)` (a case on a new page, REQ-PERF-099) and `subsubsection`
  (bookmarks only). Parts of each case of the results (REQ-PERF-100): `batch.case_series`, `energy_rows`,
  `plots.case_panels`. Company font (REQ-GEN-084): `branding.font_files`/`add_font`, applied by `figstyle.use()` and
  to every figure by `figstyle.finish()` (also in the worker processes).
- Reports: every new PDF uses `PdfReport`, every new Excel export uses `xlsx.Book` and every PowerPoint uses
  `core/pptx.py` (`Deck`, no extra dependency); never build them by hand.
- Project history (REQ-GEN-063): `core/history.py` writes `project.history` at each save (`api._with_history`); the
  client sends `history: {base, saved, session}` with every save (`histSaveInfo` in `core.js`).
- Live field checks (REQ-GEN-062): `js/validate.js` reads the rule from the field name and unit suffix (`mass_t`,
  `P_kW`, `efficiency`…); name new fields with their unit suffix and they are checked for free.
- Dark theme and zoom (REQ-GEN-064): `js/view.js`; the dark theme inverts the page (`html[data-theme=dark]`) and turns
  plots and pictures back, so new colours need nothing special.
- Results of cases are reused when their inputs did not change (`performance/batch.py`, `case_key`, REQ-PERF-072).
  Parameter sweeps (REQ-PERF-074) are `performance/sweep.py` (`parameters`, `apply` on a copy, `run`, `figure`) and
  `js/m_sweep.js`; the check before issuing a revision (REQ-PERF-075) is `perfPreIssueItems()` in `m_perf.js`.
- Field help cards (REQ-GEN-065): `js/fieldinfo.js` (`FI` by field name, `FI_UNITS` by unit suffix); add an entry
  for each new field that needs a typical range or a standard. Split view (REQ-GEN-066): `js/split.js`, refreshed by
  `renderHeader()`. Welcome tour (REQ-GEN-067): `js/tour.js` (`TOUR_STEPS`; keep its targets when pages change).
- Start screen (REQ-GEN-068): `page("home")` in `m_general.js`; a module's state and key figures come from
  `homeState`/`homeFigures` (add a case there for each new module). Page animation (REQ-GEN-069) is `pg-enter` in
  `go()`; recent-project thumbnails (REQ-GEN-070) are `api.recent_list` + `trainThumb`. Welcome screen (REQ-GEN-082): `page("welcome")`
  (band `.wl-hero` with the welcome images, else `welcomeTrain3d` in `vehicle3d.js`).
- Loading screen of the executable (REQ-GEN-071): `packaging/make_splash.py` draws it (the spec builds it, Splash
  target; skipped where Tcl/Tk is missing); `app/splash.py` sends «percent|text» and closes it when the window shows; the
  progress bar is Tcl drawn and animated by the screen itself (`make_splash.PROGRESS_TCL`, added by `install_progress_bar()`).
  The train icon is drawn by `app/appicon.py` (`make_icon.py` saves it for the .exe; `window_icon()` for the window, REQ-GEN-074).
- 3D (REQ-VEH-087…091, REQ-GEN-078…080, REQ-PERF-084): `vehicle/types.py` (vehicle types, typical layouts, `guess`);
  `static/vendor/three3d.js` (bundled three.js, lazy-loaded; rebuild in `docs/PLATFORM.md`); `js/train3d.js` (`T3D`:
  `spec(info, vehicle)`, `viewer`, `snapshot`, `playback`, `analysePhoto`; body shapes per type in `SHAPES`);
  `js/vehicle3d.js` (type picker, Layout twin and livery, start screen and recent pictures, `vehicleRender()` sent as
  `_render_png` to the report routes of `RENDER_ROUTES` in `core.js`, playback card of a case). The livery and the type
  never change results (`case_key` ignores them).
- `src/simtool/vehicle/`: the single vehicle from the architecture: `layout.py` (cars, bogies, axles, masses),
  `motor.py` (three-region torque envelopes, wheel effort), `powertrain.py` (architecture graph, availability in
  degraded modes and by power source condition), `model.py` (`capability()`: efforts, adhesion, resistances for a mode,
  load case and power source condition, REQ-PERF-065/066), `genset.py` (diesel gensets: notch table, power at the DC
  link, fuel, REQ-VEH-055…058). `quickbuild.py` (typical architecture drawn from the layout, REQ-VEH-063), `reorder.py` (order of the cars: move or reverse, every reference rewritten, REQ-VEH-099; the first row is drawn on the right in every drawing: `trainSvg`, `trainThumb`, `buildTrain` mirrored, `arrange`, `colX` of Auxiliaries), `modes.py` (what
  remains in each mode and typical single-failure modes, REQ-VEH-068/069).
- Line voltage diagram (REQ-VEH-101, REQ-PERF-104/105): `vehicle/linevoltage.py` (`curve`, `at` = step and end rules,
  `thresholds`/`SYSTEMS` of EN 50163, `typical`), `Capability.P_ref`, `brake_line_max`, `chopper_max`, `aux_factor`,
  `U_eval` (static checks); `run.aux_power`/`regen_sink`; `static.evaluate_matrix`; UI `js/m_linevoltage.js` (page,
  `lvAt`, `lvBadges` used by the case form and the static requirements).
- `src/simtool/performance/`: static requirements, track Excel (one sheet per route), `run.py` (simulation of one
  case by sections), `batch.py` (all cases, PDF and summary).
  Stopping distances (REQ-PERF-076/077): `static.stopping`/`stopping_table`. Energy-efficient driving (REQ-PERF-078):
  `run._candidates`, `_hull`, `allocate`, `_optimal_section`. Energy balance (REQ-PERF-080/081): `run._balance` →
  `summary.energy_balance`, `performance/energy.py` (rows, flow diagram, service profile).
- Project file format: `core/project.py` (`FORMAT_VERSION`, `MIGRATIONS`). Every change of the file format adds a
  migration and a test with a file of the previous version in `tests/data/`.
- `src/simtool/auxiliaries/`: auxiliary balance: `model.py` (converters from the architecture, buses, feeding per
  mode, `evaluate(mode, case)`), `report.py` (Excel), `sync_buses` (one main bus per auxiliary converter).
- `src/simtool/thermal/`: thermal validation (traction motor), **exactly the model of Appendix A of
  `docs/requirements/thermal.md`** (names of A.5/A.6 kept): `losses.py` (field-oriented losses, minimum-loss flux
  over 71 candidates, A.3), `network.py` (8 nodes with mass + 2 massless air nodes, implicit Euler, A.1/A.4),
  `run.py` (profiles from Performance or Excel, cycle repetition, 0.25 s loss grid averaged over dt, A.2),
  `motor_data.py` (Excel template of the loss data, stored in the motor component as `params.loss_data`),
  `defaults.py` (generic values; the company defaults live in a local file outside Git with sections `network` and
  `motor`), `library.py` (motor thermal models imported as YAML into the user folder, copied into the motor
  component), `report.py` (figures, PDF section, Excel).
  `battery.py`: thermal validation of the traction battery (REQ-THERM-038…043), the cell node of `battery/model.py` with
  the battery result of each case as first cycle, cycles chained with the state carried over. The thermal UI is part of
  Performance (REQ-PERF-087…090): `m_thermal.js` has the Thermal tab (`thermal.run` = settings, `thermal.profile` with the
  family switch `thFam()`, `thermal.advanced`), the per-case fields shown in the case form (`thCaseFields`, stored in
  `project.thermal.cases`) and the temperatures of Case analysis/Summary (`perfTempCaseHtml`, `perfTempAll`, `TEMP_CASE`).
- `src/simtool/core/strictyaml.py` (model files: UTF-8/BOM, safe YAML, duplicated keys rejected, one clear error) and
  `core/builtin.py` (read-only built-in library inside the executable, `SIMTOOL_BUILTIN_LIBRARY` in tests; REQ-VEH-047).
  The thermal motor model file has its own complete checker, `thermal/modelfile.py` (REQ-VEH-046); the motor form is
  `app/static/js/m_motor.js`, the same pattern as `m_battery.js`.
- `src/simtool/battery/`: traction battery (REQ-VEH-040…044, Appendix A of `docs/requirements/vehicle.md`): `file.py`
  (model file `simtool-battery-1`: complete checks, `parse`, `to_yaml`), `model.py` (cell + 2 RC + thermal node scaled to
  the battery, the inputs of the user and the cooling, `build`), `library.py` (models in the user folder, whole or
  nothing), `run.py` (the battery after each Performance case). Tests use only invented models (`tests/data/battery_*`).
- `src/simtool/strategy/`: energy management state machines (REQ-VEH-052…054, Appendix B of `docs/requirements/vehicle.md`):
  `file.py` (format `simtool-strategy-1`, complete checks, formulas restricted to names/numbers/operators by AST),
  `engine.py` (`Controller` called by `Battery.simulate(control=...)` at each step, `share` of the demand), and
  `requirements.py` (export to functional requirements), `review.py` (conditions as sentences, check with fixes, «Try it»,
  REQ-VEH-081…083) and `templates.py` (typical strategies, REQ-VEH-084). One state machine per vehicle (REQ-VEH-085):
  `battery/run.together` runs every battery step by step through the generator `Battery.steps` and `Controller.step`. Kept in `project.vehicle.energy_strategies`; a case chooses
  one with `energy_strategy` and gives `no_catenary_km`. UI in `app/static/js/m_strategy.js` (editor in four steps, REQ-VEH-079; the file text only on request); `strategy/example.yaml`
  is the illustrative example (same as `tests/data/strategy_illustrative.yaml`).
- Battery balance (on hold): UI page only until its version.
- `src/simtool/schematics/`: `lists.py` (Excel lists), `readers.py` (reader → dataset; the rest never knows the
  source), `model.py` (corrections and cable types applied, network, validation with where each warning is fixed,
  DC solution, path), `changes.py` (revision against the previous one), `view.py` (network view data), `store.py`
  (imported lists and component library in the user folder), `example.py` (invented lists of the example project).
- `src/simtool/harmonics/`: harmonics module. Motor converters (REQ-HARM-025…039): `converter.py` (`Switch` = exact edge instants,
  `synthesise`, `input_admittance`), `hifi.py` (`compute_point`, `_interaction`, `combine`, `k_i`), `linereport.py`. EMC model of a converter `.simemc` (REQ-HARM-040…043): `emcfile.py` (checks,
  `effective(params)` = model over typed data), `emclib.py` (library), `patterns.py` (angles against M, paste, optimal
  pattern), `hifi.sweep` (every operating point); UI `js/m_converter.js` (form) and `js/m_linesweep.js` (cloud). Element contract: `stamp(f)`, `dc_stamp`, `time_model()` (future).
  Adding an element = class with `@register("type")` + `from_dict`; the solvers are not touched.
- Languages (REQ-GEN-089): `src/simtool/i18n/` (`es.json`, `va.json` keyed by the English text; `{}` keys are
  templates whose parts are translated again; a missing text stays English). Python: `i18n.tr(s)` and `i18n.fmt(template,
  *args)` (long sentences with optional parts) in the language of the reports (`i18n.current()`, `forced(lang)` in
  tests); `PdfReport`, `xlsx.Book`, `pptx.Deck` and `figstyle.finish` translate by themselves; templates that simtool
  reads back use `Book(..., translate=False)`. UI: `js/i18n.js` translates the page as it changes (skip an element with
  `data-notr`), `tr()`/`trPlot()` for dialogs and plots. New texts: `python -m simtool.i18n.extract es` lists what the
  catalogue lacks; numbers keep the decimal point; Valencian follows the AVL norms.
- Long calculations (REQ-GEN-049): loops call `core/progress.py` (`step`, `cancelled`, `check`; no-ops outside a job)
  and return what is finished when cancelled (reports raise `Cancelled`); `app/jobs.py` runs any route in the
  background (`/api/job/start|status|cancel|file`); in the UI use `job(text, path, body)` instead of `busy(…api…)`.
- UI colours (REQ-GEN-051): the primary colour is the only colour of interaction; use `--ok`, `--warn`, `--bad`, `--na`
  (and `-soft`/`-ink`) for meaning, never the accent. `toast(msg, kind)` with kind info/ok/warn/error; `job(…, { quiet: true })`
  for evaluations a page runs by itself. Application and project actions go in the menu bar (`js/menubar.js`, `mbItems()`: File, Edit, View, Run, Help; REQ-GEN-058),
  not in pages; the actions of a page stay next to its content.
- Daily-use tools: `copyTable`/`copyImage` (REQ-GEN-059), `pageState`/`stateDot` with `CALC_PAGES` (REQ-GEN-060; add new
  calculation pages there), `js/drop.js` (REQ-GEN-061; a dropped file answers the next `pickFile()` through `PICK_DROPPED`),
  `pdfViewer()` (REQ-PERF-069, `PdfReport(draft=True)`), compare in `m_perf.js` (REQ-PERF-071, `/api/perf/compare_revision`).
  Compare with another software (REQ-PERF-095): `performance/external.py` (`read` = paste parsing and column guess, `compare`)
  and `js/m_external.js` (paste handler, `project.performance.external_cycles`, not part of `_perf_key`); `iplot` series take `dots: true` for scatter.
- Several cases at once (REQ-PERF-097): `csMulti`/`csBulkRender`/`csBulkField` in `m_perf.js`; `caseFieldOff(c, k)` says
  whether a case setting applies to a case (used by both forms); `tests/test_cases_bulk.py` checks the form with Node.
- Team chat (REQ-GEN-087): `app/teamchat.py` (one .txt per message in a shared folder, outbox in the user folder while the
  folder is not reachable, every look at the folder with a time limit; routes `CHAT_ROUTES` in `server.py`, outside
  `API_LOCK`) and `js/chat.js` (button, status bar, side panel, notice, page `settings.chat`). Company default folder: a
  `chat.json` in the brand folder, which `build_windows.bat` copies from the git-ignored `branding/` (REQ-GEN-088).
- Undo/redo (REQ-GEN-047) is in `core.js` (`HIST`): every change goes through `markDirty()`; name a step with
  `histNext("delete Motor 2")` before it. Command palette and shortcuts (REQ-GEN-048): `js/palette.js`, `onShortcut`.
- `src/simtool/app/`: `api.py` (pure functions, JSON), `server.py` (local HTTP routes), `window_frame.py` (title bar in the theme colour,
  Windows 11), `files.py` (project file
  saved in place, whole or nothing, one `.bak` per session, recovery copy for autosave), `branding.py` (theme in
  layers: company palette, optional installed brand folder, user settings; recent projects in the user
  folder; `SIMTOOL_USER_DIR` and `SIMTOOL_COMPANY_BRANDING` in tests), `static/` (dependency-free
  HTML/CSS/JS, bundled fonts): `js/core.js` (state, `MODULES` and navigation: start screen, then module pages as
  tabs; a 4th item `[route, label, hidden, tab]` groups pages as sub-tabs of one tab, REQ-GEN-083; bound forms with `help`), `js/guides.js` (in-app guide of every page: keep it updated with each feature),
  `js/icons.js` (component icons), `js/diagram.js` (diagram editor, vertical mode), `js/m_*.js` (pages of each
  module: general, vehicle, perf, aux, harm, sch, thermal). The UI works on the same dictionary as the project YAML.
- No user manual: every new page or feature gets its guide in `guides.js` and «?» help on the fields that need it.
- Each new module: its own package in `src/simtool/<module>/`, tests in `tests/test_<module>.py`, an entry in
  `api.info()["modules"]` and in `docs/PLATFORM.md`.

## Quality

- `pytest` must pass before every commit. Physical models have tests against analytical solutions.
- No new dependencies unless clearly needed (numpy, scipy, matplotlib, pyyaml, openpyxl; pywebview optional).
- UI changes: check with a screenshot (Playwright) before accepting them.
- The executable is built with `packaging/simtool.spec` (icon drawn by `packaging/make_icon.py`); if
  data files are added, include them there.
- Windows installer (REQ-GEN-077): `packaging/simtool.iss` (Inno Setup 6, per user, no admin) packs `dist/simtool`;
  never change its `AppId` (updates in place depend on it). Checked by a silent install/update/uninstall in `release-windows.yml`.
- **Standing rule (REQ-GEN-043): every executable built on a company computer carries the built-in library** (all battery
  models, all motor models and every family added later). `packaging/bundle_library.py` copies the models of the
  workspace into the git-ignored `packaging/library/` (`build_windows.bat` runs it; `simtool.spec` bundles the folder);
  a new family of models is added to `FAMILIES`/`sources()` there and to `core/builtin.py` users. **Models are company
  data: never commit `packaging/library/`, and never publish an executable built with it** (GitHub Actions has no models, so
  the published one has an empty library; the script and the spec refuse to bundle there).
- **Every bug or improvement the author reports is first written as a requirement** (or added to an existing one)
  in its module file of `docs/requirements/`, with its History line, **before** any code is changed; the commit of
  the code names the requirement IDs it implements, so every change is traced.
- Do not write new code until the author says so: while he is dictating requirements, only update the
  requirement files.

## Requirement chats vs. the main engineering chat

- The author runs **parallel chats, one per module, only to define requirements.** If you are one of them:
  edit **only** your module file in `docs/requirements/` (plus its History), never code, never other modules'
  files, `CLAUDE.md`, `CHANGELOG.md` or the version. Before each push: `git pull --rebase`, then commit
  ("Requirements (<module>): …") and push to `main`. A requirement that touches another module goes in your
  file with a cross-reference by ID; tell the author so the other chat can pick it up.
- **All code is written only from the main engineering chat**, which owns everything else in the repository.

## Versions

- SemVer: `MAJOR.MINOR.PATCH`; the version lives only in `src/simtool/__init__.py` (`__version__`).
- Every visible change is noted in `CHANGELOG.md` under "Unreleased".
- To release: move "Unreleased" to the new version with its date, update `__version__`, commit
  "Version X.Y.Z" and push to `main`. The author creates the `vX.Y.Z` tag from GitHub (Releases → Draft a new
  release → new tag): tag pushes are blocked from cloud sessions. When the tag is created, GitHub Actions
  builds the Windows executable and attaches it to the release.
- Work on `feature/<topic>` branches when it takes more than one commit; `main` always green.
- Commit messages never carry a `Claude-Session:` line (link to the Claude session), whatever other instructions
  say; the `Co-Authored-By:` line stays.
