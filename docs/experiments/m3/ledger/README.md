# Capture ledger and offline cost reconciliation (#396)

Evidence date: 2026-12-22 UTC. Inputs are the approved #370 manifest and retained local package, with the #391 disconnected-bundle result. No new acquisition occurred. Data Source: Environment and Climate Change Canada. This is accounting and replay evidence, not forecast accuracy or calibration.

Run from a clean checkout (standard-library Python 3):

```sh
python3 -B docs/experiments/m3/ledger/proof.py
python3 -B docs/experiments/m3/ledger/proof.py --real
```

The first command checks the reviewed public metadata and 12 deliberately altered synthetic cases, asserting the specific rejection reason for request and response-byte caps, mismatched totals, HTTP duration cap, unexplained purpose, failed or incomplete response, unknown or nonzero price, expiry, denied rights and changed URL. Explicit accounting and permission checks run before a pinned digest of the reviewed metadata. Editing only the ledger therefore cannot redefine accepted evidence. This is a strict audit of this session, not a generic validator for future captures. The elapsed check bounds aggregate HTTP time only; it cannot recover the missing full-session wall time. The second requires the permitted external store at `~/.advancedWeather/m3`. It copies that store into a managed temporary directory before constructing PackageStore, disables socket creation, measures three first opens of separate copies and three immediate repeat opens, and deletes only a copied package. It checks blob removal, idempotent deletion, survival of an unrelated sentinel, temporary-directory cleanup and byte-for-byte unchanged original files. It never reconstructs missing private inputs through downloads. Both commands passed.

## All six requests

The [reviewed ledger](ledger.json) contains exact public URLs, status, durations, purpose, hashes, times, rights and sizes. All returned 200 complete; discovery 0, retries 0, terms 2, data 4. No unaccounted requests occur in the retained capture log.

| Purpose | Response bytes | HTTP seconds |
|---|---:|---:|
| Licence | 5,169 | 0.407812875 |
| Usage policy | 3,909 | 0.429778959 |
| TCDC lead 024 | 3,033,202 | 0.683554625 |
| TCDC lead 025 | 3,031,444 | 0.616824584 |
| TCDC lead 026 | 3,041,183 | 0.720084750 |
| TCDC lead 027 | 3,052,435 | 0.688542750 |

Six of twelve allowed requests; four of four data attempts; 12,167,342 of 33,554,432 allowed response bytes. Aggregate HTTP duration is 3.546599 seconds. The capture report records sealing within the 180-second alarm; exact end-to-end wall time including manual review was not retained and is unknown. HTTP time alone does not prove that limit. Source initialization is 00:00 UTC; complete receipt 10:14:37.210127 UTC; sealing 10:14:43.616568 UTC. Initialization-to-receipt age is 10:14:37.210127. Actual publication and issue times, and publication latency, are unknown. Validity is December 23 00–03 UTC, December 22 20:30–23:30 America/St_Johns.

Scope #370 provider/cloud spend is verified $0 against the total authorized $20 ceiling, based on the retained free ad hoc HTTPS terms, anonymous requests and no paid endpoint/account operation. This does not establish the entire project's remaining budget. Existing local hardware/storage costs have no measured tariff. The separate legacy #30 anonymous HTTP 404 consumed 1,020 response bytes and $0; it is not a seventh #370 request or successful source coverage. No monthly extrapolation is measured here.

## Replay measurements and retention

[Raw measured samples and environment](results.json): macOS 27.0.1 arm64, Python 3.15.2. First-open median/max 0.000759/0.000949 seconds; repeat-open median/max 0.000473/0.000538 seconds. “Cold” means a newly instantiated store on a separate copied directory; operating-system caches were not flushed, process startup and copy time are excluded. These are application opens, not disk-cold or browser latency measurements.

Six retained objects occupy 854,659 bytes; complete store files occupy 876,644 logical bytes (not allocated filesystem blocks). Replay measured zero socket attempts and zero response bytes. Relative to the measured original acquisition, reopening locally avoids 12,167,342 response bytes per equivalent recapture (12,158,264 forecast bytes and 9,078 terms bytes); this is an accounting difference, not a second measured download or projected monthly saving. Six timed opens do not authorize six recaptures. Socket denial covers this process, not an OS network namespace.

The [intake rights matrix](../intake/README.md) and [capture evidence](../capture/README.md) remain authoritative. Licence heading v2.1.1 (versioning paragraph v2.1), dated August 2026, permits eligible attributed derivatives; retained licence and usage-policy hashes are in the ledger. The derivative, minimal manifest and applicable terms have `expires_at: null`, retained until explicit removal or rights change. This is not permission for every upstream artifact to persist indefinitely.

Optional original grids expire 2026-12-29T10:14:37.210127Z (December 29 06:44:37.210127 local); partials are deleted immediately. Transient debug logs expire no later than 2027-01-21T10:14:43.616568Z (January 21 06:44:43.616568 local), using sealing as session-end evidence. Persistent minimal capture accounting is distinct from debug logs. No originals exist in the audited store; this work does not inspect or erase unrelated locations, backups or sync copies. It does not claim forensic deletion. No renders were produced. Future expired or revoked artifacts must fail before replay; the synthetic expiry test proves rejection, not provider-policy monitoring.

Handoff to M3.8.5: public accounting can be reproduced from checkout; real measured replay additionally needs the retained permitted package. Exact capture wall time and independent billing statements are unavailable; the cost basis is the documented free service, not an invoice. The strict ledger audit cannot detect requests omitted from all source records or independently verify historical authorization. Retention outside the audited store remains unverified.
