# M3.1 combined intake trace (#355)

Evidence date: 2026-12-22. Base: `6e2a66b669ef07e79ab11d1fcfeee32d96018d82`.
This is a local synthetic integration result, not provider coverage or measured
forecast skill. The combined timing test passes; full acceptance remains held
because the map API does not preserve a missing reason.

| Child | Result and scope |
|---|---|
| #363 | [Source record](../schema/README.md): versioned source, units, UTC and missing-reason contract |
| #364 | [Rights checklist](../intake/README.md): dated retained documentation review, no capture |
| #365 | [Budget](../budget/README.md): unknown cost or permission blocks requests |
| #366 | [Packages](../packages/README.md): immutable local package and integrity-checked reopening |
| #367 | [API](../api/README.md): real read-only local package endpoints |

The [cutoff implementation and evidence (#389)](../cutoff/README.md) supplies
the frozen replay decision. The [combined test](test_combined.py) uses these
implementations, temporary SQLite stores, synthetic native-cell JSON, and
`create_app(api_only=True)` through FastAPI's in-process TestClient.
No server, provider capture or network request is required.

| Step | Asserted result |
|---|---|
| A complete receipt 2027-01-09 23:55Z; freeze January 10 midnight UTC | A selected, St. John's cloud 25% |
| Insert B received 00:10Z; audit midnight again | A selected; B explicitly excluded as received after cutoff; B API request returns 404 |
| Freeze 00:15Z | B selected; API cloud 75% |
| Recreate stores and reopen original midnight decision offline | Identical frozen decision; A still returns 25% |
| Whitbourne null cell in both packages | Null remains null, missingCount is 1; missingReason is absent |
| Unknown price or unknown permission | Zero reserved requests, transport calls and transferred bytes |

All comparisons join UTC. Midnight cutoff is January 9 20:30, later cutoff is
20:45 and the 01:00Z valid time is January 9 21:30 in America/St_Johns.
Coordinates are illustrative town anchors, not private observing locations.
API assertions compare source, units, valid time and site mapping against the
same package used by cutoff replay. The two revisions use different synthetic
values to detect accidental replacement, not to demonstrate improved forecasts.

## Reproduce and interpret

With existing server dependencies installed, run from the repository root:

```sh
PYTHONPATH=. poc/map/server/.venv/bin/python -B docs/experiments/m3/phase-1/test_combined.py -v
git diff --check
```

Recorded run used the existing sibling `advancedWeather-M3/poc/map/server/.venv`
Python 3.14.3: 2 tests passed. The executable fixture prints
`A 23:55Z -> midnight A; B 00:10Z excluded; 00:15Z B; restart midnight A; API 25/75/25`.
Existing SQLite resource and FastAPI deprecation warnings appeared; neither
failed the assertions. Dependencies were reused without installation.
The test blocks socket connect during API/reopen checks; this is a test guard,
not an operating-system network sandbox. Cost $0; no external transferred
bytes, refresh schedule or retained provider payloads. Temporary stores are
removed; only synthetic test code and this report remain in Git.

Compared with the [M2 baseline](../../m2-walkthrough/README.md), this adds
persisted actual-receipt selection and reopening across a late revision through
the local package API. It does not rerun M2 browser, performance or forecast
quality measurements. M2's synthetic 80%/20% and trip-minute outcomes remain
separate fixtures, not numerical baselines for these 25%/75% values.

The M2 requirement to preserve reasons is not met end to end: #363 can encode
missingReason, but #367 emits only null/missingCount. The combined test records
this limitation explicitly; it does not supply an invented reason or assert
that the schema validator is wired into the API. Full missing-reason agreement
needs separately authorized implementation work and verification before epic
closure. No settled decisions were changed. Original provider-object hashes in
this fixture are placeholders; package storage verifies its own retained bytes,
not acquisition provenance. Live source coverage, real receipt history,
restricted-data rights at capture time, calibration, held-out evaluation and
field observations remain unverified. No probability of observing success is
claimed, and this report does not authorize capture, deployment or closure.
