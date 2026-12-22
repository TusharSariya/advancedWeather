# Degraded retained inputs (#395)

Evidence date: 2026-12-22. Production build at base `812f9ec` uses the real
retained HRDPS package through the loopback API. All alterations below are
synthetic fault injections; they establish UI recovery, not measured forecast
skill or actual provider incidents. Original retained files are read-only.

## Rerun

Follow the [cache-only setup](../demo/README.md#reproduce-offline), then:

```sh
python3 -B poc/map/run.py --port 49395
# Separate terminal, repository root:
node poc/map/e2e/m3/faults/check.mjs
```

Stop the owned server with Ctrl-C afterward. Requires the permitted retained
store outside Git, cached dependencies and installed Chrome. A clean checkout
without that store cannot reproduce real-package checks; no downloader or
fallback acquisition is provided. Node 26.5.0, Python 3.14.3, TypeScript 7.1.2,
Vite 8.4.5 and Playwright 1.66.1 were used.

## Procedure and results

Both 320×900 and 1280×900 start on Forecast, enter Compare sites, then open
Compare trip options using keyboard Enter. Interception starts only after real
site selection appears. Every fault starts with a successful explicit local
read and recovers using keyboard Enter on Re-read local trip evidence, keeping
the same source, forecast hour, cutoff and immutable receipt. Three options
remain abstentions even in the baseline. Each failed read clears all old options,
announces its actionable explanation in an aria-live polite region, and leaves
both independent site cards unchanged and the provider overlay canvas present.

| Input mutation | Expected and observed explanation | Recovery |
| --- | --- | --- |
| Only 01:00Z request redirected to absent 04:00Z frame; real API HTTP 404 | Frame unavailable; restore retained package | Original requests restored |
| Decrement actual response generation | Stale evidence; check package date | Original generation |
| Replace original digest | Checksum changed; restore verified package | Original digest |
| Replace revision | Competing revisions; resolve selection | Original revision |
| Replace source | Stale evidence | Original source, no fallback |
| Controlled DUPLICATE_MEMBER error | Duplicate member; repair records | Original response |
| Controlled RIGHTS_DENIED error | Rights denied; review permission | Original response |
| Controlled TRANSFER_DENIED error | Transfer budget exhausted; review allowance | Original response |
| Unknown error containing fake private path | Safe frame-unavailable explanation; no path disclosure | Original response |
| Hold four genuine successful reads, invalidate with rights error, then release all four | Reading status clears old options; late success cannot replace newer denial | Explicit original read |
| Mask cells as null, fail read, clear fault while retaining null mask | Cloud unknown before and after recovery; never 0% | Remove mask explicitly |

Each ordinary case consumes exactly 12 trip area requests: baseline four,
fault four, recovery four. The complete suite uses 144 area requests per width.
It asserts no retry or wrong-source fallback after 350 ms settling, zero external
browser attempts, unchanged independent site text, three restored option cards,
no private marker in body text, and no horizontal overflow. All four held
responses must arrive and finish fulfilling within bounded waits. No positive
recommendation is possible; old rendered evidence is absent during invalidation.

## Limits, cost and retention

The missing-frame check is a genuine server error for an absent validity, not a
physical deletion of retained files. Revision and hash faults alter parsed real
responses, without corrupting storage. Duplicate-member, rights and budget
errors use the documented #394 controlled API shape because this deterministic
endpoint has no actual ensemble membership or transfer-budget operation. Null
masking is synthetic. The map assertion checks canvas presence and independent
site evidence, not pixel equivalence. Keyboard activation and live-region markup
are tested; human screen-reader evaluation remains unverified. Delayed retries
beyond the 350 ms observation interval, new provider runs, actual network loss,
field observations and operational permission enforcement remain unverified.

All HTTP is loopback, including interception's reads of real API responses.
External provider requests/bytes: zero. Spend: $0. No new raw retention or
committed payloads. The runner reports compact JSON totals of parsed response
bytes before mutation (not compressed wire bytes), not raw bodies. The server
and browser processes are local and disposable. Handoff: #362 M3.8.5 should
combine this result with options and delivery evidence; this report grants no
closure, deployment or merge approval.

Final production rerun: **both widths passed**, 144 trip area requests and
33,222,780 parsed-response bytes per width, zero external attempts. These totals
exclude initial page assets and independent selected-frame reads before the
trip interceptor is installed. The browser guard covers those initial requests
as well. `git diff --check` passed. No build output or raw forecast is committed.

## Byte-counter correction

The earlier 32,988,539-byte total was an instrumentation undercount, not a
provider transfer measurement. A compound assignment spanning an awaited
missing-response body could overwrite concurrent increments. The runner now
awaits that body separately before adding its length synchronously. It counts
every completed interception, waits for all four handlers even when the UI
rejects on the first error (including masked-null recovery), and asserts 144
completed reads and identical fresh byte totals across widths. The corrected
production run on base `fa8c95e` passed both widths at 33,222,780 bytes each.
No provider data, application behavior or original retained files changed.
