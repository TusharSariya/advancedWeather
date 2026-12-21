# Jupiter reference tracks

Checked 2026-12-21 UTC for [issue #18](https://github.com/TusharSariya/advancedWeather/issues/18), parent #3; handoff to #19 and #21. All 16 frozen displayed angles pass the 0.05° + 1e-9° comparison. Maximum absolute residual is **0.048284211°**, St. John's azimuth at 02:30 UTC (108.148284211° versus 108.1°). No expected value was changed.

## Evidence and method

This uses the issue's permitted alternative: separately retrieve full-precision provider tables and compare them with the frozen displayed values. It is not an independent ephemeris implementation or an observation of Jupiter. Parsing and CSV consistency are checked offline; agreement with the issue's reference checks the reproduced astronomy configuration, but common Horizons model errors remain undetected.

Three anonymous, small GET requests returned 7,579 response bytes each (22,737 total), two illustrative sites and one deliberate longitude-sign failure. No credentials, paid services, bulk downloads or installed dependencies were used. The 33-row native reference fixture is retained in [St. John's](stjohns.json), [Whitbourne](whitbourne.json) and [reversed longitude](reversed.json). Each contains the exact encoded URL, request parameters, actual UTC receipt time, API signature and full native response. These are public computed ephemerides, not private field logs. Attribution: NASA/JPL Horizons. See the [SSD FAQ](https://ssd.jpl.nasa.gov/faq.html) for public-data use guidance; no warranty or endorsement is implied.

[API documentation](https://ssd-api.jpl.nasa.gov/doc/horizons.html) and [manual](https://ssd.jpl.nasa.gov/horizons/manual.html) reviewed 2026-12-21: documentation lists API 1.3 while the actual response signature reports **1.2**. Preserve the received version instead of silently upgrading it. Target and center model are `jup365_merged`, lunar interferer DE441; Earth orientation file is `eop.261218.p270316`, with observations through 2026-12-18 and predictions through 2027-03-15. These are calculated future geometry using predicted Earth orientation, not measured skill or verified conditions on the example night.

Requests specify Jupiter 599, Earth `coord@399`, GEODETIC, quantity 4, AIRLESS, EXTRA_PREC YES, CSV output, UT, and 2027-01-10 00:00 through 05:00 at 30-minute intervals. Coordinates are illustrative east-positive longitude, geodetic latitude, ellipsoid height in km: St. John's (-52.71, 47.56, 0.050); Whitbourne (-53.55, 47.42, 0.050). The response normalizes longitudes to 307.29° and 306.45°. The 50 m height is an assumed ellipsoid height, not a surveyed orthometric elevation. Azimuth increases clockwise from true north; elevation is above the mathematical local horizon. AIRLESS excludes weather-dependent atmospheric refraction; it does not remove the apparent topocentric light-time/aberration conventions or supply terrain clearance.

Horizons UT labels after 1962 represent UTC. The native response explicitly warns that future time conversion holds the last known leap second constant. UTC keys therefore retain that provider assumption; do not reinterpret them as TT, TDB or local civil time. Receipt time is not validity, release or historical first availability. These requests do not establish an as-issued historical archive.

The [#53 evidence](../source-horizons/README.md) and its fixture were reviewed. That fixture explicitly invents values beyond its reference pair and cannot validate astronomy. Its missing-row abstention and availability warnings remain applicable. No shared adapter was modified; this bounded experiment uses Python's standard HTTP/JSON/CSV libraries to retain native metadata without adding a dependency.

## Offline checks and handoff

From repository root, with Python 3 and system IANA timezone data:

```sh
python3 -B docs/experiments/18-jupiter-track/proof.py
```

Observed offline output on 2026-12-21:

```text
PASS: 16 angles; max error 0.048284211 deg; 22 keyed rows
PASS: reversed longitude rejected; max error 141.133633371 deg
PASS: UTC equality, local midnight, north wrap, four missing/error cases, both CSVs
```

[Residuals](residuals.csv) preserve all 16 comparisons. [Tracks](tracks.csv) supplies 22 rows keyed by site and UTC, with degrees and explicit convention for downstream consumers. The proof compares both checked-in CSVs against parsed provider responses, checks equal site key sets and 30-minute spacing, and rejects absent markers, empty tables and provider errors. It never substitutes geocentric output. The actual reversed-longitude response differs by up to 141.133633371° at the reference instants and fails the same angular tolerance.

The timezone checks establish Jan 9 20:30 local = Jan 10 00:00 UTC and Jan 10 00:00 local = 03:30 UTC. Circular signed difference is `(a-b+180)%360-180`; interpolate azimuth as `(a + f*delta(b,a))%360`. Thus 359° to 1° halfway is 0°. An exactly 180° separation has an ambiguous direction and needs an explicit downstream policy; interpolation is only a proposed short-interval approximation, not validated between the sampled instants. Elevation can be linearly interpolated under the same limitation.

At St. John's, elevation rises from 8.978522989° at 00:00 to 47.270937438° at 04:00 UTC: +38.292414449° while staying put. At 04:00, Whitbourne is 46.933144011°, 0.337793427° lower than St. John's at the same instant. Comparing departure at one site with arrival at another would conflate time and location. These tracks establish neither cloud conditions, access permission, terrain clearance, telescope resolution nor probability of seeing Jupiter.

All acceptance cases are covered by this reference-comparison method. Independent astronomy software, field observations, actual horizon masks, and interpolation-error bounds remain unverified. For an intentional live refresh, reuse the exact saved URLs and preserve a new receipt/model version; the default proof has no network path and does not overwrite fixtures.
