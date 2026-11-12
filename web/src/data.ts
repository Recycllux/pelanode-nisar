import type { Aoi, Discharge, Scene, Story } from "./types";

export const OPEN_WATER = "open water";
export const FLOODED_VEG = "water under vegetation";

async function getJson<T>(path: string): Promise<T | null> {
  try {
    const r = await fetch(path, { cache: "no-cache" });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

export async function loadAll(base = "data/") {
  const [aois, manifest, discharge, story] = await Promise.all([
    getJson<Aoi[]>(`${base}aois.json`),
    getJson<{ scenes: Scene[] }>(`${base}manifest.json`),
    getJson<Discharge>(`${base}discharge.json`),
    getJson<Story>(`${base}story.json`),
  ]);
  return { aois: aois ?? [], scenes: manifest?.scenes ?? [], discharge, story };
}

export function scenesFor(scenes: Scene[], aoiId: string): Scene[] {
  return scenes
    .filter((s) => s.aoi_id === aoiId)
    .sort((a, b) => a.acquired_at.localeCompare(b.acquired_at));
}

export function waterKm2(s: Scene): { open: number; flooded: number; total: number } {
  const open = s.areas_km2[OPEN_WATER] ?? 0;
  const flooded = s.areas_km2[FLOODED_VEG] ?? 0;
  return { open, flooded, total: open + flooded };
}

/** Change in total water area from the first to the given scene, in percent. */
export function changeFromFirst(scenes: Scene[], index: number): number | null {
  if (scenes.length === 0 || index <= 0) return null;
  const first = waterKm2(scenes[0]).total;
  if (first === 0) return null;
  return ((waterKm2(scenes[index]).total - first) / first) * 100;
}

/** Discharge on the scene date, or the closest day within maxDays. */
export function dischargeOn(d: Discharge | null, point: string | undefined, isoDate: string, maxDays = 1) {
  if (!d || !point || !d.series[point]) return null;
  const t = Date.parse(isoDate.slice(0, 10));
  let best: { v: number; dd: number } | null = null;
  for (const p of d.series[point]) {
    if (p.discharge_m3s == null) continue;
    const dd = Math.abs(Date.parse(p.date) - t) / 86_400_000;
    if (dd <= maxDays && (!best || dd < best.dd)) best = { v: p.discharge_m3s, dd };
  }
  return best ? best.v : null;
}
