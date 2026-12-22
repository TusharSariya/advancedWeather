# Station evidence, 22 December 2026

Refs #465. Local implementation and synthetic parsing checks only. No new provider
requests, raw measurements, spending or measured forecast skill. This issue remains
incomplete: a native real observation and its receipt cannot be independently verified.

The [retained visibility audit](../../17-visibility-audit/README.md) establishes
1,437 conservative-QC archive visibility hours (CYYT 719, CYQX 718). Baseline difference:
zero. The archive has no complete receipt timestamp and retains counts rather than
native observations. The [archive follow-up](../../17-visibility-audit/archive-check-2026-12-21.json)
corroborates two missing hours; it supplies no substitute weather values. These are
validation-only records, unusable as historical departure inputs. The existing aviation
XML fixture is synthetic, not a real capture.

## Implemented and reproducible

`PYTHONPATH=poc/map/server python3 -B -m unittest m4.observations.test_observations -v`

The offline TGFTP text subset checks the station and date against DDHHMMZ; preserves
raw AUTO/COR markers without asserting QC; distinguishes zero, unknown and censored
statute-mile visibility; rejects malformed dates, nonfinite coordinates and receipt
before validity. Late and stale status prevent a caller from treating these as current.
Only `available` reports could be considered for departure; availability is still not
instrument validation or a site outcome. Sensor height, release and initialization
remain unknown. Distances use a spherical Earth to both public illustrative anchors.
No parser or UI path performs provider acquisition. The UI shows explicit states for
aviation, ECCC hourly, GHCNh, IGRA and buoys, with no invented station markers.

## Acquisition hold

Candidate TGFTP URL: `https://tgftp.nws.noaa.gov/data/observations/metar/stations/CYYT.TXT`.
One anonymous GET, maximum 65,536 response bytes, no redirects, retries or queries;
no scheduled refresh. Not executed. Exact current availability and Content-Length
have not been checked. The [NWS disclaimer](https://www.weather.gov/disclaimer), read
2026-12-22, allows free use of NWS material but separately limits third-party material.
Canadian-report rights therefore remain unresolved; do not use a blanket NWS grant.

Prefer an ECCC dated SWOB file following the [documented intake](../../source-buoys/swob-download/README.md).
That documentation requires a discovered filename, not a guessed object. No exact
real file is retained. Do not poll directory listings for availability. Root must verify an object supplied
by a documented notification or a verified historical file contract, current ECCC terms,
Content-Length and native QC first. An acquisition CLI cannot truthfully be finalized
before those inputs exist. All live acquisition remains held; the eventual single
manual command must use `m4.cache.manual_acquire`, the shared cache/ledger, an exact
URL allowlist and the smaller 64 KiB cap. Rights, retention and source release are
not inferred. Proposed local retention is one day only after terms review.

Cache reuse and zero hidden fetch behavior of the shared controller are covered by
its own offline tests; no observation capture/cache replay occurred here. Python
standard library is sufficient for the parser; the server uses the existing FastAPI
runtime. No raw trip logs, credentials or private coordinates are included.

## Open evidence and handoff

For #23 and #35: native station rows, instrument heights, native QC, marine platform
coverage, upper-air profile validity and operational complete receipt remain missing.
Neither anchor has a verified current station layer. No December 22 21:30 NST total
cloud comparison is claimed from visibility archives. Real capture, cache replay,
independent native-value verification and shared validity comparison remain acceptance
gaps. Do not close this issue based on synthetic tests.

The retained historical CSV fallback likewise has no verified stable download
operation, native preamble or station-ID crosswalk. No guessed URL was prepared.
The #459 scalar-cell API is not populated by archive counts; it cannot
represent native station flags or unknown receipt as a verified weather cell.

Web build attempted: blocked because local TypeScript executable is absent.
No dependencies installed. Three parser tests pass; UI browser validation is pending.
