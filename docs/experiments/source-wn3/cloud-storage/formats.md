# Native WeatherNext array and table formats

Documentation audit 2026-12-21; this is not an HTTP JSON schema. [GCS layout and recipes](https://developers.google.com/weathernext/guides/gcs) distinguish these four stores:

| Bucket | Prefix | Native structure |
|---|---|---|
| weathernext_3_0_0_ensembles | zarr/predictions.zarr | canonical Zarr v3 DataTree, groups res_0p1, res_0p05, res_0p25 |
| weathernext_3_0_0_statistics | zarr/predictions.zarr | canonical summary DataTree, surface groups only |
| weathernext3_spatial | weathernext_3_0_0/zarr/2026_to_present/20260826_00hr_01_preds/predictions.zarr | documented per-init example, not verified available |
| weathernext3_statistics_spatial | weathernext_3_0_0_statistics/zarr/2026_to_present/20260826_00hr_01_preds/predictions.zarr | documented per-init summary example |

Canonical metadata resides in zarr.json, including consolidated metadata; binary objects contain indexed compressed chunks inside shards. A byte range retrieves encoded bytes, not a cell. Let Zarr resolve codecs, chunk indices, offsets and fill values. Opening metadata can itself perform paid reads. Geographic subsetting is client-side array selection after metadata discovery, never a GCS query parameter. Full-store transfer must include metadata and every needed object; a recursive listing under an exact prefix followed by generation-pinned downloads is the workflow. Record object names/generations and check consistency because a live store can mutate during the copy. Do not issue unbounded recursive transfers.

Canonical surface axes are init_time, sample, lead_time, lat and lon (statistics omit sample). Ensemble outer shards: 1 init ×64 samples ×24 hours ×405 lat ×360 lon; inner chunks: 1×64×3×45×45. Statistics use 48-hour blocks with no member axis. These are documented layouts, not measured compression ratios. Selecting sample 7 still reads a chunk containing 64 samples. For the two nearby sites and three leads, tile boundaries and lead alignment determine whether one or multiple chunks are needed. Both coordinates may share a tile. Native dtype, codec and compressed sizes must be read from the actual metadata before bounding bytes.

Canonical lat ascends -90 to 90, lon uses 0–360; requested longitude -52.71 becomes 307.29, -53.55 becomes 306.45. Preserve selected cell coordinates. UTC init_time plus decoded timedelta lead_time gives valid time. `is_processed` and `max_lead_hours` gate readiness; all preallocated slots are not usable forecasts. `decode_timedelta=True` turns hours into timedelta64. Future empty cells can be NaN, and unprocessed horizon NaT. Never average away missing members to claim completeness.

Spatial ensemble grids use lat_0p1/lon_0p1 (and resolution-specific variants). They combine lead_time and lead_subtime: stack those axes and calculate valid time from init + both offsets, then select desired valid instants. Do not apply canonical selectors blindly. Spatial statistics already flatten hourly leads. Historical spatial 2024/6hr_inits.zarr and 2024/interim_inits.zarr (also 2025) differ from canonical historical interim coverage.

The [variable catalogue](https://developers.google.com/weathernext/guides/models) names total_cloud_cover, low_cloud_cover, medium_cloud_cover and high_cloud_cover as fractions 0–1. temperature_2m/dewpoint_temperature_2m are kelvin; winds m/s; precipitation *_1hr is meters over one hour, radiation J/m². Station-head temperature/dew point uses 0.05 degrees. Pressure fields use res_0p25, with level dimension for six 3D variables and only synoptic populated runs; 3D leads are six-hourly despite hourly padding.

Synthetic decoded result for canonical member selection is an xarray Dataset with `site:2, lead_time:3`, scalar `init_time`, scalar `sample:7`, selected lat/lon along site, total_cloud_cover values all 0.25 and source attrs retained. This is not a binary payload example or an observed array. A summary dataset has total_cloud_cover_mean and no sample coordinate; equality of numeric values cannot restore membership.

BQ native nesting: init_time TIMESTAMP, geography GEOGRAPHY, geography_polygon GEOGRAPHY and forecast repeated RECORD; forecast.time TIMESTAMP, forecast.hours INTEGER and scalar statistic fields. EE uses one image per hourly lead with start_time/end_time strings, forecast_hour integer, system:time_start milliseconds and ingestion_time_utc double. Preserve the double's original representation until epoch units are independently confirmed. Mean/p10/p25/p50/p75/p90 are summaries of the same source ensemble, not six independent members. Their availability does not imply joint trajectories.
