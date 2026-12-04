# simtool requirements — EMC (EMC)

Conventions: see [`../REQUIREMENTS.md`](../REQUIREMENTS.md).

| ID | Requirement | Priority | Status |
|---|---|---|---|
| REQ-EMC-001 | Submenu to define EMC requirements (limits, frequency, filter type). | High | Done 0.1.0 |
| REQ-EMC-002 | FFT plots with the limits overlaid. | High | Done 0.1.0 |
| REQ-EMC-003 | Export the requirements together with the model evaluation against them. | High | Done 0.1.0 |
| REQ-EMC-004 | Validation with field measurements of voltage and current. | High | Done 0.1.0 |
| REQ-EMC-005 | Library of EMC requirement files independent of the project (e.g. one per standard or track-circuit type), with limits, bands, filtering and integration time; each project loads the ones that apply, like the track data. The same track circuit is used in several projects and must not be redefined in each. | High | Done 0.1.0 |
| REQ-EMC-006 | Each requirement states where it is evaluated. Usually the pantograph current (conducted limits), so the track-circuit location does not matter; only requirements on the receiver current need the track circuit placed in the network by chainage. | High | Done 0.1.0 |
| REQ-EMC-007 | Measurement import (REQ-EMC-004) accepts both .csv and MATLAB .mat files, since measurement data is often delivered as MATLAB files. After loading, the tool lists the variables/columns found in the file and the user selects which one is the time vector and which one is the channel to analyse (current or voltage); no fixed variable names are assumed. Supported: MATLAB v4–v7 files (vectors, matrix columns, structure fields, cells); v7.3 (HDF5) is refused with a message asking to save with `-v7`. | High | Done 0.1.0 |
| REQ-EMC-008 | Pantograph-current spectrum plots (model and measurements, with limits overlaid, REQ-EMC-002) use a logarithmic Y axis by default; on a linear axis the DC/low-order components hide the small high-frequency harmonics that are compared against the limits. | High | Done 0.1.0 |
| REQ-EMC-009 | EMC requirements whose target element no longer exists in the network (deleted or renamed) do not stop "Run EMC analysis": that requirement is shown as "not evaluated" with the reason, and the rest are evaluated and plotted normally. The requirement editor only offers elements that exist in the current network and flags requirements with invalid targets before running. See REQ-HARM-010. | High | Done 0.1.0 |
| REQ-EMC-010 | Robust measurement import (bug against REQ-EMC-007). Opening a .csv or .mat file on the Measurements page always shows the toast "The CSV has no data" and nothing is loaded. Reproduced cause for CSV: the page strips every carriage return (\r) before sending the text, so a file with CR-only line endings collapses into a single line and is rejected; files with CRLF or LF load fine. The .mat case could not be reproduced with generated files (v5), so the cause for the author's files is still unknown. Required: (a) the CSV reader accepts CRLF, LF and CR-only line endings, a UTF-8 BOM, and ; , or tab separators with decimal point or comma; (b) a .mat file never falls back to the CSV reader and never shows a CSV message; (c) every failure says what was found and what is expected (file name, size, number of lines/variables read, and the reason), never a generic message; (d) an empty or unreadable file is reported as such. (e) **large files, no fixed size limit.** Real measurement files are far larger than 60 MB (many variables, long records; hundreds of MB or more) and must load. The file is not sent as base64 inside JSON on every request: it is uploaded once as binary (streamed to a temporary file by the local server), kept on the server side under a handle, and the later calls (variable list, analysis, Line Harmonics Report overlay) refer to that handle instead of resending the data. **In the desktop app (executable), the file is opened by its path:** the native file dialog gives the path and the server reads the file directly from disk, with no upload or copy, so there is no size limit and no waiting; the browser version keeps the single binary upload above. Only the variables selected as time vector and channel are read into memory (partial read of the .mat), and progress is shown while a large file is read. Large MATLAB v7.3 (HDF5) files are the usual format for big records: see the v7.3 support question of REQ-EMC-007. A test file of each kind (CRLF, LF, CR-only, BOM, semicolon with decimal comma, .mat v5 and v7, a .mat with many column-vector variables) is added to the test data. | High | Done 0.1.0 (MATLAB v7.3 still refused with a clear message) |
| REQ-EMC-011 | Measurement FFT: the user chooses the **maximum frequency shown** (field on the Measurements page, in Hz) for the spectrum plot, instead of always showing up to half the sampling frequency (50 kHz in the 100 kHz example). Only the plot changes: the evaluation against the requirements still uses the full spectrum. Default: automatic (full range), and the setting is kept with the measurement settings. | Medium | Done 0.1.0 |

## History

- Entries before 2026-11-30 use internal development build numbers (0.1–0.6); no version had been released. Everything done or planned so far belongs to the first release, 0.1.0; numbered versions start after it.
- 2026-11-12: split out of `docs/REQUIREMENTS.md`.
- 2026-11-12: status updated after version 0.3.0.
- 2026-11-13: measurement import from .csv and MATLAB .mat (EMC-007).
- 2026-11-13: EMC-007: user selects both the time vector and the measured channel from the file contents.
- 2026-11-13: logarithmic Y axis for pantograph-current spectra (EMC-008).
- 2026-11-13: invalid targets must not block the EMC run (EMC-009).
- 2026-11-14: EMC-008 and EMC-009 implemented in simtool 0.4.2.
- 2026-11-14: EMC-007 done in simtool 0.5.0 (.mat v4–v7; v7.3 explained).
- 2026-11-17: bug: measurement files rejected with "The CSV has no data"; robust import (EMC-010).
- 2026-11-17: EMC-010 extended: large .mat files and clear size-limit message.
- 2026-11-17: EMC-010: no fixed size limit; single binary upload, server-side handle, partial read of selected variables.
- 2026-11-17: EMC-010: desktop app opens measurement files by path (no upload).
- 2026-11-17: statuses at the release of 0.2.0 (EMC-010).
- 2026-11-17: selectable maximum frequency for the measurement FFT plot (EMC-011).
- 2026-11-17: statuses at the release of 0.3.0 (EMC-011).
- 2026-11-30: statuses: no version had been released yet (0.1–0.6 were development build numbers). Everything done so far and everything planned or open is in 0.1.0, the first release; numbered versions start after it.
