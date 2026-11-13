# PelaNode NISAR: the Delta that shrinks and refills

2026 NASA Space Apps Challenge entry, built on the PelaNode river-intelligence work from the EIT Water hackathon.

In summer 2026 the lower Danube fell to record lows: navigation stopped near Ruse, Srebarna Lake declared an
emergency, and Cernavoda shut a reactor. This app uses NASA-ISRO **NISAR L-band radar** to map how much of the
Danube Delta was under water, scene by scene, from June to November 2026, and sets it against river flow.

L-band matters here because it passes through reed and forest canopy. It maps two classes:

- **open water**: dark in both HH and HV (the radar pulse reflects away)
- **water under vegetation**: very bright in HH (double bounce off water and stems), which optical satellites and C-band radar mostly miss

## First results (Danube Delta, NISAR track 100 ascending, 10 scenes)

| Date | Open water | Water under vegetation | GloFAS discharge at Tulcea |
| --- | --- | --- | --- |
| 2026-06-21 | 892 km² | 165 km² | 5,082 m³/s |
| 2026-07-03 | 1,038 km² | 71 km² | 4,113 m³/s |
| 2026-07-15 | 953 km² | 33 km² | 3,398 m³/s |
| 2026-07-27 | 983 km² | 16 km² | 3,085 m³/s |
| 2026-08-20 | 980 km² | 6 km² | 2,029 m³/s |
| 2026-09-01 to 2026-10-31 | 919–1,030 km² | 4–7 km² | 2,088–2,480 m³/s |

Lakes and channels hold steady (about ±7 %), but water standing under reed and flooded forest, which only
L-band sees, falls about 25-fold as the river drops, and has not come back by the end of October. Across the
ten scenes it tracks modelled discharge closely (Pearson r = 0.94; open water r = -0.17). This is a hypothesis,
not a validated result: both series also follow the season, and denser late-summer reed canopy can weaken the
double bounce on its own. The 25 September scene is single-pol (HH only) and is skipped.

## Validation

**Sentinel-2 optical check** (`nisar-pipeline optical`). For each NISAR date the clearest Sentinel-2 L2A day
within 5 days is read straight from the public COG bucket (MNDWI > 0, clouds masked with SCL) on the same grid.
Open water agrees on 89-94% of the compared pixels; 77-94% of the optical water is found by NISAR and 77-87%
of NISAR water is confirmed optically. 31 October had no clear optical day.
Details: `pipeline/data/validation/delta_sentinel2.json`.

**Sentinel-1 radar check** (`nisar-pipeline sentinel1`). C-band VV backscatter (terrain-corrected, Microsoft
Planetary Computer `sentinel-1-rtc`) from the pass within 3 days of each NISAR date, read windowed at 40 m.
Because it is radar it works through clouds, so all 10 dates are compared, including 31 October.
Open water agrees on 83-94% of pixels (median about 0.91). The lowest values are 21 June and 31 October,
where the C-band threshold sat at its limit. Details: `pipeline/data/validation/delta_sentinel1.json`.

**NASA OPERA surface water check** (`nisar-pipeline opera`, 13 November). OPERA DSWx-S1 is NASA JPL's own
surface water map from Sentinel-1 (30 m: not water, open water, inundated vegetation). A NISAR version is planned
but not yet published. For every NISAR date the Sentinel-1 pass on the same day was available (20 June for
21 June). On the 9 dates with full coverage, open water agrees on 89-95% of the compared pixels; 80-97% of
OPERA's open water is found by NISAR and 74-89% of NISAR's open water is confirmed by OPERA. On 7 October
OPERA covers only 34% of the Delta, so that date is flagged and not counted.
Water under vegetation does **not** match: only 4-49% of the pixels NISAR maps as water under vegetation are
water of any kind in OPERA, and OPERA's C-band "inundated vegetation" class shows no clear trend (92-748 km2). This is expected, not a contradiction: NASA's own ARSET
training (October 2026) notes that the double bounce from flooded vegetation is mostly observable at L-band and
much less at C-band. It also means NASA's current product cannot validate that class; only the second NISAR orbit
does. Details: `pipeline/data/validation/delta_opera.json`.

**Second orbit** (`process --track 172 --frame 25 --stats-only`). Track 172 sees the western Delta from another
geometry. On the 8 scenes that pass QC, water under vegetation falls from 0.84% (8 July) to 0.32-0.47%
(September to 5 November) of the observed wetland, the same direction as track 100 (1.98% to 0.12-0.19%), though
flatter. Three scenes (26 June, 13 August, 12 October) are flagged because the HV Otsu threshold hit its limit,
a sign of wind or rain on the water; they are kept in the file but left out of the trend.
The first November scene (5 November, 0.44%) shows no refill yet. GloFAS discharge at Tulcea only starts
to rise after it (2,720 m³/s on 4 November, 3,570 m³/s on 7 November), so the next passes are the ones to watch.
Details: `pipeline/data/validation/cross_track.json`.

**Third orbit, descending** (`process --track 65 --frame 66 --stats-only`, 13 November). Track 65 passes over
the Delta in the evening (about 20:11 local time), from the opposite side, and covers about 2,900-3,300 km2 of the
AOI. Its open water is not usable: the HV Otsu threshold hits its limit on all 11 scenes and open water jumps
between 1% and 17% of the observed area (track 100 holds steady at 25-29%), most likely wind roughening the
water. Water under vegetation, which does not depend on that threshold, tells the same story as track 100: 5.23%
(18 June), 2.58%, 1.20%, 0.78%, 0.32% (17 August), then 0.18-0.27% to 28 October. Paired with the track 100 pass
three days later, the two orbits agree with r = 0.998 (10 pairs). The decline is therefore not an artefact of one
viewing geometry. Track 65 is kept as a cross-check, not on the map. Details: `pipeline/data/validation/cross_track.json`
and `pipeline/data/validation/delta_track65.json`.

**Data maturity.** NISAR data acquired before 21 October 2026 is a PROVISIONAL release (CRID P05023), to be
reprocessed in 2027; from 21 October it is VALIDATED (CRID P05036). Each scene now records `maturity`, and the
app shows it next to the source, so the 31 October Delta scene and the late-October Srebarna scenes are marked
validated and the rest provisional. Source: NISAR Data User Guide, https://nisar-docs.asf.alaska.edu/.

**Srebarna Lake** (30 scenes from 3 orbits, 20 m). The open lake stays near 1.0 km2 all season, in line with
the emergency pumping that started on 14 July. The water under the reed belt is what drops: from about
0.25 km2 in June to 0.06-0.09 km2 in late July and August on tracks 28 and 166, and back to 0.2-0.35 km2 by late
October. Track 65 shows a smaller dip (0.24 to 0.16 km2), another reminder that geometry matters. One scene
(29 September) is flagged by QC.

Every scene now records `thresholds_db.clamped`, so the app and the analysis can drop unreliable dates.

**Season or drought? Sentinel-1 reference year** (`pipeline/scripts/s1_season.py`). NISAR has no 2025 data, so
2025 comes from Sentinel-1 instead. Every Sentinel-1 pass from June to October in 2025 and 2026 (4 relative
orbits, 204 passes, 80 m) is read inside the pixels NISAR mapped as water under vegetation on 21 June 2026.
The indicator is the share of those pixels with bright C-band VV (> -6 dB, double bounce).
GloFAS gives 3,700-4,400 m³/s at Tulcea for July-October 2025 and 2,100-2,500 m³/s in 2026, so 2025 works as a
year without the drought.

| Ascending orbit | Year | June | July | August | September | October |
| --- | --- | --- | --- | --- | --- | --- |
| 160 | 2025 | 2.1% | 0.9% | 0.7% | 0.6% | 0.6% |
| 160 | 2026 | 6.1% | 1.1% | 0.8% | 0.7% | 0.6% |
| 58 | 2025 | 2.2% | 0.7% | 0.6% | 0.5% | 0.5% |
| 58 | 2026 | 4.7% | 0.9% | 0.7% | 0.6% | 0.6% |

What this says:

- **There is a seasonal drop.** In 2025 the bright share falls about 3-fold from June to August even though the
  river stays high. Part of the NISAR decline is therefore likely reed growth, not only drought.
- **2026 starts higher and falls further** (6-8-fold). June 2026 is brighter than June 2025 although discharge
  was lower (median 4,950 versus 5,860 m³/s), so the C-band signal does not simply follow the river.
- **C-band cannot settle it.** From August on both years look the same in C-band despite twice the flow in
  2025. C-band (5.6 cm) is blocked by dense summer reed, which is exactly why L-band is needed.
  The two descending orbits (36, 138) are noisier and show no clear pattern. Raw rows:
  `pipeline/data/validation/delta_s1_season.json`, discharge `pipeline/data/validation/glofas_tulcea_2025.json`.

So the drought link stays a hypothesis: NISAR's 25-fold drop is most likely season plus drought. The clean
test needs an L-band reference year (NISAR in 2027), the November refill scenes, or water depth measured
in the reed beds, which is the job a floating PelaNode probe is built for.

## Layout

| Folder | What it is |
| --- | --- |
| `pipeline/` | Python. Finds NISAR GCOV scenes on ASF, reads only the AOI window, classifies water, writes small PNG overlays and area statistics. Also pulls modelled daily discharge from GloFAS. |
| `web/` | Static site (Vite + TypeScript + Leaflet, about 46 kB gzipped JS). Reads `web/public/data/*.json`; no server. |
| `web/public/data/aois.json` | Study areas, shared by the pipeline and the web app. |
| `web/public/data/story.json` | Dated 2026 drought events with their news sources. |

## Efficiency

The heavy work runs once, offline. A NISAR GCOV frame is several GB, but the pipeline reads only the rows and
columns that cover the study area, and the browser receives one compressed PNG per scene plus a few kB of JSON.
The site is static and can be hosted for free on GitHub Pages.

## Run it

```bash
# pipeline
cd pipeline && pip install -e ".[search,glofas,dev]" && pytest -q
export EARTHDATA_TOKEN=...   # urs.earthdata.nasa.gov -> Generate Token
export EWDS_API_KEY=...      # ewds.climate.copernicus.eu profile; accept the GloFAS licence once
# GCOV files are read remotely, window only; nothing large is downloaded.
nisar-pipeline search  --aoi danube-delta --start 2026-06-17 --end 2026-11-10
nisar-pipeline process --aoi danube-delta --scenes data/raw/danube-delta_scenes.json --track 100 --frame 24
nisar-pipeline glofas  --start 2026-06-01 --end 2026-11-10

# web
cd web && npm install && npm run dev
```

## Data and provenance

| Data | Source | Label in the app |
| --- | --- | --- |
| Water classes | NISAR L2 GCOV, L-band HH/HV, NASA/ISRO via ASF DAAC (PROVISIONAL products from 17 June 2026) | satellite |
| River discharge | GloFAS v4 historical, intermediate (Copernicus Emergency Management Service) | modelled |
| Wetland domain | ESA WorldCover 2021 v200 (CC BY 4.0): water and herbaceous wetland, minus the Black Sea | reference |
| Drought events | BTA, IntelliNews, Insurance Journal (linked per event) | source link |

Known limits: NISAR has no data from 27 July to 10 August 2026, during the drought peak. Thresholds are set per
scene by Otsu's method inside the wetland domain; on 3 July they recover 87 % of WorldCover 2021 water. Nothing
has been checked in the field yet.

## Licence

MIT. NISAR data: NASA/ISRO, open. GloFAS: Copernicus licence. Basemap: OpenStreetMap contributors.
