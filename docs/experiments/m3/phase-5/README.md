# M3.5 combined site evidence (#359)

Offline evidence dated 2026-12-22. The [combined trace](trace.json) passes five
fixed-target cases through the existing horizon, permission and lighting Python
APIs. This is a local simulation, not real permission, observing-site
qualification, measured forecast skill or a calibrated probability.

Child results: [#381 terrain](../horizon/README.md),
[#382 permission](../permission/README.md), [#383 lighting](../lighting/README.md)
and [#384 drawer](../site-panel/README.md).

## Fixed-target comparison

Every case holds the synthetic point target at true bearing 90°, geometric
unrefracted altitude 12°, and 2027-01-10T01:30:00Z (January 9 at 22:00 in
America/St_Johns). Decision cutoff is 2027-01-09T23:00:00Z. The #382 fixture
supplies unchanged arrival/setup, observing and teardown/exit legs. Zero off-site
travel remains an explicit fixture assumption. Return deadline is unchanged.
Lighting dates are explicitly rescheduled synthetic claims and its horizon sector
is changed to [80°,100°), with a 10° screen. These are not revised provider data.
The separate clearance bracket assumes compatible 8–10° angular bounds.

| Case | Angular clearance | Permission | Physical access | Lighting |
| --- | --- | --- | --- | --- |
| Supported bracket | clear, [2°,4°] | accepted | accepted | proxy 2, target unmasked |
| Missing east sector | unknown | accepted | accepted | proxy 2, mask unknown |
| Expired access | clear, [2°,4°] | unresolved | accepted | proxy 2, target unmasked |
| Missing sector and expired access | unknown | unresolved | accepted | proxy 2, mask unknown |
| Unsupported nearby pin | unknown | unresolved | unresolved | proxy and mask unknown |

Expiry is at 01:00Z: setup remains covered, but observing and exit carry
`stale_or_incomplete_coverage`. It is an evidence hold, not proof of legal closure.
The nearby pin uses a distinct site ID; neither permission nor lighting is copied.
Lamp-sector exposure is false at 90° for supported lighting inputs, and unknown
at the unsupported pin; actual glare always remains unknown. Regional proxy units
remain arbitrary radiance-like units and never become masked radiance.

## Retained coverage and baseline

The trace separately includes the exact illustrative St. John's (47.56,-52.71)
and Whitbourne (47.42,-53.55) anchors plus a displaced point (47.5601,-52.71).
St. John's retains its NRCan cell identifier, projected EPSG:3979 footprint,
1 m resolution and CGVD2013 height convention, source assets and dated metadata.
Whitbourne has no retained paired cell; the displaced point has neither cell nor
profile. No adjacent-cell inheritance occurs. Actual clearance, buildings and
trees remain unresolved at all three. PVGIS vertical reference and compatibility
with the trajectory's assumed 50 m ellipsoid observer height remain unverified.
Synthetic angular bounds do not derive from that retained raster or coarse profile.

Compared with the [M1 combined horizon baseline](../../4-horizon-integration/README.md),
missing sectors still yield unknown clearance and retained raster coverage still
cannot establish local sightlines. M3 adds simultaneous, independent full-leg
permission expiry and lighting context at a fixed instant. A positive synthetic
margin therefore cannot clear the access hold. No settled design decision changes.

The #384 report records prior local browser checks at 320 and 1280 pixels,
source/time preservation and concurrent warning presentation. It explicitly
labels its expiry selector as presentation only. This proof adds real calls to
the fixture evaluators but does not wire their results into the drawer or rerun
its browser checks. End-to-end live drawer evaluation remains unverified.

## Reproduce

Run from the repository root using Python 3 and system IANA timezone data:

```sh
python3 -B docs/experiments/m3/phase-5/proof.py
python3 -B -m unittest poc.map.server.m3.horizon.test_horizon poc.map.server.m3.permission.test_permission poc.map.server.m3.lighting.test_lighting
python3 -B docs/experiments/4-horizon-integration/proof.py
git diff --check
```

Expected and observed: five integrated cases and three anchor checks pass;
14 child tests pass; the M1 baseline reproduces. The proof computes twice and
compares with the retained trace; `--write` explicitly regenerates that trace.
Input issue, complete receipt, expiry and validity stay separate in the output;
all joins use UTC, with local labels from the existing APIs.

Zero external requests, transferred bytes, spend, refresh jobs or deployments.
Only small synthetic and previously retained public evidence is read. No new
provider coverage is established; historical audit dates remain unchanged.
Field obstructions, actual permission, transport durations, radiance coverage,
photometry and camera/visual/telescope outcome calibration remain unresolved.
