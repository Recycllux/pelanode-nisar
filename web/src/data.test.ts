import { describe, expect, it } from "vitest";
import { changeFromFirst, dischargeOn, scenesFor, waterKm2 } from "./data";
import type { Scene } from "./types";

const scene = (id: string, at: string, open: number, flooded: number, aoi = "a"): Scene => ({
  scene_id: id, aoi_id: aoi, acquired_at: at, pass_direction: "Ascending", track: 1, frame: 1,
  overlay: "", bounds: [0, 0, 1, 1], source: "test", provenance: "satellite",
  areas_km2: { "open water": open, "water under vegetation": flooded },
});

describe("data helpers", () => {
  const s = [scene("2", "2026-08-20T04:00", 80, 10), scene("1", "2026-07-08T04:00", 100, 20), scene("x", "2026-07-01", 1, 1, "b")];

  it("filters and sorts scenes by date", () => {
    expect(scenesFor(s, "a").map((x) => x.scene_id)).toEqual(["1", "2"]);
  });
  it("sums water classes", () => {
    expect(waterKm2(s[0])).toEqual({ open: 80, flooded: 10, total: 90 });
  });
  it("computes change from first scene", () => {
    const a = scenesFor(s, "a");
    expect(changeFromFirst(a, 0)).toBeNull();
    expect(changeFromFirst(a, 1)).toBeCloseTo(-25);
  });
  it("finds discharge within a day", () => {
    const d = { source: "t", provenance: "modelled" as const, series: { P: [{ date: "2026-07-07", discharge_m3s: 3000 }, { date: "2026-07-10", discharge_m3s: null }] } };
    expect(dischargeOn(d, "P", "2026-07-08T04:00")).toBe(3000);
    expect(dischargeOn(d, "P", "2026-07-10T04:00")).toBeNull();
    expect(dischargeOn(null, "P", "2026-07-08")).toBeNull();
  });
});
