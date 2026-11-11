import type { DischargePoint, Scene, Story } from "./types";
import { waterKm2 } from "./data";

const W = 640;
const H = 200;
const PAD = { l: 48, r: 52, t: 12, b: 24 };

const svgEl = (tag: string, attrs: Record<string, string | number>) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  return e;
};

/** Water area per scene (bars) against modelled discharge (line), on one time axis. */
export function renderChart(
  host: HTMLElement,
  scenes: Scene[],
  discharge: DischargePoint[] | null,
  story: Story | null,
  selected: number,
  onSelect: (i: number) => void,
) {
  host.innerHTML = "";
  const times = [
    ...scenes.map((s) => Date.parse(s.acquired_at)),
    ...(discharge ?? []).map((p) => Date.parse(p.date)),
  ];
  if (times.length === 0) return;
  const t0 = Math.min(...times);
  const t1 = Math.max(...times, t0 + 86_400_000);
  const x = (t: number) => PAD.l + ((t - t0) / (t1 - t0)) * (W - PAD.l - PAD.r);
  const maxA = Math.max(1, ...scenes.map((s) => waterKm2(s).total));
  const yA = (v: number) => H - PAD.b - (v / maxA) * (H - PAD.t - PAD.b);

  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Water area and river discharge over time" });

  for (const g of story?.gaps ?? []) {
    const a = x(Math.max(t0, Date.parse(g.from)));
    const b = x(Math.min(t1, Date.parse(g.to)));
    if (b > a) svg.append(svgEl("rect", { x: a, y: PAD.t, width: b - a, height: H - PAD.t - PAD.b, class: "gap" }));
  }

  const q = (discharge ?? []).filter((p) => p.discharge_m3s != null) as { date: string; discharge_m3s: number }[];
  if (q.length > 1) {
    const maxQ = Math.max(...q.map((p) => p.discharge_m3s));
    const yQ = (v: number) => H - PAD.b - (v / maxQ) * (H - PAD.t - PAD.b);
    const d = q.map((p, i) => `${i ? "L" : "M"}${x(Date.parse(p.date)).toFixed(1)},${yQ(p.discharge_m3s).toFixed(1)}`).join("");
    svg.append(svgEl("path", { d, class: "q-line" }));
    const lab = svgEl("text", { x: W - PAD.r + 4, y: yQ(maxQ) + 4, class: "axis q" });
    lab.textContent = `${Math.round(maxQ)} m³/s`;
    svg.append(lab);
  }

  const bw = Math.max(4, Math.min(14, (W - PAD.l - PAD.r) / Math.max(scenes.length, 1) / 2));
  scenes.forEach((s, i) => {
    const { open, flooded } = waterKm2(s);
    const cx = x(Date.parse(s.acquired_at));
    const g = svgEl("g", { class: i === selected ? "bar sel" : "bar", tabindex: 0 });
    g.append(svgEl("rect", { x: cx - bw / 2, y: yA(open), width: bw, height: H - PAD.b - yA(open), class: "open" }));
    g.append(svgEl("rect", { x: cx - bw / 2, y: yA(open + flooded), width: bw, height: yA(open) - yA(open + flooded), class: "flooded" }));
    const tip = svgEl("title", {});
    tip.textContent = `${s.acquired_at.slice(0, 10)}: ${open.toFixed(1)} km² open water, ${flooded.toFixed(1)} km² under vegetation`;
    g.append(tip);
    g.addEventListener("click", () => onSelect(i));
    g.addEventListener("keydown", (e) => (e as KeyboardEvent).key === "Enter" && onSelect(i));
    svg.append(g);
  });

  const top = svgEl("text", { x: PAD.l - 6, y: yA(maxA) + 4, class: "axis", "text-anchor": "end" });
  top.textContent = `${Math.round(maxA)} km²`;
  svg.append(top);
  for (const [t, anchor] of [[t0, "start"], [t1, "end"]] as const) {
    const e = svgEl("text", { x: x(t), y: H - 6, class: "axis", "text-anchor": anchor });
    e.textContent = new Date(t).toISOString().slice(0, 10);
    svg.append(e);
  }
  host.append(svg);
}
