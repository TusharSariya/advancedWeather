# M4 database-first cache (#458)

Offline implementation, 2026-12-22. No provider acquisition was executed. All
payloads are synthetic. M3 packages are unchanged; this adds a separate indexed
SQLite store with normalized UTC keys and complete-receipt timestamps. Initialization,
release (nullable), validity and receipt remain separate. Revision-specific lookup
and receipt cutoff preserve late corrections without overwriting prior revisions.

Run from repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest m4.cache.test_cache -v
git diff --check
```

Eleven offline checks pass (including inherited cache cases): two processes and a reopened cache fetch once; failed fetch
rolls back; corruption fails closed; expired and post-cutoff records are unavailable;
revision lookup, region-scoped deletion and source revocation behave as expected.
Reads never acquire or fall back offline. SQLite BEGIN IMMEDIATE serializes all
acquisition, including across processes, and commits payload and digest together.
This favors correctness over parallel throughput. Rights and expiry accompany each
record. Revocation removes source rows and blocks future acquisition. Deletion is
logical SQLite deletion, not forensic erasure of disk blocks or backups.

`m4.cache` exposes `Key`, `Cache`, `campaign_cache`, and `manual_acquire`.
Fixture stores use explicit temporary paths. The campaign cache is fixed outside
Git at `~/.local/state/advancedWeather/m4-cache.sqlite`; the transport uses the
separate #457 campaign ledger. No ledger bootstrap occurs implicitly. A main-thread SIGALRM encloses all
network work, including DNS; non-main-thread acquisition fails closed. Metadata
checksums detect accidental edits to keys, rights, receipt and expiry; they do not
provide adversarial authentication. `catalogue(source=, limit=, after=)` scans
bounded indexed metadata pages without loading payloads. Manual
transport requires an exact reviewed HTTPS URL allowlist and free storage rights;
there is no default enabled endpoint. It disables redirects, queries, credentials,
proxies and retries, validates response headers and caps body reads against the
remaining shared session. Failed or uncertain transfers keep the full reserved
bytes and stop ledger admission rather than refunding guessed consumption.

Measured provider requests: 0. Provider bytes: 0. Cost: USD 0. Fixture payload:
7 bytes. Python standard-library implementation. Retention is caller-supplied
expiry, checked on reads and acquisition; expired rows remain until scoped deletion.

Open evidence gaps: no real capture, field validation, provider rights review, or
real network transport validation. The fake matrix covers success, cache reuse,
short bodies, redirects, errors, absent/oversized/duplicate length, encoding,
whole-operation timeout, unapproved URLs and queries. Caller-supplied allowlists and rights are review inputs,
not independent proof of provider permission. Cache deletion cannot restore ledger
headroom. The existing M3 package store remains read-only and is not migrated.
