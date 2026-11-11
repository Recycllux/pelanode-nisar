"""Find and download NISAR GCOV scenes over an AOI from ASF.

Downloads need an Earthdata Login token. Either set EARTHDATA_TOKEN, or run behind a
proxy that adds the "Authorization: Bearer" header itself (as the cloud environment
does), in which case the token never enters this process. Search is public.
"""
import json
import os
from pathlib import Path

from .aoi import Aoi


def find_scenes(aoi: Aoi, start: str, end: str) -> list[dict]:
    import asf_search as asf

    results = asf.search(
        dataset=asf.DATASET.NISAR,
        processingLevel="GCOV",
        intersectsWith=aoi.wkt,
        start=start,
        end=end,
    )
    scenes = []
    for r in results:
        p = r.properties
        scenes.append(
            {
                "scene_id": p.get("sceneName") or p.get("fileID"),
                "start_time": p.get("startTime"),
                "pass_direction": p.get("flightDirection"),
                "path": p.get("pathNumber"),
                "frame": p.get("frameNumber"),
                "url": p.get("url"),
                "bytes": p.get("bytes"),
            }
        )
    scenes.sort(key=lambda s: s["start_time"] or "")
    return scenes


def download(scenes: list[dict], out_dir: Path) -> list[Path]:
    import asf_search as asf

    token = os.environ.get("EARTHDATA_TOKEN")
    session = asf.ASFSession().auth_with_token(token) if token else asf.ASFSession()
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for s in scenes:
        name = s["url"].rsplit("/", 1)[-1]
        target = out_dir / name
        if not target.exists():
            asf.download_url(url=s["url"], path=str(out_dir), filename=name, session=session)
        paths.append(target)
    return paths


def write_scene_list(scenes: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scenes, indent=2) + "\n")
