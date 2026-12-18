"""Writes the MATLAB v7.3 test files (REQ-EMC-012) with hdf5storage, which writes the HDF5 layout of MATLAB
(only needed to regenerate them: ``pip install hdf5storage`` and run this script from this folder)."""
import h5py
import hdf5storage
import numpy as np

FS = 2000.0
t = np.arange(400) / FS
x = 100 * np.sin(2 * np.pi * 50 * t) + 5 * np.sin(2 * np.pi * 300 * t)
rec = {"time": t.reshape(-1, 1), "I_pant": (2 * x).reshape(-1, 1), "fs": np.array([[FS]])}
cells = np.empty((1, 2), dtype=object)
cells[0, 0] = (3 * x).reshape(-1, 1)
cells[0, 1] = np.array([[1.0]])
data = {
    "time": t.reshape(-1, 1),                                  # column vector
    "I_line_A": x.reshape(1, -1),                              # row vector
    "both": np.column_stack([t, 4 * x]),                       # 400 x 2 matrix
    "rec": rec,                                                # scalar structure
    "c": cells,                                                # cell array
    "trip": (x > 0).reshape(-1, 1),                            # logical
    "i16": np.round(x).astype(np.int16).reshape(-1, 1),
    "Fs": np.array([[FS]]),
}
hdf5storage.savemat("v73.mat", data, format="7.3", matlab_compatible=True, store_python_metadata=False)
with h5py.File("v73.mat", "a") as h:
    # complex (MATLAB: compound real/imag, transposed)
    zc = np.zeros((1, 400), dtype=[("real", "<f8"), ("imag", "<f8")])
    zc["real"], zc["imag"] = x, 7.0
    h.create_dataset("z", data=zc).attrs["MATLAB_class"] = np.bytes_("double")
    # structure array runs(1..2).I: a group of reference datasets without MATLAB_class
    refs = h.require_group("#refs#")
    g = h.create_group("runs")
    g.attrs["MATLAB_class"] = np.bytes_("struct")
    rr = []
    for k in (1, 2):
        d = refs.create_dataset(f"run{k}", data=(k * 10 * x).reshape(1, -1))
        d.attrs["MATLAB_class"] = np.bytes_("double")
        rr.append(d.ref)
    g.create_dataset("I", data=np.array(rr, dtype=h5py.ref_dtype).reshape(2, 1), dtype=h5py.ref_dtype)
    # text (char, uint16) is not offered
    lab = np.frombuffer("line current".encode("utf-16-le"), dtype="<u2").reshape(-1, 1)
    h.create_dataset("label", data=lab).attrs["MATLAB_class"] = np.bytes_("char")
    # a MATLAB object (timeseries) as MATLAB stores it
    d = h.create_dataset("ts", data=np.array([[3707764736], [2], [1], [1], [1], [1]], dtype=np.uint32))
    d.attrs["MATLAB_class"] = np.bytes_("timeseries")
    d.attrs["MATLAB_object_decode"] = np.int32(3)

hdf5storage.savemat("v73_only_objects.mat", {"dummy": np.array([[1.0]])}, format="7.3", matlab_compatible=True,
                    store_python_metadata=False)
with h5py.File("v73_only_objects.mat", "a") as h:
    del h["dummy"]
    for name, cls in (("ts", "timeseries"), ("T", "table")):
        d = h.create_dataset(name, data=np.array([[3707764736], [2], [1], [1], [1], [1]], dtype=np.uint32))
        d.attrs["MATLAB_class"] = np.bytes_(cls)
        d.attrs["MATLAB_object_decode"] = np.int32(3)
