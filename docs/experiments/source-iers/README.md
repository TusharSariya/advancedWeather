# IERS access comparison

Checked 2026-12-21 UTC for #69 and parent #50, handoff to #18 and #19. Documentation research and synthetic proof only. No provider data requests, installation or spending.

Prefer Astropy with an explicitly preserved local table for replay. A current bundled table is a simple baseline for new calculations if its coverage and prediction age meet the task. Preserve every table version and receipt event before enabling refresh for live work. If no eligible table covers the instant, abstain.

| Route | Shape and meaning | Access and limits |
|---|---|---|
| Bundled astropy-iers-data | Earth rotation and leap-second files distributed with the data package | Local access after package acquisition. Pin both package and table identities |
| IERS-A update | Daily Earth-orientation rows including predictions, UT1−UTC and polar motion | Astropy can retrieve and refresh the table. A refresh changes available values |
| IERS-B final series | Final orientation values by epoch | Useful for later evaluation. Final publication cannot establish past availability |
| Leap-second table | Effective date and TAI−UTC integer seconds with expiry metadata | Separate from continuous UT1−UTC and polar motion |

The [IERS product index](https://www.iers.org/iers/en/dataproducts/earthorientationdata/eop), checked on this date, provides orientation products and separate web services. It does not establish a version-preserving operational archive for this project. Formats and service-specific quotas need validation before adoption.

The [Astropy IERS guide](https://docs.astropy.org/en/stable/utils/iers.html), checked on this date, documents bundled data, IERS-A/B and automatic updating. The default online table is updated weekly. Predictive age and current wall-clock time influence refresh. Disable automatic downloading for historical replay. Reject out-of-range requests and retain prediction status. A warning-only accuracy policy can allow unsuitable computations. Native row epochs are MJD, UT1−UTC is seconds and polar motion is angular. Preserve each column's unit, quality and masked state. Whole-file retrieval has no page cursor. Empty, incomplete or unparseable files must leave the last compatible snapshot intact.

# SDK selection

| Client | Evidence and maintenance | Recommendation |
|---|---|---|
| Python Astropy | [Current documentation](https://docs.astropy.org/en/stable/utils/iers.html) identifies v8.0.3. [Repository licence](https://github.com/astropy/astropy/blob/main/LICENSE.rst) describes BSD licensing | Supported table readers and automatic retrieval. No custom HTTP required for this route |
| astropy-iers-data | [Maintainer repository](https://github.com/astropy/astropy-iers-data) identifies the Astropy IERS maintainers, ongoing repository history and BSD-3-Clause licence | Data distribution used through Astropy. It is not a standalone service client |
| LeapSeconds in Astropy | [API documentation](https://docs.astropy.org/en/stable/api/astropy.utils.iers.LeapSeconds.html) describes file readers and expiry handling | Keep source file and expiry with the Earth-orientation dependency manifest |

The IERS index and Astropy documentation were searched for provider SDKs and alternate clients. No provider-maintained packaged client for every web-service variant was verified. This is a bounded search. Python's file utilities can retain bytes but do not validate Earth-orientation semantics. No paid SDK tier was identified. Authentication is not required for local reads. Network entitlement, exact file byte sizes and service quotas remain unverified.

Documented local-reader pseudocode follows. It was not executed against Astropy in this research.

```python
from astropy.utils import iers
iers.conf.auto_download = False
table = iers.IERS_A.open("approved_snapshot.txt")
# Confirm immutable file identity, receipt cutoff and coverage before querying.
# Preserve units and prediction flags when extracting UT1−UTC and polar motion.
```

For leap seconds use a specific permitted file with the documented LeapSeconds reader. Retain effective dates, source and expiry. Do not replace an expired table silently. The [data package repository](https://github.com/astropy/astropy-iers-data) supplies software licence evidence. Provider redistribution and archival retention rights for separately downloaded products require confirmation.

# Dry cost and mapping

The workload is one local lookup at 02:00 UTC daily for 30 days with seven-day retention. Let S be the bytes in an orientation file, L a leap-second file, R a retained result and C the unmeasured parsing cost.

| Strategy | One lookup | 30 days and retention |
|---|---|---|
| Pinned local tables | Zero network requests, read at most S+L, return R | 30 local computations, seven R plus the required snapshot files |
| Daily full refresh upper bound | Two requests, at most S+L transferred assuming both change | At most 60 requests and 30(S+L), seven(S+L)+7R retained |
| SDK cached update | Zero or a full-file refresh depending on state | Bound by the daily refresh case under the assumed schedule |

These are dry formulas, not measured sizes. USD service charges, billing-account requirements, allowance resets and overage pricing were not documented in consulted sources. No paid route or trial allowance is assumed. Local CPU, disk and network costs depend on hosting. Seven-day retention cannot support older replays unless their input snapshots are preserved separately.

Map provider/product and table release into #16 identities. MJD and original time scale map to validity. Preserve UT1−UTC in seconds, polar motion and prediction/final flags as separate variables. Member, grid and site are inapplicable to this global dependency. Publication is unknown unless evidenced. First receipt is generated by the collector, never inferred from effective date. No universal integer revision order was established. A file identifier and preserved version manifest are needed. Leap-second expiry and table interpolation coverage need explicit fields beyond #16. Treat these as geometry dependencies, with predicted and observed components, pending schema review.

# Offline evidence

Run `python3 -B docs/experiments/source-iers/proof.py`. [Fixture](fixture.json) uses invented values. The proof checks +0.1 seconds and prediction status, late final exclusion, equality, missing receipt, coverage, expired leap seconds, fallback and abstention. It validates policy examples without verifying a parser or astronomy calculation.

#18 and #19 should pin table identity and conversion software alongside geometry. SDK integration, current real coverage, precise provider rights and quotas remain pending.

# Native interface artifacts

| Route | Contract |
|---|---|
| IERS-A | [Documented file GET](iers-a/README.md) |
| IERS-B and leap file | [HPIERS file GETs](hpiers/README.md) |
| Bundled tables | [Local sidecar and schema](local/README.md) |
| USNO/IANA mirrors and portal services | Incomplete interface evidence, no executable operation claimed |

Run the shared validator from merged master with service folders iers-a and hpiers. Command is python -B scripts/source_contracts/validate.py followed by the two repository-relative folders. The examples validate text envelopes, not complete native payload parsing. Synthetic header-only success envelopes intentionally fail the native data requirement.

# Availability extension

Keep IERS for geometry with a pinned bundled fallback and final values reserved for historical evaluation. See the [dated availability review](availability.md) and [route dispositions](dispositions.csv). The extension records archive limitations and the current SDK documentation discrepancy on leap-second updates.
