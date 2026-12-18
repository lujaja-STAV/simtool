"""FFT of measured signals (CSV or MATLAB .mat) and their evaluation against the EMC requirements.

Files (REQ-EMC-007, REQ-EMC-010): a measurement file is registered once (uploaded as binary and streamed to a
temporary file, or opened by its path in the desktop application) and referred to by a *handle*; the later calls
read from it only what they need (the header and the variables chosen as time vector and channel), so there is no
size limit. Small files can still be given inline (``text`` or base64 ``data``).

CSV: one column per signal, header with names or no header (then the first column is the time in s). Line endings
CRLF, LF or CR only; UTF-8 with or without BOM (else Windows-1252); separators «;», «,» or tab; decimal comma with
«;» or tab.
MATLAB .mat: every numeric vector of the file is offered, also the columns of matrices and the fields of structures
(``name.field``) and cells; the user picks the time vector (or gives the sampling frequency) and the channel. Only
the chosen variables are read. Every MATLAB format is read (REQ-EMC-012): v4, v6 and v7 with scipy, v7.3 (HDF5) and
other HDF5 files with h5py, listing only shapes and scalars and reading only the chosen datasets. MATLAB objects
(timeseries, table, string…) cannot be read outside MATLAB: they are skipped and named. Also (REQ-EMC-013): structure
arrays and 1×1×N arrays of Simulink in every version, text files of ``save -ascii`` (read as a CSV without header,
separated by spaces) and MATLAB figures (.fig: the X and Y data of each plotted line).

Each channel is split into windows of duration T (by default the integration time of the requirement, or 0.5 s),
with overlap; in each window:

    X_k = FFT(x·w) · 2 / Σw / √2      (RMS value with coherent gain correction)

The mean spectrum (power average) and the maximum spectrum (max-hold) are given,
and for each requirement the value of each band in the worst window.
"""
from __future__ import annotations

import atexit
import base64
import io
import os
import re
import shutil
import tempfile
import uuid
from collections import OrderedDict
from pathlib import Path

import numpy as np

from .emc import evaluate_spectrum

WINDOWS = {"hann": (np.hanning, 1.5), "rect": (np.ones, 1.0)}
_ASCII_NUMBERS = re.compile(rb"^[\s0-9eE+\-.,NnAaIiFf]+$")      # a .mat written by save -ascii
TIME_NAMES = ("t", "time", "tiempo", "zeit", "t_s", "time_s")
_NUMERIC = {"double", "single", "int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64", "logical"}
_TEXT = {"char"}
OBJECT_HINT = ("MATLAB objects cannot be read outside MATLAB: convert them to numeric arrays and save again, "
               "e.g. t = ts.Time; x = ts.Data; for a timeseries, or T.Var for a table")

# ======================================================================== registered files (REQ-EMC-010)
_STORE: dict[str, dict] = {}
_TMP: Path | None = None
KEEP_UPLOADS = 4          # uploaded files kept on disk (the oldest are deleted)
CACHE_VECTORS = 6         # vectors kept in memory per file


def _tmpdir() -> Path:
    global _TMP
    if _TMP is None or not _TMP.is_dir():
        _TMP = Path(tempfile.mkdtemp(prefix="simtool-meas-"))
        atexit.register(shutil.rmtree, _TMP, True)
    return _TMP


def _human(n: int) -> str:
    for unit in ("bytes", "kB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def register(path, name: str | None = None, owned: bool = False) -> str:
    """Registers a file on disk and returns its handle. ``owned`` files (uploads) are deleted when pruned."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"File not found: {p}")
    h = uuid.uuid4().hex[:16]
    _STORE[h] = {"path": p, "raw": None, "name": name or p.name, "size": p.stat().st_size, "owned": owned,
                 "cache": OrderedDict(), "layout": None}
    owned_handles = [k for k, f in _STORE.items() if f["owned"]]
    for k in owned_handles[:-KEEP_UPLOADS]:
        old = _STORE.pop(k)
        try:
            old["path"].unlink()
        except OSError:
            pass
    return h


def receive(stream, length: int, name: str, chunk: int = 1 << 20) -> str:
    """Streams an uploaded file (``length`` bytes from ``stream``) to a temporary file and registers it."""
    fd, tmp = tempfile.mkstemp(dir=_tmpdir(), suffix=Path(name).suffix[:8])
    left = int(length)
    with os.fdopen(fd, "wb") as f:
        while left > 0:
            b = stream.read(min(chunk, left))
            if not b:
                break
            f.write(b)
            left -= len(b)
    if left > 0:
        os.unlink(tmp)
        raise ValueError(f"The upload of «{name}» was interrupted: {_human(length - left)} of {_human(length)} "
                         f"received")
    return register(tmp, name, owned=True)


def from_text(text: str, name: str) -> str:
    """Registers a measurement given as text (e.g. the example measurement)."""
    fd, tmp = tempfile.mkstemp(dir=_tmpdir(), suffix=Path(name).suffix[:8] or ".csv")
    with os.fdopen(fd, "wb") as f:
        f.write(text.encode("utf-8"))
    return register(tmp, name, owned=True)


def info(handle: str) -> dict:
    f = _STORE.get(handle)
    return {"handle": handle, "name": f["name"], "size": f["size"]} if f else {}


def _file(m: dict) -> dict:
    """The file of a measurement description: a registered handle or inline ``text`` / base64 ``data``."""
    if m.get("handle"):
        f = _STORE.get(m["handle"])
        if f is None:
            raise ValueError(f"The measurement file «{m.get('name') or 'measurement'}» is no longer loaded "
                             f"(the application was restarted): open it again")
        return f
    if m.get("data"):
        data = str(m["data"])
        if data.lstrip().startswith("data:") and "," in data[:200]:
            data = data.split(",", 1)[1]
        raw = base64.b64decode(data)
    elif m.get("text") is not None:
        raw = str(m["text"]).encode("utf-8")
    else:
        raise ValueError("No measurement file: open a CSV or .mat file first")
    return {"path": None, "raw": raw, "name": m.get("name") or "measurement", "size": len(raw), "owned": False,
            "cache": OrderedDict(), "layout": None}


def _open(f: dict):
    return open(f["path"], "rb") if f["path"] is not None else io.BytesIO(f["raw"])


def _fail(f: dict, reason: str) -> ValueError:
    return ValueError(f"«{f['name']}» ({_human(f['size'])}): {reason}")


def _kind(f: dict) -> str:
    """'mat', 'mat73' (HDF5), 'fig' or 'csv'; a binary .mat file never goes to the CSV reader (REQ-EMC-010 b); a .mat
    written by ``save -ascii`` holds only numbers as text and is read as a CSV without header (REQ-EMC-013 b)."""
    if f["size"] == 0:
        raise _fail(f, "the file is empty")
    with _open(f) as fh:
        head = fh.read(600)
    if head[:4] == b"\x89HDF" or head[512:516] == b"\x89HDF" or b"MATLAB 7.3" in head[:128] \
            or f["name"].lower().endswith((".h5", ".hdf5")):
        return "mat73"
    if f["name"].lower().endswith(".fig"):
        return "fig"
    if head[:6] == b"MATLAB":
        return "mat"
    if f["name"].lower().endswith(".mat"):
        return "csv" if _ASCII_NUMBERS.match(head[:512]) else "mat"
    if not head.strip():
        raise _fail(f, "the file has only blank lines")
    return "csv"


def _cache_put(f: dict, name: str, v: np.ndarray) -> None:
    c = f["cache"]
    c[name] = v
    c.move_to_end(name)
    while len(c) > CACHE_VECTORS:
        c.popitem(last=False)


# ======================================================================== CSV
def _decode(raw: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def _num(s: str, comma: bool) -> float:
    return float(s.strip().replace(",", ".") if comma else s.strip())


def _csv_layout(f: dict) -> dict:
    """Separator, decimal comma, header and column names, read from the first lines only."""
    if f["layout"]:
        return f["layout"]
    with _open(f) as fh:
        raw = fh.read(256 * 1024)
        more = bool(fh.read(1))
    text, enc = _decode(raw)
    if enc == "utf-8-sig" and more:      # a multi-byte character may be cut at the end of the block
        text = text.rstrip("�")
    lines = text.splitlines()            # CRLF, LF and CR only
    if more and lines:
        lines = lines[:-1]               # the last line may be incomplete
    rows = [ln for ln in lines if ln.strip()]
    if not rows:
        raise _fail(f, "no text lines were found")
    sample = rows[:25]
    delim = None
    for d in ("\t", ";", ","):
        counts = {ln.count(d) for ln in sample[1:] or sample}
        if sample[0].count(d) > 0 and len(counts) == 1 and counts.pop() > 0:
            delim = d
            break
    if delim is None:                    # spaces, as written by MATLAB save -ascii (REQ-EMC-013 b)
        counts = {len(ln.split()) for ln in sample[1:] or sample}
        if len(sample[0].split()) > 1 and len(counts) == 1 and counts.pop() > 1:
            delim = " "
    if delim is None:
        raise _fail(f, f"{len(rows)} lines read but no column separator found: a time column and at least one "
                       f"channel are needed, separated by «;», «,», tab or spaces")
    sep = None if delim == " " else delim
    comma = delim != "," and any(re.search(r"\d,\d", ln) for ln in sample)
    first = [c.strip().strip('"') for c in sample[0].split(sep)]
    try:
        _num(first[0], comma)
        header = False
        names = ["t"] + [f"channel_{i}" for i in range(1, len(first))]
    except ValueError:
        header = True
        names = [h or f"channel_{i}" for i, h in enumerate(first)]
    if len(names) < 2:
        raise _fail(f, "a time column and at least one channel are needed")
    data_rows = rows[1:] if header else rows
    if not data_rows:
        raise _fail(f, "the file has a header line but no data")
    for k, ln in enumerate(data_rows[:5]):
        try:
            _num(ln.split(sep)[0], comma)
        except ValueError:
            raise _fail(f, f"line {k + 1 + header} is not numeric: «{ln[:60]}»") from None
    # rows: exact when the whole file was read, else estimated from the line breaks
    if not more:
        n = len(data_rows)
    else:
        nl = 0
        with _open(f) as fh:
            buf = fh.read(1 << 22)
            sep = b"\n" if b"\n" in buf else b"\r"
            while buf:
                nl += buf.count(sep)
                buf = fh.read(1 << 22)
        n = max(nl + 1 - int(header), 0)
    lay = {"delim": delim, "comma": comma, "header": header, "names": names, "rows": n, "encoding": enc}
    f["layout"] = lay
    return lay


def _csv_columns(f: dict, idx: list[int]) -> np.ndarray:
    lay = _csv_layout(f)
    fh = _open(f)
    txt = io.TextIOWrapper(fh, encoding=lay["encoding"], errors="replace", newline=None)
    comma = lay["comma"]

    def gen():
        skip = lay["header"]
        for ln in txt:
            if not ln.strip():
                continue
            if skip:
                skip = False
                continue
            yield ln.replace(",", ".") if comma else ln
    try:
        arr = np.loadtxt(gen(), delimiter=None if lay["delim"] == " " else lay["delim"], usecols=idx, ndmin=2,
                         dtype=float)
    except ValueError as exc:
        raise _fail(f, f"the data are not numeric ({exc})") from None
    finally:
        txt.close()
    if arr.shape[0] < 3:
        raise _fail(f, f"only {arr.shape[0]} data rows: at least 3 are needed")
    return arr


def _csv_vector(f: dict, name: str) -> np.ndarray:
    lay = _csv_layout(f)
    if name not in lay["names"]:
        raise _fail(f, f"there is no column «{name}»")
    if name in f["cache"]:
        return f["cache"][name]
    v = _csv_columns(f, [lay["names"].index(name)])[:, 0]
    _cache_put(f, name, v)
    return v


def parse_csv(text: str) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Time and channels of a CSV given as text (all columns)."""
    f = _file({"text": text, "name": "measurement.csv"})
    _kind(f)
    lay = _csv_layout(f)
    arr = _csv_columns(f, list(range(len(lay["names"]))))
    return arr[:, 0], {lay["names"][i]: arr[:, i] for i in range(1, arr.shape[1])}


# ======================================================================== MATLAB .mat
def _walk(name, v, vecs: dict, scal: dict, depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(v, np.ndarray) and v.dtype.names:                  # structure
        if v.size == 1:
            for fld in v.dtype.names:
                _walk(f"{name}.{fld}", v[fld].flat[0] if v[fld].size == 1 else v[fld], vecs, scal, depth + 1)
        else:                                                         # structure array (REQ-EMC-013 a)
            for i, el in enumerate(v.ravel(order="F")):
                for fld in v.dtype.names:
                    _walk(f"{name}({i + 1}).{fld}", el[fld], vecs, scal, depth + 1)
        return
    if isinstance(v, np.ndarray) and v.dtype == object:              # cell array
        for i, x in enumerate(v.ravel(order="F")):
            _walk(f"{name}{{{i + 1}}}", x, vecs, scal, depth + 1)
        return
    if not isinstance(v, np.ndarray) or not (np.issubdtype(v.dtype, np.number) or v.dtype == bool):
        return
    a = np.real(v).astype(float)
    if a.ndim > 2:                       # e.g. 1×1×N values of Simulink: one non-singleton dimension (REQ-EMC-013 a)
        a = np.squeeze(a)
        if a.ndim > 2:
            return
    if a.size == 1:
        scal[name] = float(a.flat[0])
    elif a.ndim == 2 and min(a.shape) == 1 and a.size >= 3:
        vecs[name] = a.ravel()
    elif a.ndim == 2 and a.size >= 3:
        cols = a if a.shape[0] >= a.shape[1] else a.T
        for i in range(cols.shape[1]):
            vecs[f"{name}(:,{i + 1})"] = cols[:, i]
    elif a.ndim == 1 and a.size >= 3:
        vecs[name] = a


def _loadmat(f: dict, names: list[str]) -> dict:
    from scipy.io import loadmat
    try:
        with _open(f) as fh:
            return loadmat(fh, squeeze_me=False, struct_as_record=True, variable_names=names)
    except Exception as exc:  # noqa: BLE001 - scipy raises several kinds for a damaged file
        raise _fail(f, f"the .mat file could not be read ({exc})") from None


def _mat_list(f: dict) -> tuple[dict[str, int], dict[str, float]]:
    """Vectors (name → length) and scalars of a .mat file, reading only scalars, structures and cells."""
    if f["layout"]:
        return f["layout"]["vectors"], f["layout"]["scalars"]
    from scipy.io import whosmat
    try:
        with _open(f) as fh:
            who = whosmat(fh)
    except Exception as exc:  # noqa: BLE001
        raise _fail(f, f"the .mat file could not be read ({exc})") from None
    order, to_load, skipped = [], [], []
    for name, shape, cls in who:
        n = int(np.prod(shape)) if len(shape) else 1
        if cls in _NUMERIC and n >= 3 and len([d for d in shape if d > 1]) == 1:   # also 1×1×N
            order.append(("vec", name, n))
        elif cls in _NUMERIC and n >= 3 and len(shape) == 2:
            rows, cols = (shape[0], shape[1]) if shape[0] >= shape[1] else (shape[1], shape[0])
            order += [("vec", f"{name}(:,{i + 1})", rows) for i in range(cols)]
        elif cls in _NUMERIC and n >= 3 and len(shape) == 1:
            order.append(("vec", name, n))
        elif (cls in _NUMERIC and n == 1) or cls in ("struct", "cell"):
            order.append(("load", name, 0))
            to_load.append(name)
        elif cls not in _NUMERIC and cls not in _TEXT:
            skipped.append({"name": name, "class": cls})
    loaded = _loadmat(f, to_load) if to_load else {}
    vecs, scal = {}, {}
    for kind, name, n in order:
        if kind == "vec":
            vecs[name] = n
        elif name in loaded:
            sub_v, sub_s = {}, {}
            _walk(name, loaded[name], sub_v, sub_s)
            for k, v in sub_v.items():
                vecs[k] = int(v.size)
                _cache_put(f, k, v)
            scal.update(sub_s)
    _no_vectors(f, vecs, len(who), skipped)
    f["layout"] = {"vectors": vecs, "scalars": scal, "skipped": skipped}
    return vecs, scal


def _no_vectors(f: dict, vecs: dict, n_vars: int, skipped: list[dict]) -> None:
    if vecs:
        return
    if skipped:
        names = ", ".join(f"{s['name']} ({s['class']})" for s in skipped[:6]) + (" …" if len(skipped) > 6 else "")
        raise _fail(f, f"{n_vars} variables read but none is a numeric array: {names}. {OBJECT_HINT}")
    raise _fail(f, f"{n_vars} variables read but no numeric vector with at least 3 samples")


def _mat_vector(f: dict, name: str) -> np.ndarray:
    vecs, _ = _mat_list(f)
    if name not in vecs:
        raise _fail(f, f"there is no numeric vector «{name}»")
    if name in f["cache"]:
        f["cache"].move_to_end(name)
        return f["cache"][name]
    top = re.split(r"[.({]", name, maxsplit=1)[0]
    loaded = _loadmat(f, [top])
    sub_v, sub_s = {}, {}
    if top in loaded:
        _walk(top, loaded[top], sub_v, sub_s)
    if name not in sub_v:
        raise _fail(f, f"«{name}» could not be read")
    _cache_put(f, name, sub_v[name])
    return sub_v[name]


def parse_mat(raw: bytes) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """Vectors (length ≥ 3) and scalars of a MATLAB .mat file given as bytes, flattened with dotted names."""
    f = {"path": None, "raw": raw, "name": "measurement.mat", "size": len(raw), "owned": False,
         "cache": OrderedDict(), "layout": None}
    kind, vecs, scal = _listing(f)
    return {k: _vector(f, kind, k) for k in vecs}, scal


# ======================================================================== MATLAB v7.3 and HDF5 (REQ-EMC-012)
# MATLAB writes each array transposed (HDF5 shape = MATLAB dims reversed) with its class in the attribute
# MATLAB_class; a scalar structure is a group, a structure array a group of reference datasets, a cell a dataset of
# references into «#refs#»; objects carry MATLAB_object_decode and sparse matrices MATLAB_sparse.
def _h5_file(f: dict):
    try:
        import h5py
    except ImportError:                                  # pragma: no cover - h5py is a dependency
        raise _fail(f, "reading MATLAB v7.3 (HDF5) files needs the Python package h5py") from None
    try:
        return h5py.File(str(f["path"]) if f["path"] is not None else io.BytesIO(f["raw"]), "r")
    except Exception as exc:  # noqa: BLE001 - h5py raises several kinds for a damaged file
        raise _fail(f, f"the MATLAB v7.3 (HDF5) file could not be read ({exc})") from None


def _h5_attr(obj, key: str):
    v = obj.attrs.get(key)
    if isinstance(v, bytes):
        return v.decode("ascii", "replace")
    if isinstance(v, np.ndarray) and v.dtype.kind == "S" and v.size == 1:
        return v.flat[0].decode("ascii", "replace")
    return v


def _h5_real(a: np.ndarray) -> np.ndarray:
    if a.dtype.names and "real" in a.dtype.names:        # MATLAB complex: compound (real, imag)
        a = a["real"]
    return np.real(np.asarray(a)).astype(float)


def _h5_walk(h, obj, name: str, matlab: bool, out: dict, depth: int = 0) -> None:
    import h5py
    if depth > 8:
        return
    cls = _h5_attr(obj, "MATLAB_class") if matlab else None
    if "MATLAB_object_decode" in obj.attrs or (cls and cls not in _NUMERIC | _TEXT | {"struct", "cell"}):
        out["skipped"].append({"name": name, "class": cls or "object"})
        return
    if "MATLAB_sparse" in obj.attrs:
        out["skipped"].append({"name": name, "class": "sparse"})
        return
    if isinstance(obj, h5py.Group):
        for key in obj:
            if key.startswith("#"):
                continue
            child = obj[key]
            if (matlab and isinstance(child, h5py.Dataset) and child.dtype == h5py.ref_dtype
                    and _h5_attr(child, "MATLAB_class") is None):    # field of a structure array
                refs = child[()]
                for i, r in enumerate(refs.flat):
                    sub = f"{name}.{key}" if refs.size == 1 else f"{name}({i + 1}).{key}"
                    if r:
                        _h5_walk(h, h[r], sub, matlab, out, depth + 1)
                continue
            _h5_walk(h, child, f"{name}.{key}" if name else key, matlab, out, depth + 1)
        return
    if not isinstance(obj, h5py.Dataset) or "MATLAB_empty" in obj.attrs or cls in _TEXT:
        return
    if obj.dtype == h5py.ref_dtype:                                  # cell array
        if matlab and cls not in (None, "cell"):
            return
        for i, r in enumerate(obj[()].flat):
            if r:
                _h5_walk(h, h[r], f"{name}{{{i + 1}}}", matlab, out, depth + 1)
        return
    dt = obj.dtype
    if not (dt.kind in "biufc" or (dt.names and "real" in dt.names)):
        return
    shape = tuple(obj.shape[::-1]) if matlab else tuple(obj.shape)   # MATLAB dims
    n = int(np.prod(shape)) if shape else 1
    if n == 1:
        out["scalars"][name] = float(_h5_real(obj[()]).ravel()[0])
    elif n >= 3 and len([d for d in shape if d > 1]) == 1:          # vector, also 1×1×N (REQ-EMC-013 a)
        out["vectors"][name] = n
        out["where"][name] = (obj.name, None)
    elif n >= 3 and len(shape) == 2:
        rows, cols = shape
        # one entry per column of the MATLAB matrix (per row when the matrix is wider than tall)
        along = 1 if rows >= cols else 0
        k = shape[along]
        for i in range(k):
            vn = f"{name}(:,{i + 1})"
            out["vectors"][vn] = shape[1 - along]
            ax = (0 if along == 1 else 1) if matlab else along       # axis of the HDF5 array to index
            out["where"][vn] = (obj.name, (ax, i))


def _h5_list(f: dict) -> tuple[dict[str, int], dict[str, float]]:
    """Vectors and scalars of a MATLAB v7.3 / HDF5 file: only shapes, scalars and references are read."""
    if f["layout"]:
        return f["layout"]["vectors"], f["layout"]["scalars"]
    with _open(f) as fh:
        matlab = fh.read(6) == b"MATLAB"
    out = {"vectors": {}, "scalars": {}, "where": {}, "skipped": []}
    with _h5_file(f) as h:
        top = [k for k in h if not k.startswith("#")]
        try:
            for key in top:
                _h5_walk(h, h[key], key, matlab, out)
        except Exception as exc:  # noqa: BLE001
            raise _fail(f, f"the MATLAB v7.3 (HDF5) file could not be read ({exc})") from None
    _no_vectors(f, out["vectors"], len(top), out["skipped"])
    f["layout"] = out
    return out["vectors"], out["scalars"]


def _h5_vector(f: dict, name: str) -> np.ndarray:
    vecs, _ = _h5_list(f)
    if name not in vecs:
        raise _fail(f, f"there is no numeric vector «{name}»")
    if name in f["cache"]:
        f["cache"].move_to_end(name)
        return f["cache"][name]
    path, sel = f["layout"]["where"][name]
    with _h5_file(f) as h:
        ds = h[path]
        try:
            if sel is None:
                a = ds[()]
            else:
                ax, i = sel
                a = ds[i, :] if ax == 0 else ds[:, i]
        except Exception as exc:  # noqa: BLE001
            raise _fail(f, f"«{name}» could not be read ({exc})") from None
    v = _h5_real(a).ravel()
    _cache_put(f, name, v)
    return v


# ======================================================================== MATLAB figures (.fig), REQ-EMC-013 c
def _fig_list(f: dict) -> tuple[dict[str, int], dict[str, float]]:
    """X and Y data of every plotted line of a .fig file (a MAT file with the figure tree ``hgS_070000``)."""
    if f["layout"]:
        return f["layout"]["vectors"], f["layout"]["scalars"]
    from scipy.io import loadmat
    try:
        with _open(f) as fh:
            d = loadmat(fh, squeeze_me=True, struct_as_record=False)
    except NotImplementedError:
        raise _fail(f, "this figure was saved as MATLAB v7.3; open it in MATLAB and save it with savefig "
                       "(default format)") from None
    except Exception as exc:  # noqa: BLE001
        raise _fail(f, f"the .fig file could not be read ({exc})") from None
    root = d.get("hgS_070000")
    if root is None:
        raise _fail(f, "the figure has no plot data that can be read outside MATLAB; in MATLAB: h = findobj(gcf, "
                       "'Type', 'line'); t = h(1).XData; x = h(1).YData; save('data.mat', 't', 'x')")
    data: dict[str, np.ndarray] = {}
    count = {"axes": 0}

    def kids(node):
        c = getattr(node, "children", None)
        if c is None or (isinstance(c, np.ndarray) and c.size == 0):
            return []
        return list(np.atleast_1d(c))

    def visit(node, ax: str, depth: int = 0):
        if depth > 12:
            return
        typ = str(getattr(node, "type", "") or "")
        props = getattr(node, "properties", None)
        if typ == "axes":
            count["axes"] += 1
            ax = f"axes {count['axes']}"
            count[ax] = 0
        x = getattr(props, "XData", None) if props is not None else None
        y = getattr(props, "YData", None) if props is not None else None
        if x is not None and y is not None:
            x, y = np.asarray(x, dtype=float).ravel(), np.asarray(y, dtype=float).ravel()
            if x.size >= 3 and x.size == y.size:
                count[ax] = count.get(ax, 0) + 1
                label = getattr(props, "DisplayName", "")
                label = label if isinstance(label, str) and label.strip() else f"line {count[ax]}"
                base = f"{ax} · {label.strip()}"
                while f"{base} · X" in data:
                    base += "'"
                data[f"{base} · X"], data[f"{base} · Y"] = x, y
        for k in kids(node):
            visit(k, ax, depth + 1)

    for r in np.atleast_1d(root):
        visit(r, "figure")
    if not data:
        raise _fail(f, "the figure has no plotted line with at least 3 points")
    f["layout"] = {"vectors": {k: int(v.size) for k, v in data.items()}, "scalars": {}, "skipped": [], "data": data}
    return f["layout"]["vectors"], {}


def _fig_vector(f: dict, name: str) -> np.ndarray:
    _fig_list(f)
    if name not in f["layout"]["data"]:
        raise _fail(f, f"there is no line data «{name}»")
    return f["layout"]["data"][name]


# ======================================================================== variables, signals
def _listing(f: dict) -> tuple[str, dict[str, int], dict[str, float]]:
    kind = _kind(f)
    if kind == "mat":
        vecs, scal = _mat_list(f)
        return kind, vecs, scal
    if kind == "mat73":
        vecs, scal = _h5_list(f)
        return kind, vecs, scal
    if kind == "fig":
        vecs, scal = _fig_list(f)
        return kind, vecs, scal
    lay = _csv_layout(f)
    return kind, {n: lay["rows"] for n in lay["names"]}, {}


def _vector(f: dict, kind: str, name: str) -> np.ndarray:
    if kind == "mat73":
        return _h5_vector(f, name)
    if kind == "fig":
        return _fig_vector(f, name)
    return _mat_vector(f, name) if kind == "mat" else _csv_vector(f, name)


def load_signals(m: dict) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """All the signals of a measurement file (reads every variable: only for small files)."""
    f = _file(m)
    kind, vecs, scal = _listing(f)
    if kind == "csv":
        lay = _csv_layout(f)
        arr = _csv_columns(f, list(range(len(lay["names"]))))
        return {n: arr[:, i] for i, n in enumerate(lay["names"])}, {}
    return {n: _vector(f, kind, n) for n in vecs}, scal


def columns(m: dict) -> dict:
    """Variables of a measurement file and a guess of the time vector and the channel (reads the header only)."""
    f = _file(m)
    kind, vecs, scal = _listing(f)
    names = list(vecs)
    depth = lambda n: len(re.findall(r"[.({]", n))                 # a top-level «time» before «rec.time»
    time = next((n for n in sorted(names, key=depth) if n.split(".")[-1].lower() in TIME_NAMES), None)
    if time is None and kind == "csv":
        time = names[0]
    if time is None:
        for n in names[:5]:
            try:
                v = _vector(f, kind, n)
            except ValueError:
                continue
            if np.all(np.diff(v) > 0):
                time = n
                break
    chan = next((n for n in names if n != time and (time is None or vecs[n] == vecs[time])), None)
    fs = next((v for k, v in scal.items() if k.split(".")[-1].lower() in ("fs", "f_s", "samplerate", "sample_rate")),
              None)
    return {"variables": [{"name": n, "length": int(vecs[n])} for n in names],
            "scalars": [{"name": k, "value": v} for k, v in scal.items()], "time": time, "channel": chan, "fs": fs,
            "file": {"name": f["name"], "size": f["size"], "kind": "csv" if kind == "csv" else "mat",
                     "format": {"mat73": "v7.3 (HDF5)", "fig": "figure (.fig)"}.get(kind), "variables": len(names)},
            "skipped": list((f["layout"] or {}).get("skipped") or []), "skipped_hint": OBJECT_HINT}


def spectra(t: np.ndarray, x: np.ndarray, window_s: float = 0.5, overlap: float = 0.5, window: str = "hann"):
    dt = float(np.median(np.diff(t)))
    if dt <= 0:
        raise ValueError("The time column must be increasing")
    fs = 1 / dt
    n = int(round(window_s * fs))
    if n < 16 or n > x.size:
        raise ValueError(f"Window of {window_s} s not valid for {x.size / fs:.2f} s of signal at {fs:.0f} Hz")
    step = max(1, int(n * (1 - overlap)))
    wfun, enbw = WINDOWS.get(window, WINDOWS["hann"])
    w = wfun(n)
    starts = list(range(0, x.size - n + 1, step))
    segs = np.array([x[s:s + n] for s in starts])
    dc = segs.mean(axis=1)
    # the mean of each window is removed so that DC does not leak into the first bins
    X = np.abs(np.fft.rfft((segs - dc[:, None]) * w, axis=1)) * 2 / w.sum() / np.sqrt(2)
    X[:, 0] = np.abs(dc)
    f = np.fft.rfftfreq(n, dt)
    return {"f": f, "windows": X, "t0": np.array(starts) * dt, "fs": fs, "n": n, "enbw": enbw,
            "mean": np.sqrt(np.mean(X ** 2, axis=0)), "max": X.max(axis=0)}


def signal(m: dict) -> tuple[np.ndarray, np.ndarray, str, list[str]]:
    """Time and channel chosen in a measurement description ``m`` (file, time, channel, fs); reads only those."""
    f = _file(m)
    kind, vecs, _ = _listing(f)
    names = list(vecs)
    tname = m.get("time")
    if tname not in vecs and not m.get("fs"):
        tname = columns(m)["time"]
    chan = m.get("channel")
    if chan not in vecs or chan == tname:
        chan = next((n for n in names if n != tname and (tname is None or vecs[n] == vecs[tname])), None)
    if chan is None:
        raise ValueError("Choose the channel to analyse")
    x = _vector(f, kind, chan)
    if m.get("fs") and (not tname or tname not in vecs):
        t = np.arange(x.size) / float(m["fs"])
    else:
        if tname is None:
            raise ValueError("Choose the time vector, or give the sampling frequency")
        t = _vector(f, kind, tname)
        if t.size != x.size:
            raise ValueError(f"The time vector «{tname}» has {t.size} samples and the channel «{chan}» {x.size}: "
                             f"choose vectors of the same length")
    return t, x, chan, [n for n in names if n != tname]


def analyse(text, channel: str | None, scale: float = 1.0, window_s: float = 0.5,
            overlap: float = 0.5, window: str = "hann", reqs: list[dict] | None = None) -> dict:
    """``text`` is the CSV text (first column = time) or a measurement description dict (REQ-EMC-007)."""
    m = text if isinstance(text, dict) else {"text": text, "channel": channel, "name": "measurement.csv"}
    t, x, channel, chans = signal(m)
    x = x * float(scale)
    sp = spectra(t, x, window_s, overlap, window)
    evals = []
    for r in reqs or []:
        T = float(r.get("integration_ms") or window_s * 1e3) / 1e3
        try:
            s2 = sp if abs(T - window_s) < 1e-9 else spectra(t, x, T, overlap, window)
        except ValueError as exc:
            evals.append({"id": r.get("id"), "name": r.get("name"), "error": str(exc)})
            continue
        per_window = [evaluate_spectrum(s2["f"], Xw, r, s2["enbw"]) for Xw in s2["windows"]]
        worst = []
        for bi in range(len(r.get("bands") or [])):
            vals = [pw[bi] for pw in per_window]
            k = int(np.argmax([v["value"] for v in vals]))
            worst.append({**vals[k], "t_worst_s": float(s2["t0"][k])})
        evals.append({"id": r.get("id"), "name": r.get("name"), "unit": r.get("unit"), "window_s": T,
                      "bands": worst, "pass": all(b["pass"] for b in worst),
                      "worst_margin_dB": min((b["margin_dB"] for b in worst if b["margin_dB"] is not None), default=None)})
    return {"channels": chans, "channel": channel, "t": t, "x": x, "spectra": sp, "evaluation": evals,
            "duration_s": float(t[-1] - t[0]), "fs": sp["fs"]}


def example_csv(seed: int = 3) -> str:
    """Synthetic line current signal (DC + 12-pulse harmonics + PWM + noise)."""
    rng = np.random.default_rng(seed)
    fs, T = 10_000, 2.0
    t = np.arange(int(fs * T)) / fs
    i = 400 + rng.normal(0, 0.3, t.size)
    for f, a in [(100, 2.0), (300, 1.0), (600, 4.0), (1200, 1.2), (1800, 0.4)]:
        i += np.sqrt(2) * a * np.cos(2 * np.pi * f * t + rng.uniform(0, 2 * np.pi))
    for f, a in [(2000, 1.5), (2120, 0.5), (1880, 0.5), (4000, 0.6)]:
        i += np.sqrt(2) * a * (1 + 0.3 * np.sin(2 * np.pi * 0.7 * t)) * np.cos(2 * np.pi * f * t)
    lines = ["t_s,I_line_A"] + [f"{a:.5f},{b:.4f}" for a, b in zip(t, i)]
    return "\n".join(lines) + "\n"
