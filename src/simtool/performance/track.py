"""Track data in Excel: template, reading and validation (REQ-PERF-012…015).

Workbook layout
---------------
``README``    how to fill the workbook.
``Settings``  parameter | value: default dwell at stations, at traffic lights, at crossings and at
              the end of the route (s).
One sheet **per route**, each with a single table (header in row 1):

    distance_m | gradient_permil | curve_radius_m | speed_limit_kmh | stop | stop_type | dwell_s | scheduled_time_from_start_s | catenary

Each row is a point of the route. Gradient, curve radius and speed limit hold
from that point to the next row; an empty cell keeps the previous value
(radius 0 = straight track). ``stop`` empty = no stop, text = stop name.
``stop_type`` is ``station`` (default), ``traffic_light`` or ``crossing`` (REQ-PERF-038). ``dwell_s``
overrides the default dwell of that stop. ``scheduled_time_from_start_s`` is the arrival time of the
timetable at that stop, counted from the departure at the first stop and including the dwells of the intermediate
stops (REQ-PERF-032; used by the *scheduled* driving strategy). Files of earlier versions had
``scheduled_run_time_s`` (running time from the previous stop); they are converted when read. The first row is the
start of the route and the last row is its end (end-of-route dwell). ``catenary`` (REQ-PERF-067) is yes / no (1 / 0)
from that point to the next row; empty keeps the previous value and the first row empty is yes, so files of earlier
versions (without the column) have catenary everywhere.

Track in the project (``performance.tracks[]``)::

    {id, name, gradients: [[x0, x1, ‰]], curves: [[x0, x1, R]], speed_limits: [[x0, x1, km/h]],
     stops: [[x, name, type, dwell_s | null, scheduled_time_from_start_s | null]], no_catenary: [[x0, x1]],
     settings: {station_dwell_s, traffic_light_dwell_s, crossing_dwell_s, terminal_dwell_s}}
"""
from __future__ import annotations

import io
import re

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLUMNS = ["distance_m", "gradient_permil", "curve_radius_m", "speed_limit_kmh", "stop", "stop_type", "dwell_s",
           "scheduled_time_from_start_s", "catenary"]
OLD_TIME_COLUMN = "scheduled_run_time_s"              # files of 0.3.0 and older (running time from the previous stop)
STOP_TYPES = ("station", "traffic_light", "crossing")
DEFAULT_SETTINGS = {"station_dwell_s": 20.0, "traffic_light_dwell_s": 8.0, "crossing_dwell_s": 8.0,
                    "terminal_dwell_s": 180.0}
SETTING_LABELS = {"station_dwell_s": "Default dwell at stations (s)",
                  "traffic_light_dwell_s": "Default standstill at traffic lights (s)",
                  "crossing_dwell_s": "Default standstill at crossings (s)",
                  "terminal_dwell_s": "Dwell at the end of the route (s)"}
HEAD = PatternFill("solid", fgColor="14171C")

#: Generic example route (illustrative values).
EXAMPLE_ROWS = [
    [0, 0, 0, 30, "Depot Road", "station", None, None, "yes"],
    [300, None, None, 70, None, None, None, None, None],
    [1200, 25, None, None, None, None, None, None, None],
    [1600, None, None, None, "Market", "station", None, 150, None],
    [1800, None, 120, None, None, None, None, None, None],
    [1950, None, 0, None, None, None, None, None, None],
    [2100, -10, None, None, None, None, None, None, None],
    [2600, None, None, None, "Signal 12", "traffic_light", None, None, None],
    [3300, 0, None, None, "Town Hall", "station", 25, 290, None],
    [3500, None, None, 20, None, None, None, None, None],
    [3600, None, 25, None, None, None, None, None, None],
    [3700, None, 0, None, None, None, None, None, None],
    [3800, None, None, 60, None, None, None, None, None],
    [4300, None, None, None, "Crossing 4", "crossing", None, None, "no"],
    [4900, None, None, None, "Hospital", "station", None, 480, None],
    [5200, 40, None, None, None, None, None, None, None],
    [6000, 0, None, None, None, None, None, None, "yes"],
    [6200, None, 300, None, None, None, None, None, None],
    [6400, None, 0, None, None, None, None, None, None],
    [7500, None, None, None, "University", "station", None, 690, None],
]

#: Longer generic example route (REQ-PERF-020): ~36 km, 27 stations, steep descending start, flat middle,
#: rising suburban end. Illustrative values: averaged gradients, rough speed limits, no curves.
EXAMPLE_LINE_A = [
    [0, -20.0, 0, 40, "Stop 01", "station", None, None, None],
    [600, -30.8, 0, 55, "Stop 02", "station", None, None, None],
    [1120, -29.2, 0, 55, "Stop 03", "station", None, None, None],
    [2180, -52.8, 0, 55, "Stop 04", "station", None, None, None],
    [3410, -43.6, 0, 55, "Stop 05", "station", None, None, None],
    [3960, -27.4, 0, 55, "Stop 06", "station", None, None, None],
    [4910, -27.6, 0, 40, "Stop 07", "station", None, None, None],
    [5490, -4.7, 0, 40, "Stop 08", "station", None, None, None],
    [6130, -6.5, 0, 55, "Stop 09", "station", None, None, None],
    [6750, -1.1, 0, 70, "Stop 10", "station", None, None, None],
    [7640, -0.5, 0, 90, "Stop 11", "station", None, None, None],
    [9620, 0.4, 0, 90, "Stop 12", "station", None, None, None],
    [12390, 2.2, 0, 90, "Stop 13", "station", None, None, None],
    [13730, 4.0, 0, 90, "Stop 14", "station", None, None, None],
    [14970, 2.1, 0, 90, "Stop 15", "station", None, None, None],
    [16850, 0.7, 0, 90, "Stop 16", "station", None, None, None],
    [19800, -3.5, 0, 80, "Stop 17", "station", None, None, None],
    [22090, 3.1, 0, 80, "Stop 18", "station", None, None, None],
    [23360, 14.5, 0, 80, "Stop 19", "station", None, None, None],
    [24460, 9.2, 0, 90, "Stop 20", "station", None, None, None],
    [26300, 11.0, 0, 100, "Stop 21", "station", None, None, None],
    [27660, 9.7, 0, 100, "Stop 22", "station", None, None, None],
    [30760, 11.2, 0, 100, "Stop 23", "station", None, None, None],
    [32990, 21.6, 0, 90, "Stop 24", "station", None, None, None],
    [34150, 10.6, 0, 70, "Stop 25", "station", None, None, None],
    [35090, 13.0, 0, 70, "Stop 26", "station", None, None, None],
    [36010, None, None, None, "Stop 27", "station", None, None, None],
]


def default_dwell(settings: dict | None, stop_type: str | None) -> float:
    """Default dwell of a stop type (s). A crossing without its own default takes the one of the traffic lights
    (routes of earlier versions, REQ-PERF-038)."""
    st = {**DEFAULT_SETTINGS, **(settings or {})}
    if stop_type == "traffic_light":
        return float(st["traffic_light_dwell_s"])
    if stop_type == "crossing":
        c = (settings or {}).get("crossing_dwell_s")
        return float(st["traffic_light_dwell_s"] if c is None else c)
    return float(st["station_dwell_s"])


def effective_stops(track: dict, stop_traffic_lights: bool = True, stop_crossings: bool = True) -> list:
    """Stops the vehicle really makes in a case (REQ-PERF-037): the stops of a type that is switched off are
    ignored (no braking, no standstill). The first and the last stop of the route are always kept."""
    stops = track["stops"]
    off = {t for t, on in (("traffic_light", stop_traffic_lights), ("crossing", stop_crossings)) if not on}
    return [s for i, s in enumerate(stops) if i in (0, len(stops) - 1) or s[2] not in off]


def reverse_rows(rows: list) -> list:
    """The same route in the opposite direction (gradients change sign)."""
    seg = _segments(_fill(rows))
    L = rows[-1][0]
    out = []
    pts = sorted({r[0] for r in rows})
    for x in reversed(pts):
        xr = L - x
        g = next((s[2] for s in seg["gradients"] if s[0] < x <= s[1]), 0.0)
        R = next((s[2] for s in seg["curves"] if s[0] < x <= s[1]), 0.0)
        v = next((s[2] for s in seg["speed_limits"] if s[0] < x <= s[1]), seg["speed_limits"][-1][2])
        st = next((r for r in rows if r[0] == x and r[4]), None)
        cat = not any(a < x <= b for a, b in seg["no_catenary"])
        out.append([xr, -g, R, v, st[4] if st else None, st[5] if st else None, st[6] if st else None, None,
                    "yes" if cat else "no"])
    # timetable of the opposite direction: the same runs seen from the other end; the arrival at a stop is the
    # total time minus the forward arrival at that stop and its dwell (needs a target at the last stop)
    stops_fw = [r for r in rows if r[4]]
    total = stops_fw[-1][7]
    rev_stops = [r for r in out if r[4]]
    if total is not None:
        for i, r in enumerate(rev_stops):
            src = stops_fw[len(stops_fw) - 1 - i]
            if i == 0:
                r[7] = None
            elif src[7] is not None:
                typ = str(src[5] or "station")
                d = src[6] if src[6] is not None else default_dwell(None, typ)
                r[7] = float(total - src[7] - d)
    return out


def template_xlsx(example: bool = True) -> bytes:
    wb = Workbook()
    info = wb.active
    info.title = "README"
    rows = [
        ["simtool track data template"],
        [],
        ["Sheet", "Contents"],
        ["Settings", "Default dwell times: stations, traffic lights, crossings and end of the route."],
        ["One sheet per route", "The sheet name is the route name. One single table, one row per point of the route."],
        [],
        ["Column", "Meaning"],
        ["distance_m", "Distance in metres, increasing in the direction of travel. First row = start, last row = end."],
        ["gradient_permil", "Gradient from this point to the next row, in ‰ (positive = uphill). Empty = same as before."],
        ["curve_radius_m", "Curve radius from this point to the next row, in m (0 = straight). Empty = same as before."],
        ["speed_limit_kmh", "Speed limit from this point to the next row, in km/h. Empty = same as before."],
        ["stop", "Empty = no stop. Text = stop name (the vehicle stops at this distance)."],
        ["stop_type", "station (default), traffic_light or crossing (stops with a shorter standstill, e.g. signals and level crossings; each case chooses whether the vehicle stops at them)."],
        ["dwell_s", "Optional dwell of this stop in s; empty = default from Settings."],
        ["catenary", "yes or no (1 or 0): whether there is catenary from this point to the next row. Empty = same as before; the first row empty = yes. Without catenary the line gives no power there: an electric case cannot draw from it, and a hybrid case uses its batteries and diesel."],
        ["scheduled_time_from_start_s", "Optional arrival time of the timetable at this stop, in s, counted from the departure at the first stop and including the dwells of the intermediate stops. Empty = this stop has no target of its own: the time to the next stop with a target is shared among the sections in between."],
        [],
        ["Rules"],
        ["- Do not rename the columns of row 1 or the Settings sheet."],
        ["- Add a sheet per route (e.g. outbound and inbound) with the same columns."],
        ["- The example data are generic: replace them with the data of the line."],
    ]
    for r in rows:
        info.append(r)
    from ..core import figstyle
    primary = ((figstyle.theme().get("colors") or {}).get("primary", "#0B3F75")).lstrip("#")
    info.sheet_view.showGridLines = False
    info.sheet_properties.tabColor = primary
    info["A1"].font = Font(bold=True, size=16, color=primary)
    for c in ("A3", "B3", "A7", "B7"):
        info[c].font = Font(bold=True, color="FFFFFF")
        info[c].fill = PatternFill("solid", fgColor=primary)
    info["A18"].font = Font(bold=True, color=primary)
    info.column_dimensions["A"].width = 24
    info.column_dimensions["B"].width = 100
    st = wb.create_sheet("Settings")
    st.append(["parameter", "value", "description"])
    for k, v in DEFAULT_SETTINGS.items():
        st.append([k, v, SETTING_LABELS[k]])
    _head(st, 3, [28, 12, 48])
    routes = {"Line 1 outbound": EXAMPLE_ROWS, "Line 1 inbound": reverse_rows(EXAMPLE_ROWS),
              "Line A outbound": EXAMPLE_LINE_A, "Line A inbound": reverse_rows(EXAMPLE_LINE_A)} if example else {"Route 1": []}
    for name, data in routes.items():
        ws = wb.create_sheet(name)
        ws.append(COLUMNS)
        _head(ws, len(COLUMNS), [16] * 4 + [20, 14, 10, 30, 11])
        ws.freeze_panes = "A2"
        for r in data:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _head(ws, n, widths):
    from ..core.xlsx import style_header_row
    style_header_row(ws, n, widths)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "route"


def catenary_value(v, where: str = "") -> bool | None:
    """A cell of the column ``catenary`` (REQ-PERF-067): yes / no, 1 / 0, true / false; empty = ``None``."""
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if v in (0, 1):
            return bool(v)
    else:
        t = str(v).strip().lower()
        if t in ("yes", "y", "true", "1", "si", "sí"):
            return True
        if t in ("no", "n", "false", "0"):
            return False
    raise ValueError(f"{where}catenary must be yes or no (got «{v}»)")


def _fill(rows: list) -> list:
    """Empty gradient / radius / speed / catenary cells take the previous value (catenary: yes at the start)."""
    out, prev = [], [0.0, 0.0, None]
    cat = True
    for r in sorted(rows, key=lambda r: r[0]):
        r = list(r) + [None] * (9 - len(r))
        vals = []
        for j, p in zip((1, 2, 3), prev):
            vals.append(p if r[j] in (None, "") else float(r[j]))
        prev = vals
        c = catenary_value(r[8], f"distance {float(r[0]):.0f} m: ")
        cat = cat if c is None else c
        out.append([float(r[0]), *vals, *r[4:8], cat])
    return out


def _segments(rows: list) -> dict:
    seg = {"gradients": [], "curves": [], "speed_limits": [], "no_catenary": []}
    for a, b in zip(rows, rows[1:]):
        if b[0] <= a[0]:
            continue
        seg["gradients"].append([a[0], b[0], a[1]])
        if a[2]:
            seg["curves"].append([a[0], b[0], a[2]])
        seg["speed_limits"].append([a[0], b[0], a[3]])
        if len(a) > 8 and a[8] is False:                 # REQ-PERF-067
            seg["no_catenary"].append([a[0], b[0], 0])
    for k in seg:                                        # merge equal neighbours
        m = []
        for s in seg[k]:
            if m and m[-1][1] == s[0] and m[-1][2] == s[2]:
                m[-1][1] = s[1]
            else:
                m.append(list(s))
        seg[k] = m
    seg["no_catenary"] = [[a, b] for a, b, _ in seg["no_catenary"]]
    return seg


def convert_run_times(track: dict) -> int:
    """Files of 0.3.0 and older: the 5th value of a stop was the running time from the previous stop (s). Turns it
    into the timetable arrival from the start (REQ-PERF-032): cumulative = sum of the previous running times and
    dwells. A section without a running time breaks the chain (the clock after it is unknown), so the later targets
    cannot be converted and are dropped. Returns the number of targets dropped."""
    clock, dropped = 0.0, 0
    for i, s in enumerate(track["stops"]):
        if i == 0:
            s[4] = None
            continue
        run = s[4]
        if run is not None and clock is not None:
            clock += float(run)
            s[4] = clock
        else:
            if run is not None:
                dropped += 1
            s[4] = None
            clock = None
        if clock is not None:
            clock += dwell(track, i)
    return dropped


CONVERSION_NOTICE = ("Track data of an earlier version: the running times between stops were converted into timetable "
                     "times from the start of the route (cumulative, dwells included).")


def from_rows(name: str, rows: list, settings: dict | None = None, old_run_times: bool = False) -> dict:
    if len(rows) < 2:
        raise ValueError(f"Route «{name}»: at least two rows are needed (start and end)")
    rows = _fill(rows)
    if rows[0][3] is None:
        raise ValueError(f"Route «{name}»: the first row needs a speed limit")
    seg = _segments(rows)
    stops = []
    for r in rows:
        if r[4] not in (None, ""):
            typ = str(r[5] or "station").strip().lower().replace(" ", "_")
            if typ not in STOP_TYPES:
                raise ValueError(f"Route «{name}», distance {r[0]:.0f} m: stop_type must be station, traffic_light or crossing")
            stops.append([r[0], str(r[4]), typ, None if r[6] in (None, "") else float(r[6]),
                          None if r[7] in (None, "") else float(r[7])])
    if not stops or stops[0][0] != rows[0][0]:
        stops.insert(0, [rows[0][0], "Start", "station", None, None])
    if stops[-1][0] != rows[-1][0]:
        stops.append([rows[-1][0], "End", "station", None, None])
    track = validate({"id": _slug(name), "name": name, **seg, "stops": stops,
                      "settings": {**DEFAULT_SETTINGS, **(settings or {})}})
    if old_run_times:
        dropped = convert_run_times(track)
        track["notice"] = CONVERSION_NOTICE + (f" {dropped} target(s) after a section without a running time could "
                                                "not be converted and were dropped." if dropped else "")
    return track


def read_xlsx(data: bytes) -> list[dict]:
    """All routes of a workbook."""
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001 - corrupt file or not an Excel workbook
        raise ValueError(f"Cannot read the Excel workbook: {exc}") from None
    settings = dict(DEFAULT_SETTINGS)
    if "Settings" in wb.sheetnames:
        for r in list(wb["Settings"].iter_rows(values_only=True))[1:]:
            if r and r[0] in DEFAULT_SETTINGS and r[1] not in (None, ""):
                try:
                    settings[r[0]] = float(r[1])
                except (TypeError, ValueError):
                    raise ValueError(f"Settings: {r[0]} must be a number") from None
        if not any(r and r[0] == "crossing_dwell_s" and r[1] not in (None, "") for r in
                   list(wb["Settings"].iter_rows(values_only=True))[1:]):
            settings["crossing_dwell_s"] = settings["traffic_light_dwell_s"]     # REQ-PERF-038: default = traffic light
    tracks = []
    for sheet in wb.sheetnames:
        if sheet in ("README", "Settings"):
            continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        if not rows:
            continue
        head = [str(h).strip() if h is not None else "" for h in rows[0]]
        head = ["distance_m" if h == "chainage_m" else h for h in head]      # files of 0.5.0 and older
        if "distance_m" not in head:
            continue
        old = COLUMNS[7] not in head and OLD_TIME_COLUMN in head
        if old:
            head = [COLUMNS[7] if h == OLD_TIME_COLUMN else h for h in head]
        idx = [head.index(c) if c in head else None for c in COLUMNS]
        data_rows = []
        for n, r in enumerate(rows[1:], start=2):
            vals = [r[i] if i is not None and i < len(r) else None for i in idx]
            if all(v in (None, "") for v in vals):
                continue
            try:
                vals[0] = float(vals[0])
                for j in (1, 2, 3, 6, 7):
                    vals[j] = None if vals[j] in (None, "") else float(vals[j])
            except (TypeError, ValueError):
                raise ValueError(f"Sheet «{sheet}», row {n}: non-numeric value") from None
            vals[8] = catenary_value(vals[8], f"Sheet «{sheet}», row {n}: ")          # REQ-PERF-067
            data_rows.append(vals)
        tracks.append(from_rows(sheet, data_rows, settings, old_run_times=old))
    if not tracks:
        raise ValueError("No route sheet found (a sheet with a 'distance_m' column in row 1; use the template)")
    return tracks


def validate(track: dict) -> dict:
    track["no_catenary"] = sorted([[float(a), float(b)] for a, b in (track.get("no_catenary") or [])])   # REQ-PERF-067
    for a, b in track["no_catenary"]:
        if b <= a:
            raise ValueError(f"no_catenary: section {a:.0f}–{b:.0f} ends before it starts")
    for key in ("gradients", "curves", "speed_limits"):
        rows = sorted(track.get(key) or [], key=lambda r: r[0])
        for a, b in zip(rows, rows[1:]):
            if b[0] < a[1] - 1e-6:
                raise ValueError(f"{key}: sections {a[0]:.0f}–{a[1]:.0f} and {b[0]:.0f}–{b[1]:.0f} overlap")
        for r in rows:
            if r[1] <= r[0]:
                raise ValueError(f"{key}: section {r[0]:.0f}–{r[1]:.0f} ends before it starts")
        track[key] = rows
    stops = sorted(track.get("stops") or [], key=lambda r: r[0])
    stops = [list(s) + [None] * (5 - len(s)) if len(s) < 5 else list(s) for s in stops]
    for s in stops:
        if s[2] not in STOP_TYPES:                 # 0.2 format: [x, name, dwell]
            s[3], s[2] = (float(s[2]) if isinstance(s[2], (int, float)) else None), "station"
    if len(stops) < 2:
        raise ValueError("At least two stops are needed (start and end)")
    if not track["speed_limits"]:
        raise ValueError("At least one speed limit is needed")
    track["stops"] = stops
    track.setdefault("settings", dict(DEFAULT_SETTINGS))
    track.setdefault("name", "Route")
    track.setdefault("id", _slug(track["name"]))
    return track


def dwell(track: dict, i: int) -> float:
    """Dwell of stop i (s); the last stop gets the end-of-route dwell."""
    s = track["stops"][i]
    st = {**DEFAULT_SETTINGS, **(track.get("settings") or {})}
    if i == len(track["stops"]) - 1:
        return float(st["terminal_dwell_s"])
    if i == 0:
        return 0.0
    if s[3] is not None:
        return float(s[3])
    return default_dwell(track.get("settings"), s[2])


def stations(track: dict) -> list[str]:
    """Names of the stations of a route, in order (REQ-PERF-044: the choices of «From» and «To»)."""
    return [str(s[1]) for s in track.get("stops") or [] if s[2] == "station"]


def route_part(track: dict, from_station: str | None = None, to_station: str | None = None) -> tuple[dict, str | None]:
    """The route between two of its stations (REQ-PERF-044), as a route of its own: it starts at standstill at
    «From» and ends with the stop at «To»; the timetable counts from the scheduled departure at «From» (its
    scheduled time plus its dwell). Empty «From» / «To» = first / last station. Returns (route, label), the label
    being None for the whole route. Raises ValueError for an unknown station or «From» not before «To»."""
    stops = track["stops"]
    st = [i for i, s in enumerate(stops) if s[2] == "station"]

    def find(name, default):
        if not name:
            return default
        for i in st:
            if str(stops[i][1]) == str(name):
                return i
        raise ValueError(f"Station «{name}» is not a station of route {track.get('name', track.get('id'))}")

    a, b = find(from_station, 0), find(to_station, len(stops) - 1)
    if (a, b) == (0, len(stops) - 1):
        return track, None
    if a >= b:
        raise ValueError(f"«From» ({stops[a][1]}) must come before «To» ({stops[b][1]}) in the direction of the route")
    if a == 0:
        t_dep = 0.0
    elif stops[a][4] is not None:
        t_dep = float(stops[a][4]) + dwell(track, a)
    else:
        t_dep = None                       # no timetable at «From»: the part has no targets
    part = []
    for k, s in enumerate(stops[a:b + 1]):
        s = list(s)
        if k == 0:
            s[4] = 0.0 if t_dep is not None else None
        else:
            s[4] = (float(s[4]) - t_dep) if (s[4] is not None and t_dep is not None) else None
        part.append(s)
    label = f"{stops[a][1]} → {stops[b][1]}, {(stops[b][0] - stops[a][0]) / 1000:.1f} km"
    return {**track, "stops": part}, label
