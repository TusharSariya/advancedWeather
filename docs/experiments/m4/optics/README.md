# Optical source qualification

Refs #467. Audit: 2026-12-22. Local-only implementation; no provider payload acquired.

The Optical conditions panel switches among three documented source candidates. All remain blocked; no simulated values are displayed as real observations. Vertical support and units are shown separately from field meaning. Selection performs zero network requests and stores no data. Initialization, actual release, complete receipt and validity remain unknown rather than invented.

## Documentation findings

The [official June 2025 announcement](https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/dd_info%40comm.collab.science.gc.ca/2025/6/) describes operational RDPS seeing and transparency indices on a 10 km rotated latitude/longitude grid, hourly through 84 hours. Example filename: `20250612T12Z_MSC_RDPS_SeeingIndex_EAtm_RLatLon0.09_PT029H.grib2`. It schedules retirement of the legacy alpha 35 km product. This supersedes reliance on that legacy candidate, but does not establish a current exact object or its receipt time.

The [current FireWork documentation](https://eccc-msc.github.io/open-data/en/msc-data/nwp_raqdps-fw/readme_raqdps-fw/) marks the dataset retired. Do not infer availability from older download instructions. CAMS remains an authenticated, licence-dependent candidate from the existing inventory, with no new acquisition qualification here.

No current exact object and complete rights/retention/service-limit review was established. Consequently no guarded capture request was submitted. No source adopted and historical inventory audit dates unchanged. Operational astronomy merits a separately qualified exact-file request through #458; workers must not discover or download payloads themselves.

## Offline verification

Run from the repository root:

```sh
node poc/map/e2e/m4/optics/check.mjs
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
git diff --check
```

Ten synthetic assertions cover the valid case, missing input, unknown level, stale initialization, malformed value, late receipt, wrong unit, unknown quality and mismatched validity, plus catalogue cardinality. Freshness uses an explicitly provisional 24-hour initialization-age ceiling, not an asserted provider SLA. The pure validator is preparatory and is not used to certify any provider sample. The UI never calls a provider or local acquisition endpoint. Cache reuse is not applicable because no optical sample exists.

Baseline difference: M3 total cloud does not supply turbulence, aerosol column optical depth or surface PM2.5. Neither public illustrative anchor has a qualified optical sample or shared validity hour. No site ranking or telescope sharpness inferred. UTC validation is exact; local display awaits actual validity metadata.

Cost $0; provider payload requests/bytes 0; no retention, credentials or private coordinates. Public documentation was read through web search only. No field observations, calibration evidence, provider-readout match or real missing/stale feed exercise exists. Acceptance requiring a retained sample remains open. Browser integration and actual visual interaction still require orchestration verification; TypeScript production build is checked locally.
