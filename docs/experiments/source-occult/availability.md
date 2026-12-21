# Occultation availability review

Checked 2026-12-21 for #75. Keep My Events for announced-station event predictions and public lists for discovery. Defer automated desktop feed ingestion and Occult export interpretation. These are research recommendations, not permission to collect data. [Recommendations](dispositions.csv) cover the four unchanged [routes](routes.csv).

## Forward coverage and route choices

| Route | Useful future input and recommendation | Cadence, delivery and history |
|---|---|---|
| My Events | Keep station-specific event timing from details. Upcoming events have no documented maximum lead. Summary, details and elements are different products. | Event/station changes trigger updates rather than scheduled model runs. No promised delivery lag. Lists include upcoming events and the last three days, not a forecast-vintage archive. |
| Desktop feeds | Deferred for automated ingestion until feed and selected-prediction identity survive capture. Useful for manual discovery. | Feed-dependent event predictions. No uniform future horizon, issuance hour, refresh interval, receipt lag or revision retention established. |
| Occult export | Deferred for numerical path calculations until the native elements and parser version are validated. | Event-specific calculation inputs, not hourly forecast steps. Recalculation frequency is operator-controlled. Provider issuance and archive guarantees remain unknown. |
| Published lists | Keep as public discovery context. Prune their use as substitutes for site-specific timing or complete coverage. | Publication depends on the list. The IOTA index still describes one linked brighter-event list as 2024. This is not evidence of January 2027 coverage. |

The [My Events documentation](https://www.occultwatcher.net/help/my-events-api.html), publication date unstated, distinguishes summary values for the nearest station from details containing all stations. Elements select the chosen prediction or default. Times can contain fractional seconds, with separate uncertainty in seconds. This is event resolution, not a regular valid-time grid. Fetch a few times daily or before observing, not every few minutes. The API is restricted to announced events and does not authorize scripted general search. JSON uses UTC without suffixes and elements require the personal GUID, not the public event identifier. The documented Requests transport and local JSON reader are described in the [existing contract](my-events/README.md).

The API's weather fields are a separate product. Neither model initialization, step spacing, weather revision lineage nor delivery lag is established here. Missing weather must remain unknown. Do not use these fields as a weather forecast replacement. The [desktop homepage](https://www.occultwatcher.net/), publication date unstated and version 5.6 displayed, describes a three-day cloud display. That does not establish the API weather horizon or event horizon. It also describes a free account and multiple feeds, including regional subsets. These feeds are not independent measurements of the same event.

[IOTA's OW explanation](https://occultations.org/observing/software/ow/), modified 2023-09-18, explains annual IOTA tagging and alternative predictions. Desktop normally shows a selected default, not the full prediction set. Changing the default changes provenance. The [IOTA predictions index](https://occultations.org/observing/occultation-predictions/), modified 2024-06-17, distinguishes planetary, asteroid and lunar routes. No index entry guarantees eastern Newfoundland completeness. The Occult-specific IOTA page returned a verification screen during this review. Its undocumented export details remain deferred rather than inferred.

## History, rights and backfill

For My Events, the three-day past-event window is the only explicit historical extent verified. Earliest and latest populated instants, gaps, revision retention and continuity are unverified across all routes. Example timestamps in documentation are not archive boundaries. Past observation reports are outcomes, not archived predictions. Current defaults or newly calculated paths cannot reconstruct what an observer knew before departure.

The exact documented retrieval path for recent My Events is `/api/v1/events/details-list`, followed when necessary by `/api/v1/owc/event/my/{Id}/occelmnts`. Neither accepts an as-of revision selector. There is no verified remote route to backfill exact old vintages. Older replay must use an authorized local snapshot with original provenance and receipt evidence, or abstain. Public list editions and locally exported elements can support retrospective study when retained, but revised or reconstructed inputs must be labelled accordingly. Formats, edition coverage and parser compatibility require verification before importing a historical file.

Free applications and public pages do not establish storage or redistribution rights. My Events needs an account and private API key. Quotas, retention rights, paid entitlements and overage terms remain unverified. Existing dry costs in [README](README.md) apply. No provider payload, account action, installation or billable request was made.

## Synthetic decision and handoff

At 2027-01-10 00:00 UTC, or Jan 9 at 20:30 America/St_Johns, the [fixture](fixture.json) supplies version A received at 23:50 for St. John's at 02:00 UTC with ±2 seconds. Whitbourne has no matching station, so remains unknown. This is synthetic event timing, not verified disappearance geometry or evidence of an event that night.

[Proof](proof.py) retains that result when version B arrives at 00:10, and permits B only at the later cutoff. Missing receipt, a different event identifier, a past target and summary-only input fail the proposed replay gate. The earlier result is unchanged. This gate is local fixture logic and does not prove provider availability.

For #19 and #16, retain native event and selected-prediction identifiers, feed, edition/parser version, source update, publication when known, actual first complete receipt, event valid time, uncertainty and station coordinates. Preserve original time scale and raw provenance privately, with every revision. Member identity is inapplicable. Receipt is not interchangeable with `PredictionUpdated`. Require matched event and station evidence at both sites for a two-site timing comparison.

Reconsider deferred routes after documented element semantics, complete revision identity and authorized capture establish an advantage. Reconsider discovery lists for precise timing only after station applicability, freshness and uncertainty are verified. Keep a permitted complete cache as replay fallback when live delivery fails. Otherwise abstain. This review establishes neither forecast skill nor archive completeness.
