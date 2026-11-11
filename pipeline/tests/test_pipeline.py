"""Synthetic arrays only: these check the code paths, not the radar science."""
import json

import h5py
import numpy as np
import pytest

from nisar_pipeline.aoi import Aoi
from nisar_pipeline.classify import FLOODED_VEGETATION, LAND, NODATA, OPEN_WATER, class_areas_km2, classify, to_db
from nisar_pipeline.export import resample_to_lonlat, scene_record, upsert_manifest, write_png
from nisar_pipeline.gcov import GRID, IDENT, read_window
from nisar_pipeline.glofas import river_cell


def db(x):
    return 10 ** (np.asarray(x, dtype=float) / 10)


def test_to_db_masks_bad_values():
    out = to_db(np.array([1.0, 0.0, -1.0, np.nan, 0.1]))
    assert out[0] == 0 and np.isnan(out[1:4]).all() and out[4] == pytest.approx(-10)


def test_classify_four_classes():
    hh = db([[-22, -10], [-1, np.nan]])
    hv = db([[-28, -16], [-12, -20]])
    c = classify(hh, hv)
    assert c.tolist() == [[OPEN_WATER, LAND], [FLOODED_VEGETATION, NODATA]]


def test_classify_shape_mismatch():
    with pytest.raises(ValueError):
        classify(np.ones((2, 2)), np.ones((3, 2)))


def test_areas():
    c = np.array([[OPEN_WATER, OPEN_WATER], [LAND, NODATA]], dtype=np.uint8)
    a = class_areas_km2(c, 400.0)
    assert a["open water"] == pytest.approx(0.0008) and a["land / dry vegetation"] == pytest.approx(0.0004)


def make_gcov(path, epsg=32635):
    # UTM 35N grid over the Danube Delta, 100 m pixels
    x = np.arange(580000, 640000, 100.0) + 50
    y = np.arange(5040000, 4960000, -100.0) - 50
    hh = np.full((y.size, x.size), db(-10), dtype=np.float32)
    hv = np.full_like(hh, db(-16))
    hh[:, : x.size // 2] = db(-22)
    hv[:, : x.size // 2] = db(-28)
    with h5py.File(path, "w") as f:
        g = f.create_group(GRID)
        g["xCoordinates"] = x
        g["yCoordinates"] = y
        g["HHHH"] = hh
        g["HVHV"] = hv
        g["projection"] = np.int32(epsg)
        g["projection"].attrs["epsg_code"] = epsg
        i = f.create_group(IDENT)
        i["zeroDopplerStartTime"] = b"2026-07-15T04:10:00"
        i["orbitPassDirection"] = b"Ascending"
        i["trackNumber"] = 42
        i["frameNumber"] = 7
    return x, y


def test_window_classify_export_roundtrip(tmp_path):
    make_gcov(tmp_path / "s.h5")
    aoi = Aoi("t", "Test", (28.1, 44.9, 28.6, 45.2), "")
    win = read_window(tmp_path / "s.h5", aoi.bounds)
    assert win.epsg == 32635 and win.pass_direction == "Ascending" and win.track == 42
    assert win.hh.shape[0] < 800 and win.hh.shape[1] < 600  # only the window was read
    classes = classify(win.hh, win.hv)
    over = resample_to_lonlat(classes, win.x, win.y, win.epsg, aoi.bounds, 0.005)
    assert {OPEN_WATER, LAND} <= set(np.unique(over).tolist())
    write_png(over, tmp_path / "o.png")
    rec = scene_record("s", aoi, win, classes, "overlays/t/s.png")
    assert rec["areas_km2"]["open water"] > 0 and rec["acquired_at"].startswith("2026-07-15")
    m = tmp_path / "manifest.json"
    upsert_manifest(m, rec)
    upsert_manifest(m, rec)
    assert len(json.loads(m.read_text())["scenes"]) == 1


def test_window_outside_frame(tmp_path):
    make_gcov(tmp_path / "s.h5")
    with pytest.raises(ValueError):
        read_window(tmp_path / "s.h5", (20.0, 40.0, 20.1, 40.1))


def test_river_cell_picks_main_channel():
    lats = np.array([45.2, 45.15, 45.1])
    lons = np.array([28.75, 28.8, 28.85])
    q = np.zeros((3, 3, 3))
    q[:, 2, 0] = 5000  # main channel, off the town point
    q[:, 1, 1] = 10
    assert river_cell(q, lats, lons, 45.15, 28.8) == (2, 0)
