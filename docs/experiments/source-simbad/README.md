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
