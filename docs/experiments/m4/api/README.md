# Local evidence API (#459)

2026-12-22. Local only; no acquisition, campaign writes, deployment or provider requests. Existing M3 retained packages remain the real-weather source. Historical forecasts are not observed skill.

The discovered `m4_api` router exposes layers, coverage, area, point, series, budget and preflight. Area/point/series require exact packageId, run, revision, cutoffUtc and generation; point/series additionally require stjohns or whitbourne. Area/point require validUtc. Responses preserve provenance, selection and null cells. A different revision cannot silently replace the selected package. Foreign origins and non-loopback clients/hosts are rejected. Errors contain no paths.

`/cache/area` accepts all #458 Key fields and cutoffUtc. Its SQLite connection is mode=ro and never initializes a missing database. Public payloads require rights.display_schema=m4-weather-v1 plus existing free/store permissions. Payload contract: units (%, K, m/s, m, Pa), cells (index, lat, lon, value), optional sites (stjohns, whitbourne indices). Only wn3, hrdps, rdps-astro, aviation and eccc-hourly are permitted. Unknown payload properties never leave the API. Raw GRIB and observational logs cannot satisfy this contract.

Operator preflight: `PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -m m4.api --package ID`. This inspects a cached package and reports cached frames; acquisition is always disabled. Missing packages fail closed rather than inventing a purchasable subset. No campaign balance is inferred from the zero request accounting.

Verification: offline locked dependencies, Python 3.14.3 and Node 26.5.0. `PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -m unittest m4.api.test_api -v` passed two tests covering revision/cutoff, expiry, byte-identical read-only SQLite, redaction, foreign origin, traversal and rejected POST. `npm run build --prefix poc/map/web` passed with existing bundle-size warning. Browser check: run `python3 -B poc/map/run.py --port 49559`, then `node poc/map/web/src/extensions/m4-api/check.mjs`.

Real retained HRDPS package was read at four native validity hours December 23 00–03 UTC, with both town indices present. No values or raw packages are committed. Receipt and initialization remain distinct. Cost $0, zero external bytes; retention unchanged. Registry rights and timing are historical assessments, not fresh verification.

Limits: preflight does not admit acquisitions; campaign balance remains unknown. M4 display objects require explicit producer adaptation; WN3 is blocked by Requester Pays and observations by missing native evidence. Cache endpoint currently exposes area only; town series use retained M3 packages. Catalogue panel displays evidence and package timing, not a new weather map. No current freshness, calibration, field observation or full concurrent HTTP fault suite is claimed.
