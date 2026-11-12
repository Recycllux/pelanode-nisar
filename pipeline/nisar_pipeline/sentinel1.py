"""Cross-check NISAR open water against Sentinel-1 (C-band SAR, VV, terrain-corrected).

Sentinel-1 is radar too, so it sees through clouds and gives a check on every date,
including those Sentinel-2 missed. C-band (5.6 cm) barely penetrates reeds, so like the
optical check it covers only the open-water class. Water = VV backscatter below an Otsu
threshold inside the wetland domain, clamped to (-24, -15) dB.

Scenes come from the Microsoft Planetary Computer `sentinel-1-rtc` collection (public,
anonymous SAS token); only the window over the study area is read, at 40 m.
"""
from datetime import date, timedelta

import numpy as np
import requests

from .classify import otsu
from .export import lonlat_grid
from .optical import domain_on_lonlat, read_href_on_lonlat

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc"
VV_RANGE = (-24.0, -15.0)


def search(bounds, d0: date, d1: date) -> list[dict]:
    body = {"collections": ["sentinel-1-rtc"], "bbox": list(bounds), "datetime": f"{d0}/{d1}", "limit": 200}
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    return r.json()["features"]


def _token() -> str:
    r = requests.get(SAS, timeout=60)
    r.raise_for_status()
    return r.json()["token"]


def acquisitions(features) -> dict[tuple, list[str]]:
    """Group frames by (day, relative orbit): one pass over the Delta can span two frames."""
    out: dict[tuple, list[str]] = {}
    for f in features:
        p = f["properties"]
        key = (date.fromisoformat(p["datetime"][:10]), p["sat:relative_orbit"], p["sat:orbit_state"])
        out.setdefault(key, []).append(f["assets"]["vv"]["href"])
    return out


def vv_db(hrefs, token, lons, lats, res_m):
    vv = np.full((lats.size, lons.size), np.nan, np.float32)
    for h in hrefs:
        arr, ok = read_href_on_lonlat(f"{h}?{token}", lons, lats, res_m)
        ok &= np.isnan(vv) & (arr > 0)
        vv[ok] = 10 * np.log10(arr[ok])
    return vv


def s1_water(vv, domain):
    valid = np.isfinite(vv)
    m = valid & domain
    raw = otsu(vv[m], lo=-35, hi=0) if m.any() else VV_RANGE[0]
    t = float(np.clip(raw, *VV_RANGE))
    with np.errstate(invalid="ignore"):
        return valid & (vv < t), valid, round(t, 2), not VV_RANGE[0] < raw < VV_RANGE[1]


def best_pass(features, around: date, days: int, aoi, token, deg_per_px=0.004):
    """The pass within +-days that covers the most of the AOI, closest in time on ties (coarse check)."""
    lons, lats = lonlat_grid(aoi.bounds, deg_per_px)
    best = None
    for key, hrefs in acquisitions(features).items():
        if abs((key[0] - around).days) > days:
            continue
        cover = int(np.isfinite(vv_db(hrefs, token, lons, lats, 400.0)).sum())
        score = (cover, -abs((key[0] - around).days))
        if best is None or score > best[0]:
            best = (score, key, hrefs, cover / (lons.size * lats.size))
    return None if best is None else {"key": best[1], "hrefs": best[2], "cover": round(best[3], 3)}
