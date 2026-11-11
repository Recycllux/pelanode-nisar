"""Command line entry points.

  nisar-pipeline search  --aoi danube-delta --start 2026-06-17 --end 2026-11-10
  nisar-pipeline process --aoi danube-delta --gcov data/raw/*.h5
  nisar-pipeline glofas  --start 2026-06-01 --end 2026-11-10
"""
import argparse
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


def cmd_process(a):
    from .classify import classify
    from .export import resample_to_lonlat, scene_record, upsert_manifest, write_png
    from .gcov import read_window

    aoi = AOIS[a.aoi]
    for path in map(Path, a.gcov):
        win = read_window(path, aoi.bounds)
        classes = classify(win.hh, win.hv)
        overlay = resample_to_lonlat(classes, win.x, win.y, win.epsg, aoi.bounds, a.deg_per_px)
        png_rel = f"overlays/{aoi.aoi_id}/{path.stem}.png"
        write_png(overlay, WEB_DATA / png_rel)
        upsert_manifest(WEB_DATA / "manifest.json", scene_record(path.stem, aoi, win, classes, png_rel))
        print(f"{path.name}: {win.start_time} -> {png_rel}")


def cmd_glofas(a):
    from .glofas import extract, request

    grib = request(date.fromisoformat(a.start), date.fromisoformat(a.end), RAW / "glofas.grib2")
    extract(grib, WEB_DATA / "discharge.json")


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
    pr.add_argument("--gcov", nargs="+", required=True)
    pr.add_argument("--deg-per-px", type=float, default=0.0005)
    pr.set_defaults(fn=cmd_process)

    g = sub.add_parser("glofas", help="fetch modelled daily discharge")
    g.add_argument("--start", required=True)
    g.add_argument("--end", required=True)
    g.set_defaults(fn=cmd_glofas)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
