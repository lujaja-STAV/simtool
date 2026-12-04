"""EMC requirements, FFT of measurements and export."""
import base64

import numpy as np
import pytest

from simtool.harmonics import emc, emc_xlsx, measurement


def test_rect_band_rss():
    f = np.array([90.0, 100.0, 110.0, 200.0])
    x = np.array([3.0, 4.0, 0.0, 10.0])
    b = {"f_c_Hz": 100, "bw_Hz": 30, "filter": "rect", "limit": 1}
    assert emc.band_value(f, x, b) == pytest.approx(5.0)


def test_butterworth_response():
    b = {"f_c_Hz": 1000, "bw_Hz": 100, "filter": "butterworth", "order": 3}
    assert emc.response([1000.0], b)[0] == pytest.approx(1.0)
    # at the band edges (f² − fc² = ±f·BW) the attenuation is 3 dB
    edge = (100 + np.sqrt(100 ** 2 + 4 * 1000 ** 2)) / 2
    assert emc.response([edge], b)[0] == pytest.approx(1 / np.sqrt(2), rel=1e-6)
    assert emc.response([2000.0], b)[0] < 1e-3


def test_units_and_margin():
    r = {"unit": "mA", "bands": [{"f_c_Hz": 50, "bw_Hz": 10, "limit": 20}]}
    out = emc.evaluate_spectrum(np.array([50.0]), np.array([0.010]), r)[0]
    assert out["value"] == pytest.approx(10.0) and out["pass"]
    assert out["margin_dB"] == pytest.approx(20 * np.log10(2))
    assert emc.to_unit(1e-3, "dBuA") == pytest.approx(60.0)


def test_measured_fft_recovers_tone_amplitude():
    fs, T = 8000, 1.0
    t = np.arange(int(fs * T)) / fs
    x = 5 + np.sqrt(2) * 2.0 * np.sin(2 * np.pi * 437.3 * t)      # tone between bins
    text = "t,x\n" + "\n".join(f"{a},{b}" for a, b in zip(t, x))
    req = {"id": "R", "unit": "A", "integration_ms": 500,
           "bands": [{"f_c_Hz": 437.3, "bw_Hz": 40, "filter": "rect", "limit": 3}]}
    a = measurement.analyse(text, None, reqs=[req])
    sp = a["spectra"]
    assert sp["mean"][0] == pytest.approx(5.0, rel=1e-3)
    v = a["evaluation"][0]["bands"][0]["value"]
    assert v == pytest.approx(2.0, rel=0.01)                     # thanks to the ENBW correction
    assert a["evaluation"][0]["pass"]


def test_csv_semicolon_decimal_comma():
    t, ch = measurement.parse_csv("t;I\n0,0;1,5\n0,001;2,5\n0,002;3,5\n")
    assert list(ch) == ["I"] and ch["I"][1] == pytest.approx(2.5)


def test_xlsx_roundtrip():
    reqs = emc.default_requirements()
    data = emc_xlsx.export(reqs, None, None, "p")
    back = emc_xlsx.import_requirements(data)
    assert [r["id"] for r in back] == [r["id"] for r in reqs]
    assert back[0]["bands"][1]["limit"] == reqs[0]["bands"][1]["limit"]
    assert base64.b64encode(data)


def test_measurement_from_mat_file():
    """A MATLAB .mat file: the variables (also struct fields and matrix columns) are listed, the user picks the time
    vector and the channel, or gives the sampling frequency (REQ-EMC-007)."""
    import base64
    import io as _io
    import numpy as np
    from scipy.io import savemat
    from simtool.harmonics import measurement
    fs = 20000.0
    t = np.arange(0, 1.0, 1 / fs)
    i = 300 + 2.0 * np.sqrt(2) * np.sin(2 * np.pi * 600 * t)
    buf = _io.BytesIO()
    savemat(buf, {"rec": {"time": t[:, None], "I_pant": i[:, None]}, "both": np.c_[t, i], "fs": fs})
    m = {"name": "run.mat", "data": "data:application/octet-stream;base64," + base64.b64encode(buf.getvalue()).decode()}
    cols = measurement.columns(m)
    names = [v["name"] for v in cols["variables"]]
    assert "rec.time" in names and "rec.I_pant" in names and "both(:,2)" in names
    assert cols["time"] == "rec.time" and cols["fs"] == fs
    a = measurement.analyse({**m, "time": "rec.time", "channel": "rec.I_pant"}, None, window_s=0.5)
    sp = a["spectra"]
    k = int(np.argmin(abs(sp["f"] - 600)))
    assert abs(sp["mean"][k] - 2.0) < 0.05                     # 2 A RMS at 600 Hz
    b = measurement.analyse({**m, "fs": fs, "time": None, "channel": "both(:,2)"}, None, window_s=0.5)
    assert abs(b["spectra"]["mean"][k] - 2.0) < 0.05


def test_measurement_mat_v73_is_explained():
    import base64
    import pytest
    from simtool.harmonics import measurement
    bad = base64.b64encode(b"\x89HDF\r\n\x1a\n" + b"\0" * 600).decode()
    with pytest.raises(ValueError, match="could not be read|v7.3"):
        measurement.columns({"name": "x.mat", "data": bad})
