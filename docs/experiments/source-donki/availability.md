# DONKI availability review

Checked 2026-12-21 for #84. **Keep DONKI for research event context and defer Scoreboard ingestion.** Neither predicts local aurora visibility at St. John’s or Whitbourne. [Dispositions](dispositions.csv) cover all six existing [routes](routes.csv), with three Keep, two Deferred and one Fallback. These are purpose-specific planning recommendations, not verified live access or forecast skill.

## Forward coverage

| Route | Useful future information | Horizon, step and updates | Recommendation |
|---|---|---|---|
| events | CME observations and analyses with linked arrival predictions | Event-driven analysis. No fixed forecast horizon, valid-time grid or scheduled issuance established | Keep event identity and research context |
| notifications | Issued messages may discuss future impacts | Message issue timestamps, not a regularly initialized model. No guaranteed publication interval or delivery lag established | Keep issued context without parsing it as local visibility |
| simulations | WSA-Enlil predicted shock arrival and impact locations | Event-specific arrival timestamps, not hourly site forecasts. Completion time is neither initialization nor first receipt. Maximum lead, new-run schedule and delivery lag unknown | Keep Earth arrival research context |
| scoreboard | Community Earth arrival estimates by prediction method | Event-specific predicted arrival, no fixed step, guaranteed lead, submission cadence or delivery lag established | Deferred until response placement and revision semantics are verified |
| legacy | Old links and displays | No independent forecast coverage or cadence established | Deferred pending migration parity, prune from planned ingestion |
| retained | Original versions captured locally | Inherits captured route semantics. No new forecasts or provider schedule | Fallback for receipt-proven research replay |

The [CCMC API directory](https://ccmc.gsfc.nasa.gov/tools/API/) is dated 2026-10-15 and describes separate DONKI and community Earth Scoreboard services. The [DONKI guide](https://ccmc.gsfc.nasa.gov/tools/DONKI/), dated 2026-10-29, describes near-real-time research information and a 2026-09-30 host migration. Those descriptions supply no delivery SLA. Actual first complete receipt must be measured independently. Public documentation was checked, no payload or live latency was measured.

## History and backfill

| Route | Exact documented route or local path | Historical interpretation and limits |
|---|---|---|
| events | `https://ccmc.gsfc.nasa.gov/DONKI-API/get/CME` with explicit `startDate`, `endDate`, `catalog` and `version` | Maximum 60-day query window, not retention. Default Latest can replace older analysis. For a known activity use `/get/event?activityID=...&version=ALL` to request versions |
| notifications | Same base with `/get/notifications`, explicit dates and `type` | Maximum 60-day window. Past messages are issued context, not observations or guaranteed complete forecast vintages |
| simulations | Same base with `/get/WSAEnlilSimulations`, explicit dates | Maximum 60-day window selected by completion time. Historical predictions differ from later observed arrivals |
| scoreboard | `https://ccmc.gsfc.nasa.gov/CMESB-Earth/WS/get/predictions` with `CMEtimeStart`, `CMEtimeEnd`, `format=json` | Maximum 366-day query window. `CMEID` overrides dates. Set both `closeOutCMEsOnly=false` and `skipNoArrivalObservedCMEs=false` for prospective research, avoiding outcome-selected defaults |
| legacy | Old kauai links reconciled against current host and documented paths | A display or redirect is not a separate historical archive. No new backfill implementation recommended |
| retained | Local immutable response and receipt manifest | Only coverage actually collected. No historical start or end yet exists for this pilot |

The [current DONKI OpenAPI](https://ccmc.gsfc.nasa.gov/DONKI-API/v3/api-docs), version 2.0 with no publication date supplied, was accessible on the review date. It documents date filters and version lookup. It does not establish immutable vintage completeness or publication latency. Use bounded date chunks and deduplicate catalog, activity, analysis, model and version identities. The stored [events contract](events/openapi.json) remains unchanged.

The [Scoreboard specification](https://ccmc.gsfc.nasa.gov/CMESB-Earth/v3/api-docs) could not be reopened through the documentation browser on this review. Its previously retained [contract](scoreboard/openapi.json) and [recipe](scoreboard/recipes.py) provide the filter details above. The API directory independently confirms the service, but does not resolve its open response object. Its publication date is unknown. This limitation prevents promoting it to Keep.

DONKI documents contributors from 2010–2020 and M2M from 2020 onward, with the primary catalog changing responsibility in June 2020. These are provenance periods, not proof of earliest event, last available event or continuous coverage. Earliest and latest retrievable CME, notification, simulation and Scoreboard dates, retention commitments, revision retention and gap counts remain unknown for each route. No coverage on the synthetic 2027 night is asserted. Revised catalog entries and today’s backfills are research reconstructions unless original availability is independently retained. Past observations and final event closeout cannot stand in for forecasts available before departure.

## Receipt contract and synthetic decision

Retain catalog, activityID, versionId, analysis and model identifiers, prediction method, impact location, source URL and request filters, response hash, schema version and full raw timestamp strings. Keep submissionTime, messageIssueTime and modelCompletionTime distinct from issue, publication and actual first complete receipt. Missing publication times stay unknown. Retain arrival target, uncertainty if supplied, revision lineage and query completeness. Geographic site and weather ensemble member are inapplicable to Earth arrival context. Two model estimates remain one event with two estimates, never two independent weather members.

The [proof](proof.py) uses only the [synthetic fixture](fixture.json). At 2027-01-10 00:00 UTC, or Jan 9 20:30 America/St_Johns, version 1 received at 23:00 supports research context for both illustrative sites at 02:00 UTC. Its 01:00 and 03:00 arrival estimates bracket the target without promising visibility or a probability. Version 2 first received at 00:10 cannot change the earlier decision. Missing receipt rejects the record. Wrong event identity, non-Earth impact, observed-arrival substitution and an arrival window outside the target are rejected by the added synthetic gate. This window gate is an experiment policy, not a provider expiry rule. A later decision may select version 2. If the primary fails, only the eligible retained version is available, otherwise abstain.

## Adoption and handoff

Use the existing [client comparison](README.md) and local JSON readers in the route recipes. No provider SDK was established, generated clients require envelope validation, and legacy Nasapy compatibility remains unknown. Public interfaces do not establish unrestricted redistribution or a free hosting budget. Provider fees, quotas and entitlement requirements remain unverified. The DONKI guide requests collaboration for event and validation studies and treats products as research quality. Confirm retention and reuse before collection. This review incurred no spend or deployment.

Hand #28 the route dispositions and receipt tests. Reconsider Scoreboard after documented envelope, method identity and original submission/revision preservation are demonstrated. Reconsider legacy only for unique missing coverage with proven migration parity. Keep routes remain conditional on rights and payload validation. Reconsider retained fallback if it lacks complete provenance or the target falls outside its captured context. No evidence here supports local visibility, calibrated percentages or historical completeness. Forward planning must use event-specific arrival times and measured receipt, because no fixed issuance schedule or guaranteed maximum lead was established.
