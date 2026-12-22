# M3.2 combined retained-cloud proof (#356)

Evidence date: 2026-12-22. Tested integrated base:
`0d2058eafe98b7ce30cd79a439df4341f89c47ac`.
The genuine #373 browser suite passed both viewport cases (320 and 1280 pixels)
in 6.1 seconds. This proves retained forecast transport and rendering agreement,
not forecast accuracy, observing success or calibrated probabilities.

| Child | Integrated evidence |
|---|---|
| #368 | [Strict TCDC decoding and field semantics](../decode/README.md) |
| #369 | [Rotated grid, town mapping and crop](../grid/README.md) |
| #370 | [Permitted capture and independent decoder checks](../capture/README.md) |
| #371 | [Native-cell cloud renderer](../cloud/README.md) |
| #372 | [Provider clock and source identity](../clock/README.md) |
| #373 | [Browser walkthrough](../demo/README.md) |
| #374 | [Separate fog and general visibility eligibility](../visibility/README.md) |

## Combined trace

[trace.json](trace.json) is the actual browser comparison output from this rerun,
keyed by viewport width. Each width contains eight town/time comparisons plus
four northern crop-edge comparisons. It retains public town/native indices and
forecast values only. API point and area cells agree exactly; town indices and
values also agree with the same-capture independent decoder references in the
retained manifest. Visible text agrees to three decimal percentage points.

The package is `73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5`.
Run initialization is 2026-12-22T00:00:00Z; immutable complete receipt is
2026-12-22T10:14:37.210127Z. Provider issue/release remain unknown rather than
being inferred from initialization. Four consecutive native hourly validities
are joined on UTC and displayed in America/St_Johns.

| Valid UTC, 2026-12-23 | Local, 2026-12-22 | St. John's % | Whitbourne % |
|---|---|---:|---:|
| 00:00 | 20:30 | 67.725 | 95.500 |
| 01:00 | 21:30 | 98.975 | 82.775 |
| 02:00 | 22:30 | 83.400 | 78.275 |
| 03:00 | 23:30 | 90.725 | 87.700 |

At each width the suite enters Forecast, seeks through all four times using
keyboard arrows, compares town and crop-edge native cells, and checks actual
canvas pixels at zoom 9 and 11 against the transfer function. It removes one
frame from its owned temporary copy: Home produces unavailable without stale
percentages. Restoring the file and seeking restores readings. A held area
response released after returning to M2 cannot recreate provider pixels.
Reentering Forecast restores retained readings. Renderer failure preserves
numeric text; ordinary pointer activation of Retry map recovers. Home returns
to index zero and the final M2 timeline DOM matches its original state.
All of these steps ran offline, with external browser origins blocked; the
assertion of zero attempted external browser requests passed.

Compared with the [M2 baseline](../../m2-walkthrough/README.md), the retained
provider run adds four real dated native-cloud frames. M2 retains its 19-frame
simulation and initial 80%/20% readings after exit. Those simulated readings
are a regression baseline, not observed weather or an accuracy comparison.
The older #22 sample and listing are not substituted for the captured run.

## Reproduce

From the repository root, with the approved retained store already available
at `~/.advancedWeather/m3` and locked dependencies in local caches:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m3/demo/playwright.config.ts
python3 -B docs/experiments/m3/visibility/check.py
git diff --check
```

The suite builds production assets and verifies all 19 M2 scene frames, but
browser interaction uses the DEV view on loopback 49373 to access the renderer
failure hook; API/production startup uses 8037. Both ports must be free. This
is not a production-only browser test. The setup copies the original store to
an owned system temporary directory and cleans up its servers and copy.
Only that copy is mutated. Comparison JSON is in the suite's temporary results
directory under each viewport case; compare those files with trace.json.
A fresh checkout without the retained package cannot reproduce the real-data
checks and must not initiate another capture. Dependency setup was offline.
The production build passed with its existing large-chunk advisory.

## Limits and decisions

No settled decision changed. General visibility remains unqualified; VISLFG
and VISIFG remain quarantined for unresolved level, cap and diagnostic semantics.
TCDC is total cloud, never a fog flag, low-cloud measurement or success probability.
The visibility policy tests separately preserve these exclusions.

There is only one retained run: source switching means provider versus M2,
not comparison of two real runs. This run repeats no live basemap alignment,
screen-reader evaluation, field observation, forecast skill, calibration or
held-out evaluation. Browser interception is not an OS firewall. No provider
acquisition, external requests, new provider bytes, deployment or cloud spend
occurred in this rerun; cost $0 using existing local resources. Raw payloads
remain outside Git. Original acquisition accounting and retention are documented
in #370 and are not repeated or extended here. This proof does not authorize
epic closure or subsequent work.
