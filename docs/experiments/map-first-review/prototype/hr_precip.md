# Hourly HRDPS precipitation

The read-only grid function subtracts consecutive surface APCP accumulations from the same December 22, 2026 00 UTC run. Values are millimetres of liquid-water equivalent over the hour ending at the selected valid time. Dry cells remain zero. Missing, negative and decreasing accumulations remain missing.

The retained messages report ecCodes units as unknown. Their GRIB2 discipline 0, category 1, parameter 8, table version 4 and surface accumulation metadata identify total precipitation. The [ECCC field table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv) gives APCP kg/m². [NOAA's GRIB2 parameter table](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_table4-2-0-1.shtml) independently identifies the same parameter and unit. The module keeps the decoder's unknown unit alongside this explicit resolution. It rejects other metadata, units, levels and intervals. References checked December 22, 2026.

All native centres inside 46.56–47.99°N and 54.14–52.03°W are returned. Spherical averages of adjacent centres approximate native cell corners. Parent receipt times and earliest expiry remain attached to the hourly result. Every read rechecks the source cache's integrity and expiry before reusing decoded arrays. No runtime fetch path exists.

Run with Python including NumPy and ecCodes, with `PYTHONPATH=poc/map/server:docs/experiments/map-first-review/prototype` from the repository root. Execute `python -B -m unittest test_hr_precip` for synthetic counterexamples. `hr_precip.grid('precipitation', hour)` supports the four baseline hours 0–3. `grid_at` takes a timezone-aware UTC timestamp. Raw inputs remain private in the campaign cache.

The authorized capture retrieved leads 023 and 025–027 in four requests totaling 20,317,689 bytes at $0, and reused retained lead 024. Each full-grid message qualified. Real replay compared both town values independently with ecCodes array subtraction at all four hours. Subsequent calls used cache only. `grid_at` accepts leads 001–048 when both qualifying consecutive records exist, while the initial capture supplies only 024–027 hourly differences.

The expanded crop matches the surface module and returns 4,096 cells at each of the four tested hours. The town values remained identical after expansion. Cache reads use SQLite read-only mode. Cache failures and malformed records return unavailable. Four focused tests cover arithmetic, masks, time bounds, corrupted GRIB and unavailable storage.
