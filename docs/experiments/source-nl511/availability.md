# NL511 availability review

Keep NL511 as a candidate for reported closure context, with a human map fallback. Defer machine use until rights and timestamp mapping are resolved. It supplies no documented forecast horizon or forecast vintage archive for this event contract. Checked 2026-12-21 for #90 and #50, with handoff to #32. No provider payloads, credentials or live requests were used.

## Forward coverage

The [event schema](https://511nl.ca/help/endpoint/event) supports reported incidents and planned work intervals, not a weather forecast or numerical nowcast. Start and expected end are Unix seconds. That encoding is not a promised observation resolution. Future planned work can inform a trip, but maximum advance notice, valid-time step, completeness and recurrence interpretation are unknown. An expected end never certifies reopening. There are no model initializations, ensemble members or scheduled forecast releases.

The [FAQ](https://511nl.ca/about/faq) says roadwork changes follow construction phases, completion and significant developments. Major highway events change with new developments and event endings. These are event-driven updates, with no documented UTC issuance times or delivery lag guarantee. Its three daily winter-road updates apply to a separate resource, not this Events contract. Actual API receipt, map refresh and notification delivery have not been measured. A daily lookup budget cannot establish freshness.

## Routes and pruning

[Dispositions](dispositions.csv) preserve all five keys in [routes](routes.csv). Keep denotes research priority, not verified operational access.

| Route | Recommendation and purpose | Forward use and historical limits | Reconsideration |
|---|---|---|---|
| Events v2, registered key | Keep for closure constraints | JSON or XML event inventory. Planned intervals can extend ahead by an undocumented amount. No historical query or past revision retrieval documented. | Confirm API rights, geometry, recurrence and receipt capture before integration |
| Public map, anonymous | Fallback for human context | Current display, no distinct archive or machine receipt contract. The same underlying events are not independent corroboration. | Review if timestamped export becomes documented |
| Notifications, registered | Deferred for automated constraints | Filtered human messages, not complete snapshots. Delivery window settings can omit overnight events. No historical recovery established. | Require completeness, delivery timestamps and recovery contract |
| Historical archive, unknown | Deferred for exact replay | No documented endpoint, earliest/latest date or retention period. Lack of documentation is insufficient to reject a future archive. | Require documented vintages and original availability evidence |
| Synthetic local v1 | Keep for offline regression | Fictional January 2027 versions only, no real coverage or forecast value | Replace assumptions only after authorized field validation |

The [developer guide](https://511nl.ca/developers/doc) documents registration, a developer key and ten calls per sixty seconds. API price and commercial retention entitlement remain unknown. The [help guide](https://511nl.ca/about/help) documents saved routes and subscriptions. [Mobile help](https://511nl.ca/about/mobileapp) describes daily traffic checks at a selected time, not a forecast issuance schedule. [Terms](https://511nl.ca/terms) disclaim timeliness and completeness and note SMS carrier charges. They do not establish a verified archival reuse grant in this review. Human public service access is free according to the FAQ. No paid fallback or budget is authorized.

## Archives and provenance

The exact current route is `GET https://511nl.ca/api/v2/get/event` with registered key and optional `format=json` or `xml`. The [existing client comparison](README.md#sdk-matrix-and-request-trace) recommends Python standard-library transport and JSON decoding conditionally, with no verified provider SDK. Preserve event ID, source ID, organization, geometry and direction. Retain Reported, LastUpdated, StartDate and PlannedEndDate separately. Reported and LastUpdated do not prove publication or receipt.

No backfill URL, history SDK method, forecast-vintage start date, latest archive date, retention guarantee or gap inventory is documented for any external route. Past event timestamps in documentation examples do not establish archive coverage. API v2 identifies an interface, not an immutable data edition. Schema change history and changes in spatial coverage remain unknown. Provincial highway coverage cannot establish coverage of every driveway, park access road or route to St. John's and Whitbourne.

Exact replay would require a future rights-cleared local archive of complete original receipts. Later reconstructed event histories, corrected records or backfilled snapshots can support retrospective analysis but cannot establish what was known at departure. Record the raw payload and content identity, source URL without secrets, API/schema version, original event identities, UTC publication when known, first complete successful receipt, validity and recurrence, revision history, completeness and failure state, geometry/direction matches, freshness policy and decision manifest. Record each site's outbound and return constraints independently. Forecast run/member fields are inapplicable. Missing receipt stays unknown.

## Synthetic departure example

For the two-site comparison at 2027-01-10 00:00 UTC, target 02:00 UTC, the [fixture](fixture.json) represents only one invented outbound segment. It does not assert actual access to either site. Version A is received at 23:50, with a prevalidated closure interval from 01:00 to 03:00. It removes the matching outbound route at arrival. The reverse direction and an unrelated site segment remain unknown. Setup and return access still need separate evidence.

Version B arrives at 00:10 and cannot change the midnight decision. Even at the later cutoff, its false closure flag means unknown access, not open. Missing receipt, expired interval, wrong segment, reverse direction, empty feed and quota failure cannot prove passage. The [proof](proof.py) exercises those cases and the recommendation table offline. Interval expiry is a synthetic inappropriate-input case, not a measured freshness threshold. No stale-age threshold is asserted for production.

## Evidence and handoff

Primary pages above were checked through indexed official documentation on 2026-12-21 after direct opens failed. Their publication and revision dates are not supplied. Crawl dates are not publication dates. The terms URL corrects the unavailable candidate in the older report, without resolving API retention rights. No dataset completeness, latency, SDK interoperability or forecast skill was measured.

#32 receives the event-versus-forecast distinction and conservative access logic. #50 receives two Keep, one Fallback and two Deferred recommendations. Prune notifications from automatic eligibility for now and avoid archive implementation until a documented route exists. Reconsider after rights, complete receipt provenance and real segment coverage are established. The useful future signal is planned event validity with unknown maximum lead, not a guaranteed two-hour forecast.
