# Access and travel evidence proposal (#32)

Checked 2026-12-21. Handoff to #33 and parent #10. This is a proposed contract and offline experiment, not a travel recommendation or measured ETA model. No field visits, credentials, paid calls or private routes were used. Both real candidates remain **access unknown** for the illustrative requested visit, 2026-12-22 20:00–22:00 America/St_Johns (23:30Z–01:30Z next day), passenger car, return deadline 2026-12-23 03:30Z. Origin is withheld; no real drive time can be inferred.

## Dated public evidence

| Candidate / provider | Verified statement | Source, checked date and source date | Decision limitation |
|---|---|---|---|
| Cape Spear, Avalon / Parks Canada | Grounds open year-round; building hours shown for June 1–October 8, 2027, 10:00–18:00 | [Hours](https://parks.canada.ca/lhn-nhs/nl/spear/visit/heures-hours), checked 2026-12-21, modified 2026-11-19 | Building hours are not gate hours. Year-round grounds does not verify parking, winter surface or full nighttime visit. UNKNOWN_ACCESS |
| Sandy Pond, Terra Nova / Parks Canada | Listed as a stargazing location | [Dark sky guidance](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky), checked 2026-12-21, modified 2025-03-10 | Astronomy designation establishes candidate relevance, not current road or gate permission. UNKNOWN_ACCESS |
| Provincial Marine Services | Schedules/status directed to NL511; schedules may change without notice including weather | [Marine services](https://www.gov.nl.ca/ti/ferryservices/), checked 2026-12-21, publication time unknown | No actual sailing was verified; ferry examples below are simulated |
| NL511 | Developer documentation retrieval failed in this audit | [Documentation](https://511nl.ca/developers/doc), attempted 2026-12-21 | Existing [research](../../research/landscape.md) reports keyed endpoints. No current API or history coverage reverified; no account created |

For **each** candidate, the road endpoint, parking area, walk and telescope position are separate unresolved objects. Names identify public candidate areas only; exact endpoints and telescope permissions are pending. At the initial audit, gate hours, seasonal vehicle opening, reservations, parking availability, walk surface, winter maintenance and backup exit were all unresolved for the requested visit. The follow-up below adds conditional winter maintenance and shared-access evidence; visit-specific verification remains pending. Neither candidate requires a ferry by assumption here; ferry failure is a separate synthetic route. A road graph link alone can resolve none of these gaps. No new provider is onboarded by this research.

## Proposed access record

One evidence row per claim and affected segment, never a single site-wide boolean:

- `id`, `candidate_id`, `component` (road_endpoint/parking/walk/telescope/gate/ferry), `segment_id`, `direction` (outbound/return/both), `vehicle`, `claim` and `value` including explicit unknown.
- `provider`, `source_url`, `source_revision`, `released_at`, `available_at`, `checked_at`, `effective_from`, `effective_to`, `expires_at`, `observed_at`; UTC instants or null. Preserve source text timezone and display with America/St_Johns. Date-only source modification is not a release instant.
- `status`: verified_open/closed/unknown/stale; `basis`: official_notice/operator_confirmation/observation/graph/simulated; permission, gate intervals, season, reservation requirement/status, parking, surface, winter maintenance, backup_exit references.
- `decision_at`, requested observing interval, departure earliest/latest, return deadline, vehicle and equipment/mobility assumptions; null origin in public exports.

Required components must all cover the entire occupied interval including teardown and egress, not just arrival. Unverified optional alternatives are not backup exits. Store immutable revisions and ingestion times; knowledge available after `decision_at` is excluded from replay. Never backfill historical decisions from today's notices, cameras or routing graph. Unknown release time is retained; first ingestion can bound availability but cannot prove earlier availability.

## Precedence, expiry and reason codes for #33

| Condition | Result / reason | Action |
|---|---|---|
| Applicable authoritative closure | closed / ACCESS_CLOSED | Exclude route/site; graph or camera cannot override |
| Gate closes before complete exit | closed / GATE_RETURN_BLOCKED | Shorten visit only if target/setup/egress still fit; otherwise exclude |
| Last required sailing cutoff missed | closed / FERRY_MISSED | Exclude ferry route; later departure cannot restore missed return |
| Required permission/component absent | unknown / UNKNOWN_ACCESS | Require confirmation; compare home and verified alternatives |
| Evidence expired or effective range does not cover visit | stale / STALE_EVIDENCE | Refresh before eligibility |
| Conflicting authoritative notices without explicit supersession | unknown / CONFLICTING_EVIDENCE | Hold; seek operator clarification |
| Camera lacks reliable capture timestamp | unknown corroboration / CAMERA_TIME_UNKNOWN | Ignore image for current condition claims |
| All mandatory components verified across visit and return | verified_open / ACCESS_VERIFIED | Access eligible only; weather and target success remain separate |

Specific operator/land-manager restrictions govern their facility; official highway events govern affected road segments and direction; ferry operator cancellation overrides timetable. An explicitly superseding revision from the responsible authority may lift closure. Graph topology, generic tourism descriptions and cameras cannot grant access. Preserve all conflicting records. Stale closure remains a hold, never defaults to open.

Proposed conservative refresh limits, not provider guarantees: live road/ferry status 15 minutes, camera capture 10 minutes, same-day gate/parking/operator confirmation 24 hours, seasonal static rules 7 days. Expire at the earliest of policy TTL and effective end. Recheck before departure and before irreversible crossings; missing coverage remains unknown even within TTL. Historical availability and update latency are unmeasured.

## ETA record and replay protocol

`eta_id`, route graph extract/version/profile, segment and direction, planned versus observed label, issue/available/valid times, units, and provenance accompany each duration. Record separate outbound drive, queue, crossing, parking, walk, setup/cooldown, observing interval, teardown, return walk, return drive and return queue/crossing. Store lower/central/upper bounds with their method; fixture bounds are assumptions, not calibrated percentiles. Observed durations and sample counts remain null until measured. Preserve scenario/member identity across outbound and return so bad weather can jointly delay both.

Compute arrival as departure plus drive/queue/crossing/parking/walk/setup. Exit includes teardown and walk, and home arrival includes all return stages. Require ferry terminal arrival plus check-in margin before cutoff, explicit queue uncertainty and cancellation scenarios in both directions. A schedule is not boarding assurance. Gate exit and return deadlines use conservative bounds; unknown durations produce ETA_UNKNOWN. Traffic coverage, winter speeds, historical closures and archive rights remain unverified. A reproducible replay needs the original graph/profile, archived permitted notices and ingestion times; absent these report REPLAY_INPUT_MISSING rather than substitute current data.

## Offline acceptance evidence

Run `python3 -B docs/experiments/32-access-evidence/check.py`. All inputs are clearly simulated and public/redacted, including the open and closed states. The real examples above are unknown. The executable checks gate arrival before closure with exit after, missed last ferry, untimestamped camera, stale evidence and late information. A road graph link is deliberately present during closure and never grants eligibility.

Alternatives: in the gate case a shorter visit exiting by closure is possible only if its observing goal fits; in the ferry case a verified mainland site or home avoids the crossing. Waiting can help an explicitly temporary closure but cannot repair a missed last sailing inside the same deadline. Home remains the comparison baseline, not a claim of clear sky. All alternative sites need their own complete evidence.

Before a real visit: confirm current land-manager notices and full visit permission; verify gates/season/reservation requirements; validate exact road endpoint, legal parking, walk and telescope location; check surfaces, winter maintenance and an actual backup exit; inspect official highway events in both directions; verify any ferry cutoffs/queues/cancellations and return service; recompute setup/teardown and deadline margins for vehicle/equipment; record timestamped provenance. All remain pending for these two candidates.

No CSV is used. The redacted executable fixture contains no origin, coordinates, route history or observations. The test validates proposed decision semantics only, not safety, current access or ETA skill.


## Winter evidence follow-up, 2026-12-21

This supplements, rather than replaces, the initial audit above. Requested visit remains December 22, 2026, 20:00–22:00 America/St_Johns, plus setup and egress. These public primary-source findings establish policy context, not observed conditions. Publication times are unknown except where stated; search-index retrieval is not a captured live operational feed.

| Evidence checked 2026-12-21 | Finding and scope | Decision consequence |
|---|---|---|
| [Cape Spear visit guidance](https://parks.canada.ca/lhn-nhs/nl/spear/visit?wbdisable=true), modified 2025-06-05 | Grounds accessible year-round; services seasonal | General access supported; no explicit nighttime gate, plowing or parking guarantee |
| [Cape Spear construction bulletin](https://parks.canada.ca/voyage-travel/securite-safety/bulletins/6e54646e-12fc-4e08-9a04-97d6aadb77d4), issued 2026-11-10, ends 2026-12-12 | Site remained accessible during work; parking, traffic and trail access could change; washrooms closed for season | Expired before requested visit. Cannot infer work completed or access restored; seek current replacement notice |
| [Cape Spear superintendent notices](https://parks.canada.ca/lhn-nhs/nl/spear/info/avis-notices), signed 2025-07-14, until further notice | Vehicles restricted to roads and parking; snowmobiles/ATVs prohibited except authorized administration | Cannot invent an off-road or snowmobile fallback when normal access is blocked. Indexed primary page read; direct open failed |
| [Terra Nova harvest visitor guidance](https://parks.canada.ca/pn-np/nl/terranova/nature/forets-forests/visit), season 2026-10-13 through 2027-01-31 | Sandy Pond Day Use Area and Trail shared between visitors and harvesters | Supports winter visitor access context, not full after-dark permission or cleared road. Blaze-orange wording differs between mandatory and recommended passages; use stricter wording pending clarification |
| [Terra Nova harvest FAQ](https://www.parks.canada.ca/pn-np/nl/terranova/nature/forets-forests/harv/ques), source date unknown | Sandy Pond Road included in conditional plowing, subject to operational needs; temporary construction closures possible | Replaces absence of maintenance policy evidence with conditional policy evidence. Current surface and parking clearing still unknown |
| [Terra Nova hours](https://www.parcs.canada.ca/pn-np/nl/terranova/visit/heu-hou), source date unknown | Lists May–October 2027 day-use season | Does not establish a December 2026 closure, particularly alongside shared winter access guidance |

Confidence is high in these published policy statements, but insufficient for either complete trip. Cape Spear requires nighttime gate/parking confirmation, current construction status, surface/clearing evidence, telescope permission and return access. Sandy Pond requires the same visit-specific checks plus clarification of shared-access restrictions. Neither is classified closed solely because services are seasonal; neither is verified open solely because visitor access is generally supported. No current road-condition snapshot or direct operator confirmation was obtained.

NL511 follow-up: the [original developer URL](https://511nl.ca/developers/doc) remains indexed with keyed access and ten calls per 60 seconds. The [event documentation](https://511nl.ca/help/endpoint/event) is also indexed, describing roadway, provider and travel direction fields. Direct developer-page retrieval still failed. No evidence of a URL move was found; this improves documentation discovery, not live API verification. No key, registration or API request was used.

Run `python3 -B docs/experiments/32-access-evidence/check_winter.py` in addition to the original check. The new synthetic evidence-classification cases prevent these policy statements or an expired construction notice from filling missing after-dark, surface or return checks. A complete simulated confirmation is a positive control only. No CSV or real observations were added.

## Review corrections, 2026-12-21

The winter classifier now requires known receipt at the decision cutoff and effective coverage through the full occupied interval. Its synthetic default covers 23:30Z through 01:30Z. Callers must supply an earlier start or later end when setup or egress extends that interval. Expiry exactly at exit is accepted. Expiry thirty minutes into the visit, late or unknown receipt and effective coverage beginning after arrival leave all checks unresolved.

The access fixture rejects reversed or empty visits. Missing availability remains unknown, missing expiry remains stale, and incomplete ferry times return FERRY_TIME_UNKNOWN. Camera capture later than the decision remains CAMERA_TIME_UNKNOWN. Capture older than the proposed ten-minute limit returns CAMERA_STALE, with equality accepted. These checks apply to the explicit fixture fields. They do not implement the complete proposed multi-record precedence or component model, or validate real access.

Both offline commands pass after these corrections, with 18 access cases and 12 winter cases plus invalid-interval rejection. Real-site status remains unknown.
