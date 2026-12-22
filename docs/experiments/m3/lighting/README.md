# Separate lighting indicators (#383)

Offline synthetic check dated 2026-12-22. No real radiance coverage, resolution,
local lamp survey, directional sky brightness or measured forecast skill is
established. The [#26 experiment](../../26-directional-light/README.md) supplies
only synthetic source-term evidence. Its units are arbitrary radiance-like units,
not native satellite radiance. The [#381 evidence](../horizon/README.md) does not
establish actual directional clearance; this fixture's 15° screen is independent
and explicitly synthetic. No shared contracts or provider inventory changed.

## Procedure and inputs

The [fixture](fixture.json) attaches separately dated regional, lamp and horizon
records to illustrative St. John's (47.56, -52.71) and Whitbourne (47.42, -53.55)
town anchors. No spatial extrapolation or real pixel lookup occurs. Regional
coverage is synthetic only and physical resolution unknown. Each record keeps
issue, complete receipt and validity times separate. The decision is midnight
UTC December 22, target 02:00 UTC; local display is December 21 at 22:30 in
America/St_Johns. Receipt and issue must precede the decision; the target must
fall in the half-open validity interval. Missing or late receipt and expired
records remain unknown independently.

Compare headings 5° and 180°, both at altitude 12°. Bearings are clockwise from
true north; lamp sectors are half-open, 350° inclusive to 10° exclusive. The
regional proxy is site-wide and is never modified by heading or a horizon mask.
Lamp exposure means Boolean sector membership, not measured intensity or direct
line of sight. The horizon checks target altitude only: a mask at the target's
bearing does not prove a nearby lamp is hidden. Actual glare and scattered sky
brightness remain unknown. No radiance-to-visual-magnitude conversion is made.

## Reproduce and results

From a clean checkout, Python 3.9+ with standard library and timezone data
(tested Python 3.15.2):

```sh
python3 -B -m unittest discover -s poc/map/server/m3/lighting -v
python3 -B -m poc.map.server.m3.lighting
```

The second command reproduces [result.json](result.json). Four focused tests pass.
Expected and actual results at each synthetic town anchor:

| Heading | Regional proxy | Lamp-sector membership | Target masked |
| --- | --- | --- | --- |
| 5° | 2 arbitrary radiance-like units | true (Boolean) | true: 12° ≤ 15° |
| 180° | 2 arbitrary radiance-like units | false (Boolean) | unknown: no horizon sector |

Boundary checks include 350°, 10° and normalized 365°. Masked radiance returns
null. An absent local survey returns null even with a valid zero radiance value.
Missing, late and expired evidence cannot affect the result. Naive times and
nonfinite bearings are rejected. Safe parking, actual glare and visual sky
brightness remain unknown for every case. Units and source records are retained
separately in each result.

## Handoff and limits

M3.5.4 can consume `evaluate(site, heading, altitude, decision_utc, target_utc)`
from `poc.map.server.m3.lighting`, preserving nulls and synthetic labels. This is
a fixture interface, not production source ingestion. Empty or full-circle
sectors are not supported by the lamp-sector function. Regional [0, 360] is
metadata indicating site-wide context, never passed to that function.

Real requirements remain unverified: exact provider assets, pixel footprints,
resolution, QA masks and count coverage at both anchors; native units; rights
and acquisition costs; dated local surveys with lamp elevation/intensity,
obstruction geometry and calibrated directional photometry. Camera, visual and
telescope outcomes require separate validation. Do not infer darkness, absence
of glare or safe parking from a dark pixel. No percentage skill claims apply.

Usage: zero external requests, zero transferred bytes, $0 spend, no refresh
cadence and no deployed resources. Retain these small synthetic fixtures and
results in Git; no raw imagery, private positions or restricted data was used.
Historical source audit dates remain unchanged; no references were fetched anew.
