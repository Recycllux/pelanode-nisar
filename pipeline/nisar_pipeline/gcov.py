"""Read an AOI window of HH and HV from a NISAR L2 GCOV HDF5 file.

Dataset paths follow the NISAR L2 GCOV product specification
(/science/LSAR/GCOV/grids/frequencyA/...). Only the rows and columns that cover the
AOI are read from disk, so a multi-GB frame costs a few tens of MB of memory.
Check the paths against the first real file (h5ls -r) before trusting a run.
"""
from dataclasses import dataclass
import h5py
import numpy as np
from pyproj import Transformer

GRID = "/science/LSAR/GCOV/grids/frequencyA"
IDENT = "/science/LSAR/identification"


@dataclass
class GcovWindow:
    hh: np.ndarray
    hv: np.ndarray
    x: np.ndarray  # projected easting of pixel centres, metres
    y: np.ndarray  # projected northing of pixel centres, metres
    epsg: int
    start_time: str
    pass_direction: str
    track: int | None
    frame: int | None

    @property
    def pixel_area_m2(self) -> float:
        return abs(float(self.x[1] - self.x[0]) * float(self.y[1] - self.y[0]))


def _scalar(f: h5py.File, path: str, default=None):
    if path not in f:
        return default
    v = f[path][()]
    if isinstance(v, bytes):
        return v.decode()
    if isinstance(v, (np.ndarray, np.generic)):
        v = v.item() if np.ndim(v) == 0 else v.tolist()
    return v.decode() if isinstance(v, bytes) else v


def _epsg(f: h5py.File) -> int:
    proj = f[f"{GRID}/projection"]
    if "epsg_code" in proj.attrs:
        return int(proj.attrs["epsg_code"])
    return int(proj[()])


class MissingPolarization(ValueError):
    """The product lacks HV (some acquisitions are single-pol HH)."""


def _index_range(coords: np.ndarray, lo: float, hi: float) -> slice:
    idx = np.nonzero((coords >= lo) & (coords <= hi))[0]
    if idx.size == 0:
        raise ValueError("AOI does not overlap this GCOV frame")
    return slice(int(idx[0]), int(idx[-1]) + 1)


def read_window(path, bounds: tuple[float, float, float, float]) -> GcovWindow:
    """`path` may be a local path or an open binary file object (e.g. a remote file)."""
    with h5py.File(path, "r") as f:
        if f"{GRID}/HVHV" not in f:
            raise MissingPolarization("no HVHV layer (single-pol acquisition)")
        epsg = _epsg(f)
        to_proj = Transformer.from_crs(4326, epsg, always_xy=True)
        w, s, e, n = bounds
        xs, ys = to_proj.transform([w, e, e, w], [s, s, n, n])
        x_all = f[f"{GRID}/xCoordinates"][()]
        y_all = f[f"{GRID}/yCoordinates"][()]
        cols = _index_range(x_all, min(xs), max(xs))
        rows = _index_range(y_all, min(ys), max(ys))
        hh = f[f"{GRID}/HHHH"][rows, cols].astype(np.float32)
        hv = f[f"{GRID}/HVHV"][rows, cols].astype(np.float32)
        return GcovWindow(
            hh=hh,
            hv=hv,
            x=x_all[cols],
            y=y_all[rows],
            epsg=epsg,
            start_time=str(_scalar(f, f"{IDENT}/zeroDopplerStartTime", "")),
            pass_direction=str(_scalar(f, f"{IDENT}/orbitPassDirection", "")),
            track=_scalar(f, f"{IDENT}/trackNumber"),
            frame=_scalar(f, f"{IDENT}/frameNumber"),
        )
