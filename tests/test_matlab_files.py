"""More MATLAB files for measurements (REQ-EMC-013, after REQ-EMC-012): v4/v6/v7, structure arrays and 1×1×N
Simulink values in every version, save -ascii and .fig. The files are written here without MATLAB; the v7.3 writer follows the MATLAB layout
(512-byte header, column-major data, ``MATLAB_class`` attributes, cells and structure arrays as references)."""
import itertools

import h5py
import numpy as np
import pytest
import scipy.io

from simtool.harmonics import measurement

FS = 2000.0
T = np.arange(400) / FS
X = 100 * np.sin(2 * np.pi * 50 * T) + 5 * np.sin(2 * np.pi * 300 * T)


class Obj:
    """A MATLAB object (table, timeseries…) as MATLAB stores it in a v7.3 file."""
    def __init__(self, cls):
        self.cls = cls


_CLASS = {np.dtype("float64"): "double", np.dtype("float32"): "single", np.dtype("int16"): "int16",
          np.dtype("int32"): "int32", np.dtype("uint8"): "uint8", np.dtype("int64"): "int64"}


def write_v73(path, variables: dict) -> None:
    ids = itertools.count()
    with h5py.File(path, "w", userblock_size=512) as h:
        refs = h.create_group("#refs#")

        def ref_of(value):
            name = f"r{next(ids)}"
            put(refs, name, value)
            return refs[name].ref

        def put(parent, name, v):
            if isinstance(v, dict):                                   # structure
                g = parent.create_group(name)
                g.attrs["MATLAB_class"] = np.bytes_("struct")
                for k, x in v.items():
                    put(g, k, x)
            elif isinstance(v, list):                                 # 1×N structure array
                g = parent.create_group(name)
                g.attrs["MATLAB_class"] = np.bytes_("struct")
                for k in v[0]:
                    g.create_dataset(k, data=np.array([[ref_of(e[k])] for e in v], dtype=h5py.ref_dtype))
            elif isinstance(v, tuple):                                # 1×N cell
                ds = parent.create_dataset(name, data=np.array([[ref_of(e)] for e in v], dtype=h5py.ref_dtype))
                ds.attrs["MATLAB_class"] = np.bytes_("cell")
            elif isinstance(v, str):
                ds = parent.create_dataset(name, data=np.array([[ord(c)] for c in v], dtype=np.uint16))
                ds.attrs["MATLAB_class"] = np.bytes_("char")
                ds.attrs["MATLAB_int_decode"] = np.int32(2)
            elif isinstance(v, Obj):
                ds = parent.create_dataset(name, data=np.array([[3707764736], [2], [1], [1], [1], [1]], np.uint32))
                ds.attrs["MATLAB_class"] = np.bytes_(v.cls)
                ds.attrs["MATLAB_object_decode"] = np.int32(3)
            else:
                a = np.asarray(v)
                if a.ndim == 1:
                    a = a[:, None]                                    # MATLAB column vector
                data = a.transpose()                                  # column-major: dimensions reversed
                if a.dtype == bool:
                    data, cls = data.astype(np.uint8), "logical"
                elif np.iscomplexobj(a):
                    cls = "double"
                    c = np.empty(data.shape, dtype=[("real", "<f8"), ("imag", "<f8")])
                    c["real"], c["imag"] = data.real, data.imag
                    data = c
                else:
                    cls = _CLASS[a.dtype]
                ds = parent.create_dataset(name, data=data)
                ds.attrs["MATLAB_class"] = np.bytes_(cls)

        for k, v in variables.items():
            put(h, k, v)
    head = b"MATLAB 7.3 MAT-file, Platform: GLNXA64, Created on: Fri Dec 18 10:00:00 2026 HDF5 schema 1.00 ."
    with open(path, "r+b") as fh:
        fh.write(head.ljust(116) + b"\0" * 8 + b"\x00\x02" + b"IM")


def _names(cols):
    return [v["name"] for v in cols["variables"]]


def test_v73_simulink_1x1xn_values(tmp_path):
    p = tmp_path / "scope73.mat"
    write_v73(p, {"ScopeData": {"time": T, "signals": [{"values": 8 * X, "label": "U"},
                                                      {"values": X.reshape(1, 1, -1), "label": "I"}]}})
    h = measurement.register(p)
    cols = measurement.columns({"handle": h})
    assert set(_names(cols)) == {"ScopeData.time", "ScopeData.signals(1).values", "ScopeData.signals(2).values"}
    _, x, _, _ = measurement.signal({"handle": h, "time": "ScopeData.time", "channel": "ScopeData.signals(2).values"})
    assert np.allclose(x, X)


@pytest.mark.parametrize("fmt,compress", [("4", False), ("5", False), ("5", True)])
def test_v4_v6_v7(tmp_path, fmt, compress):
    p = tmp_path / f"v{fmt}{compress}.mat"
    scipy.io.savemat(p, {"time": T[:, None], "I_line_A": X[:, None], "M": np.column_stack([X, 2 * X])},
                     format=fmt, do_compression=compress)
    h = measurement.register(p)
    cols = measurement.columns({"handle": h})
    assert {"time", "I_line_A", "M(:,1)", "M(:,2)"} <= set(_names(cols)) and cols["time"] == "time"
    _, x, _, _ = measurement.signal({"handle": h, "time": "time", "channel": "M(:,2)"})
    assert np.allclose(x, 2 * X)


def test_v7_structure_arrays_and_simulink_values(tmp_path):
    p = tmp_path / "scope.mat"
    sig = np.zeros((1, 2), dtype=[("values", object), ("label", object)])
    sig[0, 0] = (X[:, None], "U")
    sig[0, 1] = ((3 * X).reshape(1, 1, -1), "I")                    # Simulink 1×1×N
    scipy.io.savemat(p, {"ScopeData": {"time": T[:, None], "signals": sig}})
    h = measurement.register(p)
    cols = measurement.columns({"handle": h})
    assert _names(cols) == ["ScopeData.time", "ScopeData.signals(1).values", "ScopeData.signals(2).values"]
    assert cols["time"] == "ScopeData.time"
    _, x, _, _ = measurement.signal({"handle": h, "time": "ScopeData.time", "channel": "ScopeData.signals(2).values"})
    assert np.allclose(x, 3 * X)


def test_v7_top_level_3d_array(tmp_path):
    p = tmp_path / "nd.mat"
    scipy.io.savemat(p, {"t": T[:, None], "v": X.reshape(1, 1, -1)})
    h = measurement.register(p)
    assert "v" in _names(measurement.columns({"handle": h}))
    _, x, _, _ = measurement.signal({"handle": h, "time": "t", "channel": "v"})
    assert np.allclose(x, X)


@pytest.mark.parametrize("name", ["ascii.mat", "ascii.txt"])
def test_save_ascii(tmp_path, name):
    p = tmp_path / name
    p.write_text("".join(f"   {a:.7e}   {b:.7e}  {-b:.7e}\n" for a, b in zip(T, X)))
    h = measurement.register(p)
    cols = measurement.columns({"handle": h})
    assert _names(cols) == ["t", "channel_1", "channel_2"] and cols["time"] == "t"
    _, x, _, _ = measurement.signal({"handle": h, "time": "t", "channel": "channel_2"})
    assert np.allclose(x, -X, rtol=1e-6)


def _fig_node(typ, props=None, children=()):
    kids = np.zeros((len(children), 1), dtype=[("type", object), ("handle", object), ("properties", object),
                                               ("children", object), ("special", object)])
    for i, c in enumerate(children):
        kids[i, 0] = tuple(c[0, 0])
    node = np.zeros((1, 1), dtype=kids.dtype)
    node[0, 0] = (typ, 1.0, props or {}, kids if children else np.zeros((0, 0)), np.zeros((0, 0)))
    return node


def test_fig_lines_are_offered_as_x_and_y(tmp_path):
    p = tmp_path / "plot.fig"
    line1 = _fig_node("line", {"XData": T[None, :], "YData": X[None, :], "DisplayName": "I pantograph"})
    line2 = _fig_node("line", {"XData": T[None, :], "YData": 2 * X[None, :], "DisplayName": ""})
    ax1 = _fig_node("axes", {"Title": 1.0}, [line1, line2])
    ax2 = _fig_node("axes", {}, [_fig_node("line", {"XData": T[None, :], "YData": 3 * X[None, :]})])
    scipy.io.savemat(p, {"hgS_070000": _fig_node("figure", {}, [ax1, ax2])})
    h = measurement.register(p)
    cols = measurement.columns({"handle": h})
    assert cols["file"]["format"] == "figure (.fig)"
    assert _names(cols) == ["axes 1 · I pantograph · X", "axes 1 · I pantograph · Y", "axes 1 · line 2 · X",
                            "axes 1 · line 2 · Y", "axes 2 · line 1 · X", "axes 2 · line 1 · Y"]
    assert cols["time"] == "axes 1 · I pantograph · X" and cols["channel"] == "axes 1 · I pantograph · Y"
    _, x, _, _ = measurement.signal({"handle": h, "time": "axes 1 · I pantograph · X", "channel": "axes 2 · line 1 · Y"})
    assert np.allclose(x, 3 * X)


def test_fig_without_lines_is_explained(tmp_path):
    p = tmp_path / "empty.fig"
    scipy.io.savemat(p, {"other": np.ones((3, 1))})
    with pytest.raises(ValueError, match=r"empty\.fig.*findobj"):
        measurement.columns({"handle": measurement.register(p)})
