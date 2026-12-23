# Dated sky positions and transit timing

[#708](https://github.com/TusharSariya/advancedWeather/issues/708), part of #692.
Checked December 23, 2026 UTC. In the Avalon map, open **More → Sky
positions**. The inspector uses its own date, target, observer, cutoff and
optional setup time. Closing it returns keyboard focus to **More**. The map
and forecast selection stay mounted.

## Adapter contract

**EventSpec v1** binds a target to an observer's geodetic latitude and
east-positive longitude in degrees, height in metres and explicit height
datum, with an inclusive UTC interval, a decision cutoff and optional
setup-complete time. The browser sends only one of two public illustrative
site IDs and opens a UTC day of position support. It shows civil time using
`America/St_Johns`. The supported site heights are assumed 50 m above the
WGS84 ellipsoid. Other adapters can reuse the spec with their own sites.
The Horizons adapter requires equality with the source's exact anchor.

**Provenance** carries source attribution, evidence type, native time scale,
frame, Earth orientation, version and model revisions, content digest,
support type and validity bounds, cadence, uncertainty, phases, masks,
release, complete receipt and storage expiry. Unknown properties stay
null. The direction is topocentric apparent altitude above the mathematical
horizon without refraction, and true azimuth clockwise from north, both in
degrees. Track rows use exact samples. There is no interpolated position,
terrain or local horizon qualification.

**Reference inspection** can display a retained position when its date and
site match. **Eligible replay** also requires complete receipt by cutoff,
a nonfuture receipt, an unexpired record at read time, any known release
by cutoff and setup complete at the selected instant. Receipt proves the
local copy was available by that time. Provider release and first global
availability are unverified. The January bundle includes an acquisition
timestamp. Its historical complete availability for replay is unverified,
so it remains a reference. The December campaign has a validated complete
cache receipt. Its native Earth-orientation identifier is unverified at
this adapter boundary because the existing sample interface omits it.

**TransitTiming** is separate from planet-centre positions. Eligible timing
needs independent contacts for the correct target, site and feature or shadow,
a timing uncertainty and provenance, plus full ingress-to-egress support
inside the usable interval. A feature and its shadow are distinct event
kinds. Neither event has qualified retained timings. Synthetic timings in the
unit test exercise the contract and supply no astronomical event dates.

## Retained evidence and acceptance

[Planet trace](trace.json) contains provider-computed January reference
positions and December results at the public illustrative anchors. The
January inputs come from [#18](../../../18-jupiter-track/README.md) with
provenance conventions from [#514](../../../m4/ui/source-17/README.md).
The [#469 seven-day campaign](../../../m4/sky/README.md) supplied the
December Sun/Moon samples. No raw campaign objects or private site positions
are included in this trace.

| Expected | Observed |
| --- | --- |
| 16 January angle values within 0.05° + 1e-9° | 16 passed, with largest absolute difference 0.048284211° |
| January 10 02:30 UTC displays January 9 at 23:00 local | St. John’s 108.1° true azimuth, Whitbourne 107.3° |
| December 23 01:00 UTC clears Jupiter with eligible Moon available | No December Jupiter row. The retained Moon passes cutoff at both sites. At Whitbourne, the browser shows 131.7° true azimuth and 63.2° airless altitude. |
| Expiry and unsupported transits withhold values | Simulated record rejected at expiry in both modes. Reference positions return no feature or shadow timings. A separate simulated shadow cannot qualify as a feature. |
| Keyboard interaction with external requests blocked on desktop and phone | Chrome passed at 1280×900 and 320×812. The forecast selection stayed unchanged, January rows cleared, December Moon replay rendered, Escape restored focus, and no external requests were attempted. |

The [#387 December approximation](../../../m3/trajectory/README.md) is
separate analytic evidence. This adapter never substitutes it when the
matched provider position is missing. January's Horizons response reported
predicted Earth orientation and future leap-second assumptions. Agreement
with frozen display values measures fidelity to the retained source.
Independent ephemeris accuracy, orientation corrections, field observations,
actual site masks and real feature/shadow timings remain open. These positions
supply no evidence of observing conditions or forecast skill.

## Offline rerun

From repository root, using a locally cached Python environment and installed
Chrome with Playwright Core:

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with httpx \
  python -B -m unittest poc.map.server.avalon.test_event_geometry m4.sky.test_sky m4.sky.test_capture -v
python3 -B docs/experiments/18-jupiter-track/proof.py
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with uvicorn==0.34.2 \
  python -B -m poc.map.server.app --port 49708
# In another terminal, while the original December campaign records are retained
EXPECT_RETAINED_MOON=1 node poc/map/server/avalon/test_sky_view.mjs
git diff --check
```

Set `PLAYWRIGHT_MODULE` to an existing Playwright Core `index.mjs` if it is
installed outside this checkout. After December campaign expiry, run the
browser check without `EXPECT_RETAINED_MOON` to allow the unavailable state.
The focused read-only replay uses simulated Moon and transit records for
deterministic timing and expiry tests. Actual December values in the trace
came from the qualified cache during its retention window. All 16 focused and upstream unit tests passed. The upstream capture
test emitted a SQLite connection ResourceWarning. Additional
acquisitions, external requests, bytes transferred from providers and
incremental cost were all zero.
