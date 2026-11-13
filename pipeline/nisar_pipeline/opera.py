"""Cross-check NISAR against NASA's own surface water product, OPERA DSWx-S1 (Sentinel-1, 30 m).

DSWx-S1 is produced by NASA JPL's OPERA project from Sentinel-1 C-band and classifies each 30 m pixel as
not water (0), open water (1) or inundated vegetation (3); 250 (height-above-drainage mask), 251
(layover/shadow) and 255 (fill) are left out. A NISAR-based DSWx (DSWx-NI) is planned but not yet
published, so the Sentinel-1 product is the closest independent NASA reference.

Granules are found through NASA CMR and read from PO.DAAC (Earthdata Login), only the window over the
study area. For every NISAR scene the Sentinel-1 pass closest in time (within +-days) is used; when a
tile was produced more than once for the same pass, the latest production wins.
"""
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import requests
from PIL import Image

from .classify import FLOODED_VEGETATION, OPEN_WATER
from .export import lonlat_grid
from .optical import domain_on_lonlat, read_href_on_lonlat

CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
SHORT_NAME = "OPERA_L3_DSWX-S1_V1"
NOT_WATER, WATER, INUNDATED_VEG = 0, 1, 3
VALID = (NOT_WATER, WATER, INUNDATED_VEG)
_TITLE = re.compile(r"_T(?P<tile>\w{5})_(?P<sensed>\d{8}T\d{6})Z_(?P<produced>\d{8}T\d{6})Z_")


def search(bounds, d0: date, d1: date) -> list[dict]:
    w, s, e, n = bounds
    params = {
        "short_name": SHORT_NAME,
        "bounding_box": f"{w},{s},{e},{n}",
        "temporal": f"{d0}T00:00:00Z,{d1}T23:59:59Z",
        "page_size": 2000,
    }
    r = requests.get(CMR, params=params, timeout=120)
    r.raise_for_status()
    out = []
    for g in r.json()["feed"]["entry"]:
        m = _TITLE.search(g["title"])
        href = next((l["href"] for l in g["links"] if l["href"].endswith("_B01_WTR.tif") and "protected" in l["href"]), None)
        if m and href:
            out.append({"title": g["title"], "tile": m["tile"], "href": href,
                        "sensed": datetime.strptime(m["sensed"], "%Y%m%dT%H%M%S"),
                        "produced": datetime.strptime(m["produced"], "%Y%m%dT%H%M%S")})
    return out


def latest_per_tile(granules: list[dict]) -> list[dict]:
    """One granule per (tile, pass): the most recent production."""
    best: dict[tuple, dict] = {}
    for g in granules:
        key = (g["tile"], g["sensed"].replace(second=0, microsecond=0, minute=g["sensed"].minute // 5 * 5))
        if key not in best or g["produced"] > best[key]["produced"]:
            best[key] = g
    return list(best.values())


def best_pass(granules: list[dict], around: date, days: int) -> tuple[date, list[dict]] | None:
    """The Sentinel-1 acquisition day closest to `around` (ties: the one with more tiles)."""
    by_day: dict[date, list[dict]] = {}
    for g in granules:
        d = g["sensed"].date()
        if abs((d - around).days) <= days:
            by_day.setdefault(d, []).append(g)
    if not by_day:
        return None
    day = min(by_day, key=lambda d: (abs((d - around).days), -len(by_day[d])))
    return day, latest_per_tile(by_day[day])


def fetch(href: str, cache: Path) -> Path:
    """Download one WTR layer (about 0.3 MB) once. PO.DAAC redirects through Earthdata Login."""
    path = cache / href.rsplit("/", 1)[-1]
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        r = requests.get(href, timeout=180)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def dswx_on_lonlat(granules: list[dict], lons, lats, cache: Path) -> np.ndarray:
    """Mosaic the WTR layers onto the lon/lat grid; 255 where no valid class."""
    out = np.full((lats.size, lons.size), 255, np.uint8)
    for g in granules:
        arr, ok = read_href_on_lonlat(str(fetch(g["href"], cache)), lons, lats, res_m=30.0, local=True)
        arr = arr.astype(np.uint8)
        take = ok & np.isin(arr, VALID) & (out == 255)
        out[take] = arr[take]
    return out


def compare(nisar_png, dswx: np.ndarray, aoi, deg_per_px: float) -> dict:
    """Open water and water-under-vegetation agreement inside the wetland domain."""
    lons, lats = lonlat_grid(aoi.bounds, deg_per_px)
    nisar = np.array(Image.open(nisar_png))
    seen = domain_on_lonlat(aoi, lons, lats) & (nisar > 0)
    m = seen & (dswx != 255)
    px_km2 = (deg_per_px * 111.32) ** 2 * np.cos(np.radians(lats.mean()))

    def km2(mask):
        return round(float(mask.sum() * px_km2), 1)

    nw, ow = (nisar == OPEN_WATER) & m, (dswx == WATER) & m
    nf, of = (nisar == FLOODED_VEGETATION) & m, (dswx == INUNDATED_VEG) & m
    return {
        "compared_km2": km2(m),
        "opera_cover": round(float(m.sum() / max(seen.sum(), 1)), 3),
        "partial_coverage": bool(m.sum() < 0.6 * max(seen.sum(), 1)),
        "nisar_open_water_km2": km2(nw),
        "opera_open_water_km2": km2(ow),
        "open_water_agreement": round(float(((nw == ow) & m).sum() / max(m.sum(), 1)), 3),
        "opera_water_found_by_nisar": round(float((nw & ow).sum() / max(ow.sum(), 1)), 3),
        "nisar_water_confirmed_by_opera": round(float((nw & ow).sum() / max(nw.sum(), 1)), 3),
        "nisar_flooded_veg_km2": km2(nf),
        "opera_inundated_veg_km2": km2(of),
        "nisar_flooded_veg_also_water_in_opera": round(float((nf & (ow | of)).sum() / max(nf.sum(), 1)), 3),
    }
