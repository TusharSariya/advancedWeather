# MPC availability and route review

Keep MPC as a candidate for versioned orbital context. Defer bulk catalogue adoption and use retained solutions as a conditional fallback. Prune direct local-pointing and weather-forecast uses because orbital elements supply neither. These recommendations for #73 and #19 do not authorize collection. Checked 2026-12-21 using public documentation only, with no payload requests or measured skill.

## What future information exists?

The [orbit tutorial](https://docs.minorplanetcenter.net/tutorials/notebooks/mpc_tutorial_api_orbits/) describes best-fit elements, covariance and physical parameters used as inputs to propagation. This is evolving orbital context, not a forecast grid, nowcast or event schedule. No fixed future horizon or valid-time step is promised for these routes. The usable propagation interval depends on the object's arc, uncertainty, dynamics and required pointing accuracy. A mean motion is not a forecast timestep. H and G do not guarantee visual detection.

| Existing route | Recommendation and purpose | Cadence and delivery | History and backfill |
|---|---|---|---|
| orbit-query, anonymous candidate | Keep for one-object orbital context research | Query returns a solution. Initialization cycles, issue frequency, scheduled publication times and actual delivery lag are undocumented in the checked API reference. Measure receipt separately. | GET `/api/get-orb` with JSON `desig` selects one designation, not an as-of date. No historical-vintage parameter is documented. Current output cannot recover an earlier received solution. |
| catalogue, unknown access | Deferred for bulk orbital context | Selected edition and delivery schedule remain unverified. No established new-edition frequency, clock time or latency. | Export layout exists, but the existing row's evolving JSON version cannot be assumed to describe a legacy fixed-width file. Exact versioned backfill URL, archive dates, retention and gaps remain unverified. |
| retained-solutions, local | Fallback for evidenced orbital replay | Capture cadence is an adapter choice. Store actual first complete receipt and original bytes. No provider delivery SLA follows from a local cache. | Retrieve a retained original by designation, revision and provenance, then apply the decision cutoff. Coverage starts with the first evidenced retained record and ends with the last. There is no real cache in this experiment. |

For all three routes, earliest and latest documented archive editions and guaranteed retention are unknown. Observation arc dates and orbital epoch do not bound a forecast archive. Re-fitting old observations today produces a reconstruction, not the orbit available then. A later corrected solution must remain a separate revision. Neither an observational archive nor a regenerated ephemeris supplies missing receipt evidence.

## Primary evidence and format limits

All references below were checked on 2026-12-21. Their rendered pages provide no publication date, so that date remains unknown rather than being replaced by the audit date.

The [API reference](https://docs.minorplanetcenter.net/mpc-ops-docs/apis/get-orb/) documents single-designation GET queries and an `mpc_orb` JSON response. Its example uses Python Requests, which handles transport but not native orbital validation. Preserve designation aliases and resolved object identity. No archive selection, publication clock, quota reset or retention guarantee is established by this reference.

The [JSON format guide](https://docs.minorplanetcenter.net/mpc-ops-docs/orbits/mpc-orb-json/) documents provider-maintained `mpc_orb` parsing and validation and warns that 0.x schemas can change. Pin the schema and parser version. The [existing contract](orbits/README.md) pins a v0.7 subset and preserves native epoch scale and CAR units. It is incomplete for propagation. A parser is not a retrieval SDK or proof of live access.

The [minor-planet export specification](https://docs.minorplanetcenter.net/mpc-ops-docs/orbits/minor-planet-orbit-format/) documents packed identity, a TT epoch, heliocentric elements, observation counts, arc length or first/last observation years, and last included observation date. Those fields do not establish release or receipt time. This provides layout evidence that was missing in the earlier report, but does not verify the selected catalogue delivery route or equivalence to JSON covariance. Comet and satellite layouts are separate products and are not silently covered by this minor-planet layout. The [orbit index](https://docs.minorplanetcenter.net/mpc-ops-docs/orbits/) identifies ele220 as internal and deprecated. Do not select it as a new baseline.

Anonymous access is still a candidate designation in the original route table, not a verified entitlement. Fees, rate limits, rights to store and redistribute, billing requirements and archive access terms remain unverified. Local retention is conditional on rights. The [existing dry estimates](README.md) remain applicable, with unknown byte sizes and prices. No paid or registered tier was demonstrated by this review.

## Synthetic two-site decision

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare illustrative St. John's at −52.71, 47.56 with Whitbourne at −53.55, 47.42 for the same 02:00 UTC target. The [fixture](fixture.json) invents solution A released and received at 23:00 and B released and received at 00:10. Both share an epoch. A is eligible at midnight and B is not. Missing receipt excludes A too. These dates are not claims of actual 2027 coverage.

The [proof](proof.py) retains the original tests and adds [availability checks](availability_check.py). A wrong designation cannot replace the requested object. An epoch shared by two versions cannot make the later version timely. A cached solution can serve the orbital-context comparison during outage or quota exhaustion only when its identity and timing qualify. No eligible cache means abstention. Neither version supplies site altitude or azimuth. No stale-age threshold is invented here, and even timely context remains inappropriate for direct pointing until a validated propagation and uncertainty policy exists.

Record source URL, response provenance, resolved identity and aliases, schema version, original bytes, revision, evidenced issue/publication, actual first complete receipt, native epoch with time scale, frame, units, arc and covariance. Keep unknown publication or receipt unknown. For derived geometry also retain propagation software, validity interval, Earth-orientation inputs and each observer site. Ensemble member is inapplicable to the source orbit. Never substitute epoch for publication or infer a validity window from observation arc alone.

## Handoff and pruning decision

The [dispositions](dispositions.csv) cover all three [route keys](routes.csv), including the corrected synthetic retained-solution version, with one Keep, one Deferred and one Fallback. Keep the API candidate because it is the simplest documented single-object interface. Reconsider adoption after full schema, rights, delivery and uncertainty checks. Defer catalogue work until a specific bulk need, versioned URL, format and retention evidence justify it. Retain the cache fallback only with proven identity, rights and receipt history. Reconsider historical replay coverage only after actual retained editions or an authoritative as-issued archive are demonstrated. No mirror counts as independent evidence.

For #19 and #50, run `python3 -B docs/experiments/source-mpc/proof.py`. Expected and observed results include all previous checks, route parity and negative mutations, missing and late receipt rejection, wrong-object rejection and an unchanged earlier decision after adding B. Entire-proof execution also passes with disposition rows reversed. Implementation and field validation remain separate work. MPC provides no guaranteed number of hours ahead for the proposed observing window.
