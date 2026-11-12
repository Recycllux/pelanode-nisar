"""Wetland domain from ESA WorldCover 2021 (10 m, CC BY 4.0), mapped onto the NISAR grid.

In July, dry smooth cropland is as dark at L-band as wind-free lake water, so a
backscatter threshold alone over-counts water on farmland. We therefore classify only
inside the wetland domain: WorldCover permanent water (80) and herbaceous wetland (90),
minus the Black Sea. Only the overview level nearest to the NISAR pixel size is read
from the cloud-optimised GeoTIFFs.
"""
import math

import numpy as np
from pyproj import Transformer
from scipy import ndimage

WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
WATER, WETLAND = 80, 90
WC_RES = 1 / 12000  # degrees


def _tiles(bounds):
    w, s, e, n = bounds
    for lat in range(int(math.floor(s / 3) * 3), int(math.ceil(n / 3) * 3), 3):
        for lon in range(int(math.floor(w / 3) * 3), int(math.ceil(e / 3) * 3), 3):
            yield f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"


def read_worldcover(bounds, factor: int = 2):
    """WorldCover classes on a lon/lat grid covering bounds, decimated by `factor`."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds

    w, s, e, n = bounds
    res = WC_RES * factor
    width, height = int(round((e - w) / res)), int(round((n - s) / res))
    out = np.zeros((height, width), dtype=np.uint8)
    for tile in _tiles(bounds):
        with rasterio.open("/vsicurl/" + WC_URL.format(tile=tile)) as src:
            tb = src.bounds
            ib = (max(w, tb.left), max(s, tb.bottom), min(e, tb.right), min(n, tb.top))
            if ib[0] >= ib[2] or ib[1] >= ib[3]:
                continue
            c0, r0 = int(round((ib[0] - w) / res)), int(round((n - ib[3]) / res))
            c1, r1 = int(round((ib[2] - w) / res)), int(round((n - ib[1]) / res))
            out[r0:r1, c0:c1] = src.read(
                1, window=from_bounds(*ib, transform=src.transform), out_shape=(r1 - r0, c1 - c0), resampling=Resampling.nearest
            )
    return out, (w, n, res)


def sea_mask(water: np.ndarray, erode_px: int = 25, grow_px: int = 40) -> np.ndarray:
    """Water connected to the open sea.

    Eroding the water mask cuts the river branches and channels but leaves the sea and
    the big lagoons; the eroded component touching the most AOI border is taken as the
    sea and then grown back inside the water mask for a limited distance, so it reaches
    the coast without running up the river.
    """
    core = ndimage.binary_erosion(water, iterations=erode_px, border_value=1)
    lab, nlab = ndimage.label(core)
    if nlab == 0:
        return np.zeros_like(water)
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    counts = np.bincount(border, minlength=nlab + 1)
    counts[0] = 0
    if counts.max() == 0:
        return np.zeros_like(water)
    sea = lab == int(np.argmax(counts))
    return ndimage.binary_dilation(sea, iterations=grow_px, mask=water)


def domain_lonlat(wc: np.ndarray):
    """Wetland domain and reference water (both minus the sea) on WorldCover's own lon/lat grid."""
    water = wc == WATER
    sea = sea_mask(water)
    return (water | (wc == WETLAND)) & ~sea, water & ~sea


def domain_on_grid(wc: np.ndarray, origin, x: np.ndarray, y: np.ndarray, epsg: int):
    """Map the WorldCover wetland domain onto a projected grid (pixel-centre x, y)."""
    w, n, res = origin
    water = wc == WATER
    sea = sea_mask(water)
    domain_ll = (water | (wc == WETLAND)) & ~sea
    xx, yy = np.meshgrid(x, y)
    lon, lat = Transformer.from_crs(epsg, 4326, always_xy=True).transform(xx, yy)
    c = np.floor((lon - w) / res).astype(np.int64)
    r = np.floor((n - lat) / res).astype(np.int64)
    ok = (c >= 0) & (c < wc.shape[1]) & (r >= 0) & (r < wc.shape[0])
    domain = np.zeros(xx.shape, dtype=bool)
    domain[ok] = domain_ll[r[ok], c[ok]]
    ref_water = np.zeros(xx.shape, dtype=bool)
    ref_water[ok] = (water & ~sea)[r[ok], c[ok]]
    return domain, ref_water
