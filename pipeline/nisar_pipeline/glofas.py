"""Daily modelled Danube discharge from GloFAS (Copernicus EWDS) at a few river points.

GloFAS is a hydrological model, not a gauge: the web app labels it "modelled".
Needs EWDS_API_KEY (the key from the ewds.climate.copernicus.eu profile page) and the
GloFAS historical licence accepted once on the dataset page.
"""
import json
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np

EWDS_URL = "https://ewds.climate.copernicus.eu/api"

# Approximate river positions (from the PelaNode Danube station pack, coords_approx).
POINTS = {
    "TULCEA": (45.18, 28.80),
    "ISACCEA": (45.27, 28.46),
    "SILISTRA": (44.12, 27.26),
}


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def request(start: date, end: date, target: Path) -> Path:
    import cdsapi

    # Behind a proxy that injects the PRIVATE-TOKEN header, any placeholder works.
    key = os.environ.get("EWDS_API_KEY", "injected-by-proxy")
    days = list(_days(start, end))
    lats = [p[0] for p in POINTS.values()]
    lons = [p[1] for p in POINTS.values()]
    area = [max(lats) + 0.2, min(lons) - 0.2, min(lats) - 0.2, max(lons) + 0.2]  # N, W, S, E
    client = cdsapi.Client(url=EWDS_URL, key=key)
    client.retrieve(
        "cems-glofas-historical",
        {
            "system_version": ["version_4_0"],
            "hydrological_model": ["lisflood"],
            "product_type": ["intermediate"],
            "variable": ["average_river_discharge_in_the_last_24_hours"],
            "timespan": ["time_mean"],
            "year": sorted({f"{d.year}" for d in days}),
            "month": sorted({f"{d.month:02d}" for d in days}),
            "day": sorted({f"{d.day:02d}" for d in days}),
            "data_format": "netcdf",
            "download_format": "unarchived",
            "area": area,
        },
        str(target),
    )
    return target


def river_cell(values: np.ndarray, lats: np.ndarray, lons: np.ndarray, lat: float, lon: float, radius=0.1):
    """Pick the grid cell with the largest mean discharge within radius degrees.

    A town coordinate often falls on the bank, not on the model's river cell; the
    largest-flow cell nearby is the main channel.
    """
    lat2, lon2 = np.meshgrid(lats, lons, indexing="ij")
    near = (np.abs(lat2 - lat) <= radius) & (np.abs(lon2 - lon) <= radius)
    with np.errstate(all="ignore"):
        cell_mean = np.nanmean(np.where(np.isfinite(values), values, np.nan), axis=0)
    mean = np.where(near & np.isfinite(cell_mean), cell_mean, -np.inf)
    return np.unravel_index(int(np.argmax(mean)), mean.shape)


def extract(nc: Path, out_json: Path) -> None:
    import xarray as xr

    ds = xr.open_dataset(nc)
    var = next(v for v in ds.data_vars if ds[v].ndim == 3)
    tname = next(c for c in ("valid_time", "time") if c in ds.coords)
    q = ds[var].transpose(tname, "latitude", "longitude").values
    times = [str(t)[:10] for t in ds[tname].values]
    series = {}
    for pid, (lat, lon) in POINTS.items():
        i, j = river_cell(q, ds["latitude"].values, ds["longitude"].values, lat, lon)
        series[pid] = [
            {"date": t, "discharge_m3s": None if np.isnan(v) else round(float(v), 1)}
            for t, v in zip(times, q[:, i, j])
        ]
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps(
            {"source": "GloFAS v4 historical (intermediate), Copernicus EMS", "provenance": "modelled", "series": series},
            indent=2,
        )
        + "\n"
    )
