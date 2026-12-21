# Event windows and instrument success rules

Research and offline checks dated 2026-12-21 for [#19](https://github.com/TusharSariya/advancedWeather/issues/19), parent #3. This is a proposed contract and historical geometry comparison, not measured observing skill or a live prediction. [Examples](examples.json) and [proof](proof.py) are standalone, standard-library fixtures. The merged [Jupiter tracks](../18-jupiter-track/README.md) provide site/UTC/target/angle inputs. Issue #18 is completed. No shared runtime was changed.

## Rule matrix

Thresholds are chosen before comparing routes and remain fixed across sites. Values below are example goals, not universal seeing limits. Each method has its own outcome label; detection by camera does not establish naked-eye detection.

| Goal | Operator and method | Required inputs beyond the track | Unknown and failure handling |
|---|---|---|---|
| Solar second or third contact | Exact instant; visual or filtered instrument with appropriate observing procedure | Site-specific contact, time scale, clock error, limb model, directional clearance and quality at contact | Blocked solar limb fails; absent contact/quality is unknown; cadence coarser than required timing is unknown |
| Full solar totality | Continuous coverage of local [C2,C3); visual/camera separately | Totality path eligibility, local contacts, setup, unobstructed disk and usable weather | Outside path fails totality even in perfect weather; grazing uncertainty remains unknown |
| Partial solar eclipse | Independent continuous or exact phase goal within [C1,C4), excluding totality if partial-only requested | Local partial contacts, requested obscuration/phase, method-specific evidence | Outside totality does not fail partial; absent partial contacts is unknown, never inferred from totality failure |
| Lunar eclipse | Continuous requested penumbral/partial/total phase, or exact ingress/egress | P1/P4, U1/U4, U2/U3 as applicable; lunar altitude, sky background, contrast | Missing phase contacts unknown; known Moon below horizon fails; visual colour and camera detection separate |
| Lunar limb/occultation | Exact disappearance/reappearance, or continuous feature observation | Target identity, local limb position angle, libration, event path, timing uncertainty and clock/cadence | Blocked relevant limb fails; grazing path or unresolved timing unknown; disk centre clearance alone insufficient |
| Planet detection | Continuous visual detection for requested duration | Detection evidence, instrument/method, target contrast | Blurred but detectable can pass; absent detection evidence unknown |
| Planet detail | Continuous or accepted frame sum with named feature | Aperture, image scale, focus/tracking and measured feature/sharpness evidence | Known blur fails this rule; missing sharpness unknown, even when detection passes |
| Deep-sky image | Accepted frame exposure sum, e.g. 600 seconds | Exposure timestamps, instrument/filter, target, quality flags, background and tracking checks | Rejected frames excluded; known short total fails insufficient_exposure; ungraded frames may leave result unknown |
| Meteors | Count of unique accepted events within session, e.g. at least two | Event IDs/times, radiant/sky coverage, method, detection/classification evidence | Deduplicate cross-camera sightings; incomplete observations yield unknown below threshold; calendar rate is not an observed count |

## Interval and evidence contract

All durations use seconds; timestamps are timezone-aware UTC. Display with `America/St_Johns`. Preserve source release, actual availability and valid time separately; unknown release is null. Future availability excludes evidence from the earlier decision, regardless of its valid time. Keep model/run/member identity through sites and time. No probabilities are emitted by this experiment.

Accessible session is the intersection of arrival plus setup/cooldown, site opening intervals, requested future window, and latest observing end after reserving pack-up/return time. Unknown access is unknown, not an empty confirmed session. Pass each resulting disjoint interval to the evaluator; do not bridge a closed-access gap. Known empty intersection fails outside_session. Intersect event phases, visibility and accepted-quality intervals with that session.

Intervals are half-open [start,end). Start equality is included; end equality excluded. A contact is an explicit instant, never a zero-length exposure. A C3 contact goal is separate from full [C2,C3) coverage and requires session end strictly later than C3. Adjacent accepted intervals merge; any positive gap breaks continuity. Overlapping accepted exposures from the same goal count their union, not their sum; do not combine different instruments or filters without a separately versioned combination rule. A frame must first pass its whole-frame quality check; clipped temporal coverage contributes only its intersection. Exact-contact quality requires evidence covering the instant at sufficient resolution, not nearest-sample substitution.

Evaluate known accepted coverage as a lower bound and accepted plus unresolved coverage as an upper bound. If the lower bound meets a threshold, pass; if even the upper bound cannot, fail; otherwise unknown. The small proof exercises known-coverage arithmetic and explicit missing-input gates, not a general uncertainty engine. Preserve all reasons in production; its gate returns only the first decisive reason. Missing ephemeris, missing weather, blocked limb, outside totality and insufficient exposure must remain distinct. A stale observation is unresolved quality, not known clear sky. Grazing geometry and source cadence too coarse for the requested timing also produce unknown.

The JSON schema example is a compact field contract, not a JSON Schema validator. Required identity fields are rule version, target, site, method, instrument and scenario. Operators are exact_contact (contact UTC), continuous (required_seconds), accepted_sum (required_seconds) or count (minimum_count). Evidence carries status pass/fail/unknown, reasons and provenance. Consumers must reject missing required fields, reversed intervals, naive timestamps and incompatible units. The example intentionally has late availability and missing sharpness.

## Historical boundary evidence

[NASA/Fred Espenak's 2024 path table](https://eclipse.gsfc.nasa.gov/SEpath/SEpath2001/SE2024Apr08Tpath.html), checked 2026-12-21, publishes WGS84 north/south limits at 120-second Universal Time steps. Four rows from 19:42 through 19:48 on 2024-04-08 are transcribed as decimal east-positive longitude/latitude in the fixture. At 19:44 the published centre is 48°25.1′ N, 55°03.9′ W; this supplies the inside point. The outside point at the same longitude is 46.8° N. Both are illustrative public coordinates, not trip records.

The proof forms the local swept path strip from these timed boundary samples, uses ray crossing for containment and computes approximate nearest-segment distance in a local equirectangular metric. The inside point passes geometric eligibility, about 81.0 km from the strip boundary. The southern outside point fails, about 95.8 km away, even with all other gates set true. The path moves monotonically east in this excerpt; the southern point lies well south of the local southern envelope. These distances deliberately avoid edge uncertainty; they are not geodetic accuracy claims. This is a timed published path-boundary check, **not an instantaneous shadow polygon test**, local contact derivation or proof of cloud-free observing. Universal Time is retained verbatim; no subsecond UTC conversion is claimed.

[NASA limb guidance](https://eclipse.gsfc.nasa.gov/help/limb.html), checked on the same date, explains why topography matters for contact timing, especially near limits. [NASA SVS 5123](https://svs.gsfc.nasa.gov/5123/) was also checked as the historical shadow-archive reference. Its native polygon archive was not downloaded or decoded here. The existing [source audit](../source-eclipse/README.md) leaves native schema and clock verification open. The follow-up below now verifies an instantaneous timed shadow through NASA Eclipse Explorer; this earlier path comparison is retained as separate evidence. Partial eligibility at the outside point is intentionally unknown pending local partial contacts; it is never assigned no-eclipse from the totality failure.

## Rerun and acceptance evidence

From repository root:

```sh
python3 -B docs/experiments/19-event-windows/proof.py
git diff --check
```

Expected and observed on 2026-12-21: inside pass (81.0 km), outside fail:outside_totality (95.8 km), followed by PASS for duration, overlap, clipping, contacts, planet, missing inputs, counts and late availability. Two six-minute runs separated by two minutes fail 600 continuous seconds and pass 600 accumulated seconds. Duplicate/overlapping exposures cannot inflate the union. Exact endpoint and blocked-limb negatives pass. A detectable blurred planet passes detection and fails detail; absent sharpness remains unknown. Counts deduplicate IDs and exclude events exactly at session end. These are synthetic semantic results, not observations or calibration evidence.

For #3, horizon work consumes target/limb directions and returns clearance evidence; routing supplies accessible intervals; calibration consumes method-specific outcome labels and reason arrays with unknowns separate. Missing inputs are local eclipse contacts/partial eligibility, production shadow decoding, real access/horizon masks, instrument thresholds and observations, weather cadence/error bounds and historical availability. No field sample, fitted baseline or held-out forecast result exists here. No paid requests, credentials, cloud operations, deployment or data collection were used. The proof performs zero network requests; documentation browsing was anonymous public access.

## Instantaneous shadow retrieval attempt

A bounded follow-up on 2026-12-21 at approximately 19:20 UTC attempted the actual time-specific polygon product. The primary SVS 5123 page still links `https://svs.gsfc.nasa.gov/vis/a000000/a005100/a005123/2024eclipse_shapefiles.zip`. HEAD returned HTTP 301 to `https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a005100/a005123/2024eclipse_shapefiles.zip`; HEAD at that destination returned HTTP 404. A redirect-following GET with range 0-1023, a 65,536-byte maximum and 30-second timeout confirmed HTTP 404 with a 297-byte error body. No archive was received or retained.

The alternative primary [SVS 5073 map/data page](https://science.nasa.gov/svs/the-2023-and-2024-solar-eclipses-map-and-data/) documents the same ten-second global low-resolution umbra layer and links a KML ZIP at `https://svs.gsfc.nasa.gov/vis/a000000/a005000/a005073/2024eclipse_kml.zip`. The same bounded GET followed its redirect to the corresponding assets.science.nasa.gov path and also returned HTTP 404, 297 bytes. Thus both tested native format routes are currently unavailable; archive size, native time fields and format integrity cannot be established from these responses. No bulk archive, third-party mirror, accounts or paid source was used. The timed path comparison above remains reproducible; at that stage the instantaneous-shadow check was blocked, not passed by substituting that path. The later Explorer result below resolves this evidence gap without restoring these ZIP assets.

To repeat the non-bulk availability check intentionally (the normal proof stays offline):

```sh
curl -sS -L --max-time 30 --max-filesize 65536 -r 0-1023 -o /dev/null -w 'status=%{http_code} bytes=%{size_download} url=%{url_effective}\n' https://svs.gsfc.nasa.gov/vis/a000000/a005100/a005123/2024eclipse_shapefiles.zip
```

Stop if the server ignores the range or exceeds the cap. A restored primary asset still needs a bounded extraction and verification of its CRS, polygon timestamp and source rights before that ZIP route can be adopted.

## Verified instantaneous shadow follow-up

On 2026-12-21, the official [NASA Eclipse Explorer description](https://svs.gsfc.nasa.gov/5169/) led to a working alternative. Credit: **NASA's Scientific Visualization Studio**. Its [event metadata](https://eclipse-explorer.smce.nasa.gov/data/2024/eclipse.json) identifies 2024-04-08; the [time index](https://eclipse-explorer.smce.nasa.gov/data/2024/time_meta.json) maps 19:44 to chunk 024. The [application bundle](https://eclipse-explorer.smce.nasa.gov/main.js) interprets index times as UTC. This is a public static calculated visualization asset, not a forecast service or field observation.

The [low-resolution umbra chunk](https://eclipse-explorer.smce.nasa.gov/data/2024/time_chunks/umbra_lo_time_chunk_024.json) returned HTTP 200, 421,649 bytes, Last-Modified 2024-03-29 18:46:08 GMT. Its SHA-256 is recorded in [shadow.json](shadow.json), which retains only the unmodified FeatureCollection at key `2024-04-08T19:44:00` plus provenance. This is one feature (ID 1111), property UTCTime `19:44:00`, a Polygon with one closed 290-coordinate ring. Centre properties are null. Coordinate interpretation is GeoJSON longitude/latitude degrees; no explicit native CRS field exists. Last-Modified and present retrieval do not establish historical actual availability; release and historical availability remain null. The day of the actual retrieval is known; an exact receipt timestamp was not retained.

[shadow_proof.py](shadow_proof.py) checks that the requested UTC instant, native key and UTCTime agree, refuses other instants rather than interpolating, and rejects unsupported geometry types, unclosed rings, invalid coordinates and rings with fewer than three distinct vertices or zero signed area. Native adjacent duplicate vertices are preserved in the fixture and removed in the working ring. The shared local distance helper also handles zero-length segments. This is a bounded single-ring validator, not a general GeoJSON engine; holes, multiple features and MultiPolygons are deliberately rejected. It does not establish polygon simplicity or handle antimeridian crossings. The area check applies to this local longitude/latitude ring.

```sh
python3 -B docs/experiments/19-event-windows/proof.py
python3 -B docs/experiments/19-event-windows/shadow_proof.py
```

Expected and observed: the prior checks still pass. At **2024-04-08 19:44:00 UTC**, (-55.065, 48.4183333333) is inside the instantaneous shadow, 77.85 km from its boundary in the approximate local metric; (-55.065, 46.8) is outside, 94.92 km from the boundary. Both are well away from edge ambiguity. Duplicate insertion leaves results unchanged; unavailable time, mismatched UTCTime, Point/MultiPolygon, unclosed ring, non-finite coordinate and zero-area collinear ring negatives pass. Reversing the ring winding preserves containment. The instantaneous inside/outside requirement now has actual primary geometry evidence. The earlier swept-path check additionally supports the outside point having no totality opportunity over the event; being outside at only one instant would not prove that. Perfect synthetic sky cannot override either geometric exclusion. The partial goal remains distinct and unknown until local partial contacts are supplied.

The ZIP 404 observations above remain historical facts. No ZIP was downloaded. This follow-up uses the previously retrieved small public application assets and commits only one compact feature. The default checks have no network path. An intentional refresh can fetch the linked chunk with a 500,000-byte read cap and verify the saved SHA-256 before extracting that exact key; an edition change requires explicit review. No model error, timing precision, cloud conditions, instrument thresholds or forecast calibration is validated by polygon containment. Solar safety procedures are outside this geometry test.
