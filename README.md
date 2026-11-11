# PelaNode NISAR: the Delta that shrinks and refills

2026 NASA Space Apps Challenge entry, built on the PelaNode river-intelligence work from the EIT Water hackathon.

In summer 2026 the lower Danube fell to record lows: navigation stopped near Ruse, Srebarna Lake declared an
emergency, and Cernavoda shut a reactor. This app uses NASA-ISRO **NISAR L-band radar** to map how much of the
Danube Delta was under water, scene by scene, from June to November 2026, and sets it against river flow.

L-band matters here because it passes through reed and forest canopy. It maps two classes:

- **open water**: dark in both HH and HV (the radar pulse reflects away)
- **water under vegetation**: very bright in HH (double bounce off water and stems), which optical satellites and C-band radar mostly miss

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
nisar-pipeline search  --aoi danube-delta --start 2026-06-17 --end 2026-11-10 --download
nisar-pipeline process --aoi danube-delta --gcov data/raw/*.h5
nisar-pipeline glofas  --start 2026-06-01 --end 2026-11-10

# web
cd web && npm install && npm run dev
```

## Data and provenance

| Data | Source | Label in the app |
| --- | --- | --- |
| Water classes | NISAR L2 GCOV, L-band HH/HV, NASA/ISRO via ASF DAAC (PROVISIONAL products from 17 June 2026) | satellite |
| River discharge | GloFAS v4 (Copernicus Emergency Management Service) | modelled |
| Drought events | BTA, IntelliNews, Insurance Journal (linked per event) | source link |

Known limits: NISAR has no data from 27 July to 10 August 2026, during the drought peak. The water thresholds are
starting values from the L-band wetland literature and still have to be checked against optical imagery and
field data. GCOV dataset paths follow the product specification and must be confirmed on the first real file.

## Licence

MIT. NISAR data: NASA/ISRO, open. GloFAS: Copernicus licence. Basemap: OpenStreetMap contributors.
