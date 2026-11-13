"""Command line entry points.

  nisar-pipeline search  --aoi danube-delta --start 2026-06-17 --end 2026-11-10
  nisar-pipeline process --aoi danube-delta --scenes data/raw/danube-delta_scenes.json --track 100 --frame 24
  nisar-pipeline glofas  --start 2026-06-01 --end 2026-11-10
"""
import argparse
import time
from datetime import date
from pathlib import Path

from .aoi import AOIS

WEB_DATA = Path(__file__).resolve().parents[2] / "web" / "public" / "data"
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def cmd_search(a):
    from .search import download, find_scenes, write_scene_list

    scenes = find_scenes(AOIS[a.aoi], a.start, a.end)
    write_scene_list(scenes, RAW / f"{a.aoi}_scenes.json")
    total = sum(s["bytes"] or 0 for s in scenes) / 1e9
    print(f"{len(scenes)} GCOV scenes over {a.aoi}, {total:.1f} GB")
    if a.download:
        download(scenes, RAW)


def _sources(a):
    """Local GCOV paths, or remote URLs from a `search` scene list (optionally one track/frame)."""
    import json

    if a.gcov:
        return [(Path(p).stem, p, False) for p in a.gcov]
    scenes = json.loads(Path(a.scenes).read_text())
    out = []
    for s in scenes:
        if a.track is not None and s["path"] != a.track:
            continue
        if a.frame is not None and s["frame"] != a.frame:
            continue
        out.append((s["url"].rsplit("/", 1)[-1].removesuffix(".h5"), s["url"], True))
    return out


def cmd_process(a):
    import numpy as np

    from .classify import classify, to_db
    from .export import resample_to_lonlat, scene_record, upsert_manifest, write_png, write_radar_jpg
    from .gcov import MissingPolarization, read_window
    from .reference import domain_on_grid, read_worldcover
    from .search import open_remote

    aoi = AOIS[a.aoi]
    manifest = Path(a.manifest) if a.manifest else WEB_DATA / "manifest.json"
    done = set()
    if manifest.exists() and not a.force:
        import json

        done = {s["scene_id"] for s in json.loads(manifest.read_text())["scenes"] if s["aoi_id"] == aoi.aoi_id}
    wc = None
    domains = {}
    for scene_id, src, remote in _sources(a):
        if scene_id in done:
            print(f"{scene_id}: already processed, skipping")
            continue
        win = None
        for attempt in range(3):  # remote reads can drop; retry, then move on
            try:
                win = read_window(open_remote(src) if remote else src, aoi.bounds)
                break
            except MissingPolarization as e:
                print(f"{scene_id}: skipped, {e}", flush=True)
                break
            except OSError as e:
                print(f"{scene_id}: read failed ({e.__class__.__name__}), attempt {attempt + 1}/3", flush=True)
                time.sleep(10 * (attempt + 1))
        if win is None:
            continue
        if wc is None:
            wc = read_worldcover(aoi.bounds)
        key = (win.epsg, float(win.x[0]), float(win.y[0]), win.hh.shape)
        if key not in domains:
            domains[key] = domain_on_grid(*wc, win.x, win.y, win.epsg)[0]
        res = classify(win.hh, win.hv, domains[key])
        if a.stats_only:
            upsert_manifest(manifest, scene_record(scene_id, aoi, win, res.classes, None, res.used, None))
            print(f"{scene_id}: {win.start_time} stats only, thresholds {res.used}", flush=True)
            continue
        overlay = resample_to_lonlat(res.classes, win.x, win.y, win.epsg, aoi.bounds, a.deg_per_px)
        hh_ll = resample_to_lonlat(win.hh, win.x, win.y, win.epsg, aoi.bounds, a.deg_per_px * 2, fill=np.nan)
        png_rel = f"overlays/{aoi.aoi_id}/{scene_id}.png"
        jpg_rel = f"radar/{aoi.aoi_id}/{scene_id}.jpg"
        write_png(overlay, WEB_DATA / png_rel)
        write_radar_jpg(to_db(hh_ll), WEB_DATA / jpg_rel)
        upsert_manifest(manifest, scene_record(scene_id, aoi, win, res.classes, png_rel, res.used, jpg_rel))
        print(f"{scene_id}: {win.start_time} thresholds {res.used}", flush=True)


def cmd_glofas(a):
    from .glofas import extract, request

    grib = request(date.fromisoformat(a.start), date.fromisoformat(a.end), RAW / "glofas.nc")
    extract(grib, WEB_DATA / "discharge.json")


def cmd_optical(a):
    import json
    from datetime import date

    from .optical import best_s2_day, compare, write_report

    aoi = AOIS[a.aoi]
    scenes = [s for s in json.loads((WEB_DATA / "manifest.json").read_text())["scenes"] if s["aoi_id"] == aoi.aoi_id]
    rows = []
    for s in scenes:
        nisar_day = date.fromisoformat(s["acquired_at"][:10])
        pick = best_s2_day(a.tiles, nisar_day, a.days, aoi)
        if not pick or pick["clear_fraction"] < a.min_clear:
            print(f"{nisar_day}: no clear Sentinel-2 within {a.days} days", flush=True)
            continue
        res = compare(WEB_DATA / s["overlay"], pick["products"], aoi, a.deg_per_px)
        row = {"nisar_date": str(nisar_day), "s2_date": str(pick["day"]), "s2_products": pick["products"],
               "s2_clear_fraction": pick["clear_fraction"], **res}
        rows.append(row)
        print(json.dumps(row, default=str), flush=True)
    write_report(rows, Path(a.out))


def cmd_sentinel1(a):
    import json
    from datetime import date, timedelta

    from .export import lonlat_grid
    from .optical import domain_on_lonlat, nisar_vs, write_report
    from .sentinel1 import _token, best_pass, s1_water, search, vv_db

    aoi = AOIS[a.aoi]
    scenes = [s for s in json.loads((WEB_DATA / "manifest.json").read_text())["scenes"] if s["aoi_id"] == aoi.aoi_id]
    days = sorted(date.fromisoformat(s["acquired_at"][:10]) for s in scenes)
    feats = search(aoi.bounds, days[0] - timedelta(a.days), days[-1] + timedelta(a.days))
    token = _token()
    lons, lats = lonlat_grid(aoi.bounds, a.deg_per_px)
    domain = domain_on_lonlat(aoi, lons, lats)
    rows = []
    for s in scenes:
        nisar_day = date.fromisoformat(s["acquired_at"][:10])
        pick = best_pass(feats, nisar_day, a.days, aoi, token)
        if not pick or pick["cover"] < a.min_cover:
            print(f"{nisar_day}: no Sentinel-1 pass within {a.days} days", flush=True)
            continue
        vv = vv_db(pick["hrefs"], token, lons, lats, 40.0)
        water, valid, t, clamped = s1_water(vv, domain)
        res = nisar_vs(WEB_DATA / s["overlay"], water, valid, aoi, a.deg_per_px, "s1")
        day, orbit, state = pick["key"]
        row = {"nisar_date": str(nisar_day), "s1_date": str(day), "s1_relative_orbit": orbit, "s1_pass": state,
               "s1_vv_threshold_db": t, "s1_threshold_clamped": clamped, "s1_cover": pick["cover"], **res}
        rows.append(row)
        print(json.dumps(row), flush=True)
    write_report(rows, Path(a.out))


def cmd_opera(a):
    import json
    from datetime import date, timedelta

    from .export import lonlat_grid
    from .opera import best_pass, compare, dswx_on_lonlat, search
    from .optical import write_report

    aoi = AOIS[a.aoi]
    scenes = [s for s in json.loads((WEB_DATA / "manifest.json").read_text())["scenes"] if s["aoi_id"] == aoi.aoi_id]
    days = sorted(date.fromisoformat(s["acquired_at"][:10]) for s in scenes)
    granules = search(aoi.bounds, days[0] - timedelta(a.days), days[-1] + timedelta(a.days))
    lons, lats = lonlat_grid(aoi.bounds, a.deg_per_px)
    rows = []
    for s in scenes:
        nisar_day = date.fromisoformat(s["acquired_at"][:10])
        pick = best_pass(granules, nisar_day, a.days)
        if not pick:
            print(f"{nisar_day}: no OPERA DSWx-S1 within {a.days} days", flush=True)
            continue
        day, gs = pick
        dswx = dswx_on_lonlat(gs, lons, lats, RAW / "opera")
        row = {"nisar_date": str(nisar_day), "opera_date": str(day),
               "opera_granules": sorted(g["title"] for g in gs), **compare(WEB_DATA / s["overlay"], dswx, aoi, a.deg_per_px)}
        rows.append(row)
        print(json.dumps(row), flush=True)
    write_report(rows, Path(a.out))


def main(argv=None):
    p = argparse.ArgumentParser(prog="nisar-pipeline")
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("search", help="list (and optionally download) NISAR GCOV scenes")
    s.add_argument("--aoi", choices=AOIS, required=True)
    s.add_argument("--start", required=True)
    s.add_argument("--end", required=True)
    s.add_argument("--download", action="store_true")
    s.set_defaults(fn=cmd_search)

    pr = sub.add_parser("process", help="classify GCOV files into web overlays")
    pr.add_argument("--aoi", choices=AOIS, required=True)
    src = pr.add_mutually_exclusive_group(required=True)
    src.add_argument("--gcov", nargs="+", help="local GCOV .h5 files")
    src.add_argument("--scenes", help="scene list JSON written by `search`; files are read remotely")
    pr.add_argument("--track", type=int)
    pr.add_argument("--frame", type=int)
    pr.add_argument("--force", action="store_true", help="reprocess scenes already in the manifest")
    pr.add_argument("--manifest", help="manifest to write (default: the web app's manifest.json)")
    pr.add_argument("--stats-only", action="store_true", help="areas only, no images (for cross-checks)")
    pr.add_argument("--deg-per-px", type=float, default=0.0005)
    pr.set_defaults(fn=cmd_process)

    g = sub.add_parser("glofas", help="fetch modelled daily discharge")
    g.add_argument("--start", required=True)
    g.add_argument("--end", required=True)
    g.set_defaults(fn=cmd_glofas)

    o = sub.add_parser("optical", help="cross-check NISAR open water against Sentinel-2")
    o.add_argument("--aoi", choices=AOIS, required=True)
    o.add_argument("--tiles", nargs="+", required=True, help="MGRS tiles, e.g. 35TQK 35TQL")
    o.add_argument("--days", type=int, default=5)
    o.add_argument("--min-clear", type=float, default=0.6)
    o.add_argument("--deg-per-px", type=float, default=0.0005)
    o.add_argument("--out", required=True)
    o.set_defaults(fn=cmd_optical)

    s1 = sub.add_parser("sentinel1", help="cross-check NISAR open water with Sentinel-1 VV")
    s1.add_argument("--aoi", choices=AOIS, required=True)
    s1.add_argument("--days", type=int, default=3)
    s1.add_argument("--min-cover", type=float, default=0.6)
    s1.add_argument("--deg-per-px", type=float, default=0.0005)
    s1.add_argument("--out", required=True)
    s1.set_defaults(fn=cmd_sentinel1)

    op = sub.add_parser("opera", help="cross-check NISAR with NASA OPERA DSWx-S1 surface water")
    op.add_argument("--aoi", choices=AOIS, required=True)
    op.add_argument("--days", type=int, default=3)
    op.add_argument("--deg-per-px", type=float, default=0.0005)
    op.add_argument("--out", required=True)
    op.set_defaults(fn=cmd_opera)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
