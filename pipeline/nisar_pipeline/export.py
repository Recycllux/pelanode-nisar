"""Resample a class raster to a lon/lat PNG overlay and record it in the web manifest."""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer

from .classify import FLOODED_VEGETATION, LAND, NODATA, OPEN_WATER, class_areas_km2

# RGBA per class. Land is transparent so the basemap shows through.
PALETTE = {
    NODATA: (0, 0, 0, 0),
    LAND: (0, 0, 0, 0),
    OPEN_WATER: (29, 112, 214, 220),
    FLOODED_VEGETATION: (22, 196, 160, 220),
}


def lonlat_grid(bounds, deg_per_px: float):
    w, s, e, n = bounds
    lons = np.arange(w + deg_per_px / 2, e, deg_per_px)
    lats = np.arange(n - deg_per_px / 2, s, -deg_per_px)
    return lons, lats


def resample_to_lonlat(classes, x, y, epsg, bounds, deg_per_px=0.0005, fill=NODATA):
    """Nearest-neighbour sample of a projected raster onto a regular lon/lat grid."""
    lons, lats = lonlat_grid(bounds, deg_per_px)
    lon2, lat2 = np.meshgrid(lons, lats)
    tx, ty = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon2, lat2)
    dx, dy = x[1] - x[0], y[1] - y[0]
    ci = np.rint((tx - x[0]) / dx).astype(np.int64)
    ri = np.rint((ty - y[0]) / dy).astype(np.int64)
    inside = (ci >= 0) & (ci < classes.shape[1]) & (ri >= 0) & (ri < classes.shape[0])
    out = np.full(lon2.shape, fill, dtype=classes.dtype)
    out[inside] = classes[ri[inside], ci[inside]]
    return out


def aoi_mask(x, y, epsg, bounds) -> np.ndarray:
    """True for native pixels whose centre falls inside the lon/lat AOI box."""
    xx, yy = np.meshgrid(x, y)
    lon, lat = Transformer.from_crs(epsg, 4326, always_xy=True).transform(xx, yy)
    w, s, e, n = bounds
    return (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)


def write_png(classes: np.ndarray, path: Path) -> None:
    """Palette PNG (1 byte per pixel, transparent land): a few hundred kB per scene."""
    img = Image.fromarray(classes, "P")
    pal = []
    for c in range(256):
        pal.extend(PALETTE.get(c, (0, 0, 0, 0))[:3])
    img.putpalette(pal)
    alpha = bytes(PALETTE.get(c, (0, 0, 0, 0))[3] for c in range(4))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True, transparency=alpha)


def write_radar_jpg(hh_lonlat_db: np.ndarray, path: Path, lo: float = -25.0, hi: float = 0.0) -> None:
    """Grey HH backscatter for the 'raw radar' view; NaN becomes black."""
    v = np.clip((np.nan_to_num(hh_lonlat_db, nan=lo) - lo) / (hi - lo), 0, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((v * 255).astype(np.uint8), "L").save(path, quality=70, optimize=True)


# NISAR composite release IDs (CRID) from P05036 on are VALIDATED (released 6 Nov 2026, acquisitions from
# 21 Oct 2026). Earlier CRIDs such as P05023 are PROVISIONAL and will be superseded by a 2027 reprocessing.
# Source: NISAR Data User Guide, https://nisar-docs.asf.alaska.edu/availability-overview
FIRST_VALIDATED_CRID = 5036


def maturity(scene_id: str) -> str:
    m = re.search(r"_P(\d{5})_", scene_id)
    if not m:
        return "unknown"
    return "validated" if int(m.group(1)) >= FIRST_VALIDATED_CRID else "provisional"


def scene_record(scene_id, aoi, window, classes, png_rel, thresholds=None, radar_rel=None):
    masked = np.where(aoi_mask(window.x, window.y, window.epsg, aoi.bounds), classes, NODATA)
    return {
        "scene_id": scene_id,
        "aoi_id": aoi.aoi_id,
        "acquired_at": window.start_time,
        "pass_direction": window.pass_direction,
        "track": window.track,
        "frame": window.frame,
        "overlay": png_rel,
        "radar": radar_rel,
        "thresholds_db": thresholds or {},
        "bounds": list(aoi.bounds),
        "areas_km2": class_areas_km2(masked.astype(np.uint8), window.pixel_area_m2),
        "source": "NISAR L2 GCOV (L-band, HH/HV), NASA/ISRO via ASF DAAC",
        "maturity": maturity(scene_id),
        "provenance": "satellite",
    }


def upsert_manifest(manifest_path: Path, record: dict) -> None:
    data = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"scenes": []}
    scenes = [s for s in data.get("scenes", []) if s["scene_id"] != record["scene_id"] or s["aoi_id"] != record["aoi_id"]]
    scenes.append(record)
    scenes.sort(key=lambda s: (s["aoi_id"], s["acquired_at"]))
    data["scenes"] = scenes
    manifest_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
