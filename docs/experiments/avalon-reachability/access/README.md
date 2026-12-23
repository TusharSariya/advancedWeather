# Avalon site access replay (#714)

Offline experiment for M5.4.2. The evaluator links the road endpoint, legal parking, both directions of the walk, observing position, gate and exit by candidate and segment ID. It returns a reason and the applicable record IDs for each occupied interval. The example records and times are entirely synthetic. No locations, observations, credentials, external requests or spending were used.

## Retained evidence

[Access research #32](../../32-access-evidence/README.md) checked public documentation on 2026-12-21. Cape Spear's year-round grounds and building hours leave nighttime parking, gate and exit permission unresolved. Sandy Pond's stargazing designation and conditional winter road policy leave nighttime road, parking, gate, walk and observing permission unresolved. Treat both as unresolved for the illustrated visit. Seasonal services and year-round grounds alone cannot settle nighttime access.

[Routes and access #472](../../m4/routes/README.md) uses the M4 access convention of unresolved missing, stale or malformed evidence and a closed state for an explicitly blocked exit. [Parks Canada source view #534](../../m4/ui/source-37/README.md) preserves the historical source audit and has no qualified hours or closure records. The replay uses these as references and supplies no retained records for either real site. Dated operating notices, current surfaces and vehicle conditions, legal parking and reservation status, telescope use, and a usable return and backup exit still need verification. The original audit dates and unknown historical receipt times remain as recorded in those studies.

## Version 1 records and schedule

[simulated-access.json](simulated-access.json) contains a candidate document and a proposed visit. Call `evaluateSiteAccess(document, visit)` from [site_access.mjs](../../../../poc/map/server/avalon/site_access.mjs) to replay them.

- The document has a `schemaVersion`, `candidateId`, `evidenceMode`, component IDs, and immutable records. Each record identifies its candidate, component, segment, direction, vehicle, source, revision and basis. A park or viewpoint tag can nominate a candidate. The evaluator requires matching evidence for each segment and direction.
- Each record gives permission, seasonal allowance, reservation status, UTC release, first receipt, validity and expiry. A gate record can give explicit `permittedFrom` and `permittedThrough` bounds. Those bounds express the permission itself. A shorter evidence validity or expiry is an evidence gap. The decision cutoff and all interval boundaries are inclusive. Simulated records are evaluated only in simulation mode.
- A known revision can supersede an earlier record by its ID within the same source, vehicle and direction. The replacement must have a higher revision and a release time at or after the earlier release. Both release and receipt must be known by the decision. Overlapping, contradictory evidence without applicable supersession leaves that segment unresolved. A closure applicable during occupancy returns closed. Expired evidence and partial permission coverage leave unresolved gaps when there is no applicable closure. A positive result requires one current record to cover each occupied interval in full.
- The proposed visit gives the decision cutoff, vehicle and UTC occupancy intervals. Parking spans the pedestrian visit, from arrival until the vehicle leaves parking. The observing-position interval includes setup and teardown. The gate permission spans parking arrival through complete site exit. This continuous requirement is conservative for sites with separately governed entry and egress.

For M5.4.3 (#715), use `components.roadEndpoint` and `components.exit` as separate direction-specific links to the caller's road graph. The fixture IDs carry no coordinates or topology. For M5.4.4 (#716), recompute the parking, walk, observing-position and complete exit intervals for each proposed finish and pass them through the evaluator at the original decision cutoff. A gate deadline alone cannot establish the latest viable finish because every occupied segment also needs coverage. This experiment leaves travel, routing, duration estimation and deadline search to those work packages.

## Offline results

Run from the repository root with Node 26.5.0.

```sh
node --test poc/map/server/avalon/test_site_access.mjs
```

| Simulated case | Expected | Observed in the offline test |
| --- | --- | --- |
| Complete exit at Dec. 22 21:20 Newfoundland standard time (Dec. 23 00:50 UTC) | `verified_open / ACCESS_VERIFIED` | `verified_open / ACCESS_VERIFIED` |
| Complete exit at 21:21 (00:51 UTC) under the same gate condition | `closed / GATE_RETURN_BLOCKED` | `closed / GATE_RETURN_BLOCKED` |
| Gate record removed | `unresolved / UNKNOWN_ACCESS` | `unresolved / UNKNOWN_ACCESS` |
| Closure released at 19:59 and first received at 20:01, replayed at 20:00 | `verified_open / ACCESS_VERIFIED`, original revision | `verified_open / ACCESS_VERIFIED`, original revision |
| Same closure replayed at 20:01, its first receipt | `closed / GATE_RETURN_BLOCKED`, superseding revision | `closed / GATE_RETURN_BLOCKED`, superseding revision |

All 12 focused checks passed, including expiry and validity equality, contradictory evidence, stale parking, vehicle and reservation restrictions, and invalid schedules. The complete Avalon Node suite, both #32 replay scripts, and four M4 route regression checks also passed.

This evaluator accepts one declared vehicle and a fixed sequence per candidate. It neither assembles consecutive partial releases into full coverage nor models split access, shared occupancy, booking transactions or field conditions. All results concern access evidence for the proposed visit. Real visits, route times, access coverage and forecast skill remain unverified.
