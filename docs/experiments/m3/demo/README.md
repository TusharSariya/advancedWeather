# Retained HRDPS browser walkthrough (#373)

Evidence date: 2026-12-22. This test uses the permitted retained HRDPS capture,
not synthetic cloud values or observations. It establishes rendering and transport
agreement, not forecast accuracy or calibrated observing success.

## Reproduce offline

Prerequisites: Node 26.5.0, npm 11.17.0, Python 3.14.3, uv, installed Chrome,
and the locked dependencies already in local caches. The approved retained store
must exist at `~/.advancedWeather/m3`. A fresh checkout alone does not contain
provider payloads. No acquisition is performed if that input is absent.

From the repository root:

```sh
npm ci --offline --no-audit --no-fund --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m3/demo/playwright.config.ts
```

The suite builds production assets, generates/verifies the 19-frame M2 scene,
serves the real API on loopback 8037 and the DEV view on 49373. Both ports must
be free. DEV is needed for the renderer failure hook. It opens `?offline=1`
and blocks every browser origin except its local DEV origin. The test's explicit
point requests use that same origin. This is browser interception, not an OS
firewall. Dependency setup was also offline. MapLibre uses a source-free offline
style, so unavailable background tiles cannot block cloud inspection. No tiles
are downloaded or cached.

The test copies the retained store to a private system temporary directory,
shares that one copy with its worker and removes it in the setup-owned teardown closure. A killed
process may leave a `m3-demo-owned-*` temporary directory that requires manual
removal. Browser result JSON stays in a separate temporary results directory.
The original store is never mutated. Raw provider payloads are not in Git.

## Checks and evidence

The API, native cell and visible town text are compared for St. John's
(47.56, -52.71) and Whitbourne (47.42, -53.55), at all four native times,
at 320 and 1280 pixel viewport widths. Town values and indices are also compared exactly with the same-capture independent decoder references retained in the package manifest (see [capture evidence](../capture/README.md)). Text precision is three decimal percentage
points; point and area values must agree exactly. Each frame also checks the
northernmost returned native cell against a point read. Canvas samples use actual
MapLibre projection of each native cell centre at zoom 9 and 11, independent of
the overlay's polygon traversal. RGB channels must match the documented transfer
function within two integer levels (alpha 153). The legend endpoints are checked.
These are pixel checks of native values, not a screenshot-based colour estimate.

Native keyboard arrows advance indices 0 through 3; Home returns to 0.
The original M2 timeline DOM is compared after exit, its max remains 18 and
initial 80%/20% simulated town readings remain distinct from provider values.
One decoded file is removed from the temporary store: the next request must
show unavailable, with no stale percentage. Restoring it restores real readings.
A real area response is held while switching to M2; releasing it must not
recreate provider pixels. Returning to Forecast restores the retained source.
There is one retained real package: this tests provider-to-M2 source switching,
not switching between two independently captured real provider runs.

Renderer failure must preserve numeric text and ordinary pointer activation of
Retry map must restore the overlay. The first desktop run exposed Retry map
being covered by Zoom out; this was reported to #371 without changing its code.
The corrected prerequisite is included in the final passing run below.

The [M2 geography evidence](../../newfoundland-map/README.md) records the prior
2026-12-21 live island-fit/Avalon alignment check and its limits. This offline
run does not repeat live basemap alignment. The [M2 walkthrough](../../m2-walkthrough/README.md)
separates its synthetic values from live geography and earlier renderer tests.

Run UTC is 2026-12-22T00:00:00Z; complete receipt is
2026-12-22T10:14:37.210127Z. Native validity is 2026-12-23 00:00, 01:00,
02:00 and 03:00Z (20:30 through 23:30 on December 22 in America/St_Johns).
Issue/release, run, receipt and validity remain separate in the comparison JSON.

External requests and transferred provider bytes: zero. Cost: $0. No deployment,
provider refetch or new long-term retention. Local HTTP response sizes depend on
the crop and are not provider acquisition bytes. Calibration, real observing
outcomes, screen-reader evaluation and new live geographic validation remain
unverified. Handoff to M3.8.1: use the same recorded run and complete receipt
cutoff. Handoff to M3.8.4: this replay adds no acquisition spend; original capture
cost and latency remain separate evidence.

[Retained comparison values](comparisons.json) contain only public town/native
indices and cloud values, including the northern crop-edge check. The eight town
readings at declared precision are:

| Valid UTC (2026-12-23) | St. John's % | Whitbourne % |
|---|---:|---:|
| 00:00 | 67.725 | 95.500 |
| 01:00 | 98.975 | 82.775 |
| 02:00 | 83.400 | 78.275 |
| 03:00 | 90.725 | 87.700 |

Final run on base `bfa80c7` passed both viewport cases (2/2) in 4.6 seconds including local startup, with the #371 pointer correction. All eight town comparisons and four crop-edge comparisons passed at each width, including zoom 9/11 pixels, independent decoder references, file-loss recovery, source switching, keyboard navigation and renderer recovery. No external browser requests were attempted. The production build passed with its existing large-chunk advisory. Relative report links and `git diff --check` passed.

## Response timing correction

A later #393 retest exposed a race in this test's response collection: the UI
correctly displayed the 21:30 frame while the asynchronously parsed response
array still ended with the 20:30 frame. Selecting the last array entry therefore
compared 67.725 against the correctly displayed 98.975. This was a test
synchronization defect; the comparison values above are unchanged.

The walkthrough now registers `waitForResponse` before opening Forecast and
before every keyboard advance, matching the exact expected `validUtc` query.
It awaits that response's JSON, verifies its validity, and waits for the slider's
explicit UTC label and both expected town readings before comparing cells and
pixels. All original recovery, source-switching and M2 restoration checks remain.

On base `114e35d`, both widths passed three repetitions each: **6/6 passed in
10.4 seconds**, including local startup. Reproduce with:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m3/demo/playwright.config.ts --repeat-each=3
```

The same offline and disposable-store safeguards apply. No external requests,
provider refetch, spending or original-store mutations were introduced.
