# Google Routes availability review

Checked 2026-12-21 for #94. **Keep matrix estimates as a conditional planning candidate, with route requests as a fallback.** Defer demo access and retained-result replay. These recommendations prioritize investigation and authorize no collection. Newfoundland traffic coverage, billing entitlement and storage rights remain unverified. No measured travel skill or provider response is claimed.

## Forward coverage

| Route in the inventory | Useful future information | Recommendation and review trigger |
|---|---|---|
| matrix | Driving duration for each requested departure and origin/destination pair | Keep for paired travel comparison after coverage, billing and complete-stream checks |
| route | Driving duration and route geometry for one pair per request | Fallback when geometry is needed or matrix is unavailable, after checking equivalent settings and cost |
| demo-route | Prototype computeRoutes access, not independent traffic evidence | Deferred until documented eligibility, traffic settings and limits fit the experiment |
| retained-result | Previously captured service estimate, only for its original request | Deferred until retention permission and complete receipt provenance exist |

The [route reference](https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRoutes), updated 2026-11-18, and [matrix reference](https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRouteMatrix), updated 2026-09-04, describe request-time services. They are not scheduled weather runs. A future departure can be requested for driving, but these references do not establish a maximum driving horizon or a forecast grid step. RFC3339 timestamp precision does not establish prediction resolution. Past driving departures are unsupported. Transit exceptions do not establish driving history.

Initialization, release cycles and fixed UTC delivery schedules are inapplicable. New estimates are computed on request. Internal road graph and traffic refresh cadence, observation age, numerical accuracy and expected response lag are unknown here. Measure request start and first complete receipt separately if collection is authorized. An interrupted matrix stream is not a complete snapshot, even if some elements arrived before cutoff.

[Traffic model documentation](https://developers.google.com/maps/documentation/routes/traffic-model), updated 2026-12-16, describes historical and live traffic contributions and alternative model settings. These are travel predictions, not observations or calibrated ensemble members. Preserve the chosen model and routing preference. Keep traffic-aware `duration` separate from `staticDuration`, which is a baseline without traffic conditions, not a past observed journey. Geometry and distance provide route context, not a road-access guarantee. The documentation labels the traffic-model feature experimental, so API v2 alone does not fix its behavior over time.

## History, rights and acquisition

No dated driving forecast-vintage archive, earliest or latest retained date, guaranteed retention period or gap inventory is documented in the reviewed references. Historical traffic used internally does not expose past forecasts or past observations for backfill. There is no established backfill endpoint. Reissuing a request today uses current service behavior and cannot reconstruct an earlier issued estimate. Retained results would preserve only authorized captures, with gaps during outages or incomplete streams. A revision received later remains a separate snapshot.

[Billing documentation](https://developers.google.com/maps/documentation/routes/usage-and-billing), checked 2026-12-21, distinguishes route requests from matrix elements and documents demo access. Its original publication date was not established. Four route calls and one four-element matrix are different workloads. No free allowance establishes entitlement to traffic features or retention. [Policies](https://developers.google.com/maps/documentation/routes/policies), updated 2026-12-19, restrict content caching and storage to expressly permitted uses. Place-ID retention does not grant indefinite duration retention. Obtain applicable rights before collecting replay content. No API requests, installation or spend occurred.

The existing [contract](routes/README.md) and [synthetic examples](routes/examples.json) retain exact REST v2 paths and field masks. Use the documented Python `google.maps.routing_v2` client methods `compute_routes` and `compute_route_matrix` if later authorized. JSON is the local fixture format. Preserve protobuf defaults during conversion, origin/destination indices, status, condition, fallback metadata, duration seconds and distance metres. A retained result uses the local reader, not a new provider endpoint. Demo uses computeRoutes and adds no distinct historical product. SDK execution and demo compatibility remain untested.

## Decision-time example and handoff

The [proof](proof.py) uses synthetic St. John's and Whitbourne identities for a decision at 2027-01-10 00:00 UTC, or January 9 20:30 in America/St_Johns. Its explicit departure target is 02:00 UTC. This is a departure estimate, not evidence of arrival by an observing event at 02:00. #33 must additionally budget setup and return travel against the actual observing window.

A complete version received at midnight is eligible for that request. A changed duration received at 00:10 cannot alter the midnight selection. Missing receipt, wrong destination order, a different departure time, baseline-only preference and fallback computation are excluded from the traffic comparison. Failed elements remain unknown. These checks extend the existing four-element fixture and do not claim coverage that night.

For #16 and #33, record provider issue/publication and graph revision as unknown when absent. Record actual first complete receipt, request start, explicit departure validity, ordered site coordinates, request settings, masks, response identity and local revision sequence separately. Ensemble member is inapplicable. Receipt is not provider release time. Establish a measured freshness policy before operational use, since this experiment supplies no provider expiry guarantee. Preserve authorized evidence going forward rather than manufacturing it during backfill.

The [disposition table](dispositions.csv) covers all four unchanged inventory keys. Prune automatic demo and historical fallback from the proposed path while evidence is missing. Reconsider retained results only with legal permission and a capture ledger, and reconsider live recommendations if Newfoundland coverage or held-out travel results fail. No route is rejected as universally incompatible. Run the offline proof from the repository root. Its receipt and table failures demonstrate selection discipline, not service reliability.
