# Station archive evidence, 22 December 2026

Refs #465. Real ECCC archive display plus synthetic METAR parser checks. No measured
forecast skill or observing-trip labels. Aviation, GHCNh, IGRA and marine inputs remain
blocked. This issue is incomplete for those products.

Root acquired one anonymous ECCC hourly CSV through `m4.cache.manual_acquire`:
`https://dd.weather.gc.ca/today/climate/observations/hourly/csv/NL/climate_hourly_NL_8403505_2026_P1H.csv`.
The worker performed no live data requests. Complete receipt was
2026-12-22T15:05:56.394408+00:00. Payload: 1,580,573 bytes, 8,520 native rows, private
shared cache only, seven-day raw retention. Cost $0; one GET, no recurring refresh.
Rights reviewed by root: ECCC Data Services End-use Licence 2.1.1, free local storage;
attribution: Data Source: Environment and Climate Change Canada.

[Official hourly-file documentation](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/climate_obs/readme_climateobs-datamart_en.md)
provides the archive naming contract. The native column explicitly says LST (local
standard time); Newfoundland standard time is fixed UTC-03:30, not seasonal civil
DST. Display uses America/St_Johns. Initialization and release remain unknown; the
cache year partition is not a forecast run. Sensor height remains unknown.

Independent inspection with Python csv.DictReader of the cached Latin-1 bytes found
last row `2026-12-21 23:30` LST, climate ID 8403505, latitude 47.62, longitude -52.75,
temperature -2.5 °C and visibility 24.1 km. The adapter independently returns
2026-12-22T03:00:00Z and the same values. Native visibility, temperature and record
flags are blank; this is not independent instrument QC. Missing values remain null.
These are station proxies, never outcomes at either illustrative anchor.

The read-only SQLite route verifies shared cache rights, expiry and metadata/content
integrity before parsing. It never constructs the writable cache class, fetches,
refreshes or mutates the campaign. At the reference cutoff 2026-12-23T01:00:00Z
(December 22 21:30 NST), the latest row is 22 hours old and stale. A cutoff before
receipt yields late. All rows remain validation-only regardless of age. UI shows
both anchor distances and a labelled geographic station inset, native flags, values,
UTC/local validity, receipt and explicit missing-product states. The separate #459
scalar-cell API is not populated with archive counts or station observations.

## Reproduce offline

```
PYTHONPATH=poc/map/server python3 -B -m unittest m4.observations.test_observations -v
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m m4.observations.check_retained
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49565
node poc/map/e2e/m4/observations/check.mjs
```

Python 3.14.3, locked FastAPI 0.115.12; locked TypeScript/Vite/Playwright from existing
package lock. Production build passes with existing large-bundle warning. Native
cache-only assertions check 8,520 rows, both native values, UTC conversion and late
receipt. Browser check covers narrow/wide station inset and zero external requests.
The METAR subset preserves censored visibility, excludes remarks from visibility,
and marks synthetic inputs synthetic, never available. Synthetic tests cover zero,
missing, censored, malformed, late, stale and coordinate cases. No real METAR capture
is claimed; TGFTP Canadian third-party rights remain unresolved.

[Prior audit](../../17-visibility-audit/README.md) totals remain unchanged: CYYT 719,
CYQX 718 conservative-QC visibility hours for November; baseline difference zero.
Those retained counts lack complete receipt and cannot establish historical availability.
The new archive supplies native station evidence, not retrospective possession at past
departures. Raw payloads, private logs and credentials remain outside Git.

Handoff #23/#35: independent instrument QC, sensor history/heights, marine and upper-air
coverage, real aviation reports, shared-validity forecast comparison and field observing
labels remain missing. Do not close this issue on the archive display alone.

Browser result: PASS at 320 and 1280 px; zero external requests. Four offline
parser tests pass. The M4 launcher requires the documented PYTHONPATH until the
shared #459 alias fix is integrated. Raw cache is only opened with mode=ro.

## Provider display update

The station view now pages through all 8,520 retained hourly rows, 24 at a time.
The temperature plot orders the oldest hour on the left. Missing temperatures
have no point. Expand the hourly list for exact UTC values, visibility and native
quality flags. The station marker and receipt metadata remain available.
A reference time before the archive receipt hides the history.

The API opens the existing cache read-only and validates the offset. Each page
retains the original receipt and historical-only role. This archive never supplies
a departure forecast. No new provider calls or cost were incurred.

Build, four parser tests, retained pagination checks and browser checks pass.
Browser checks cover 320 and 1280 pixels, keyboard paging, late receipt, layout and
zero external requests. Use BASE_URL for the browser check when choosing another
local port. Earliest retained hour is 2026-01-01T04:00:00Z.
Last page and out-of-range offsets are covered by check_retained.py.

The earlier field-study handoff is historical. Current handoff to #23, #474 and
#475 concerns provider record fidelity and display. Aviation, marine and upper-air
captures remain missing, so #465 stays open.

Review correction adds America/St_Johns timestamps alongside UTC in every history
row and distinguishes historical visibility labels from the station summary.
Changing the reference time or provider clock resets paging. A delayed old page
cannot overwrite the latest cutoff result. Both the observations browser suite
and the existing source-39 suite pass at 320/1280 with zero external requests.
No Python bytecode or __pycache__ paths are tracked.
