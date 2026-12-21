# CelesTrak availability review

**Keep structured GP elements for satellite geometry research.** Checked 2026-12-21 for #76 and #19. Prune legacy TLE from the long-identifier use case. No route supplies weather, optical success probabilities or a ready-made local pass. [Recommendations](dispositions.csv) cover all five unchanged [routes](routes.csv).

## Forward coverage

GP contains fitted orbital elements. Future positions require propagation, rather than selecting a forecast lead. There is no provider-guaranteed forward horizon or fixed valid-time step established here. The [Skyfield guide](https://rhodesmill.org/skyfield/earth-satellites.html), publication date not stated, checked 2026-12-21, warns that elements may be useful only within a couple of weeks of epoch. This is not a safe operational age limit. Maneuvers and decay can invalidate a prediction sooner. A client chooses sampling times and must validate errors and site geometry.

The [usage policy](https://celestrak.org/usage-policy.php), published 2026-05-15 and updated 2026-11-16, describes GP updates every two hours. This is service refresh cadence, not a promise of a new orbit for each object. UTC release phase, per-object initialization cadence and delivery lag are unknown. Epoch is a reference instant, not release or receipt. Download once per update and only when needed. Directory checks are limited to hourly. Non-200 responses require stopping and investigation, with at least 15 minutes stopped for server errors. The policy describes freely available data, but does not settle redistribution rights, storage costs or a paid service entitlement.

## Route decisions and backfill

| Route | Recommendation and purpose | Historical route and limits | Reconsideration |
|---|---|---|---|
| Single JSON/CSV | Keep for identified objects, prefer explicit CSV | `gp.php?CATNR=<id>&FORMAT=CSV` returns current elements, not a dated forecast vintage | Change if receipt capture or propagation cannot preserve identity |
| GROUP JSON/CSV | Keep for a required multi-object list | `gp.php?GROUP=<group>&FORMAT=CSV` shares the same elements, with changing membership | Prune if single-object retrieval meets the entire need |
| Legacy TLE | Rejected for identifiers above 99999 | Fixed-width identity cannot represent this study's synthetic 100123 | Reconsider only a separate five-digit compatibility use |
| First/last | Historical only for boundary context | `gp-first.php?CATNR=<id>&FORMAT=CSV` and `gp-last.php?CATNR=<id>&FORMAT=CSV` identify boundary sets, not an intervening series | Require documented full vintage archive before replay use |
| Local cache | Fallback for eligible retained elements | Read exact retained bytes plus receipt ledger, never reconstruct receipt from epoch | Reconsider if rights or complete provenance cannot be established |

The [GP format guide](https://celestrak.org/NORAD/documentation/gp-data-formats.php), published 2020-05-27 and updated 2026-06-23, documents these queries and OMM fields. JSON/CSV omit redundant Earth, TEME, UTC and SGP4 metadata. XML/KVN differ in mandatory-field representation and remain outside the tested reader. Specify the format explicitly. CSV became the default on 2026-05-09. The current banner dates exhaustion of five-digit IDs to 2026-07-11. Older assurances about fixed links therefore cannot establish present legacy availability.

No earliest/latest complete historical date, retention guarantee or gap-free element series was established. The [historical archive page](https://celestrak.org/NORAD/archives/) was intermittently inaccessible during this check. First/last documentation gives a 2024-08-16 launch example, not an archive start date. These are historical orbit solutions fitted from observations, not raw observations or stored local event predictions. Backfilled elements can support retrospective propagation, but cannot establish what this application received before departure. Exact replay requires its own retained version and receipt evidence. Local retention begins with authorized capture, which has not occurred.

## Synthetic decision and evidence

At 2027-01-10 00:00 UTC, target 02:00 UTC, the [fixture](fixture.json) has synthetic object 100123 at epoch January 9 12:00, received at 23:00. It is eligible under the proof's invented one-day age gate. Both St. John's (−52.71, 47.56) and Whitbourne (−53.55, 47.42) use the same selected elements. No site-dependent pass is calculated. The target is fourteen hours after epoch and two after departure, neither of which establishes accuracy.

The [proof](proof.py) tests a numerical revision received at 00:10. Adding it leaves the midnight choice unchanged, while a later cutoff selects it. Missing receipt, stale epoch and wrong identifier abstain. JSON and CSV remain one equivalent element set. An unavailable primary may use only an eligible cache. These are synthetic selection tests, not live retrieval, propagation or field validation.

For #19 retain raw bytes, query and format, full identifier, epoch, numerical elements, declared frame and time scale, provider release when known, actual first complete receipt, revision identity and parsing version. Record the decision cutoff and propagation version, target interval, both observer coordinates and sampled output times separately. Site and ensemble member do not belong to the element set. Missing publication stays unknown. Never use ELEMENT_SET_NO alone as revision identity.

Use the existing [GP contract and SDK mapping](gp/README.md). Skyfield `EarthSatellite.from_omm` reads retained structured fields, while retrieval and immutable receipt capture are separate work. No dependency was installed. #19 must verify runtime propagation, error handling, age limits and rights before operational use. Receipt completeness or a verified historical vintage service could change the replay recommendation. Until then CelesTrak offers future geometry inputs with a two-hour service refresh, not a guaranteed forecast horizon.
