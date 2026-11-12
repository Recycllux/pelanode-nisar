"""Surface-water classes from NISAR L-band GCOV backscatter.

GCOV stores radiometrically terrain-corrected backscatter (gamma0) as linear power.
Calm open water reflects the pulse away from the radar, so it is dark in HH and HV.
L-band also passes through reed and forest canopy: where water stands under the
vegetation, the pulse bounces off the water and then the stems back to the radar
(double bounce), so HH becomes very bright. Optical sensors and C-band radar mostly
miss that class.

Per scene, the open-water thresholds come from Otsu's method on the speckle-filtered
HH and HV inside the wetland domain, clamped to a plausible range, so changing wind
and season do not need hand tuning. Checked on the 3 July 2026 scene against
WorldCover 2021 water: 87 % of reference water found, 18 % of detected water outside
it (part of that is real change between 2021 and 2026). Not validated in the field.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

NODATA = 0
LAND = 1
OPEN_WATER = 2
FLOODED_VEGETATION = 3

CLASS_NAMES = {
    NODATA: "no data",
    LAND: "land / dry vegetation",
    OPEN_WATER: "open water",
    FLOODED_VEGETATION: "water under vegetation",
}


@dataclass(frozen=True)
class Thresholds:
    hh_range: tuple[float, float] = (-16.0, -9.0)
    hv_range: tuple[float, float] = (-21.0, -14.0)
    flooded_veg_hh_db: float = -4.0
    speckle_window: int = 5


@dataclass
class Result:
    classes: np.ndarray
    used: dict = field(default_factory=dict)


def to_db(power: np.ndarray) -> np.ndarray:
    """Linear power to decibels; non-positive and non-finite values become NaN."""
    p = np.asarray(power, dtype=np.float64)
    out = np.full(p.shape, np.nan)
    ok = np.isfinite(p) & (p > 0)
    out[ok] = 10.0 * np.log10(p[ok])
    return out


def otsu(values: np.ndarray, lo: float = -35.0, hi: float = 0.0, bins: int = 200) -> float:
    """Threshold that best splits a bimodal histogram (Otsu 1979)."""
    v = values[np.isfinite(values)]
    if v.size == 0:
        return float("nan")
    h, e = np.histogram(v, bins=bins, range=(lo, hi))
    c = (e[:-1] + e[1:]) / 2
    w = np.cumsum(h, dtype=np.float64)
    m = np.cumsum(h * c)
    between = (m[-1] * w - m * w[-1]) ** 2 / (w * (w[-1] - w) + 1e-9)
    return float(c[np.argmax(between)])


def _boxcar(power: np.ndarray, size: int) -> np.ndarray:
    p = np.where(np.isfinite(power), power, 0).astype(np.float32)
    n = ndimage.uniform_filter(np.isfinite(power).astype(np.float32), size)
    s = ndimage.uniform_filter(p, size)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0.5, s / n, np.nan)


def classify(hh: np.ndarray, hv: np.ndarray, domain: np.ndarray | None = None, t: Thresholds = Thresholds()) -> Result:
    """Classify water inside `domain` (all valid pixels when None)."""
    if hh.shape != hv.shape:
        raise ValueError(f"HH {hh.shape} and HV {hv.shape} must have the same shape")
    hh_db = to_db(_boxcar(hh, t.speckle_window))
    hv_db = to_db(_boxcar(hv, t.speckle_window))
    valid = np.isfinite(hh_db) & np.isfinite(hv_db)
    if domain is not None:
        valid &= domain

    raw_hh = otsu(hh_db[valid]) if valid.any() else t.hh_range[0]
    raw_hv = otsu(hv_db[valid]) if valid.any() else t.hv_range[0]
    t_hh = float(np.clip(raw_hh, *t.hh_range))
    t_hv = float(np.clip(raw_hv, *t.hv_range))
    # A threshold pushed to its limit means the histogram was not two-peaked
    # (wind, rain, wet soil), so the scene is flagged instead of trusted blindly.
    clamped = [n for n, raw, (lo, hi) in (("hh", raw_hh, t.hh_range), ("hv", raw_hv, t.hv_range))
               if not lo < raw < hi]

    classes = np.full(hh.shape, NODATA, dtype=np.uint8)
    classes[valid] = LAND
    with np.errstate(invalid="ignore"):
        open_water = valid & (hh_db < t_hh) & (hv_db < t_hv)
        flooded = valid & ~open_water & (hh_db > t.flooded_veg_hh_db)
    classes[open_water] = OPEN_WATER
    classes[flooded] = FLOODED_VEGETATION
    return Result(classes, {"hh_db": round(t_hh, 2), "hv_db": round(t_hv, 2), "flooded_veg_hh_db": t.flooded_veg_hh_db,
                            "clamped": clamped})


def class_areas_km2(classes: np.ndarray, pixel_area_m2: float) -> dict[str, float]:
    """Area of each class in km2, keyed by class name."""
    counts = np.bincount(classes.ravel(), minlength=4)
    return {CLASS_NAMES[c]: round(float(counts[c]) * pixel_area_m2 / 1e6, 6) for c in CLASS_NAMES}
