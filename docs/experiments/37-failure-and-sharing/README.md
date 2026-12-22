# Failure states and privacy boundary

Issue #37, 2026-12-22. Synthetic local design only. Inputs: [#36 accessible comparison](../36-trip-prototype/README.md), [#32 dated access](../32-access-evidence/README.md), [#33 travel cases](../33-trip-options/README.md), and [#34 unknown outcomes](../34-paired-outcomes/outcome-dictionary-v1.md). This companion does not alter the comparison prototype. Validated calibration and field integration remain deferred to #405. No requests, downloads, cloud cost or deployed service.

## Failure matrix

Warnings are ordered top to bottom. Show all applicable warnings in text; the first supplies the headline. None permits a drive recommendation. Unknown access is not proof that no feasible site exists. The physically impossible case includes a missed target window, insufficient setup time or a return deadline that rules out every candidate.

| State | User sees | Allowed action | Timestamp shown | Recovery |
|---|---|---|---|---|
| Closed route | Road closed; do not drive | Inspect evidence | Access report release and receipt, decision cutoff | Obtain newer full-visit access evidence |
| Physically impossible | No feasible site within constraints | Edit constraints in a new decision | Target window, readiness and return deadline | Recompute all options for the same window |
| Unconfirmed access | Site feasibility unknown | Confirm access | Last access check or explicitly missing | Obtain dated gate/route/parking evidence |
| Unavailable | Sky information unavailable | Retry | Last receipt or never received | Fetch when available; no invented value |
| Stale | Sky guidance expired | Inspect dated cache, retry | Release, receipt, validity end and cutoff | Receive genuinely new guidance |
| Uncalibrated | Uncalibrated; abstaining | Inspect illustrative durations only | Decision cutoff and calibration audit date or missing | #405 evidence before percentage claims |
| Unobserved | No observed outcome at alternative | Record unknown | Observation coverage missing, record time | Compatible independent evidence; never impute failure |

Loading initially withholds advice. Offline preserves a dated cache with its warnings. Retry changes only attempt time/status, never source release, receipt or expiry. Refresh creates a new decision and explicit supersedes link; old input, rule and output snapshots remain immutable. Later evidence cannot revise an earlier cutoff. A closed route still wins over expired sky after refresh. Unknown labels remain separate by visual, camera and telescope method.

## Private record and public boundary

The proposed private replay record contains decision and supersedes IDs; UTC cutoff; source release, actual availability and validity; frozen rule, method, equipment, paired option/scenario identity and weights; access/travel constraints; outcomes and evidence coverage; and retry attempts. Home coordinates, route geometry, raw trip notes, URLs with tokens, restricted forecast payloads, filenames, images and metadata stay outside version control in any real implementation. Private storage authorization, encryption, retention, deletion and access controls require a separate design before collection.

The fixture exporter allowlists only schema version, synthetic flag, controlled state, abstention action, unvalidated calibration label, unknown alternative label, a fixed synthetic cutoff and synthetic provenance. No arbitrary strings, nested objects, URLs or identifiers are copied. Its hardcoded dates are explicitly a single fictional example, not a general replay exporter. Production timestamps and provenance need validated types and source-specific sharing approval. Unknown future fields fail closed by omission; invalid state values are rejected.

Review surfaces: URL query/fragment and referrers, download filenames, EXIF and thumbnails, map pins and tile requests, embedded JSON and attributes, clipboard/copy controls, console/server logs and screenshots. This example creates only local HTML and JSON text, has no images/maps/scripts/links or clipboard/logging functionality, and tests the entire serialized output, including markup, against seeded markers. A production screenshot must be generated from the public view, never the private replay view. These fixture tests do not prove an eventual application safe.

Sharing terms review remains pending per provider: WeatherNext variable/derived-product redistribution and attribution; NL511 access report and road-camera redistribution; routing provider route geometry/cache restrictions; map/terrain attribution; observation consent and image licensing. Consult the [source inventory](../../research/sources.csv) and [intake policy](../../data-sources/README.md) before allowing any real fields. Preserve required attribution only when sharing is permitted; otherwise omit that source and state provenance unavailable. No real provider content is exported here.

## Repeatable checks and accessible example

Open [example.html](example.html) locally. It uses headings, native keyboard-operable disclosures, visible focus, dated text and no colour-only warning. Loading, offline, failed retry and superseding refresh are explanatory fixture states, not live controls. Screen-reader and human comprehension evaluation remain unverified.

```sh
python3 -B docs/experiments/37-failure-and-sharing/check.py
```

Observed: PASS for seven failure states, closed-road priority over expired sky, distinct impossible/unknown explanations, unknown alternative outcome, retry age preservation, snapshot immutability and allowlisted whole-document export. Seeded fictional home, fake URL token, restricted value, filename, EXIF and new nested-field markers are absent from all exported bytes; permitted fields survive. The checked HTML must exactly equal the generated sanitized output. No calibration measurements, observed nights or field safety evidence were collected. Handoff to #12: carry these warning and export boundaries into integration; #405 owns subsequent validation.
