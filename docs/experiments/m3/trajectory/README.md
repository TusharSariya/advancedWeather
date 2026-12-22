# Dated offline Jupiter geometry (#387)

Evidence date: 2026-12-22. The [retained track](track.json) calculates eight
approximate positions at the two illustrative town anchors at four shared UTC
instants on December 22/23. These are calculated geometry, not observations,
synthetic weather, forecast accuracy or observing probabilities. No January
angles are relabelled as December. No panorama is required.

Run from repository root with Python 3 and IANA timezone data:

```sh
PYTHONPATH=poc/map/server/m3 python3 -B -m unittest discover -s poc/map/server/m3/trajectory -v
```

Four tests pass, including the unchanged [#18 reference](../../18-jupiter-track/README.md)
proof: 16 reference angles, maximum residual 0.048284211 degrees, 22 keyed rows.
That proof validates the retained Horizons reference, **not** this approximation.
The [#19 rule](../../19-event-windows/README.md) separates visual detection from
telescope/camera detail; unavailable sharpness remains unknown even with geometry.
The method helper implements that planet evidence rule, not an inferred duration
of observing success. Consumers must apply their session/setup interval separately.

Implementation: [trajectory module](../../../../poc/map/server/m3/trajectory/__init__.py).
`position(site, ISO_time)` accepts offset-aware instants and returns coordinates,
UTC/local labels, azimuth, geometric altitude, conventions and coverage. `sample`
accepts exact time matches only, rejects mixed/wrong sites and abstains on absent
samples/brackets. `method_window` accepts independently supplied detection and
sharpness evidence. Source release and receipt are null for analytic calculations;
these are not forecast issuance or historical availability timestamps.

The approximation solves Kepler's equation for Earth/Sun and Jupiter using
linear secular orbital elements, rotates ecliptic coordinates with mean obliquity,
and uses Greenwich mean sidereal rotation to project onto a local horizon.
Coefficients follow the familiar low precision orbital-element formulation
(N=100.4542+0.0000276854d, i=1.3030-0.0000001557d,
w=273.8777+0.0000164505d, a=5.20256 AU,
e=0.048498+0.000000004469d, M=19.8950+0.0830853001d;
d is days since 1999-12-31 UTC). All coefficients are retained in code.
This is a documented approximation, not a verified ephemeris library. It omits
planetary perturbations, light-time, aberration, nutation, topocentric parallax,
Earth orientation corrections and refraction. Its operational date bounds are
December 1 through February 1 inclusive, **not** a certified accuracy range.

Coverage gap: no second independently verified December reference is available
locally. Absolute accuracy on the shifted dates and interpolation error remain
unverified. Do not use these approximate angles for precision telescope pointing,
limb contacts or quantitative horizon-clearance decisions. Exact January Horizons
samples remain the authoritative retained reference. Date/site differences,
UTC equivalence across local midnight, unavailable coverage, wrong-site refusal
and absent samples are tested; real-world seeing and visibility are unverified.

Local execution only: zero requests, zero transferred bytes, $0 spending,
no refresh cadence, deployment or credentials. Retain the eight public calculated
rows in version control; no private trip data. Standard library only.
