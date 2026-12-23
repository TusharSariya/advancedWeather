# Field, radiant and comet geometry

[#711](https://github.com/TusharSariya/advancedWeather/issues/711), part of #692. Checked December 23, 2026 UTC.

The [object adapter](../../../../../poc/map/server/avalon/object_geometry.py) returns one dated direction for the selected observer in the [#708 sky response shape](../planets/README.md). It preserves the canonical ID, original frame and epoch, valid UTC interval, receipt, expiry, model and uncertainty. Replay uses the same cutoff, expiry and setup checks as #708. Missing or unsupported inputs return a reason and an empty points list. [The synthetic trace](simulated-trace.json) covers three object classes at two public illustrative observer anchors. All example dates, orbital elements, rates, magnitudes and uncertainties are invented.

| Input | Geometry and limits |
| --- | --- |
| Catalogue field | Resolve canonical ID, name or alias. Report candidate IDs for ambiguous names. Project a supported fixed equatorial direction and retain the full major and minor diameters in degrees and equatorial position angle east of north. The returned point is the field centre. |
| Shower radiant | Evolve RA and declination linearly per elapsed UTC day, wrapping RA at 360°. Both the selected time and the stated peak uncertainty interval must lie within activity support. The pointing direction describes the radiant. The separate ideal zenithal hourly rate supplies calendar context. |
| Comet | Advance dated heliocentric elements using a two-body ellipse and a synthetic circular Earth orbit. Subtract Earth position, rotate from ecliptic to equatorial axes and apply the observer's WGS84 parallax. The solver handles only synthetic ellipses with semimajor axes of 0.1–100 AU and eccentricities of 0–0.8, within the declared UTC support containing the epoch. It carries the orbit's absolute magnitude parameter separately. |

Projection uses a fixed obliquity, mean sidereal angle with UTC approximating UT1, and treats the J2000 axes as mean of date. It has no precession, nutation, light-time correction, aberration, refraction, terrain or measured position errors. The fixture's ±0.5° is an input label with no physical validation. A field's extent describes its shape, and magnitude and calendar rate do not establish detectability, expected count or trip success.

## Acceptance evidence

| Expected | Observed |
| --- | --- |
| A radiant moves from 20° to 22° at one degree per day | Replayed RA was 20°, 21°, and 22° on January 10–12 at 00:00 UTC. The peak uncertainty retained January 10 18:00 through January 11 06:00 UTC. An instant one second past activity support returned an empty result. |
| Field and comet resolve to the same IDs at both sites | Field IDs matched and the 1.2° × 0.6° extent and 35° position angle survived. Comet IDs matched and the local direction changed during propagation. An analytic circular-orbit control reproduced 45° of comet motion in one Earth revolution. At the January 11 midpoint, the comet azimuth/altitude was 66.39°/17.99° at St. John’s and 65.80°/17.42° at Whitbourne. |
| Shared alias and undated orbit withhold geometry | The shared name returned two candidate IDs and no direction. The orbit with no epoch returned an empty result. Late or missing receipt, expiry and setup time each withheld replay geometry in their corresponding test. |
| Keyboard navigation with external requests blocked | Chrome passed at 1280×900 and 320×812 in the standalone fixture. It opened the dialog, selected both observers and each object class, replaced a direction with the activity gap, and restored focus on Escape. Zero external requests were attempted. |

## Retained inputs and handoff

The upstream [SIMBAD report](../../../m4/ui/source-20/README.md) has no qualified catalogue payload. The [IMO report](../../../m4/ui/source-21/README.md) has no qualified edition extraction. The [MPC report](../../../m4/ui/source-22/README.md) has no qualified native orbit or reference ephemeris. An immutable query of the existing M4 cache metadata found no source keys matching SIMBAD, IMO, meteor, MPC or Horizons. No provider payload was opened. A qualified catalogue edition and its aliases and extent, a dated radiant with verified time and rate conventions, and a complete dated orbit with a validated local reference ephemeris remain open.

M5.5 can consume the identity, points, provenance and explicit coverage gap. The payload carries the field shape, the radiant's peak interval and the comet's magnitude parameter as class context. #776 owns production route and renderer integration. The browser test drives a standalone view of the generated adapter payload. Production rendering for these three classes remains unverified. Provider requests, new bytes, cache writes and incremental spend were all zero.

## Offline rerun

Run from the repository root with the cached Python environment and installed Chrome. Set `PLAYWRIGHT_MODULE` to the local Playwright Core `index.mjs` when the package lives outside the worktree.

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with httpx \
  python -B -m unittest avalon.test_object_geometry avalon.test_event_geometry -v
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 \
  python -B -m avalon.test_object_geometry --trace \
  | diff - docs/experiments/avalon/event-geometry/objects/simulated-trace.json
node poc/map/server/avalon/test_object_geometry.mjs
python3 -B docs/experiments/source-simbad/proof.py
python3 -B docs/experiments/source-imo/proof.py
python3 -B docs/experiments/source-mpc/proof.py
python3 -B -m unittest discover -s tests -q
git diff --check
```

All 12 geometry tests, all three source proofs, both keyboard viewports and all eight repository preflight tests passed. The regenerated trace matched byte for byte.
