# Design — Land Analysis (second door) + dashboard integration

**Status:** draft for approval (brainstorming session 2026-12-11)
**Companion research:** `/home/bono/portfolio/references/analisis_puluhan_tahun_data_satelit/workflow.md`
(course workflow this pipeline implements) and `alternatives-open-source-tools.md`
(open-source tool survey that selected the stack below).

## 1. Intent and why

The Geo-RAG Earth Dashboard becomes a **two-door product**:

- **Door 1 — Geo-RAG:** existing English-language Sentinel-2 scene search (unchanged).
- **Door 2 — Land Analysis:** a precomputed explorer of surface-temperature change
  across the Kingdom of Saudi Arabia, 2002–2026 — annual LST layers, governorate
  rankings, built-vs-green contrast, and an animated map of warming, built from
  the automated multi-decade Landsat workflow (the QGIS/GEE/Python course
  pipeline, re-implemented as a self-hosted open-source stack).

Why KSA: Landsat Collection 2 is global; the hyper-arid climate makes annual
cloud-free composites *easier* than the course's tropical Jabodetabek case; the
course was explicitly designed around a swappable AOI parameter; and it creates
narrative synergy with Door 1 — Geo-RAG shows the Red Sea coast in visible
light, Land Analysis shows the thermal history of the same geography.

The site is a **portfolio showcase** (framing fixed2026-11-04): the feature must
read as real engineering to a recruiter in 60 seconds and survive a GIS peer's
questions. Honesty about what is precomputed is part of the design, not a
footnote.

## 2. Goals / non-goals / anti-goals

**Goals (v1 = Option A):**
1. Offline pipeline that produces the full KSA LST dataset from public STAC
   catalogs — no Google Earth Engine, no paid APIs, Linux-native, runnable by CLI.
2. An **explorer UI**: year scrub (2002–2026), governorate rankings, time-series
   chart, animation playback, method/honesty panel.
3. **Two-door landing** that presents both products without diluting either.
4. A **clean seam for phase 2** (Option B: user-submitted AOI → background job)
   without building the job system now.
5. Everything ships through the existing stack: same FastAPI app, same Next.js
   app, same Postgres, same CI gates.

**Non-goals (v1):**
- On-demand job runner / worker / queue (phase 2 only).
- Google Earth Engine anywhere in the pipeline or docs.
- A fourth compose service (no titiler container; no separate tiler — static
  assets + JSON endpoints only).
- Multi-country or multi-metric generalization (NDVI/land-cover modules).
- Mobile-specific UI.

**Anti-goals:**
- Fake or simulated numbers presented as computed results. Every figure traces
  to the pipeline; the UI states "precomputed" + generation date.
- Regressing Door 1: Geo-RAG tests, CI, and check-live gates stay green.
- Banned words from `design.md` (seamless / robust / supercharge …) in copy.
- Blocking on the pending manual Coolify deploy of PR #7/#8 content — this work
  builds on `main` and deploys through the same procedure later.

## 3. Constraints

- Portfolio audience: 60-second skim first, GIS-peer scrutiny second.
- This VPS is the production host; the pipeline itself runs **offline**
  (anywhere — dev box or VPS via CLI), one-time, outside the running stack.
- Repo conventions: `design.md` locked design system; plans in
  `docs/superpowers/plans/`; tests + ruff/tsc/eslint/vitest/pytest gates;
  `check-live.sh` currently pins the OpenAPI surface at **12 paths** — new
  endpoints require updating that expectation deliberately.
- API global 64 KB body cap and rate limiting already installed — v1 is
  GET-only so neither is a problem.
- Demo auth (`demo` / `demo-pass-123`, JWT) already gates the dashboard.

## 4. Approaches considered (from brainstorming)

| Option | Summary | Verdict |
|---|---|---|
| **A — Precomputed explorer** | Pipeline runs offline; results ship as assets (fixtures pattern); UI explores them | **Ship first.** Instant, demo-safe, zero queue infrastructure. |
| **B — On-demand job runner** | User draws AOI → API enqueues → worker processes → results appear | Deferred to phase 2. Adds a 4th service, job states, failure modes — the part most likely to fail live. |
| **C — Hybrid, phased** | A now, with interfaces/artifact layout shaped so B slots in later | **Chosen.** Slightly more interface discipline up front; no wasted work. |

**Decision: Option C, starting with A.** (User decision, 2026-12-11.)

## 5. Decisions made (with reasons)

| # | Decision | Reason |
|---|---|---|
| D1 | AOI = **whole Kingdom of Saudi Arabia**; years **2002–2026** (25 annual layers). **Corrected scale (builder check):** KSA ≈ 2.15M km² at 30 m = **~2.4 billion px/year (~60 billion total)** — the earlier "2.4M px" figure was wrong by 1000×. Consequently the pipeline is **chunked/streaming** (per path/row tile, resumable), and stored products are defined by the budget below, never by "materialize the full grid" | User request; course parity; streaming makes the true scale tractable (see O1) |
| D2 | Admin units = **governorates (ADM2)**, boundaries from **geoBoundaries** (open license; verify exact terms at build) | Course used kecamatan (district level); governorates are the right KSA equivalent. GADM avoided — license restricts commercial use, awkward for a public portfolio |
| D3 | Pipeline engine = **open-source STAC path**: Planetary Computer `landsat-c2-l2` via `pystac-client` + `odc-stac`/`stackstac`, masking via QA_PIXEL, LST via `pylandtemp` (L5–L7, L8/L9 same sensor family), zonal via `rasterstats`, frames via `matplotlib` + `ffmpeg`. **No GEE fallback — see D12** | Better portfolio story ("self-built, no GEE"), Linux-native, matches research file |
| D4 | Metrics per course: **annual mean LST per governorate, warming-rate ranking (first-vs-last trend), difference maps, built-vs-green contrast, anomaly vs baseline** | Course parity; the story that already exists |
| D5 | Built mask = **GHSL or ESA WorldCover** (open, global; builder picks one and records why); green = NDVI threshold on the annual composites | Open data, no account; exact source left to builder |
| D6 | Pipeline lives in a new top-level **`land-pipeline/`** directory with its own requirements — offline CLI, not imported by the API | Keeps API image lean; mirrors `etl/` separation |
| D7 | Committed artifacts = **web-sized assets** (yearly georeferenced WebP/PNG overlays ≈ 8–15 MB total, simplified governorate GeoJSON, stats seed SQL, animation GIF/MP4, manifest). **Full-resolution 30 m COGs are NOT stored by default** (corrected from an earlier "~250 MB" claim that used the bad math): stages stream tile-by-tile and aggregate straight into per-governorate sums/counts, so the full grid never has to exist on disk. An explicit `--keep-full-res [region]` flag may persist COGs for spotlight cities only | Matches the fixtures-ship-with-repo pattern; keeps clone and disk sane; streaming state is O(governorates) |
| D8 | Serving = **static assets + JSON endpoints in the existing FastAPI**; no tiler service | A4th container buys nothing at country-scale scrub rates; phase 2 can add in-process `rio-tiler` if pixel-peeping is wanted |
| D9 | Explorer route **`/analysis`**, behind the **same demo auth** as the dashboard | Consistency; reuses JWT/rate-limit patterns; landing previews stay public |
| D10 | Stats tables live in **Postgres**, seeded via fixtures (same mechanism as `fixtures/seed.sql.gz`) | One query path for rankings/series; survives `down -v` restore |
| D11 | **Full run executes on this VPS** (user decision O1, 2026-12-11): streaming pipeline, temp disk < 10 GB, wall-clock ≤ ~24 h overnight, chunked/resumable, run at low priority so the Coolify-managed live stack (same machine — there is no other host) stays unaffected | 266 GB free / 8 cores / 15 GB RAM recon'd; artifacts upload is not a concern because there is nowhere else to run |
| D12 | **Strict no-GEE** (user decision O2, 2026-12-11): GEE appears nowhere in pipeline, dependencies, or docs; contingency ladder = alternate LST method → alternate catalog (Earth Search / eodag download-then-process) → stop and ask. README may state GEE was deliberately not used and why | Portfolio honesty + user's original open-source mandate; removes the D3/anti-goal contradiction |

## 6. Architecture

### 6a. Offline pipeline (`land-pipeline/`)

Stages (one CLI entry, resumable per **stage and per tile**, config-driven
AOI/years). All raster stages are **chunked/streaming**: process one WRS-2
path/row (or fixed-size window) at a time, keep only running aggregates —
the full 30 m country grid is never materialized on disk unless
`--keep-full-res` is passed for a named sub-region:

```
config (AOI=KSA polygon, 2002..2026, paths/rows)
  │
  ├─ 1_discover   pystac-client search Planetary Computer per year:
  │               platform ∈ {landsat-5,7,8,9}, eo:cloud_cover filter,
  │               bbox intersect KSA → item manifest (JSON)
  ├─ 2_composite  windowed reads (stackstac/odc-stac) → QA_PIXEL cloud mask
  │               → annual composite (median of ≤X%-cloud scenes; dry-season
  │               preference where scene counts allow) → yearly surface
  │               reflectance/BT cube
  ├─ 3_lst        pylandtemp split-window / single-channel per sensor era;
  │               cross-sensor harmonization offset (documented method);
  │               output: LST °C, one COG per year (full res, uncommitted)
  ├─ 4_zonal      rasterstats: mean LST per governorate × year → long table
  │               (+ derived: warming rates, first/last diff, anomalies,
  │               built-vs-green means using D5 masks)
  ├─ 5_frames     downsample yearly LST → georeferenced WebP/PNG overlays
  │               with ONE fixed color scale across all years (course rule);
  │               governorate GeoJSON (simplified) with stats attached
  └─ 6_package    stats → seed SQL; manifest (years, units, generation date,
                  method notes, checksums) → consumed by the API
```

Stage outputs land in `land-pipeline/out/` (gitignored except `6_package`
outputs destined for `fixtures/land-analysis/`). Every run writes
`manifest.json` with generation date + method — the API serves it verbatim so
the UI's honesty panel is never hand-written.

### 6b. API (same FastAPI app, new router `analysis.py`)

| Endpoint | Returns |
|---|---|
| `GET /api/analysis/meta` | years, AOI name, units, generation date, method notes, manifest version |
| `GET /api/analysis/regions` | governorate GeoJSON (simplified) with per-region attributes |
| `GET /api/analysis/series?region=<id>` | yearly mean LST series (+ built/green series) for one governorate |
| `GET /api/analysis/ranking?year=<y>&metric=<m>` | ranked governorate table (warming rate, mean LST, anomaly …) |
| `GET /api/analysis/frames` | ordered list of `{year, url}` overlay frames + animation file URL |

- Reads: static assets (mounted) + Postgres tables. No compute in the request
  path. GET-only → 64 KB cap irrelevant.
- OpenAPI grows by 5 paths → `check-live.sh` expectation **12 → 17** updated in
  the same PR, with the RED-then-GREEN observation recorded (repo discipline).
- **Phase-2 seam:** `POST /api/analysis/jobs` (AOI polygon + params → job id,
  polling endpoint) slots in as a new router; artifact layout and manifest are
  already region-parameterized, so a job's output is the same shape the GET
  endpoints already read. Nothing in v1 needs rewriting to accept it.

### 6c. Web (same Next.js app)

```
/                     landing — reworked into TWO DOORS:
                       [Geo-RAG: search the Red Sea coast]  [Land Analysis:
                       25 years of surface heat across Saudi Arabia]
                       each door: one-liner + proof visual + CTA (public)
/login                unchanged
/dashboard            unchanged (Door 1)
/analysis             Door 2 explorer (demo-auth gated), Workbench-family
                       chrome per design.md:
  ┌──────────────────────────────────────────────────────────┐
  │ toolbar: product switch · year scrub 2002–2026 · ▶ play  │
  ├───────────────────────────────────────┬──────────────────┤
  │ map (maplibre, reused from dashboard) │ side panel:      │
  │  yearly LST overlay (fixed scale)     │ · ranking table  │
  │  governorate outlines, hover/click    │ · series chart   │
  │                                       │ · region detail  │
  │                                       │ · Method & data  │
  │                                       │   (precomputed,  │
  │                                       │    generated …)  │
  └───────────────────────────────────────┴──────────────────┘
  animation: in-panel player (frames) + downloadable GIF/MP4
```

- Copy voice: declarative, names the X (design.md); no hype adjectives.
- The **Method & data panel is mandatory UI**, not optional: source catalog,
  sensor list, generation date, "precomputed — phase 2 adds on-demand runs".
- Map component: reuse the dashboard's maplibre setup; extract to a shared
  component only as far as the explorer actually needs (builder's call, keep
  the diff honest).

### 6d. Integration points (what the change touches)

1. `apps/web/app/page.tsx` — hero becomes two doors (Workbench family knobs:
   which door leads, split ratio).
2. `apps/web/app/analysis/` — new route + components (explorer, scrubber,
   ranking table, series chart, method panel).
3. `apps/api/app/routers/analysis.py` + registration in `main.py`.
4. `fixtures/land-analysis/` — frames, GeoJSON, animation, seed SQL, manifest.
5. `deploy/initdb/` or fixtures restore path — seed the new tables.
6. `land-pipeline/` — new offline package (its own requirements, README with
   the exact rerun command).
7. `scripts/check-live.sh` — expected OpenAPI paths 12 → 17.
8. CI — new tests ride the existing jobs; no new workflows.
9. Nav/product-switch affordance in dashboard chrome ("Land Analysis →").

## 7. Testing & verification

- **Pipeline:** golden test on a tiny committed fixture scene (1 path/row,
  1 year) → assert LST range sane (desert scene: plausible °C), manifest
  schema valid, frame count = year count. No network in CI (fixture-based).
- **API:** pytest suite for the five endpoints against seeded fixtures
  (pattern: existing api tests).
- **Web:** vitest for scrubber/ranking/method-panel components; e2e for
  landing-door → `/analysis` → scrub year → select governorate → rankings
  update; Door 1 e2e untouched and still green.
- **Live gate:** `check-live.sh` updated path count, run post-deploy.
- **Honesty check:** UI must render generation date from the manifest, never a
  hardcoded string (test asserts manifest-driven).

## 8. Phase 2 (recorded, not built)

- `POST /api/analysis/jobs` + worker container + queue states (queued/running/
  done/failed) + AOI drawing on the analysis map.
- In-process `rio-tiler` endpoint for pixel-level zoom if asked for.
- Extra regions beyond KSA become drop-in manifest+asset packs (layout already
  region-parameterized).

## 9. Builder check record

A fresh reviewer subagent read this doc as a builder who could not ask
questions (2026-12-11). It surfaced two questions; both were answered by the
user and folded into **D11** and **D12** above. One factual defect it caught
was fixed in place: the D1/D7 scale arithmetic (1000× error — see corrected
D1). Everything else it flagged fell under "left to the builder" (§10).

## 10. What's left to the builder (implementation plan will sequence these)

- Exact boundary acquisition/simplification level for web GeoJSON size budget.
- LST cross-sensor harmonization method choice + citation.
- Built-mask source pick (GHSL vs ESA WorldCover) with reason recorded.
- Frame rendering spec (dimensions, projection, color ramp values) — fixed
  scale must be documented in the manifest.
- Component-extraction depth for the shared map.
- Test fixture scene selection (small, license-clean).
- Sequencing/ticket slicing into the implementation plan.
