"""Surface-water classes from NISAR L-band GCOV backscatter.

GCOV stores radiometrically terrain-corrected backscatter (gamma0) as linear power.
Open water is a specular reflector, so both HH and HV are very dark. At L-band the
signal also passes through reed and forest canopy: where water lies under the
vegetation, the wave bounces off the water and then the stems back to the radar
(double bounce), so HH becomes very bright while HV stays moderate. That is the
class optical sensors and C-band radar mostly miss.

Thresholds are starting values from the L-band wetland literature and are meant to be
tuned per scene against the in-situ and optical references; they are not calibrated.
"""
from dataclasses import dataclass

import numpy as np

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
    open_water_hh_db: float = -18.0
    open_water_hv_db: float = -24.0
    flooded_veg_hh_db: float = -4.0
    flooded_veg_ratio_db: float = 8.0  # HH minus HV, in dB


def to_db(power: np.ndarray) -> np.ndarray:
    """Linear power to decibels; non-positive and non-finite values become NaN."""
    p = np.asarray(power, dtype=np.float64)
    out = np.full(p.shape, np.nan)
    ok = np.isfinite(p) & (p > 0)
    out[ok] = 10.0 * np.log10(p[ok])
    return out


def classify(hh: np.ndarray, hv: np.ndarray, t: Thresholds = Thresholds()) -> np.ndarray:
    """Return a uint8 class raster from HH and HV gamma0 in linear power."""
    if hh.shape != hv.shape:
        raise ValueError(f"HH {hh.shape} and HV {hv.shape} must have the same shape")
    hh_db = to_db(hh)
    hv_db = to_db(hv)
    valid = np.isfinite(hh_db) & np.isfinite(hv_db)

    classes = np.full(hh.shape, NODATA, dtype=np.uint8)
    classes[valid] = LAND
    with np.errstate(invalid="ignore"):
        open_water = valid & (hh_db < t.open_water_hh_db) & (hv_db < t.open_water_hv_db)
        flooded = (
            valid
            & ~open_water
            & (hh_db > t.flooded_veg_hh_db)
            & ((hh_db - hv_db) > t.flooded_veg_ratio_db)
        )
    classes[open_water] = OPEN_WATER
    classes[flooded] = FLOODED_VEGETATION
    return classes


def class_areas_km2(classes: np.ndarray, pixel_area_m2: float) -> dict[str, float]:
    """Area of each class in km2, keyed by class name."""
    counts = np.bincount(classes.ravel(), minlength=4)
    return {CLASS_NAMES[c]: round(float(counts[c]) * pixel_area_m2 / 1e6, 6) for c in CLASS_NAMES}
