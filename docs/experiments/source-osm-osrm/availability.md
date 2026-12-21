# Routing availability review

Checked 2026-12-21 for #93. Keep retained regional extracts and a pinned local OSRM graph as candidates for static travel context. Prune public demo and unselected commercial hosting from the primary implementation plan until their service terms and graph provenance are verified. Neither OSM nor these OSRM services predicts future road closures, snow safety or observing conditions. No forecast horizon, valid-time step, ensemble member or forecast initialization cycle applies.

## Route decisions

| Route | Recommendation and purpose | Forward delivery and historical limits |
|---|---|---|
| Geofabrik extract | Keep for regional topology and graph input | Daily generation starts around 21:00 CET according to technical documentation. Completion time and delivery lag are unknown. Dated PBF files are static editions, not forecasts. |
| Local OSRM | Keep for reproducible route and table estimates | Graph rebuild frequency is operator-controlled. No prescribed run time or delivery latency. Retain graph, profile and engine version together. |
| Public OSRM demo | Deferred for hosted travel estimates | Graph update schedule, historical graph archive and delivery guarantee are unverified. Route geometry and table durations cannot establish current access. |
| Overpass | Fallback for bounded road-tag context | Instance replication readiness determines freshness. No fixed issuance schedule or guaranteed lag was verified. Historical queries reconstruct map states, not previously received route answers. |
| Commercial | Deferred for hosted travel estimates | No provider selected, so horizon, update cadence, retention, SDK, entitlement and price remain unknown. Require a named contract before comparison. |

[Dispositions](dispositions.csv) cover all five original [routes](routes.csv). Keep is a research priority, not permission to deploy or proof of live reliability. Overpass is not a replacement routing engine. No route is rejected wholesale because the unverified hosting choices could still become useful. Prune all five for predicting weather or asserting legal access. Reconsider those uses only with a distinct authoritative input and its own contract.

## Editions, backfill and provenance

[Geofabrik technical documentation](https://download.geofabrik.de/technical.html), checked 2026-12-21, has no displayed publication date. It documents daily regional splitting, occasional reinitialization from the planet file and clipping boundaries that can differ from political boundaries. Ordinary `.osm.pbf` contains a map state without edit history. Older timestamped files are deleted after an unspecified interval. Weekly `.osh.pbf` history files can reconstruct earlier states. No guaranteed earliest retained edition, latest complete edition, gap-free history or retention duration was established for Newfoundland. Those are verification requirements, not implied coverage.

Use the [regional listing](https://download.geofabrik.de/north-america/canada/newfoundland-and-labrador.html) and its directory index to choose an available dated `newfoundland-and-labrador-YYMMDD.osm.pbf`, rather than mutable `-latest.osm.pbf`. The existing [download contract](geofabrik/README.md) records a 260101 candidate, not guaranteed continued availability. Backfilling a missing edition from history or replication is reconstruction and cannot recover original receipt. Alternative XML output can lag PBF. No history download or replication adapter was tested here.

The [Overpass operator manual](https://dev.overpass-api.de/overpass-doc/en/analysis/museum.html), checked 2026-12-21 with publication date unstated, documents `[date:"2018-01-01T00:00:00Z"]` queries and describes exploration from 2013 to today. That broad range is not a verified earliest instant or completeness guarantee for the chosen instance or region. Use the same bounded highway query with a requested date and `out meta`, retaining element type, id, version, timestamp and database timestamp. Instance history support and gaps must be checked before backfill. Edits represent when mapping changed, not when a physical closure began. Today's historical query remains a retrospective reconstruction.

The [OSRM 5.24 API](https://project-osrm.org/docs/v5.24.0/api/), checked 2026-12-21 with publication date unstated, defines v1 route and table services and optional `data_version`. Neither is a forecast-vintage archive. The local C++ libosrm interface is the documented client candidate. A retained JSON response or reproduction with the identical graph, Lua profile, engine, coordinates and options supports a static comparison. It does not prove historical availability without receipt evidence. Route geometry describes a path, while table durations are seconds in declared origin/destination order. Missing cells remain unknown or unreachable. No departure-time forecast is supplied by the scoped requests.

Use PyOsmium for local PBF decoding and Overpy as the candidate Overpass client, with the metadata-preservation limits in the [existing SDK comparison](README.md). No new SDK installation or execution was performed. OSM's [licence](https://www.openstreetmap.org/copyright), checked 2026-12-21 with publication date unstated, requires attribution and ODbL compliance. Hosting quotas and retention terms are separate from data rights. Local graph building incurs compute and storage costs. The existing dry budget remains applicable. No API payload or billable operation was requested.

## What the decision can know

For the synthetic 2027-01-10 00:00 UTC departure decision, target 02:00 UTC, the [fixture](fixture.json) contains a graph A driving matrix received at 23:55 UTC. St. John's to Whitbourne is 4500 seconds, or 75 minutes. The reverse cell is null. This is static travel context only, with no claim that the roads are open on that night.

The extended [proof](proof.py) uses that fixture with an explicit synthetic one-day cache age limit. A matching complete version is eligible at midnight. A correction arriving at 00:10 cannot change that earlier choice, although a later cutoff can select it. Missing receipt, stale cache, changed graph/profile and reversed site identity are excluded. The one-day policy is illustrative, not a verified safe refresh interval. Route success never supplies the missing closure evidence.

For authorized collection record source edition and replication timestamp, publication when known, graph build time, engine/profile version, options, ordered original and snapped sites, response identity, completeness and first complete UTC receipt. Preserve revisions without overwriting earlier evidence. Forecast issue, member and meteorological validity are inapplicable. Record the intended trip window separately and obtain current access constraints independently.

Handoff to #32 and #33 is a static travel baseline and explicit abstention when identity or availability is missing. Reconsider demo/commercial hosting after verified graph provenance, usage terms, latency and budget. Reconsider Overpass after instance history and completeness evidence. All tests are synthetic and offline. No measured routing accuracy, provider completeness, live SDK fidelity or forecast skill is claimed.
