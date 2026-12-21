# Trip record availability review

Keep manual synthetic records as the planning baseline, retain eligible copies as fallback and defer device exports. Checked 2026-12-21 for #97. These are local interface recommendations, not evidence of real observations or operational readiness. The three [dispositions](dispositions.csv) preserve all [route identities](routes.csv).

## Forward usefulness and delivery

| Route and product | Future usefulness and time resolution | Cadence and delivery | Recommendation and reconsideration |
|---|---|---|---|
| Manual synthetic-1 JSON | User estimates of drive, setup, delay and teardown in minutes for a specified departure. No weather forecast, nowcast, guaranteed horizon or valid-time grid | One version per human edit. No initialization cycle or scheduled release. Entry latency and actual delivery lag are unknown | Keep for explicit planning assumptions. Reconsider after consent, field timing and actual availability are validated |
| Device-export GPX 1.1 candidate | Tracks can corroborate past movement. Route geometry alone does not predict setup or future access. Sample interval and future planning capability depend on an unselected device | Recording, export and synchronization cadence are unknown. A point timestamp is not delivery time | Deferred pending a named device, export rights and tested field mapping. Prune from current planning inputs |
| Retained-record synthetic-1 JSON | Same estimates as the retained manual version, with no extension of their validity | Capture each complete revision on receipt. No remote refresh schedule | Fallback for the same trip, site and departure. Reconsider if availability or consent cannot be demonstrated |

Predicted durations describe assumptions. Actual durations and access/outcome observations describe events and cannot be substituted into a prior departure plan. A skipped site remains unknown without independent evidence. This source has no ensemble members, weather forecast runs or astronomical event predictions. A two-hour planning target does not establish a two-hour forecast horizon. Teardown and return constraints still need explicit treatment downstream.

## Coverage, archives and primary evidence

The [local profile](README.md), [schema](record.schema.json), [reader](recipes.py) and [fixture](fixture.json) define synthetic-1. Its sole supplied fixture has departure 2027-01-10 00:00 UTC and receipt 2027-01-09 23:50 UTC. These are invented timestamps, not earliest or latest real coverage. No historical forecast archive, observational archive, guaranteed retention or gap inventory exists. No real coverage change is established.

The official [Topografix GPX 1.1 schema documentation](https://www.topografix.com/GPX/1/1/) was checked 2026-12-21. It defines version 1.1 XML, optional timestamps, tracks and extensions. Its publication date is not stated on the inspected page. It defines a format rather than device coverage or an archive. A device export could lose consent, setup and revision metadata. No earliest/latest export dates, retention policy, version migration history or provider SDK can be established without a device.

The official [Python JSON documentation](https://docs.python.org/3/library/json.html), checked 2026-12-21, documents standard-library json.load and json.loads. The rolling page's publication date is unspecified. These decode local JSON and do not retrieve archives or validate trip semantics. Pin the Python and timezone database versions for a real replay. The [existing client and cost comparison](README.md#device-and-client-comparison) remains applicable.

Backfill for manual and retained records means locating the original complete local JSON revision by trip, fictional site alias, departure and revision, then using recipes.read on its text. If only the latest edited file survives, earlier versions cannot be recovered by this interface. A reconstructed entry or later export is retrospective evidence with its new receipt time, not an exact historical decision input. For GPX, no backfill endpoint or tested reader exists. Device selection must precede an export procedure.

There are zero remote requests in this proof. Local storage and compute have unpriced costs. Seven-day illustrative storage estimates in the prior report are not an archive retention promise. No anonymous, registered or paid service entitlement applies to synthetic JSON. Device fees and rights remain unknown. GPX format documentation grants no rights to disclose someone else's tracks. Real consent and private storage require separate work. Never publish precise locations.

## Synthetic two-site cutoff

For a decision at 2027-01-10 00:00 UTC, target 02:00 UTC, the fictional-inland plan received at 23:50 gives 01:30 UTC ready, or 22:00 local on January 9. The proof also constructs fictional-coast with 30 minutes drive and 15 setup, giving 00:45 UTC ready. Both are invented and leave access unknown. Neither establishes observing success at 02:00.

The [availability proof](availability_check.py) scopes the existing receipt selector to the exact trip, site, departure and profile before selecting revisions. A revision received at 00:10 is excluded at midnight but selectable at 00:10. Missing receipt abstains. A previous departure or different site cannot replace the requested plan. Actual fields never enter ready-time arithmetic. This guard is an experimental harness, not a changed operational adapter. The original selector alone assumes callers already partition identities.

Going forward retain issue and publication timestamps when known, original file identity and provenance, revision, complete first receipt, departure and intended validity window, fictional/public site mapping, consent, predicted versus actual phases and observation time. Keep unknown timestamps unknown. The current profile lacks separate issue, publication, validity-end and observation clocks, so it cannot certify stale-plan expiry or event chronology. No undocumented expiry threshold is invented here.

Handoff to #34 and #37 is the retained baseline plus those clock gaps. Require consent and contemporaneous receipt capture before real replay, and field observations before estimating timing error or calibration. Run `python3 -B docs/experiments/source-trip-log/proof.py` offline. It checks table coverage, malformed recommendations, ordering independence, identity, receipt cutoffs and existing public-field safeguards. No live access or measured skill was tested.
