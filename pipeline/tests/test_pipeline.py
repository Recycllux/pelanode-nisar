"""Synthetic arrays only: these check the code paths, not the radar science."""
import json

import h5py
import numpy as np
import pytest

from nisar_pipeline.aoi import Aoi
from nisar_pipeline.classify import FLOODED_VEGETATION, LAND, NODATA, OPEN_WATER, class_areas_km2, classify, otsu, to_db
from nisar_pipeline.export import resample_to_lonlat, scene_record, upsert_manifest, write_png
from nisar_pipeline.gcov import GRID, IDENT, read_window
from nisar_pipeline.glofas import river_cell
from nisar_pipeline.reference import sea_mask


def db(x):
    return 10 ** (np.asarray(x, dtype=float) / 10)


def test_to_db_masks_bad_values():
    out = to_db(np.array([1.0, 0.0, -1.0, np.nan, 0.1]))
    assert out[0] == 0 and np.isnan(out[1:4]).all() and out[4] == pytest.approx(-10)


def test_otsu_splits_two_modes():
    rng = np.random.default_rng(0)
    v = np.concatenate([rng.normal(-20, 1.5, 5000), rng.normal(-8, 1.5, 5000)])
    assert -16 < otsu(v) < -12


def blocks(values, n=10):
    """Each value fills an n x n block, so the speckle filter keeps block centres intact."""
    return np.kron(np.asarray(values, dtype=float), np.ones((n, n)))


def test_classify_four_classes():
    hh = db(blocks([[-22, -10], [-1, -10]]))
    hv = db(blocks([[-28, -16], [-12, -16]]))
    hh[10:, 10:] = np.nan
    res = classify(hh, hv)
    c = res.classes[5::10, 5::10]
    assert c.tolist() == [[OPEN_WATER, LAND], [FLOODED_VEGETATION, NODATA]]
    assert -16 <= res.used["hh_db"] <= -9


def test_classify_respects_domain():
    hh = db(blocks([[-22, -22]]))
    hv = db(blocks([[-28, -28]]))
    domain = np.zeros(hh.shape, bool)
    domain[:, :10] = True
    c = classify(hh, hv, domain).classes[5, 5::10]
    assert c.tolist() == [OPEN_WATER, NODATA]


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
    classes = classify(win.hh, win.hv).classes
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


def test_sea_mask_keeps_lagoon_and_drops_sea():
    water = np.zeros((200, 200), bool)
    water[:, 150:] = True          # sea along the east edge
    water[80:120, 40:100] = True   # lagoon inside
    water[100:103, 100:150] = True # narrow channel joining lagoon to sea
    sea = sea_mask(water, erode_px=5, grow_px=10)
    assert sea[:, 160:].all()
    assert not sea[90:110, 50:90].any()


def test_single_pol_scene_is_reported(tmp_path):
    from nisar_pipeline.gcov import MissingPolarization

    make_gcov(tmp_path / "s.h5")
    with h5py.File(tmp_path / "s.h5", "a") as f:
        del f[GRID + "/HVHV"]
    with pytest.raises(MissingPolarization):
        read_window(tmp_path / "s.h5", (28.1, 44.9, 28.6, 45.2))


def test_clamped_threshold_is_flagged():
    rng = np.random.default_rng(1)
    bright = 10 ** (rng.normal(-5.0, 0.5, (40, 40)) / 10)  # no dark water peak at all
    res = classify(bright, bright, None)
    assert "hh" in res.used["clamped"] and "hv" in res.used["clamped"]


def test_maturity_from_crid():
    from nisar_pipeline.export import maturity

    assert maturity("NISAR_L2_PR_GCOV_033_100_A_024_2005_DHDH_A_20261019T030332_20261019T030409_P05023_N_F_J_001") == "provisional"
    assert maturity("NISAR_L2_PR_GCOV_034_100_A_024_2005_DHDH_A_20261031T030332_20261031T030409_P05036_N_F_J_001") == "validated"
    assert maturity("not-a-nisar-id") == "unknown"


def test_opera_best_pass_keeps_latest_production():
    from datetime import date, datetime

    from nisar_pipeline.opera import best_pass

    def g(tile, sensed, produced):
        return {"tile": tile, "href": f"{tile}{produced}", "title": "", "sensed": datetime.fromisoformat(sensed),
                "produced": datetime.fromisoformat(produced)}

    gs = [g("35TPK", "2026-07-03T15:59:32", "2026-07-14T08:00:00"),
          g("35TPK", "2026-07-03T15:59:32", "2026-07-17T10:00:00"),
          g("35TPL", "2026-07-03T16:00:03", "2026-07-13T22:00:00"),
          g("35TPK", "2026-07-07T04:20:48", "2026-07-19T20:00:00")]
    day, picked = best_pass(gs, date(2026, 7, 3), 3)
    assert day == date(2026, 7, 3)
    assert sorted(p["href"] for p in picked) == ["35TPK2026-07-17T10:00:00", "35TPL2026-07-13T22:00:00"]
    assert best_pass(gs, date(2026, 8, 1), 3) is None
