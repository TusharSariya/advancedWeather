# NL511 access comparison

Checked 2026-12-21 UTC for #90, parent #50; handoff to #32. Documentation research and synthetic tests only, no provider data calls or measured forecast skill. [Routes](routes.csv), [fixture](fixture.json), [proof](proof.py).

## Availability recommendation

Keep the Events candidate for closure context and the synthetic regression fixture. Use the public map as human fallback. Defer notification automation and historical replay. The [dated availability review](availability.md) explains planned-event horizons, delivery uncertainty and archive gaps. [Route dispositions](dispositions.csv) are checked by the extended [offline proof](proof.py).

## Service contracts

| Route | Contract / coverage |
| --- | --- |
| Events API | [Native service guide](events/README.md), [OpenAPI](events/openapi.json), [examples](events/examples.json), [offline recipe](events/recipes.py) |
| Public map | Human display only; no separate machine API verified |
| Notifications | Human subscription interface; no delivery API verified |
| Historical archive | No historical operation verified; abstain |
| Synthetic local | [Fixture](fixture.json) and original route proof below |

Native service examples supplement, and do not replace, the original normalized synthetic fixture. Other NL511 resources (road conditions, cameras, ferries and advisories) are not requested by this event-only contract.

## Recommendation and evidence

Use the anonymous public map as the documented no-charge human baseline. For a future machine integration prefer the registered Events v2 JSON endpoint, conditional on confirming API price and reuse terms. If it is unavailable, stop automatic route eligibility; human map inspection may supply context but cannot replace timestamped evidence. Abstain from historical replay without a rights-cleared archive of actual receipts. A planned end is not evidence of reopening.

Primary references checked on the date above: [developer documentation](https://511nl.ca/developers/doc) establishes key registration and ten calls per 60 seconds; [event schema](https://511nl.ca/help/endpoint/event) documents v2 JSON/XML; [FAQ](https://511nl.ca/about/faq) documents free public access and event-driven updates; [help](https://511nl.ca/about/help) documents registered route/advisory notifications. Direct page opens failed in this research tool, but indexed primary documentation was available. [Terms candidate](https://511nl.ca/about/terms) was unavailable: retention, redistribution, attribution and API commercial rights remain unverified. No claim of unrestricted reuse.

| Route | Shape and use | Limits and loss |
| --- | --- | --- |
| Events v2, registered key | `GET https://511nl.ca/api/v2/get/event?key=REDACTED&format=json`; array of event objects, XML optional | Returns all events; pagination not documented. Ten calls/60 seconds; account/key scope and reset semantics unknown. No latency SLA, null contract, error-body contract or historical parameter verified. |
| Public map, anonymous | Browser display of current conditions/events | Free traveller service; no stable machine schema or complete receipt/version evidence. Display is a presentation of the source, not an independent confirmation. |
| My511 notifications, registered | Saved route notifications and advisory subscription | Filtered delivery rather than complete inventory. Delivery latency, message schema, timestamp semantics, missed-message recovery and quota unknown. No archival API established. |
| Historical archive candidate | No documented historical endpoint found in developer resource list | Unsupported for provider replay; future self-retained snapshots require rights and receipt evidence. No paid, trial-credit or self-hosted provider tier established. |

The FAQ describes updates on developments and event endings, not guaranteed propagation delay. Road conditions are a distinct resource and may complement closures; they do not certify access. No retired endpoint or equivalent mirror was verified. Synthetic absence of a closure remains unknown access.

## Native contract and #16 gaps

The event schema defines integer `ID`, string `SourceId` and `Organization`; preserve all three. `DirectionOfTravel` is a string enumeration, but its sample uses Unknown: retain unknown values, never treat them as both directions. `IsFullClosure` is boolean. `EventType`, `LanesAffected` and description provide context, not permission to infer opening. Latitude/longitude and secondary coordinates are doubles in degrees; CRS/datum and precision need confirmation. `EncodedPolyline` is a coordinate-series string; detour geometry is separate. Do not match by road name alone. Restrictions retain native feet, tons and mph; recurrence text requires interpretation before validity can be asserted. Unspecified nulls are unknown, not zero.

| #16 field | Mapping / unresolved gap |
| --- | --- |
| provider/product/version | NL511 / Events / URL v2; payload schema revision unknown |
| kind/variable/units | Reported road-event context; #16 only allows forecast/observation, so context extension unresolved. Closure boolean dimensionless; preserve restriction units. |
| grid/site | Event geometry, not grid; retain source geometry and direction. CRS, vertical datum and height unknown/not applicable as appropriate. Example sites are illustrative St. John's (-52.71,47.56) and Whitbourne (-53.55,47.42); no coverage claim. |
| run/member | Not applicable to event feed; do not invent ensemble identity or forecast run |
| issued/published | `Reported` is report time, `LastUpdated` update time, both documented Unix integers; neither is proven public release or forecast issue. Preserve raw values and meanings; issue/publication unknown. |
| received | Adapter-generated first complete successful UTC receipt with immutable receipt event; unavailable for historical provider records |
| valid | `StartDate` and `PlannedEndDate` Unix times; planned end is uncertain, recurrence can alter interval. Actual expiry/reopening unknown. |
| revision/content/checksum | No explicit revision order. Preserve update timestamp and exact content identity; adapter-generated digest and snapshot ID, conflicts unresolved |
| flags/rights/retention | Preserve severity (including Unknown); add missing-time, stale, incomplete, direction-unknown flags. Rights and seven-day retention permission unverified |
| schema/policy/decision | Adapter-generated versions, cutoff, immutable manifest, exclusions and selected IDs; not provider fields |

A missing native timestamp is retained as missing, and its normalized unavailable meaning as unknown. The proof only tests a synthetic, prevalidated interval and segment match, not this unresolved adapter contract. [#16](../16-snapshot-time/README.md) cannot be applied unchanged while issue semantics and context kind remain unresolved.

## Dry costs and tiers

Price assessment date 2026-12-21; currency CAD, amounts unknown unless explicitly stated. No account, billing account or card requirement is documented beyond registration/key for the API; eligibility and API price need confirmation. Public free access does not establish free API or storage rights. No paid overage schedule found; the known throttle is a stop condition, not an authorization to pay.

Let B be full API response bytes, W a complete map load, N delivered notification bytes/day, C local parsing cost and S storage cost per byte-day. None measured. Bytes read at provider backend and provider compute are unknown for every external route.

| Route/tier | One lookup | 30 days at one/day | Seven-day retention / other cost |
| --- | --- | --- | --- |
| API registered, price unknown | 1 request, B returned, unknown CAD fee + C | 30 requests, 30B transfer; 30C | Peak 7B; steady-state 210B byte-days times S, rights unverified; egress charge unknown |
| Map anonymous free public service | Variable subrequests, W returned | 30 page visits, 30W transfer | Peak 7W if permitted; client data charges and compute unknown |
| Notifications registered, price unknown | Subscription is not a lookup; N unknown | Event-driven count unknown, not 30 guaranteed messages | Peak 7N; carrier charges/retention unknown |
| Archive/self-retained candidate | No available historical request | Unsupported, no price estimate possible | Future archive compute/storage/rights need separate authorization |
| Synthetic local | Zero network requests, file bytes only | 30 local reads if repeated | Local CPU/disk only; no cloud fee, network terms inapplicable |

Daily sampling is only the requested comparison budget; it is not adequate freshness assurance for a departure decision. No live polling cadence is selected.

## SDK matrix and request trace

Checked 2026-12-21. Provider developer and endpoint pages list no SDK or OpenAPI client generator input. Web searches `"511nl" "SDK"`, `"511nl" site:github.com client`, and `"511nl" site:pypi.org` yielded no verified client. This is a bounded negative search, not proof none exists. Open511 clients must not be assumed compatible with this v2 schema.

| Route/client | Maintainer, maintenance, licence | Auth, cost and coverage |
| --- | --- | --- |
| Events: Python stdlib `urllib.request` + `json` | Python core/PSF; [current docs](https://docs.python.org/3/library/urllib.request.html), [source](https://github.com/python/cpython/tree/main/Lib/urllib), documented changes through 3.13; [PSF v2 licence](https://docs.python.org/3/license.html) | Generic transport, not provider SDK. Query key; no library fee; API costs unresolved. Preserves response bytes/headers, JSON types. |
| Map/notifications | Provider browser interfaces; no supported retrieval SDK verified | Anonymous map / registered notifications; no automatic fallback client recommended |
| Historical/local JSON | Python `json.load`, same maintainer/licence; [reader docs](https://docs.python.org/3/library/json.html) | Decoder only, not archive retrieval; no authentication/network cost for synthetic file |

Least complex candidate is stdlib transport plus JSON reader after rights and semantics are confirmed. No dependency installed. Future pseudocode: construct query with `urllib.parse.urlencode`; `urllib.request.urlopen(request, timeout=10)`; read bounded bytes completely, retain status/headers and record receipt only on success; `json.loads(bytes)`; validate array/schema and preserve raw timestamps. Catch `HTTPError`, `URLError`, timeout and JSON errors; throttle/unavailable response yields unknown, not empty-success. No automatic retry budget proposed. Actual status codes and headers remain untested. Never log a key-bearing URL. No field-specialized SDK was verified, so explicit mapping remains necessary.

## Offline evidence and handoff

Run `python3 -B docs/experiments/source-nl511/proof.py` from root. Expected and actual: PASS, 10 synthetic checks. The fixture represents a fictional outbound matched segment, not real road geometry. Decision is 2027-01-10 00:00 UTC (Jan 9 20:30 America/St_Johns), arrival 02:00. Closure removes outbound route; reverse stays unknown. Expired/empty feeds, unknown receipt, late revision, endpoint failure and over-quota never produce open. At 00:10 the revision becomes eligible. Relative links, CSV shape and whitespace checks pass.

#32 receives the conservative decision semantics and unresolved timestamp/geometry mapping. #50 receives route/cost comparison. Before implementation confirm terms, API fees, coordinate encoding, recurrence, timestamp semantics, schema nulls/errors and actual route coverage. No real-world route safety, freshness, source latency or forecast skill has been measured.
