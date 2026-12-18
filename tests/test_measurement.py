"""Measurement files (REQ-EMC-007, REQ-EMC-010): every CSV flavour, .mat v5/v7, partial reads, clear errors,
binary upload without size limit."""
import base64
import http.client
import json
from pathlib import Path

import numpy as np
import pytest

from simtool.app import api, server
from simtool.harmonics import measurement

DATA = Path(__file__).parent / "data" / "meas"
FS = 2000.0


def _ref():
    t = np.arange(400) / FS
    return t, 100 * np.sin(2 * np.pi * 50 * t) + 5 * np.sin(2 * np.pi * 300 * t)


@pytest.mark.parametrize("name", ["lf.csv", "crlf.csv", "cr_only.csv", "bom.csv", "semicolon_decimal_comma.csv",
                                  "tab.csv"])
def test_csv_flavours_give_the_same_signal(name):
    h = measurement.register(DATA / name)
    cols = measurement.columns({"handle": h})
    assert [v["name"] for v in cols["variables"]] == ["time_s", "I_line_A"]
    assert cols["time"] == "time_s" and cols["channel"] == "I_line_A"
    assert cols["variables"][0]["length"] == 400
    t, x, chan, _ = measurement.signal({"handle": h, "time": cols["time"], "channel": cols["channel"]})
    tr, xr = _ref()
    assert chan == "I_line_A"
    assert np.allclose(t, tr, atol=1e-6) and np.allclose(x, xr, atol=1e-5)


def test_csv_without_header_uses_the_first_column_as_time():
    cols = measurement.columns({"handle": measurement.register(DATA / "no_header.csv")})
    assert [v["name"] for v in cols["variables"]] == ["t", "channel_1"] and cols["time"] == "t"


def test_legacy_inline_text_still_works():
    t, ch = measurement.parse_csv("t;I\r0,0;1,5\r0,001;2,5\r0,002;3,5\r")
    assert np.allclose(t, [0, 0.001, 0.002]) and np.allclose(ch["I"], [1.5, 2.5, 3.5])


@pytest.mark.parametrize("name", ["v5.mat", "v7.mat"])
def test_mat_v5_and_v7(name):
    h = measurement.register(DATA / name)
    cols = measurement.columns({"handle": h})
    assert {"time", "I_line_A"} <= {v["name"] for v in cols["variables"]}
    assert cols["time"] == "time"
    if name == "v7.mat":
        assert cols["fs"] == FS
    t, x, _, _ = measurement.signal({"handle": h, "time": "time", "channel": "I_line_A"})
    tr, xr = _ref()
    assert np.allclose(t, tr) and np.allclose(x, xr)


def test_mat_reads_only_the_chosen_variables():
    h = measurement.register(DATA / "many_columns.mat")
    cols = measurement.columns({"handle": h})
    assert len(cols["variables"]) == 31 and cols["time"] == "t"
    f = measurement._STORE[h]
    assert len(f["cache"]) == 0                          # listing reads no numeric vector
    _, x, _, _ = measurement.signal({"handle": h, "time": "t", "channel": "ch07"})
    assert set(f["cache"]) == {"t", "ch07"}
    assert np.allclose(x, 8 * _ref()[1])


def test_mat_v73_offers_the_same_variables_as_v7():
    """REQ-EMC-012: MATLAB v7.3 (HDF5) is read directly (file written with the HDF5 layout of MATLAB)."""
    h = measurement.register(DATA / "v73.mat")
    cols = measurement.columns({"handle": h})
    names = {v["name"] for v in cols["variables"]}
    assert names == {"time", "I_line_A", "both(:,1)", "both(:,2)", "rec.time", "rec.I_pant", "c{1}", "z", "trip",
                     "i16", "runs(1).I", "runs(2).I"}
    assert all(v["length"] == 400 for v in cols["variables"])
    assert cols["time"] == "time" and cols["fs"] == FS and cols["file"]["kind"] == "mat" and cols["file"]["format"].startswith("v7.3")
    assert cols["skipped"] == [{"name": "ts", "class": "timeseries"}]      # objects are named, not offered
    f = measurement._STORE[h]
    assert len(f["cache"]) == 0                                            # listing reads no vector
    tr, xr = _ref()
    expect = {"I_line_A": xr, "both(:,1)": tr, "both(:,2)": 4 * xr, "rec.I_pant": 2 * xr, "c{1}": 3 * xr, "z": xr,
              "trip": (xr > 0).astype(float), "i16": np.round(xr), "runs(1).I": 10 * xr, "runs(2).I": 20 * xr}
    for chan, ref in expect.items():
        t, x, _, _ = measurement.signal({"handle": h, "time": "time", "channel": chan})
        assert np.allclose(t, tr) and np.allclose(x, ref), chan
    a = measurement.analyse({"handle": h, "time": "time", "channel": "I_line_A"}, None, window_s=0.1)
    assert a["fs"] == pytest.approx(FS)


def test_mat_v73_given_inline_as_bytes():
    raw = (DATA / "v73.mat").read_bytes()
    vecs, scal = measurement.parse_mat(raw)
    assert np.allclose(vecs["both(:,2)"], 4 * _ref()[1]) and scal["Fs"] == FS


def test_clear_errors():
    with pytest.raises(ValueError, match=r"empty\.csv.*the file is empty"):
        measurement.columns({"handle": measurement.register(DATA / "empty.csv")})
    with pytest.raises(ValueError, match=r"none is a numeric array: T \(table\), ts \(timeseries\).*ts\.Time"):
        measurement.columns({"handle": measurement.register(DATA / "v73_only_objects.mat")})
    with pytest.raises(ValueError) as exc:                # a .mat never falls back to the CSV reader
        measurement.columns({"handle": measurement.register(DATA / "not_a_mat.mat")})
    assert "CSV" not in str(exc.value) and "not_a_mat.mat" in str(exc.value)
    with pytest.raises(ValueError, match="no longer loaded"):
        measurement.columns({"handle": "0123456789abcdef", "name": "x.csv"})
    with pytest.raises(ValueError, match="not numeric"):
        measurement.columns({"text": "t;I\n0;1\nabc;2\n1;3\n", "name": "bad.csv"})


def test_inline_base64_mat_still_works():
    raw = (DATA / "v5.mat").read_bytes()
    cols = measurement.columns({"data": base64.b64encode(raw).decode(), "name": "v5.mat"})
    assert cols["time"] == "time"


def test_receive_streams_beyond_the_old_body_limit(tmp_path):
    # 61 MB of CSV, above the 60 MB limit of the JSON requests: streamed to disk in chunks, listed from its header
    line = b"0.000000;1.000000\n"
    n = (61 * 1024 * 1024) // len(line) + 1

    head = b"t;I\n"
    size = len(head) + n * len(line)

    class Stream:                                         # continuous text, delivered in arbitrary chunks
        pos = 0

        def read(self, k):
            k = min(k, size - self.pos)
            out = bytearray()
            p = self.pos
            while len(out) < k:
                if p < len(head):
                    out += head[p:p + k - len(out)]
                else:
                    q = (p - len(head)) % len(line)
                    out += line[q:q + k - len(out)]
                p = self.pos + len(out)
            self.pos += len(out)
            return bytes(out)
    s = Stream()
    h = measurement.receive(s, size, "big.csv")
    f = measurement._STORE[h]
    assert f["size"] == size > server.MAX_BODY
    cols = measurement.columns({"handle": h})
    assert cols["variables"][0]["length"] == pytest.approx(n, abs=2)


def test_upload_route_and_analysis_by_handle():
    srv, url = server.start(0)
    try:
        port = srv.server_address[1]
        body = (DATA / "semicolon_decimal_comma.csv").read_bytes()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        c.request("POST", "/api/meas/upload", body=body,
                  headers={"Content-Type": "application/octet-stream", "X-File-Name": "medici%C3%B3n.csv"})
        r = c.getresponse()
        out = json.loads(r.read())
        assert r.status == 200, out
        m = out["measurement"]
        assert m["name"] == "medición.csv" and m["size"] == len(body)
        assert out["columns"]["channel"] == "I_line_A"
        project = api.new_project()["project"]
        res = api.meas_analyse(project, {**m, "time": "time_s", "channel": "I_line_A", "window_s": 0.1})
        assert res["fs"] == pytest.approx(FS)
        c.request("POST", "/api/meas/upload", body=b"", headers={"X-File-Name": "empty.csv"})
        r = c.getresponse()
        assert r.status == 400 and "empty" in json.loads(r.read())["error"]
    finally:
        srv.shutdown()


def test_open_by_path_and_example():
    out = api.meas_open(str(DATA / "v7.mat"))
    assert out["measurement"]["name"] == "v7.mat" and out["columns"]["time"] == "time"
    ex = api.meas_example()
    assert ex["measurement"]["handle"] and ex["columns"]["channel"]
    with pytest.raises(api.UserError, match="File not found"):
        api.meas_open(str(DATA / "missing.csv"))


def test_spectrum_plot_up_to_a_chosen_frequency_evaluation_unchanged(monkeypatch):
    """REQ-EMC-011: only the plot is cut; the evaluation uses the full spectrum."""
    from simtool.harmonics import plotting
    seen = {}
    orig = plotting.plot_measured_spectrum

    def spy(f, *a, **kw):
        seen["f_max"] = kw.get("f_max")
        out = orig(f, *a, **kw)
        return out
    monkeypatch.setattr(plotting, "plot_measured_spectrum", spy)
    project = api.new_project()["project"]
    h = measurement.register(DATA / "lf.csv")
    m = {"handle": h, "time": "time_s", "channel": "I_line_A", "window_s": 0.1}
    full = api.meas_analyse(project, m)
    cut = api.meas_analyse(project, {**m, "f_max_Hz": 400})
    assert seen["f_max"] == 400
    assert cut["peaks"] == full["peaks"] and cut["evaluation"] == full["evaluation"]
    assert api.meas_analyse(project, {**m, "f_max_Hz": ""})["peaks"] == full["peaks"]
