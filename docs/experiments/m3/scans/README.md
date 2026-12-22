# Synthetic GOES scan indexing (#375)

Evidence date: 2026-12-22. Python 3.15.2, standard library only. This is a synthetic indexing experiment, not observed imagery, coverage verification or measured forecast skill. Real input returns `real_navigation_unverified`. The [#24 diagnostic](../../24-satellite-alignment/README.md) does not supply three native scenes or validated navigation. No shared schema is changed.

## Inputs and procedure

The three [local records](scans.json) retain acquisition start/end, actual **complete** receipt, channel, per-site quality mask, illustrative geographic footprint and integer revision. Acquisition end is observation validity, not a forecast validity window; source issue/release are unknown and are not inferred from receipt. Both public town anchors are inside the synthetic rectangle: St. John's (47.56, -52.71), Whitbourne (47.42, -53.55). Quality value 0 is only a fixture convention, not a decoded ABI DQF mapping.

The [implementation](../../../../poc/map/server/m3/scans/__init__.py) joins timezone-aware instants in UTC and displays the cutoff in America/St_Johns. Filter by channel, reject empty acquisition intervals, missing receipt and receipt before acquisition end. Only records whose end and complete receipt are at or before cutoff enter selection. Sort by latest acquisition end, then latest receipt, then integer revision. Exact duplicate selection keys abstain as ambiguous. Select before evaluating age, footprint and quality; a bad latest scan does not silently fall back to an older good pixel. Missing site quality is bad/unknown for indexing and remains a named gap, not an observing outcome failure. Rejected record reasons remain in `excluded`; with multiple exclusions and no candidate the top-level gap is `no_eligible_scan`.

## Reproduce and results

From repository root, no installation or network is needed:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/scans -v
```

Expected and actual: all four test methods pass. Tests declare a 900-second age limit unless overridden:

| Cutoff UTC | Expected and actual |
| --- | --- |
| 22:00 | End 21:50, received 21:54; age 600 seconds; local 18:30 -03:30 |
| 22:02 | Still end 21:50; 21:55 scan is not received yet |
| 22:03 | End 21:55, received 22:03; age 480 seconds |
| 22:06 | End 22:00, received 22:06; age 360 seconds |

Single-record mutations produce `bad_pixel`, `empty_interval`, `missing_receipt`, `not_yet_available`, and `real_navigation_unverified`. A 599-second limit yields `excessive_age` for the 600-second-old scan; an inclusive 600-second limit passes. An outside point yields `outside_footprint`. A late revision cannot affect 22:00 and its bad quality produces a gap after receipt, without older-version fallback. Ambiguous revisions and invalid time/age arguments are also tested. There is no nearest-future selection.

## Handoff and limits

M3.3.2 can consume the selected `scan`, `age_seconds`, cutoff and exclusion reasons. Retain scan identity and revision across any displacement comparison. These three synthetic scans contain no image arrays, so they cannot establish cloud motion. #363's source contracts remain unchanged; this isolated fixture protocol is not a production decoder contract. Malformed record structure raises an input error rather than asserting a named meteorological gap.

Real coverage, ellipsoidal navigation, product-specific quality interpretation, actual complete-receipt logging, native pixel footprints and operational revision lineage remain unverified. The rectangular footprint and site quality map are explicitly synthetic. Nothing here converts #24 into validated real imagery or satisfies a field validation requirement.

Usage: zero external requests, zero downloaded bytes, $0 spend, no refresh job or deployment. Only small synthetic metadata is retained in version control indefinitely; temporary results stay in memory. No real imagery, credentials, private coordinates or raw trip logs are retained.
