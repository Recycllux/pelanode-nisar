export type Bounds = [number, number, number, number]; // west, south, east, north

export interface Aoi {
  aoi_id: string;
  name: string;
  bounds: Bounds;
  note: string;
  discharge_point?: string;
}

export interface Scene {
  scene_id: string;
  aoi_id: string;
  acquired_at: string;
  pass_direction: string;
  track: number | null;
  frame: number | null;
  overlay: string;
  radar?: string | null;
  thresholds_db?: { hh_db: number; hv_db: number; flooded_veg_hh_db: number; clamped?: string[] };
  bounds: Bounds;
  areas_km2: Record<string, number>;
  source: string;
  maturity?: "provisional" | "validated" | "unknown";
  provenance: "satellite";
}

export interface DischargePoint {
  date: string;
  discharge_m3s: number | null;
}

export interface Discharge {
  source: string;
  provenance: "modelled";
  series: Record<string, DischargePoint[]>;
}

export interface StoryEvent {
  date: string;
  text: string;
  source: string;
  url: string;
}

export interface Story {
  title: string;
  events: StoryEvent[];
  gaps: { from: string; to: string; text: string }[];
}
