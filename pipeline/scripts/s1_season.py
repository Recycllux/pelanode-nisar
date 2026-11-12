"""Sentinel-1 seasonal check, 2025 vs 2026, inside NISAR's 21 June 2026 water-under-vegetation pixels."""
import json, sys
from datetime import date
import numpy as np
from PIL import Image
from nisar_pipeline.sentinel1 import search, _token
from nisar_pipeline.optical import read_href_on_lonlat, domain_on_lonlat
from nisar_pipeline.export import lonlat_grid
from nisar_pipeline.aoi import AOIS
from nisar_pipeline.classify import FLOODED_VEGETATION, OPEN_WATER

from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
WEB = str(ROOT / "web/public/data") + "/"
OUT = ROOT / "pipeline/data/validation/delta_s1_season.json"
aoi = AOIS["danube-delta"]
DEG = 0.001
lons, lats = lonlat_grid(aoi.bounds, DEG)
m = json.load(open(WEB + "manifest.json"))
sc = sorted([s for s in m["scenes"] if s["aoi_id"] == aoi.aoi_id], key=lambda s: s["acquired_at"])
ov = np.array(Image.open(WEB + sc[0]["overlay"]))  # 0.0005 grid
ov = ov[::2, ::2][: lats.size, : lons.size]
fv = ov == FLOODED_VEGETATION
dom = domain_on_lonlat(aoi, lons, lats)
reed = dom & (ov == 1)  # wetland domain classed land (reed/forest, no detected water) on 21 June
print("fv px", fv.sum(), "reed px", reed.sum(), flush=True)


orbits = [int(x) for x in sys.argv[1:]] or [160, 58, 138, 36]
token = _token()
rows = []
for y in (2025, 2026):
    feats = search(aoi.bounds, date(y, 6, 1), date(y, 10, 31))
    groups = {}
    for f in feats:
        p = f["properties"]
        if p["sat:relative_orbit"] not in orbits:
            continue
        k = (p["datetime"][:10], p["sat:relative_orbit"])
        groups.setdefault(k, []).append(f["assets"])
    for (d, orb), assets in sorted(groups.items()):
        out = {}
        for pol in ("vv", "vh"):
            arr = np.full((lats.size, lons.size), np.nan, np.float32)
            for a in assets:
                v, ok = read_href_on_lonlat(f"{a[pol]['href']}?{token}", lons, lats, 80.0)
                ok &= np.isnan(arr) & (v > 0)
                arr[ok] = 10 * np.log10(v[ok])
            out[pol] = arr
        r = {"date": d, "year": y, "orbit": orb}
        for name, mask in (("fv", fv), ("reed", reed)):
            ok = mask & np.isfinite(out["vv"]) & np.isfinite(out["vh"])
            r[f"{name}_cover"] = round(float(ok.sum() / mask.sum()), 3)
            if ok.sum() < 0.5 * mask.sum():
                continue
            vv, vh = out["vv"][ok], out["vh"][ok]
            r[f"{name}_vv_med"] = round(float(np.median(vv)), 2)
            r[f"{name}_vh_med"] = round(float(np.median(vh)), 2)
            r[f"{name}_vv_minus_vh"] = round(float(np.median(vv - vh)), 2)
            r[f"{name}_bright_frac"] = round(float((vv > -6).mean()), 3)
        rows.append(r)
        print(json.dumps(r), flush=True)
        json.dump(rows, open(OUT, "w"), indent=1)
