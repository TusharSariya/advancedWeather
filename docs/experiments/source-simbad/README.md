# SIMBAD interface research

Checked 2026-12-21 for #71 and #50. Handoff to #19. Prefer Astroquery for object identification and bounded TAP queries, preserving bibliography and coordinate metadata. [TAP contract](tap/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) are the artifacts. All examples are synthetic. No catalogue payload or installed SDK was tested.

The [Astroquery guide](https://astroquery.readthedocs.io/en/latest/simbad/simbad.html) documents object lookup, ADQL and server selection. The primary and Harvard mirror are candidates for equivalent access. Synchronization and historical editions are unverified. An immutable local result with receipt time is the replay baseline. Web display and legacy scripting are discovery aids with no additional verified contract here. No paid, trial or registered enhanced tier was established.

## Client selection

[Astroquery](https://github.com/astropy/astroquery), Python, maintained by the Astropy community, has BSD-3-Clause licensing and active development documentation. Prefer `Simbad.query_object('Vega')` for identification and `Simbad.query_tap` for explicit columns. The methods return Astropy tables, with masks and units. TAP transports VOTable XML. Request additional proper-motion and bibliography fields before propagation. Their exact selected schema and coordinate epoch must be verified. PyVO is a protocol-client candidate, but product-specific parity was not tested. No separate provider SDK was established from the provider and client documentation searched. Pin a release before adoption.

Current client docs describe mirror selection and batching, and warn of temporary blocking at roughly 5–10 queries per second. Treat this as guidance, with enforced quota and reset unverified. Use a bounded query and retained result on outage. Mirror substitution needs identity and field parity checks. Unknown motion stays unknown. No result, ambiguity, overflow or absent epoch requires abstention from propagated target coordinates.

## Cost and mapping

For one lookup let Q be requests including discovery, B response bytes and C local parse CPU. The dry workload is Q requests, B returned bytes and C compute. Thirty daily lookups use 30Q, 30B and 30C. Seven-day retention needs 7B plus provenance. Server bytes scanned, prices, currency, billing eligibility, overages and host egress/storage rates remain unknown. No account requirement was found for the selected public query. Dataset redistribution rights and acknowledgement requirements need verification independently of client licensing. No paid operation was performed.

RA in the selected TAP result is degrees. The acceptance fixture separately tests a declared hour value of 2 becoming 30 degrees. Retain frame, coordinate epoch, angular units, proper-motion units and bibliographic references. The fixture assumes ICRS/J2000.0 explicitly and makes no assertion about a queried star. Coordinates are static catalogue context, with no site/member semantics. #16 release identity needs a retained query, result hash and catalogue metadata. Issue time and provider publication are unknown. Actual receipt is adapter-generated UTC. Validity is tied to coordinate epoch and propagation inputs. A bibliography year cannot establish first availability. Missing receipt remains unknown and a 00:10 receipt is excluded from the 00:00 decision.

Run `python3 -B docs/experiments/source-simbad/proof.py`. Expected and actual checks pass for conversion, epoch retention, ambiguous identity, unknown motion, late/missing receipt, unavailable primary, XML success/empty/error/overflow/malformed cases. Validate the service with `python -B scripts/source_contracts/validate.py docs/experiments/source-simbad/tap`. Real SDK metadata preservation, full VOTable binary encodings, mirror parity, catalogue history and propagation accuracy remain untested.

## Availability extension

Keep SIMBAD for target catalogue context. Defer mirror substitution until timing and field parity are verified. The [availability review](availability.md) covers cadence, epoch, history and future-use limits. [Dispositions](dispositions.csv) preserve all four existing routes. The extended [proof](proof.py) checks strict receipt replay and recommendation integrity offline.

## Remediation evidence, 2026-12-21

The following matrix records documentation evidence checked on this date. Versions identify documentation builds observed during this review, with compatibility testing still pending.

| Route | Client and maintainer | Maintenance and licence evidence | Authentication, costs and coverage |
|---|---|---|---|
| object-client | Python Astroquery, Astropy community | [Repository](https://github.com/astropy/astroquery) identifies maintainers Adam Ginsburg and Brigitta Sipőcz and BSD-3-Clause. [Guide](https://astroquery.readthedocs.io/en/latest/simbad/simbad.html) displayed 0.4.13.dev61 | Anonymous selected profile, no billing account evidenced. Client licence has no usage tariff. User compute/storage unknown. `query_object` handles identification, requested fields still need validation |
| tap-sync | Python Astroquery or PyVO, Astropy community | Above Astroquery evidence. [PyVO repository](https://github.com/astropy/pyvo) gives BSD-3-Clause and development testing guidance. [DAL documentation](https://pyvo.readthedocs.io/en/latest/dal/index.html) displayed 1.10.1.dev11 | Anonymous selected TAP profile. `Simbad.query_tap` or `TAPService.run_sync` acquires results. No client tariff, service and hosting charges unverified. PyVO is a protocol alternative with untested SIMBAD parity |
| harvard-mirror | Astroquery server selection | Same Astroquery evidence | Anonymous candidate. Same client terms, mirror capacity and charges unknown. No automatic substitution until metadata and identity parity pass |
| local-cache | Python standard-library ElementTree in this fixture, Astropy VOTable parser for future adoption | Local checked-in recipe. [Astropy parser docs](https://docs.astropy.org/en/stable/io/votable/index.html) displayed 8.0.3 | No network authentication or API cost applies to local reading. CPU and disk costs depend on host. Fixture reader supports TABLEDATA only. Astropy adoption remains deferred |

The search covered the SIMBAD client guide, Astroquery and PyVO repositories and VOTable parser documentation. No separate provider-specific or generated client was identified in that bounded search. This does not establish absence across all registries. Prefer Astroquery for acquisition and retain the native VOTable alongside table values. Astropy parser documentation describes preservation of VOTable metadata that can be lost when converting to a generic table.

The existing `query_with_client()` is a minimal identity-query recipe. It does not establish propagation readiness. Before any operational propagation, use documented field discovery to verify and request proper-motion, coordinate bibliography and coordinate metadata in addition to `main_id`, `ra` and `dec`. Record the exact selected schema and reject absent frame, epoch, units or motion. Exact live field discovery remains unexecuted. A fixed bibliography year must not become an epoch or receipt time.

`read_record()` now retains every FIELD attribute, PARAM attribute, INFO status, native cell text and the original XML. The old `read()` remains a rows-only convenience for existing examples. The proof checks degree units and datatypes, synthetic frame/epoch PARAM preservation, and missing units remaining absent. Native bibliography and proper-motion columns will be retained without inferred semantics when supplied. This is a preservation test, with absent metadata requiring abstention. Error and overflow responses still raise before use.

## Comparable dry budgets

All quantities below are symbolic estimates checked 2026-12-21. Let D be discovery requests and H their bytes, B the complete query result including metadata, C parse CPU time, and M provenance bytes per retained result. B, H, D and C require measurement. No provider payload was fetched. Costs in currency are unknown, with no verified price date or overage tariff. Anonymous access supplies no guaranteed free billing tier.

| Route | One lookup requests and returned bytes | Thirty daily lookups | Seven-day retained bytes | Bytes read, compute, egress and quota |
|---|---|---|---|---|
| object-client | 1+D, B+H | 30(1+D), 30(B+H), 30C | 7(B+M)+H if discovery retained once | Server scan unknown, local read B, client egress request bytes unknown. Approximate 5–10 queries/s client guidance, reset/enforcement unknown |
| tap-sync | 1+D, B+H, no polling for sync | 30(1+D), 30(B+H), 30C | 7(B+M)+H | MAXREC bounds rows, not transfer size or server scan. Host rates unknown. Overflow causes abstention |
| harvard-mirror | 1+D for a direct attempt, B+H | 30(1+D), 30(B+H), 30C | 7(B+M)+H | Same accounting variables, mirror quotas unknown. If primary is tried first, add its failed requests and transferred bytes |
| local-cache | 0 remote requests, 0 remote bytes, B local read | 0 remote requests, 30B local reads, 30C | B+M for one immutable retained result, or 7(B+M) for daily versions | Network fees, account, quotas, currency and reset inapplicable. Disk and CPU host rates unknown |

Seven-day retention is a workload assumption, conditional on rights. Client licensing does not grant catalogue redistribution rights. Cache validity requires retained identity, edition and receipt, with no refresh implied by offline reads. Timeouts, throttling and unavailable routes abstain unless a suitable retained result exists. No automatic paid overage or enhanced tier was verified.

## Complete #16 disposition

| Contract fields | SIMBAD disposition and gap |
|---|---|
| schema_version, policy_version, snapshot_id | Adapter-generated immutable identifiers, absent from native rows |
| kind | Static catalogue context has no permitted value in #16's forecast/observation enum. Contract extension required, no coercion |
| provider, product, product_version | CDS/SIMBAD known context, native catalogue edition may be unknown. Record server and query |
| grid | Celestial frame/epoch retained separately. Terrestrial CRS, vertical datum, height convention and site footprint are inapplicable |
| run, member | No forecast run or ensemble member. Explicit inapplicable states need contract support |
| variable, units | Native FIELD names, units and datatypes retained. Missing attributes stay missing. Versioned normalized names are adapter work |
| valid | Coordinate epoch is not a UTC forecast interval. Propagation needs motion and epoch semantics, mapping unresolved |
| issued, published | Unknown for mutable response. Bibliography and retrieval cannot establish release |
| received | Adapter records first complete receipt with original UTC text, offset, conversion policy and evidence. Missing historical receipt stays unknown |
| revision | Provider order unknown. Hash changes alone establish different content, not ordered revisions |
| content_id, checksum | Adapter records retained representation and digest, absent natively |
| flags | Adapter records ambiguity, missing motion/units/epoch, overflow and unavailable publication |
| rights, retention | Catalogue licence/acknowledgement and permitted retention unresolved, record retrieval date and explicit unknown permissions |
| receipt_event | Adapter-generated append-only event, absent natively |
| decision | Adapter freezes cutoff, requested target/fields, chosen IDs, exclusions, policy, software and manifest. Existing fixture is a selection example, not a complete ingestion record |

Expected and observed remediation checks pass for metadata preservation and all prior identity, error, overflow and replay cases. No catalogue query or installed-client parity test was performed.
