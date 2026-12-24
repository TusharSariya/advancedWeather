# M7.1.2 · Archive retention rights, free 1-year sources and WeatherNext 3 chunk-cost audit

**Audit date:** 2026-12-24 UTC · **Issue:** #902 (parent #900) · **Spend:** `$0.00` (public documentation, existing repository evidence, and aggregate byte statistics from the completed M5 WN3 ledger only; no new provider payload requests).

Related governance proposal: [ADR 0003 · Dual-layer archive retention and live/historical tier separation](../../../decisions/0003-archive-retention.md). Historical M4–M6 source audits and dates in [`sources.csv`](../../../research/sources.csv) are preserved unchanged.

---

## 1. Island of Newfoundland bounding box & WeatherNext 3 spatial chunk geometry

- **Target bounding box:** `46.5°–51.7°N`, `-59.5° to -52.5°W` (`300.5°–307.5°E`).
- **Verified Zarr layout** (from `poc/map/server/m4/wn3/native.py` and `expanded.py`, store `gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr/res_0p1/`):
  - Axes: `init_time` (hourly since `2024-01-01T00:00:00Z`), `sample` (`0..63`, 64 members), `lead_time` (`1..360` h for synoptic `00/06/12/18Z`), **`lat` (`1801`, ascending `-90.0 .. +90.0`, step `+0.1°`)**, `lon` (`3600`, `0.0 .. 359.9`, step `+0.1°`).
  - *Note on axis direction:* The issue prompt referenced `90..-90` step `-0.1`, but the live-verified Zarr schema in `native.py` and `expanded.py` stores **ascending** `lat` (`np.arange(1801) / 10 - 90`). The spatial chunk count is 6 under either ordering, while the exact chunk indices below follow the verified ascending axis.
  - Chunking: `OUTER = (1, 64, 24, 405, 360)` (Zarr v3 `sharding_indexed`, suffix index `8 × 9 × 8 × 16 + 4 = 9,220` bytes), `INNER = (1, 64, 3, 45, 45)` (`float32`, Blosc `zstd` level 5 shuffle; uncompressed inner chunk = `1,555,200` bytes).
  - Target index span: `lat[1365..1417]` (`53` cells, `46.5°–51.7°N`) × `lon[3005..3075]` (`71` cells, `300.5°–307.5°E`) = `3,763` grid points.

### Exact spatial chunk overlap (6 full-bbox / 5 land-tight / 4 eastern-central)

| Inner `(y, x)` | `lat` indices / range | `lon` indices / range (`°E` / `°W`) | Outer shard `(y, x)` | Coverage |
|---|---|---|---|---|
| `(30, 66)` | `1350..1394` (`45.0°–49.4°N`) | `2970..3014` (`297.0°–301.4°E` / `-63.0° to -58.6°W`) | `(3, 8)` | **SW NL tip:** Port aux Basques, Cape Ray, Cape Anguille, Codroy Valley (`-59.5° to -58.6°W`) |
| `(30, 67)` | `1350..1394` (`45.0°–49.4°N`) | `3015..3059` (`301.5°–305.9°E` / `-58.5° to -54.1°W`) | `(3, 8)` | Central/west NL: Stephenville (`CYJT`), Deer Lake (`CYDF`), Corner Brook, Gander (`CYQX`) |
| `(30, 68)` | `1350..1394` (`45.0°–49.4°N`) | `3060..3104` (`306.0°–310.4°E` / `-54.0° to -49.6°W`) | `(3, 8)` | Eastern NL / Avalon: St. John's (`CYYT`), Whitbourne, Bonavista, Terra Nova |
| `(31, 66)` | `1395..1439` (`49.5°–53.9°N`) | `2970..3014` (`297.0°–301.4°E` / `-63.0° to -58.6°W`) | `(3, 8)` | **Ocean / Labrador only** (Northern Peninsula stays east of `-58.5°W`) |
| `(31, 67)` | `1395..1439` (`49.5°–53.9°N`) | `3015..3059` (`301.5°–305.9°E` / `-58.5° to -54.1°W`) | `(3, 8)` | Great Northern Peninsula: Gros Morne north, Port au Choix, St. Anthony (`CYAY`) |
| `(31, 68)` | `1395..1439` (`49.5°–53.9°N`) | `3060..3104` (`306.0°–310.4°E` / `-54.0° to -49.6°W`) | `(3, 8)` | NE offshore / ocean margin of bbox |

> [!IMPORTANT]
> **4-chunk vs 5-chunk vs 6-chunk finding:** All 6 inner chunks share **1 single outer spatial shard** `(3, 8)`. The full requested bbox (`46.5°–51.7°N, -59.5° to -52.5°W`) overlaps **6** inner chunks (not 4). Dropping `(31, 66)` gives a **5-chunk** tight Island-of-Newfoundland land cover. Using **4 chunks** (`y ∈ {30, 31}, x ∈ {67, 68}`) omits `(30, 66)` and therefore drops the far SW tip (`-59.5° to -58.6°W`, ~10 longitude cells including Port aux Basques and Cape Anguille).

---

## 2. WeatherNext 3 Requester Pays request, byte & USD cost estimate

- **Bucket & location:** `gs://weathernext_3_0_0_ensembles/` in **`us-east1`**, Requester Pays **enabled**.
- **Rates (Standard storage, public pricing checked 2026-12-24):**
  - Class B operations (`GET` data & metadata): **`$0.0004` / 1,000 ops** (`$0.04` / 100k ops).
  - Internet egress (North America Premium Tier, conservative — ignores 1 GiB/mo free tier): **`$0.12` / GiB**.
- **Empirical compressed chunk sizes** (aggregate statistics from the completed M5 single-chunk `360h` run, `15 outer × 8 inner × 8 fields = 960` inner chunks + `120` shard suffixes of `9,220` B; no raw payloads or local paths stored here):
  - Mean: **`981,154` B** (`0.936` MiB, **`63.1%`** of uncompressed `1,555,200` B → `1.59×` compression)
  - Median: `1,000,304` B · Min: `665,495` B · Max: **`1,220,200` B**
  - Control/metadata overhead assumed: `12` small descriptor/sentinel/axis GETs per run + `1` descriptor GET per shard suffix + `100 KB` control bytes per run.
- **Fields:** `8 fields` = `native.py` `FIELDS` (`total/low/medium/high_cloud_cover`, `temperature_2m`, `dewpoint_temperature_2m`, `u/v_component_of_wind_10m`). `4 cloud fields` = cloud layers only.

### (a) Initial `-2w → +15d` backfill (14 past `18Z` × `+1..+24h` + 1 latest `18Z` × `+1..+360h` = 15 runs, 29 outer blocks, 232 inner blocks)

| Scenario | GET requests | Transfer (GiB) | Class B ($) | Egress ($) | **Total ($)** | vs `$10` cap |
|---|---:|---:|---:|---:|---:|---|
| Empirical mean, **8 fields**, 4 chunks | 8,068 | 6.79 | `$0.0032` | `$0.81` | **`$0.82`** | Pass |
| Empirical mean, **8 fields**, 5 chunks (NL land-tight) | 9,924 | 8.48 | `$0.0040` | `$1.02` | **`$1.02`** | Pass |
| Empirical mean, **8 fields**, 6 chunks (full bbox) | 11,780 | 10.18 | `$0.0047` | `$1.22` | **`$1.23`** | Pass |
| Empirical max, **8 fields**, 6 chunks | 11,780 | 12.66 | `$0.0047` | `$1.52` | **`$1.52`** | Pass |
| Uncompressed bound, **8 fields**, 6 chunks | 11,780 | 16.13 | `$0.0047` | `$1.94` | **`$1.94`** | Pass |
| Empirical mean, **4 cloud**, 4 chunks | 4,124 | 3.39 | `$0.0016` | `$0.41` | **`$0.41`** | Pass |
| Empirical mean, **4 cloud**, 5 chunks | 5,052 | 4.24 | `$0.0020` | `$0.51` | **`$0.51`** | Pass |
| Empirical mean, **4 cloud**, 6 chunks | 5,980 | 5.09 | `$0.0024` | `$0.61` | **`$0.61`** | Pass |
| Uncompressed bound, **4 cloud**, 6 chunks | 5,980 | 8.07 | `$0.0024` | `$0.97` | **`$0.97`** | Pass |

### (b) Ongoing daily `18Z` incremental sync

| Mode (per day / ×30 days) | GET requests/day | GiB/day | Total/day ($) | **×30 days ($/mo)** | Notes |
|---|---:|---:|---:|---:|---|
| `+1..+360h`, **8 fields**, 4 chunks | 4,092 | 3.51 | `$0.42` | **`$12.69`** | Exceeds `$10/mo` if run daily |
| `+1..+360h`, **8 fields**, 5 chunks | 5,052 | 4.39 | `$0.53` | **`$15.85`** | Exceeds `$10/mo` if run daily |
| `+1..+360h`, **8 fields**, 6 chunks | 6,012 | 5.26 | `$0.63` | **`$19.02`** | Exceeds `$10/mo` if run daily |
| `+1..+360h`, **4 cloud**, 4 chunks | 2,052 | 1.76 | `$0.21` | **`$6.34`** | Within `$10/mo` |
| `+1..+360h`, **4 cloud**, 5 chunks | 2,532 | 2.19 | `$0.26` | **`$7.93`** | Within `$10/mo` |
| `+1..+360h`, **4 cloud**, 6 chunks | 3,012 | 2.63 | `$0.32` | **`$9.51`** | Tight against `$10/mo` |
| `+1..+24h` only (`departure_18z`), **8 fields**, 5 chunks | 348 | 0.29 | `$0.035` | **`$1.06`** | Archive daily; pull 360h on-demand |
| `+1..+24h` only (`departure_18z`), **8 fields**, 6 chunks | 412 | 0.35 | `$0.042` | **`$1.27`** | Archive daily; pull 360h on-demand |

**Cost-control recommendation:** The one-time `-2w → +15d` backfill is easily under `$10.00` (even 6 chunks × 8 fields uncompressed worst-case is **`$1.94`**). For ongoing operation under a `$10/mo` ceiling, either (i) pull **`+1..+24h` daily** for `departure_18z` (`~$1.06–$1.27/mo`) and refresh `+1..+360h` only on demand when planning trips, or (ii) restrict daily `+1..+360h` sync to the **4 cloud fields** (`$6.34–$9.51/mo`), or (iii) perform spatial cropping inside `us-east1` before internet egress. All figures exclude local disk, compute and sales tax; actual bills require a dated ledger check at execution time.

---

## 3. Master source audit (`2025-12 → 2026-12`, `$0` public sources + WN3)

Verified 2026-12-24 UTC from primary public documentation (and existing repo audits where cited):

| Source | Endpoint / Bucket / Region | 1-yr (`2025-12 → 2026-12`) | Variables / Schema / Cadence | Licence & Attribution | Gaps / Limitations |
|---|---|---|---|---|---|
| **Google WeatherNext 3** | `gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr/res_0p1/` (`us-east1`, Requester Pays) | 2024–present documented; M7 targets `-2w → +15d`, 1× daily `18Z` | 64 members (`sample=0..63`), `0.1°`, hourly `1..360h`; `total/low/medium/high_cloud_cover` (`1`), `T2m`/`Td2m` (`K`), `u/v10m` (`m/s`). Sentinel: `zarr/sentinels/%Y-%m-%dT%H/res_0p1/success` | `<1h`/future: GDM Real-Time Experimental Terms (no redistribution, not official warning); `≥1h` old: **CC BY 4.0** (Google LLC) | Paid Requester Pays; release Aug 2026 so earlier runs are retrospective only; `expanded.py` currently enforces 7-day local expiry |
| **NOAA GOES-19 ABI** | `s3://noaa-goes19/` (`us-east1`, anonymous `--no-sign-request`, HTTPS `https://noaa-goes19.s3.amazonaws.com/`) | **100% GOES-19** (operational GOES-East transition **April 7, 2025**, replacing GOES-16) | `ABI-L2-ACMF` (Clear Sky Mask, Full Disk), `ABI-L2-CODF` (Cloud Optical Depth, Full Disk). **Mode 6 Full Disk: 10-min cadence**. Pixel **`DQF`** quality flag. NetCDF-4 geostationary projection | NOAA NODD / U.S. Gov public domain (credit NOAA, no endorsement) | **`CODF` is daytime-only (`SZA ≤ 82°`)**; nighttime `ACMF` uses IR brightness temperature differences only (low-cloud/fog ambiguity); parallax & oblique view angle at 47–51°N |
| **NOAA GEFS v12** | `s3://noaa-gefs-pds/` (`us-east1`, anonymous, HTTPS `https://noaa-gefs-pds.s3.amazonaws.com/index.html`) | **Complete 1-year** (operational v12 since `2020-09-23`; cloud archive back to 2017) | **31 members:** `gec00` + `gep01..gep30`. `atmos/pgrb2sp25` (`0.25°`, select params), `atmos/pgrb2ap5` & `pgrb2bp5` (`0.5°`). Cloud fields `TCDC`, `LCDC`, `MCDC`, `HCDC` (`%`). `.idx` sidecars for byte-range reads. `0–384h` (16 days), 4 cycles/day | NOAA NODD / U.S. Gov public domain (credit NOAA, no endorsement) | Exact split of `LCDC`/`MCDC`/`HCDC` between `pgrb2sp25` vs `pgrb2ap5`/`pgrb2bp5` must be confirmed from `.idx` at ingest; coarser than HRDPS/WN3 |
| **ECCC HRDPS (2.5 km) · `dynamical.org` / Source Coop** | `https://dynamical.org/catalog/eccc-hrdps-forecast/` · `https://source.coop/dynamical` (Icechunk Zarr) | **PARTIAL GAP:** archive begins **`2026-07-09T00:00:00Z` → present** (~5.5 mo of target year) | `total_cloud_cover_atmosphere` (`tcc`/`TCDC`, `%`, **`NaN` at `lead_time=0`**), ~17 surface/wind/precip variables. 6-hourly init, hourly `0–48h` | **CC BY 4.0** + ECCC Data Servers End-use Licence v2.1 | **Missing `2025-12 → 2026-07-08`!** No low/mid/high cloud split documented in catalog summary |
| **ECCC HRDPS · CaSPAr** | `https://caspar-data.ca/` (CF-NetCDF, web subset jobs) | Archives ECCC NWP since June 2017 (platform level) | Hydrological/surface NetCDF focus (`<Product>_<Type>_<ECCC Name>_<Level>`) | Research archive / ECCC attribution | **Unverified cloud-cover retention** for HRDPS (`2025-12 → 2026-07`); verify variable checklist before relying on it |
| **ECCC HRDPS · MSC Datamart / HPFX** | `https://dd.weather.gc.ca/` · `https://hpfx.collab.science.gc.ca/` | **30-day rolling window only** (`/{YYYYMMDD}/WXO-DD/` purged after ~30 days) | Live GRIB2, 2.5 km, 0–48h, 4 cycles/day | Open Government Licence – Canada / ECCC End-use Licence | Cannot backfill 1-year archive; live sync / recent window only |
| **ECCC Hourly Climate API** | `https://api.weather.gc.ca/collections/climate-stations/items` & `/collections/climate-hourly/items` | Historical hourly (station-dependent; Nov 2026 audit proved eastern NL coverage) | GeoJSON/CSV paginated OGC API-Features; temp, dew point, RH, wind, pressure, visibility, weather description | Open Government Licence – Canada | Nov 2026 `station-audit.csv` only covered `-55.5..-52.5°W, 46.5..49.5°N` (only `CYYT` `8403505` & `CYQX` `8401703` had visibility). **`CYDF`, `CYJT`, `CYAY` climate IDs & visibility completeness must be queried at ingest** across `-59.5..-52.5°W, 46.5..51.7°N` |
| **NOAA GHCNh** | `s3://noaa-ghcn-pds/` (NODD) · `https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-year/{year}/psv/` | Dataset operational/replacement for ISD; station-specific completeness to verify | PSV/Parquet hourly synoptic obs (cloud, visibility, temp, dew point, wind, QC flags) | NOAA NODD / U.S. Gov public domain | Verify GHCN station IDs & cloud/visibility completeness for `CYYT`, `CYQX`, `CYDF`, `CYJT`, `CYAY` at ingest; NCEI migration notices warn of possible archival delays |
| **NRCan MRDEM 30 m** | `https://datacube.services.geo.ca/stac/api/` (collection `mrdem-30`) | Static context (editions 1.0 `2024-02-28`, 1.1 `2025-03-19`, 1.2 `2025-06-20`) | STAC discovery → COG `dtm`, `dsm`, `dtms` source masks (30 m) | Open Government Licence – Canada (NRCan / CanElevation Series) | No historical edition archive; coarse terrain cannot verify nearby trees/buildings |
| **JPL Horizons** | `GET https://ssd.jpl.nasa.gov/api/horizons.api` (API v1.3) | On-demand calculation (ephemeris spans cover 2025–2026+ and future targets) | Topocentric observer tables (`QUANTITIES='4'`, `APPARENT='AIRLESS'`, UTC/TDB noted) | Public NASA/JPL service (cite JPL Horizons) | Recomputes with current solution; does not prove past forecast receipt |
| **NASA VIIRS Black Marble (`VNP46A2`)** | LAADS API v2 / Earthdata CMR (`short_name=VNP46A2`, `version=002`) | Daily 2012–present (check latest granule lag) | HDF5 moonlight/BRDF-corrected radiance, QA masks, snow flag, age of last good retrieval | **CC0 1.0** / public domain (NASA EOSDIS citation requested) | Requires free Earthdata bearer token; gap-filled pixels carry age of prior retrieval (not fresh obs) |
| **MODIS Snow (`MOD10C1`)** | NSIDC / Earthdata CMR (`short_name=MOD10C1`, `version=007`) | Daily `2000-02-24`–present (v061 ended `2026-12-01`) | HDF-EOS5, `0.05°` global snow cover, cloud-obscured fraction, QA | **CC0 1.0** / public domain (NSIDC citation + access date requested) | Requires free Earthdata token; cloud/darkness masks are not zero snow |
| **NRCan `STJ` Magnetometer** | `https://www.earthquakescanada.nrcan.gc.ca/fdsnws/` (`C2/STJ`) + Space Weather Canada hourly | Continuous observatory (`47.595°N, 52.677°W`); exact 2025–2026 gap list unverified | Minute/second miniSEED (`UFX/Y/Z/F`, `LFX/Y/Z/F`) & provisional hourly ranges/means | **Mixed:** OGL-CA portal metadata vs 2019-03-01 magnetic guide restricting third-party redistribution | **Keep private, non-redistributed** until written rights confirmed; provisional data; single eastern NL station |
| **NOAA SWPC OVATION** | `https://services.swpc.noaa.gov/json/ovation_aurora_latest.json` | **NO 1-year numerical archive** (live overwrite only; 24 h rolling PNGs) | JSON 1°×1° aurora intensity grid, ~30–90 min lead (0 min in Kp fallback) | U.S. Gov public domain (credit NOAA/SWPC) | Cannot backfill 2025–2026 numerical grids unless NCEI archival records exist; archive snapshots prospectively |

---

## 4. Wave 2 ingestor URL & schema quick-reference (`#903`–`#907`)

### GOES-19 ABI (`s3://noaa-goes19/`)
```text
s3://noaa-goes19/<PRODUCT>/<YYYY>/<DOY:03d>/<HH:02d>/OR_<PRODUCT>-G19_s<YYYYDDDHHMMSS>_e<YYYYDDDHHMMSS>_c<YYYYDDDHHMMSS>.nc
https://noaa-goes19.s3.amazonaws.com/<PRODUCT>/<YYYY>/<DOY:03d>/<HH:02d>/...
  Products: ABI-L2-ACMF (Full Disk Clear Sky Mask), ABI-L2-CODF (Full Disk Cloud Optical Depth)
  Cadence:  10 min (Mode 6 Flex Mode) · Region: us-east-1 · Auth: none (--no-sign-request)
  Check:    decode DQF array, scan start/end UTC, platform=G19, mask CODF when SZA > 82°
```

### NOAA GEFS v12 (`s3://noaa-gefs-pds/`)
```text
s3://noaa-gefs-pds/gefs.<YYYYMMDD>/<HH:02d>/atmos/<GRID>/<MEMBER>.t<HH:02d>z.<GRID_FILE>.f<FFF:03d>
s3://noaa-gefs-pds/gefs.<YYYYMMDD>/<HH:02d>/atmos/<GRID>/<MEMBER>.t<HH:02d>z.<GRID_FILE>.f<FFF:03d>.idx
  Members: gec00, gep01..gep30 (31 total) · Lead: f000..f384 (3h/6h steps)
  Grids:   pgrb2sp25 (0.25° select), pgrb2ap5 / pgrb2bp5 (0.5° primary/secondary)
  Fields:  TCDC, LCDC, MCDC, HCDC (verify exact grid presence via .idx at ingest!)
  Region:  us-east-1 · Auth: none (--no-sign-request)
```

### ECCC HRDPS (`dynamical.org` + MSC Datamart)
```text
Archive (2026-07-09 onward): dynamical_catalog.open("eccc-hrdps-forecast") -> ds["total_cloud_cover_atmosphere"]
  Units: percent · lead_time=0 is NaN · 6h init, 0..48h hourly · 2.5 km Canada domain
Live (30-day rolling): https://dd.weather.gc.ca/today/ (and /{YYYYMMDD}/WXO-DD/) · mirror: hpfx.collab.science.gc.ca
Fallback for 2025-12 -> 2026-07-08: GEFS v12 + GOES-19 + station obs (do NOT fabricate HRDPS values)
```

### ECCC Climate API & NOAA GHCNh
```text
Discovery: https://api.weather.gc.ca/collections/climate-stations/items?bbox=-59.5,46.5,-52.5,51.7&limit=500&f=json
Hourly:    https://api.weather.gc.ca/collections/climate-hourly/items?CLIMATE_IDENTIFIER=<ID>&datetime=<START>/<END>&limit=1000&f=json
GHCNh S3:  s3://noaa-ghcn-pds/  (anonymous; verify station IDs for CYYT, CYQX, CYDF, CYJT, CYAY)
```

---

## 5. Honest gaps & open checks for Wave 2

1. **HRDPS `2025-12 → 2026-07-08` gap:** `dynamical.org` starts `2026-07-09`; MSC Datamart holds ~30 days; CaSPAr cloud-cover availability is unverified. Document missing HRDPS dates as `unavailable` during the 1-year V4 backtest rather than substituting GEFS silently.
2. **WN3 4-chunk vs 6-chunk scope:** `4` chunks miss the SW tip of Newfoundland (`-59.5° to -58.6°W`). Confirm whether Wave 2 uses **5 chunks** (land-tight, `$1.02` backfill / `$1.06/mo` daily `+24h`) or **6 chunks** (full bbox, `$1.23` backfill / `$1.27/mo` daily `+24h`).
3. **WN3 ongoing daily `+1..+360h` cost:** running 8 fields daily at `+1..+360h` costs **`$12.69–$19.02/mo`**, exceeding a `$10/mo` cap. Use `+1..+24h` daily for `departure_18z` + on-demand `360h`, or 4 cloud fields only.
4. **GEFS `.idx` field mapping:** verify in the first Wave 2 probe whether `LCDC`/`MCDC`/`HCDC` are in `pgrb2sp25` (`0.25°`) or require `pgrb2ap5`/`pgrb2bp5` (`0.5°`).
5. **Island-wide station IDs:** `CYYT` (`8403505`) and `CYQX` (`8401703`/`8401705`) are audited for Nov 2026; `CYDF`, `CYJT`, `CYAY` climate IDs and GHCNh visibility completeness must be verified live during `#906` intake.
6. **OVATION 1-year history:** live JSON overwrites itself; no 1-year numerical grid archive is established.
7. **`STJ` redistribution terms:** retain privately/non-redistributed until NRCan confirms OGL-CA applicability over the 2019-03-01 magnetic data guide restriction.

## 6. Primary references (checked 2026-12-24 UTC)

- Google WeatherNext disclaimers & terms: https://developers.google.com/weathernext/guides/disclaimers · https://storage.googleapis.com/weathernext-public/terms-of-use.pdf · https://developers.google.com/weathernext/guides/gcs
- Google Cloud Storage pricing: https://cloud.google.com/storage/pricing
- NOAA GOES-19 / NODD: https://registry.opendata.aws/noaa-goes/ · https://www.nesdis.noaa.gov/our-satellites/currently-flying/goes-east-west/goes-r-series-data-products
- NOAA GEFS v12: https://registry.opendata.aws/noaa-gefs/ · https://noaa-gefs-pds.s3.amazonaws.com/index.html
- ECCC HRDPS / `dynamical.org` / CaSPAr: https://dynamical.org/catalog/eccc-hrdps-forecast/ · https://source.coop/dynamical · https://caspar-data.ca/ · https://eccc-msc.github.io/open-data/msc-data/nwp_hrdps/readme_hrdps-datamart_en/
- ECCC Climate API & GHCNh: https://api.weather.gc.ca/collections/climate-hourly · https://registry.opendata.aws/noaa-ghcn/ · https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly
- NRCan MRDEM 30 m & Open Gov Licence: https://datacube.services.geo.ca/stac/api/ · https://open.canada.ca/en/open-government-licence-canada
- NASA Earthdata / JPL / SWPC / NRCan STJ: https://ladsweb.modaps.eosdis.nasa.gov/ · https://nsidc.org/data/mod10c1/versions/7 · https://ssd-api.jpl.nasa.gov/doc/horizons.html · https://services.swpc.noaa.gov/json/ovation_aurora_latest.json · https://www.earthquakescanada.nrcan.gc.ca/fdsnws/
