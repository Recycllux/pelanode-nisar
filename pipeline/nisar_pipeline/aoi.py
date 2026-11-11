"""Study areas, read from the same aois.json the web app uses.

Bounds are (west, south, east, north) in degrees, WGS84.
"""
import json
from dataclasses import dataclass
from pathlib import Path

AOIS_JSON = Path(__file__).resolve().parents[2] / "web" / "public" / "data" / "aois.json"


@dataclass(frozen=True)
class Aoi:
    aoi_id: str
    name: str
    bounds: tuple[float, float, float, float]
    note: str = ""

    @property
    def wkt(self) -> str:
        w, s, e, n = self.bounds
        return f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"


def load_aois(path: Path = AOIS_JSON) -> dict[str, Aoi]:
    items = json.loads(path.read_text())
    return {a["aoi_id"]: Aoi(a["aoi_id"], a["name"], tuple(a["bounds"]), a.get("note", "")) for a in items}


AOIS = load_aois()
