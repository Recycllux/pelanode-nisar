import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";
import { renderChart } from "./chart";
import { changeFromFirst, dischargeOn, loadAll, scenesFor, waterKm2 } from "./data";
import type { Aoi, Scene } from "./types";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

const km2 = (v: number) => v.toFixed(v < 10 ? 2 : 1);
const { aois, scenes: allScenes, discharge, story } = await loadAll();

const map = L.map("map", { zoomControl: true, preferCanvas: true });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 15,
  attribution: "&copy; OpenStreetMap contributors | NISAR: NASA/ISRO via ASF DAAC | ESA WorldCover 2021",
}).addTo(map);

let overlay: L.ImageOverlay | null = null;
let aoiBox: L.Rectangle | null = null;
let current: Aoi | undefined;
let scenes: Scene[] = [];
let index = 0;
let view: "water" | "radar" = "water";

for (const v of ["water", "radar"] as const) {
  $(`v-${v}`).addEventListener("click", () => {
    view = v;
    $("v-water").setAttribute("aria-pressed", String(v === "water"));
    $("v-radar").setAttribute("aria-pressed", String(v === "radar"));
    showScene(index);
  });
}

const select = $<HTMLSelectElement>("aoi");
for (const a of aois) select.add(new Option(a.name, a.aoi_id));
select.addEventListener("change", () => setAoi(select.value));

const slider = $<HTMLInputElement>("slider");
slider.addEventListener("input", () => showScene(Number(slider.value)));

if (story) {
  $("title").textContent = story.title;
  const ol = $("story");
  for (const e of story.events) {
    const li = document.createElement("li");
    li.innerHTML = `<time>${e.date}</time> ${e.text} <a href="${e.url}" target="_blank" rel="noopener">${e.source}</a>`;
    ol.append(li);
  }
}

function bounds(a: Aoi | Scene): L.LatLngBoundsExpression {
  const [w, s, e, n] = a.bounds;
  return [[s, w], [n, e]];
}

function setAoi(id: string) {
  current = aois.find((a) => a.aoi_id === id);
  if (!current) return;
  scenes = scenesFor(allScenes, id);
  aoiBox?.remove();
  aoiBox = L.rectangle(bounds(current), { color: "#f28c28", weight: 1.5, fill: false, dashArray: "4 4" }).addTo(map);
  map.fitBounds(bounds(current));
  slider.max = String(Math.max(scenes.length - 1, 0));
  slider.disabled = scenes.length < 2;
  showScene(scenes.length - 1);
}

// NISAR data before the 21 Oct 2026 acquisitions is PROVISIONAL (to be reprocessed in 2027); from then on VALIDATED.
function maturityChip(s: Scene): string {
  if (s.maturity === "validated") return ` <span class="chip validated" title="NISAR VALIDATED release (acquisitions from 21 Oct 2026)">validated</span>`;
  if (s.maturity === "provisional")
    return ` <span class="chip provisional" title="NISAR PROVISIONAL release: calibration may change when NASA reprocesses it in 2027. Compare with validated dates with care.">provisional</span>`;
  return "";
}

function showScene(i: number) {
  overlay?.remove();
  overlay = null;
  const info = $("scene-info");
  const series = current?.discharge_point ? discharge?.series[current.discharge_point] ?? null : null;
  if (!current || scenes.length === 0) {
    info.innerHTML = `<h2>${current?.name ?? "No study area"}</h2>
      <p class="empty">No NISAR scenes processed for this area yet. Run <code>nisar-pipeline search</code> and <code>process</code> (see README).</p>`;
    $("date").textContent = "";
    for (const m of ["flooded", "open"] as const) renderChart($(`chart-${m}`), m, [], series, story, -1, () => {});
    return;
  }
  index = Math.max(0, Math.min(i, scenes.length - 1));
  slider.value = String(index);
  const s = scenes[index];
  const layer = view === "radar" && s.radar ? s.radar : s.overlay;
  overlay = L.imageOverlay(`data/${layer}`, bounds(s), { opacity: view === "radar" ? 0.9 : 0.85 }).addTo(map);
  const w = waterKm2(s);
  const ch = changeFromFirst(scenes, index);
  const q = dischargeOn(discharge, current.discharge_point, s.acquired_at);
  $("date").textContent = `${s.acquired_at.slice(0, 16).replace("T", " ")} UTC · ${s.pass_direction}`;
  info.innerHTML = `<h2>${current.name}</h2>
    <p class="note">${current.note}</p>
    <dl>
      <dt>Open water</dt><dd>${km2(w.open)} km²</dd>
      <dt>Water under vegetation</dt><dd>${km2(w.flooded)} km²</dd>
      <dt>Change since first scene</dt><dd>${ch == null ? "–" : `${ch > 0 ? "+" : ""}${ch.toFixed(1)} %`}</dd>
      <dt>River discharge</dt><dd>${q == null ? "–" : `${Math.round(q)} m³/s <span class="chip modelled">modelled</span>`}</dd>
    </dl>
    <p class="src"><span class="chip satellite">satellite</span>${maturityChip(s)} ${s.source}, track ${s.track ?? "?"}, frame ${s.frame ?? "?"}${
      s.thresholds_db ? `. Water if HH &lt; ${s.thresholds_db.hh_db} dB and HV &lt; ${s.thresholds_db.hv_db} dB` : ""
    }</p>${
      s.thresholds_db?.clamped?.length
        ? `<p class="qc">Quality flag: the ${s.thresholds_db.clamped.join("/").toUpperCase()} threshold hit its limit (wind or rain on the water likely). Treat this date with caution.</p>`
        : ""
    }`;
  for (const m of ["flooded", "open"] as const) renderChart($(`chart-${m}`), m, scenes, series, story, index, showScene);
}

if (aois.length) setAoi(aois[0].aoi_id);
