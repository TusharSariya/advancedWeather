# Native HRDPS surface display

Issue #648 exposes `grid(field, hour)` for the original four replay hours and `grid_at(field, valid)` for retained native hours in the December 22, 2026 00 UTC run. Fields are wind, humidity and temperature. Units are m/s, percent and Kelvin. Only local qualified records are read. Every call checks source integrity, expiry and rights before a bounded decode cache can be reused.

The Avalon crop contains 4,096 native centres per field and hour. Polygon corners average four adjacent native centres, a local approximation to rotated-grid cell edges. The retained public town indices are 2552475 and 2494042. The crop is 46.56–47.99 north and 54.14–52.03 west.

The [ECCC field table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv) identifies WDIR as degrees true from which wind blows. Eastward and northward components use negative sine and cosine times speed. Calm gives zero components. Missing direction preserves speed while leaving components unavailable. The decoder verifies native geometry, timestamps, height, parameter, units and instantaneous intervals before pairing.

The approved December 22 capture added three WDIR objects for leads 024–026, 6,329,810 bytes total, at zero cost. Raw data and capture logs remain private. Native temperature, relative humidity and speed were reused. Offline decoding verified nine field/hour combinations and both town indices. Lead 027 remains missing for these fields. Other same-run native hours can be supplied by separately approved cache acquisition.

Run `PYTHONPATH=poc/map/server:docs/experiments/map-first-review/prototype python -B -m unittest discover -s docs/experiments/map-first-review/prototype -p test_hr_surface.py` with NumPy and ecCodes installed. Tests cover direction conventions, calm, missing and invalid direction, missing cache and invalid timestamps. Real replay can call `grid` for each field at hours 0–2 and compare the native indices against ecCodes nearest-point lookup. Source qualification failures return an explicit unavailable reason. Rendering verification belongs to the consuming display ticket.
