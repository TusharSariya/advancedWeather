# WN3 bounded extraction readiness (#460)

2026-12-22: offline implementation only. Real acceptance remains blocked.
The [official access guide](https://developers.google.com/weathernext/guides/gcs)
identifies both full ensemble buckets as Requester Pays. The anonymous free-only
grant therefore does not permit even their metadata reads. No provider requests,
bytes, billing, credentials or campaign ledger writes occurred in this experiment.
Statistics are a separate capability and cannot substitute for 64 member paths.

The local decoder handles eight native surface fields, three consecutive hourly
leads, 64 ordered member identities and paired illustrative St. John's/Whitbourne
cells. It validates readiness, coordinate order, dimensions, finite values and
native 0–1 cloud scale. Units and coordinate encodings must still be verified
against real array metadata before use. It expects normalized hourly lead values;
raw CF duration coordinates need a reviewed conversion before this interface.
It uses a local-only Zarr store and has no acquisition fallback. Synthetic tests
use a direct NumPy oracle, not an independent real-data decoder.

## Proposed manual acquisition, currently held

Target canonical ensemble `res_0p1`, initialization 2026-12-22 00Z, leads 24–26.
The middle hour is 2026-12-23 01Z, December 22 21:30 America/St_Johns, matching
the M3 reference. Preserve provider release and complete receipt separately.
Do not infer release from initialization or array shape. Require the group's
success sentinel, matching initialization, `is_processed`, and sufficient
`max_lead_hours`; latest-run or summary fallback is forbidden.

After separate billing/access authorization, first inventory metadata requests
and reserve each through `m4.budget`. Read through `m4.cache` only; replay cache
misses must stop, never fetch. Retain restricted payloads outside Git with explicit
rights and expiry. No retention or redistribution permission is established here.
Use one session, at most 32 requests, 256 MiB and 180 seconds including metadata,
discovery and retries. These ceilings do not establish that the extract fits.

Inspect actual Zarr v3 codec metadata; do not guess chunk or shard dimensions.
For indexed shards, calculate index size from chunks-per-shard times 16 bytes,
plus the declared checksum overhead. Fetch the exact start/end index range using
a generation-pinned object size. Validate its checksum with the declared codec.
For each selected inner chunk decode offset/length, reject missing uint64 markers,
index overlap and out-of-object ranges. `chunk_range` checks these bounds; it does
not decode indexes or implement transport. Deduplicate paired-site chunks and
reserve the aggregate request/byte plan before any payload access. Stop if the
remaining cap cannot cover all eight fields and all members.

Existing shared transport lacks Range support. Before capture it must enforce
206, exact Content-Range, object generation and size, no redirects, body caps and
the shared deadline. Call `Ledger.guard_response(expected_range=...)` before
reading bodies; reject a 200/full-object response. This component does not alter
shared transport or open production ledgers.

## Verification and remaining gaps

Run from repository root:

```sh
PYTHONPATH=poc/map/server /tmp/aw15-py313/bin/python -m unittest m4.wn3.test_wn3 -v
```

Environment: Python 3.13, Zarr 3.1.5, NumPy 2.5.5. Three fixture tests exercise all
field values against NumPy, shuffled member expectations, stale initialization,
incomplete readiness, missing cloud values and invalid ranges. No measured M3
baseline differences or forecast skill are available.

For genuine second-decoder evidence use TensorStore on the same retained local
Zarr objects (no GCS driver), compare metadata shapes and every selected value
with Zarr Python. Record both versions and tolerances. Xarray using Zarr Python
is not independent codec evidence. This strategy has not been executed. Native
sharding codecs, raw time encoding, missing objects, real scale metadata, cache
replay/cost evidence and real decoder agreement remain acceptance gaps.

References reviewed 2026-12-22: [field names and units](https://developers.google.com/weathernext/guides/models),
[Zarr indexed sharding specification](https://zarr-specs.readthedocs.io/en/latest/v3/codecs/sharding-indexed/index.html).
Prior source inventory audit dates are unchanged; no provider coverage was added.

## Offline permission-gated transport extension

The subsequent implementation adds `decode_index` for the standard little-endian
uint64 index plus CRC32C profile, selected inner-chunk range mapping and deduplication
through equal ranges, and `decode_raw_chunk` for uncompressed float32 bytes. These
profiles must match actual declared codecs; compressed real chunks remain unsupported
by this independent raw decoder. The native local Zarr reader supports its installed
codecs. A stdlib `struct` reader independently verifies representative raw synthetic
chunk values; this is not real-provider decoder agreement.

`read_range` now provides an injected two-phase response protocol with an explicit
permission gate, cache reuse, ledger reservation, exact range and generation checks,
header validation before body reads, a whole-session alarm, and bounded body reads.
The injected reader must enforce socket timeout and close responses on context exit;
there is no network reader included. The operator must open the one shared product
session with 32 attempts, 256 MiB, 180 seconds before metadata acquisition, and include
all discovery in that same ledger. The adapter never opens or resets a session.
Rejected responses stop the ledger without refund. Offline fixtures demonstrate a
second read from cache without invoking transport and rejection of full/oversized
response headers before consuming a body. Five tests now pass.

`display_pair` projects a selected member/hour to the #459 cell schema; native cloud
fraction is multiplied by 100 only at this boundary, and longitude becomes signed.
It does not publish or create cache entries. A caller must retain native axes and
verified cache identity (initialization, validity, revision, member and field) when
writing the display representation. Real provenance remains blocked as above.

### Review hardening

The range adapter is now **simulation-only**: it accepts exactly the built-in
in-memory `FixtureReader`, rejects arbitrary callbacks and the campaign ledger,
and requires separate explicit zero-cost fixture attestations. It is not a
production transport. Each cache revision must equal SHA-256 of compact JSON
`[object_path, generation, [start,end], object_size]`; mismatched ranges cannot
reuse entries. Reads request exactly the reserved byte count. Native extraction
also rejects non-finite readiness horizons, malformed hourly coordinates, sites
outside retained coverage, and absent or incorrect field units. A future real
transport needs separate reviewed implementation and access authorization.

## Retained shard reader, December 22 follow-up

`m4.wn3.retained.RetainedShard` now reads an operator-retained shard with a
reviewed size and SHA-256 digest. It verifies the whole object within an explicit
local byte ceiling before interpreting its index. It checks file identity and
modification metadata around each read, validates the index CRC32C, accepts
start or end indexes, and deduplicates requested ranges while preserving their
coordinate mapping. Supported metadata profiles are explicitly limited to
little-endian bytes with CRC32C indexes and raw float32 chunks. Other profiles
stop. This is a local storage reader with no provider transport.

Seven offline tests pass, including all eight fields and 64 ordered members in
the existing fixture, shuffled members, incomplete run, bad index checksum,
wrong digest, changed or truncated object, byte bounds, unsupported codecs,
and start/end shard layouts. The new chunk results match Python `struct`
decoding independently of NumPy. The existing cache test verifies one body read
across two requests and rejects full-object response headers before body reads.

```sh
PYTHONPATH=poc/map/server python -B -m unittest m4.wn3.test_wn3 m4.wn3.test_retained -v
```

No real WeatherNext metadata or records were accessed. Incremental requests,
bytes and cost are zero. The shared campaign ledger is untouched. The native
provider codec profile, normalized coordinates, three-hour paired-site extract,
production transport and real cache replay remain unverified. #460 stays open.
The local shard API can support a future approved capture once those inputs are
established. #461, #474 and #475 must preserve the unavailable WeatherNext state.

## Reviewed request manifest

The subsequent access authorization permits root to investigate authenticated
sources within the aggregate budget. This worker made no provider requests or
ledger changes. Actual entitlement, prices and native metadata remain for review.

`m4.wn3.plan` admits a manifest of generation-pinned byte ranges. It counts prior
discovery against 32 requests and 256 MiB, deduplicates identical ranges shared
by both sites, and rejects mixed object revisions. Its result retains the
180-second limit. This calculation does not authorize transfer or quote a price.
Cache hits may be omitted after the operator verifies integrity and expiry.

Required metadata includes readiness, init_time, lead_time, sample, lat, lon,
each field's units, dimensions, codecs and chunk layout, and pinned shard sizes.
Eight indexes and eight payload ranges consume sixteen requests before discovery
and coordinates. Additional member chunks or distinct site chunks increase this
count. Prefer retained consolidated metadata where available. Actual native
layout must establish whether both anchors share one chunk. The plan does not
infer colocation from geographic proximity or merge disjoint ranges.

Run `PYTHONPATH=poc/map/server python -B -m unittest m4.wn3.test_plan` in the
existing NumPy/Zarr environment. Three tests cover shared ranges, prior usage,
revision conflicts, invalid byte bounds and cap exhaustion. Native compressed
codecs, CF time encoding and full extraction within these bounds remain unverified.

## Retained summary display

The local WeatherNext 3 summaries panel renders operator-retained experimental
Earth Engine data on native geographic cells. Eight fields and mean, p10, p50
and p90 share the retained forecast clock. Cloud fields display percentages,
temperature kelvin and wind components metres per second. Member paths remain
unavailable. Local noncommercial study is the permitted use.

A standard-library NPY reader checks the structured float32 schema, grid and
masks. Cache integrity, rights and expiry apply on every read. Unknown times
clear values. The HRDPS canvas hides while this panel is mounted and returns on
exit. Keyboard cell selection and map clicks inspect values. Receipt, validity,
initialization and source identity remain visible. HTTP cannot acquire data.

Run `PYTHONPATH=poc/map/server python -B -m m4.wn3.check_summary` in the existing
NumPy environment. Expected values derive independently from retained arrays.
No forecast values or pictures enter Git. Run `node poc/map/e2e/m4/wn3/check.mjs`
with BASE_URL for keyboard, all fields, percentiles, unavailable input and canvas
restoration at 320 and 1280 pixels. Root accounts for acquisition and cost.

Review added exact asset identity and native end-time checks, matching attribution
on metadata and pixels, receipt ordering, expiry and unavailable responses for
malformed arrays or local database errors. Local time, receipt age and expiry
appear with provenance. Readable field and town labels, a continuous color ramp
and the Weather group make the layer easier to inspect. The browser check moves
the actual forecast clock and confirms changed retained values at both widths.
Additional local adverse checks reject wrong validity, rights attribution and
future receipts. Cache digests identify the retained revisions. Earth Engine
does not provide a GCS object generation in these records.

## Native member extraction

A subsequent authorized operator capture retained native ensemble metadata,
coordinate and readiness arrays, the run sentinel, and generation-pinned shard
index and payload ranges. The worker reads this private cache only. Neither
provider values nor raw payloads enter the repository.

The native reader checks the complete 64-member order, three consecutive hourly
leads, initialization, readiness horizon, all field dimensions and native units.
It verifies each index checksum, object identity, generation, selected byte range,
declared codec and decoded size. The documented three-hour inner chunk begins
at lead 25 in this run because native lead coordinates start at one hour.
The eight-field result retains member identity at both public town anchors.

The private projection retains 64 members for each field and hour on the same
546-cell display grid as the summaries. Cells west of the retained member chunk
remain null. Clouds retain native fractions, temperature kelvin and wind
components metres per second. Native wind metadata spells the latter m s**-1.
No member quantile is interpreted as observing success. Release remains unknown.

Run the cache-only extraction with an explicit new file outside the checkout.

```sh
PYTHONPATH=poc/map/server python -B -m m4.wn3.native --output /private/operator-selected/members.json
```

The output is created exclusively with mode 0600. It inherits original receipt,
earliest expiry and source digests. Root owns any subsequent insertion into the
shared local cache. No decoder import or display request can initiate acquisition.

In the existing local verification environment, run
`PYTHONPATH=poc/map/server python -B -m m4.wn3.check_native`.
Numcodecs Blosc and NumPy decode the first path. Independent Blosc2 decompression
and Python struct unpacking reproduce every selected native chunk value. Mean
summaries match all common unmasked cells using relative and absolute tolerances
of 2e-5. Missing field objects, checksum corruption and mismatched generations
are rejected. This check derives expected values at runtime and prints no
forecast values. The decoder dependencies are confined to operator verification.

Root reported 32 provider attempts and 8,287,432 response bytes in the bounded
native capture. USD 0.32 remains conservatively reserved/accounted pending actual
billing. This worker incurred no provider calls, ledger changes or spending.
The next UI work can use fields[variable][member][hour][cell], member identifiers,
lead hours, grid centres, original timestamps and masks. Member map integration
and combined release evidence remain assigned to their downstream tickets.

Review corrected a one-row error in the Whitbourne native-site lookup. Site
indices now derive from decoded coordinate axes, with a small float32 rounding
tolerance and the lower-longitude cell selected at a tie. The correct offsets
within the retained chunk are row 26, column 13 for St. John’s and row 24,
column 4 for Whitbourne. All 3,072 town member values agree with their display
projection cells. Additional rejection cases shuffle member identities, clear
run readiness and corrupt a latitude coordinate. Independent verification passes.

## Summary map orientation

The summary panel now distinguishes the separately available native member view
from supplied precomputed statistics. The shared clock carries a visible active
WeatherNext layer label. St. John’s and Whitbourne native-cell markers show the
selected value and units, support keyboard activation and focus the matching
cell inspector. A fit button and opacity control help orient the regional grid
without external basemap tiles. Markers clear with missing data and on exit.
Scoped clock styling and HRDPS canvas visibility restore on panel teardown.
Build and browser checks pass at 320 and 1280 pixels, including the Whitbourne
marker, opacity, fit, real time changes, unavailable input and cleanup. No new
provider reads or spending occurred.
