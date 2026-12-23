# WeatherNext 3 humidity and temperature

Issue #650 adds a local-only module with `grid(field, hour)` and `grid_at(field, valid)`. Humidity is derived from paired 2 m temperature and dew point for each of the 64 members before averaging. Temperature remains an ensemble mean in Kelvin. UTC lookup preserves the three retained native hours, with a gap at hour zero. Both fields include all 546 native 0.1-degree cells, cell boundaries, town indices and parent receipt metadata.

The [NCAR CEOP equations](https://archive.eol.ucar.edu/projects/ceop/dm/documents/refdata_report/eqns.html), checked December 22, 2026, document the Bolton exponential saturation vapour pressure equation. This implementation uses RH = 100 exp(17.67 Td/(243.5+Td) − 17.67 T/(243.5+T)) with Celsius arguments, over liquid water even below freezing. The selected operating domain is −35 through 35 °C for both inputs. Values outside this domain, missing members and dew points above temperature mask the cell. Supersaturation is therefore unavailable under this display convention and is never silently clipped. These are derived relative humidities, with no probability or calibration claim.

The module reads the retained projection and requires every parent digest to remain available through the integrity/expiry-checking cache reader. Member identities, native cell coordinates and paired array dimensions are checked. The capture label uses the latest required parent receipt. Runtime performs no acquisition or writes.

Run with the existing Python environment that provides the repository dependencies, from repository root.

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s docs/experiments/map-first-review/prototype -p test_wn_humidity.py -v
```

Four fixture tests cover saturation, warm conversion, invalid inputs, nonlinear averaging, masked members, stale projections and missing stores. Independent local verification checked all 1,638 humidity cells across three real hours. Qualified cells match a separate vapour-pressure ratio calculation within 1e-10 percentage points. Cells with missing or out-of-domain members remain masked. Native cell counts were 546 at every hour. Original town indices are 252 and 295. All local records and numeric captures remain private. No provider reads or ledger changes occurred. UI rendering is handed to #651 and timeline extension to #654.
