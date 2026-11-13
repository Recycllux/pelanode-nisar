"""Cross-check NISAR open water against Sentinel-2 L2A (optical, 20 m).

Sentinel-2 cannot see water under a canopy, so it checks only the open-water class.
Water = MNDWI (green vs. short-wave infrared) above 0; cloud, cloud shadow, snow and
no-data pixels (scene classification 0, 1, 3, 8, 9, 10, 11) are left out. Products are
read from the public Sentinel-2 COG archive on AWS (no account), only the window over
the study area and at 20 m.

Both maps are compared on the web overlay's lon/lat grid, inside the wetland domain.
"""
import json
import re
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import requests
from PIL import Image
from pyproj import Transformer

from .classify import OPEN_WATER
from .export import lonlat_grid
from .reference import domain_lonlat, read_worldcover

BUCKET = "https://sentinel-cogs.s3.us-west-2.amazonaws.com"
PREFIX = "sentinel-s2-l2a-cogs/{zone}/{band}/{sq}/{y}/{m}/"
BAD_SCL = [0, 1, 3, 8, 9, 10, 11]


def list_products(tile: str, d0: date, d1: date) -> list[str]:
    """Product ids of an MGRS tile (e.g. '35TQK') between two dates."""
    zone, band, sq = tile[:2], tile[2], tile[3:]
    out = set()
    months = {(d.year, d.month) for d in (d0 + timedelta(n) for n in range((d1 - d0).days + 1))}
    for y, m in sorted(months):
        r = requests.get(f"{BUCKET}/", params={"list-type": "2", "delimiter": "/",
                                               "prefix": PREFIX.format(zone=zone, band=band, sq=sq, y=y, m=m)}, timeout=60)
        r.raise_for_status()
        for pid in re.findall(rf"(S2[A-D]_{tile}_(\d{{8}})_\d_L2A)/", r.text):
            day = date(int(pid[1][:4]), int(pid[1][4:6]), int(pid[1][6:]))
            if d0 <= day <= d1:
                out.add((pid[0], day))
    return sorted(out, key=lambda p: p[1])


def _href(pid: str, asset: str) -> str:
    zone, band, sq = pid[4:6], pid[6], pid[7:9]
    y, m = int(pid[10:14]), int(pid[14:16])
    return f"{BUCKET}/{PREFIX.format(zone=zone, band=band, sq=sq, y=y, m=m)}{pid}/{asset}.tif"


def read_on_lonlat(pid: str, asset: str, lons, lats, res_m: float = 20.0):
    """Sample one Sentinel-2 band onto the lon/lat grid."""
    return read_href_on_lonlat(_href(pid, asset), lons, lats, res_m)


def read_href_on_lonlat(href: str, lons, lats, res_m: float = 20.0, local: bool = False):
    """Sample a COG (URL, or a local file with local=True) onto the lon/lat grid (nearest), reading only the covering window."""
    import rasterio
    from rasterio.windows import from_bounds

    with rasterio.open(href if local else "/vsicurl/" + href) as src:
        lon2, lat2 = np.meshgrid(lons, lats)
        tx, ty = Transformer.from_crs(4326, src.crs.to_epsg(), always_xy=True).transform(lon2, lat2)
        b = src.bounds
        x0, x1 = max(tx.min(), b.left), min(tx.max(), b.right)
        y0, y1 = max(ty.min(), b.bottom), min(ty.max(), b.top)
        out = np.zeros(lon2.shape, dtype=np.float32)
        if x0 >= x1 or y0 >= y1:
            return out, np.zeros(lon2.shape, bool)
        win = from_bounds(x0, y0, x1, y1, transform=src.transform).round_offsets().round_lengths()
        scale = res_m / src.res[0]
        shape = (max(1, int(win.height / scale)), max(1, int(win.width / scale)))
        arr = src.read(1, window=win, out_shape=shape)
        wt = src.window_transform(win)
        px = (wt.a * win.width) / shape[1]
        py = (wt.e * win.height) / shape[0]
        c = np.floor((tx - wt.c) / px).astype(np.int64)
        r = np.floor((ty - wt.f) / py).astype(np.int64)
        ok = (c >= 0) & (c < shape[1]) & (r >= 0) & (r < shape[0])
        out[ok] = arr[r[ok], c[ok]]
        return out, ok


def s2_water(products: list[str], lons, lats):
    """MNDWI water mask and validity from one or more same-day tiles, mosaicked."""
    water = np.zeros((lats.size, lons.size), bool)
    valid = np.zeros_like(water)
    for pid in products:
        g, ok = read_on_lonlat(pid, "B03", lons, lats)
        s, _ = read_on_lonlat(pid, "B11", lons, lats)
        scl, _ = read_on_lonlat(pid, "SCL", lons, lats)
        good = ok & (g > 0) & (s > 0) & ~np.isin(scl.astype(np.int32), BAD_SCL) & ~valid
        with np.errstate(invalid="ignore", divide="ignore"):
            mndwi = (g - s) / (g + s)
        water[good] = mndwi[good] > 0
        valid |= good
    return water, valid


def nisar_vs(nisar_png: Path, water, valid, aoi, deg_per_px: float, other: str = "s2"):
    """Pixel agreement of NISAR open water with another water mask on the overlay grid, inside the wetland domain."""
    lons, lats = lonlat_grid(aoi.bounds, deg_per_px)
    nisar = np.array(Image.open(nisar_png))  # palette indices = class codes
    domain = domain_on_lonlat(aoi, lons, lats)
    m = domain & valid & (nisar > 0)
    nw = (nisar == OPEN_WATER) & m
    ow = water & m
    px_km2 = (deg_per_px * 111.32) ** 2 * np.cos(np.radians(lats.mean()))
    both = (nw & ow).sum()
    return {
        "compared_km2": round(float(m.sum() * px_km2), 1),
        "nisar_water_km2": round(float(nw.sum() * px_km2), 1),
        f"{other}_water_km2": round(float(ow.sum() * px_km2), 1),
        "agreement": round(float(((nw == ow) & m).sum() / max(m.sum(), 1)), 3),
        f"{other}_water_found_by_nisar": round(float(both / max(ow.sum(), 1)), 3),
        f"nisar_water_confirmed_by_{other}": round(float(both / max(nw.sum(), 1)), 3),
    }


def domain_on_lonlat(aoi, lons, lats):
    """WorldCover wetland domain (Black Sea removed) sampled on the lon/lat grid."""
    wc, (w, n, res) = read_worldcover(aoi.bounds)
    dom_ll, _ = domain_lonlat(wc)
    lon2, lat2 = np.meshgrid(lons, lats)
    c = np.floor((lon2 - w) / res).astype(np.int64).clip(0, wc.shape[1] - 1)
    r = np.floor((n - lat2) / res).astype(np.int64).clip(0, wc.shape[0] - 1)
    return dom_ll[r, c]


def compare(nisar_png: Path, s2_products: list[str], aoi, deg_per_px: float):
    lons, lats = lonlat_grid(aoi.bounds, deg_per_px)
    return nisar_vs(nisar_png, *s2_water(s2_products, lons, lats), aoi, deg_per_px, "s2")


def best_s2_day(tiles: list[str], around: date, days: int = 5, aoi=None, deg_per_px=0.002):
    """Same-day tile set within +-days of `around` with the most clear pixels over the AOI (coarse check)."""
    by_day: dict[date, list[str]] = {}
    for t in tiles:
        for pid, day in list_products(t, around - timedelta(days), around + timedelta(days)):
            by_day.setdefault(day, []).append(pid)
    lons, lats = lonlat_grid(aoi.bounds, deg_per_px)
    best = None
    for day, pids in by_day.items():
        seen = np.zeros((lats.size, lons.size), bool)
        for pid in pids:
            scl, ok = read_on_lonlat(pid, "SCL", lons, lats, res_m=200.0)
            seen |= ok & ~np.isin(scl.astype(np.int32), BAD_SCL)
        clear = int(seen.sum())  # union: overlapping tiles count once
        score = (clear, -abs((day - around).days))
        if best is None or score > best[0]:
            best = (score, day, pids, clear / (lons.size * lats.size))
    return None if best is None else {"day": best[1], "products": best[2], "clear_fraction": round(best[3], 3)}


def write_report(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2, default=str) + "\n")
