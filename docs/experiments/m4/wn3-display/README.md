# WeatherNext member display

Issue #461 uses the private retained native projection from #633. The local operator runs `PYTHONPATH=poc/map/server python -B -m m4.wn3-display` with NumPy and numcodecs installed. This reads the existing cache and retains a derived JSON projection with original receipt, source digests and earliest input expiry. It performs no provider requests. The application uses the standard library for projection reads.

Select WeatherNext 3 · members in the explorer and choose a shared forecast hour from December 23 01–03 UTC. Choose members 0–63 or locally calculated mean, percentiles and p90–p10 spread. Native cloud fractions become percentages, temperatures become Celsius and wind components retain m/s. Missing member values mask the cell. Source details retain receipt and expiry. Provider release remains unknown.

Verification includes the web build and eight repository tests. The browser check covers both viewport widths, native cell selection, keyboard controls, fields, a statistic, unavailable responses and zero external traffic. Real browser execution passed at 320 and 1280 pixels using the retained projection. The summary-only hour returned unavailable and all three native hours returned available. Parent cache removal, corruption and expiry withhold the derived display. Wind member and mean maps include arrows oriented from the retained eastward and northward components. Arrow lengths are normalized for visibility. Percentile and spread maps show the selected scalar component. The source catalogue alias opens the same member controls. No provider values or restricted records are included in this report.


## Reproduction and evidence

Run the following from the checkout, using a Python environment containing NumPy and numcodecs for the first command. The application reads SQLite through the existing read-only Reader.

```sh
PYTHONPATH=poc/map/server python -B -m m4.wn3-display.check
npm run build --prefix poc/map/web
python3 -B -m unittest discover -s tests -q
BASE_URL=http://127.0.0.1:49461 node poc/map/e2e/m4/wn3-display/check.mjs
```

The browser command expects this checkout's app running on that port with the retained scene directory. The offline comparison passed 3,072 native values across 64 members, both sites, three hours and eight fields. It reads the native arrays and projection once for the exhaustive comparison, then checks three real rendered API responses. In-memory mutations reject a missing member and mask a single missing cell without modifying the cache. Noncanonical member identifiers are rejected. The phone and desktop browser checks exercise all three hours and preserve member 63 when opening the catalogue alias. Map redraw retries on idle after transient style loading. Cleanup removes its listener and stale markers.

This issue adds zero provider requests, response bytes or cost. The upstream #633 native capture records 32 attempts and 8,287,432 response bytes, with USD 0.32 conservatively accounted pending the actual bill. The retained data covers three hours only. The fourth summary hour cannot supply member paths. The capture's private noncommercial rights and earliest expiry apply to this derived projection. Response metadata includes complete readiness, the verified sentinel's creation time when supplied, a digest revision and unknown provider release.
