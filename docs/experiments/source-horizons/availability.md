# Horizons availability review

Keep Horizons for future topocentric geometry. Checked 2026-12-21 for #53 and the #18 handoff. It predicts where a target will appear, not cloud, seeing or successful observation. Prune duplicate automated collection through multiple interfaces. Keep the file route as an input-size fallback and the interactive route for manual checks. [Recommendations](dispositions.csv) join every existing [route](routes.csv), including the local proof.

| Route | Decision and purpose | Coverage and reconsideration |
|---|---|---|
| Query API 1.3, anonymous | Keep for observer geometry through Astroquery | Primary for target 599 at coord@399. Reconsider if raw provenance cannot be retained or required epochs fail. |
| File API 1.0, anonymous | Fallback for long batch inputs | Same calculation backend, not independent evidence or an outage escape. Reconsider when query input size becomes a demonstrated constraint. |
| Interactive, anonymous | Fallback for manual cross-check | Export complete settings and report. Reconsider automation only with a documented supported interface. |
| Local fixture-v1 | Keep for offline receipt checks | No real ephemeris coverage. Reconsider when the geometry contract changes. |

## Future and historical time

All external routes calculate observer tables on demand. Quantity 4 supplies azimuth and elevation in degrees with AIRLESS selected here. Output step size is requested, not a publication cadence. Our contracts use one-hour sampling through 02:00 UTC. Horizon limits depend on target and underlying solution. No forecast initialization cycle, scheduled delivery deadline or guaranteed response latency was established. Actual complete receipt must be measured by the caller. The [query documentation](https://ssd-api.jpl.nasa.gov/doc/horizons.html) labels API 1.3 as June 2025 and documents JSON or text responses. This version identifies an interface, not an orbit vintage.

The [manual](https://ssd.jpl.nasa.gov/horizons/manual.html), version 4.98e dated 2026-08-25, describes daily Earth-orientation updates and hourly small-body solution updates. Planet-center coverage is shorter than barycenter coverage. Its Jupiter 1600–2500 span is an example, not verified current bounds for 599. Its general barycenter range of 9999 BC–AD 9999 cannot be assigned to 599. Changing target 599 to barycenter 5 to obtain longer coverage changes identity and is unacceptable for this contract. These are evolving calculations rather than archived weather forecast runs.

The [time-span page](https://ssd.jpl.nasa.gov/horizons/time_spans.html) reports bounds in TDB, not UTC. Checked 2026-12-21, its rendered text exposed template placeholders rather than populated body intervals. Its publication date is unstated. Exact earliest/latest current epochs for 599 therefore remain unverified. No request was made to populate the table. Historical calculation coverage is distinct from retention of old outputs. No archive of all historical solution editions, retention guarantee, complete revision history or gap list was established for any route. The [news page](https://ssd.jpl.nasa.gov/horizons/news.html) remained at Loading in the documentation reader, so no chronology is inferred from it.

## Backfill and provenance

For retrospective geometry, use GET `/api/horizons.api` with `COMMAND='599'`, `CENTER='coord@399'`, explicit `SITE_COORD`, `EPHEM_TYPE='OBSERVER'`, `QUANTITIES='4'`, `APPARENT='AIRLESS'`, and the historical `START_TIME`, `STOP_TIME`, `STEP_SIZE`. See the [query contract](query-api/README.md). This recomputes past epochs using the available model. It does not prove what could have been received before a past decision. It is neither a past observation nor an as-issued forecast archive.

The [file API documentation](https://ssd-api.jpl.nasa.gov/doc/horizons_file.html), version 1.0 dated July 2021, describes POST `/api/horizons_file.api` with multipart input beginning `!$$SOF`. Use the same settings via [file input](file-api/input.txt), retaining `TABLE_TYPE='OBSERVER'`. Both APIs return native text within the JSON result when JSON is selected. The interactive route requires the equivalent complete manual export. None supplies an independent historical vintage selector verified here.

Astroquery retrieval and raw response retention are described in the [SDK review](research.md) and [query guide](query-api/README.md). The file route has a documented Python requests example, not a verified product SDK. The [local reader](native.py) handles reduced synthetic reports only. Anonymous access has no advertised provider fee, but host, storage and egress costs remain separate. Numeric quota, retention and redistribution rights remain unresolved in the existing [cost and rights review](research.md). A second interface must not bypass a throttle.

For future authorized capture retain request settings, resolved target, site longitude/latitude/height and units, time scale, validity grid, AIRLESS convention, complete raw header and table, API signature, model and solution identifiers where supplied, Earth-orientation provenance where supplied, and a payload identity. Record provider issue and release separately as unknown when absent. Record first complete receipt, subsequent revisions and the decision cutoff. A request time or current recalculation cannot replace missing receipt. Ensemble member is inapplicable. Capture must not fabricate a release cycle or a model version from the API version.

## Synthetic departure test

At 2027-01-10 00:00 UTC, Jan 9 20:30 in America/St_Johns, compare both sites for 02:00 UTC. The [fixture](fixture.json) supplies invented St. John's geometry and receipt A at 23:50 UTC. The new [availability checks](availability_check.py) create a separate invented Whitbourne record at (-53.55, 47.42, 0.05 km), with deliberately different angles. These are test values, not a claim of coverage on that night.

| Candidate | Expected result at midnight |
|---|---|
| Complete A at each matching site, received 23:50 | Eligible for synthetic comparison |
| B received 00:10, or receipt absent | Excluded, earlier choice unchanged |
| Only St. John's result supplied for Whitbourne | Withhold two-site comparison |
| Table for yesterday rather than required epochs | Excluded even with early receipt |
| Empty report, wrong target, geocentric center or wrong angle convention | Excluded |

The proof also selects the later revision at the later cutoff. No arbitrary maximum age is invented for geometry. A cached result needs matching validity and provenance, and a changed underlying solution needs explicit revision handling. On 429 or 503 use only an eligible retained calculation or abstain. #18 should decide the production geometry contract and parser validation, and #16 should preserve receipt and revision evidence. Reconsider historical replay only when retained original reports and receipt evidence exist. No real SDK call, archive completeness, observational truth or forecast skill was tested.
