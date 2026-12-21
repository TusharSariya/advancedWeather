# GOES access and client comparison

Checked 2026-12-21 UTC for #56, parent #50 and consumer #24. Public documentation and synthetic examples only. No data retrieval, installation or spending occurred.

Prefer a bounded GOES-2-Go retrieval with retained native files, followed by a product-specific reader. Confirm GOES-19 support and exact product coverage before adoption. Use a compatible archived scan as fallback, otherwise abstain. Cloud observations at midnight cannot themselves forecast conditions two hours later.

## Routes and evidence

The [NOAA cloud registry](https://registry.opendata.aws/noaa-goes/) identifies GOES-19 as GOES-East following the April 2025 transition. It documents public cloud access and a separate reprocessed GOES-16 archive. Preserve platform and processing lineage across that transition. A later reprocessing cannot replace an operational scan in an earlier replay. The registry lists S3 resources and access without an AWS account. Treat storage and compute on the consuming side separately.

[NCEI](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm) documents AIRS and CLASS archive orders, registered CLASS subscriptions, and cloud dissemination of L1b and many L2 products. Its current migration notice warns of delayed archival and unavailable portals. No bounded delivery SLA or common quota was established. Archive metadata and cloud copies must be reconciled by product, platform, scan interval, band and processing version before deduplication.

[STAR's Canada view](https://www.star.nesdis.noaa.gov/goes/sector_band.php?band=DayNightCloudMicroCombo&length=12&sat=G19&sector=can) displays a day/night composite at a stated ten-minute update. It is a useful inspection route. Its colours cannot be converted directly into cloud optical depth. The [NOAA product catalogue](https://www.nesdis.noaa.gov/our-satellites/currently-flying/goes-east-west/goes-r-series-data-products) lists masks, radiances, cloud height and optical depth as distinct products. Product-level night validity and quality rules need separate validation before an optical-depth recommendation.

Use full-disk products for Newfoundland unless a sector footprint has been verified. Typical object discovery uses product/year/day-of-year/hour and a filename carrying platform, scan start/end and creation time. Select an explicit scan, sector and band. A list can paginate, and an object may be absent or incomplete. Exact keys, current ABI numeric dtypes, compression, product-specific field names and fill values remain unverified by payload inspection. Preserve NetCDF dimensions, x/y projection coordinates, projection parameters, units, scale/offset, fill mask and quality variables. Decode fill before scaling. L1b radiances, temperature-calibrated imagery, categorical masks and dimensionless optical depth require different semantics.

## SDK matrix

Documentation and repositories below were checked on 2026-12-21. No software was installed.

| Route | Client and maintenance evidence | Authentication, licence and limits |
|---|---|---|
| Cloud file discovery and retrieval | Python [GOES-2-Go](https://goes2go.readthedocs.io/en/latest/), [Brian Blaylock repository](https://github.com/blaylockbk/goes2go), docs identify 2025.10.1 development series | Public archive use, MIT project licence. Product-aware retrieval and xarray output. Current docs retain older platform examples, so test GOES-19 and L2 support explicitly. |
| Local L1b decoding | Python Pytroll [Satpy ABI reader](https://satpy.readthedocs.io/en/stable/api/satpy.readers.abi_l1b.html), [repository](https://github.com/pytroll/satpy), documented 0.59 development series | LGPL-3.0 project. Local NetCDF reader with radiance, reflectance and temperature calibration. Does not establish retrieval, L2 support or receipt provenance. |
| NCEI orders/subscriptions | Provider web interface | Registered subscription route. No maintained product SDK established from NCEI documentation. Archive ordering automation and terms remain unverified. |
| STAR display | Browser | Public display, no numerical SDK required. Image reuse terms and automation limits require confirmation. |
| Other cloud mirrors | Storage-provider client plus local reader | Exact mirror inventory, entitlement and price must be checked before selection. Generic storage support cannot establish product equivalence. |

GOES-2-Go documents this method sequence as a possible later integration, without executing it here.

```python
from goes2go import GOES
g = GOES(satellite=19, product="ABI-L1b-Rad", domain="F")
files = g.df(start="2027-01-09 23:40", end="2027-01-10 00:00")
# Validate platform, band, product and interval before a bounded download.
# g.timerange(start=..., end=...) retrieves files.
# Keep native metadata and actual complete receipt, then decode locally.
```

Avoid automatic latest/nearest-time selection in a historical replay. Check that the chosen client preserves raw quality and scan metadata. If GOES-19 or required products are unsupported, investigate a supported storage SDK with explicit bounded keys before implementing raw HTTP. Provider documentation, GOES-2-Go and Satpy were searched. No NOAA-owned general retrieval SDK or CLASS client was established in this bounded search.

## Dry costs and rights

One lookup assumes one full-disk file usable for both sites. Let B be its compressed bytes, P listing pages, C local processing seconds, R retained derived bytes. These are unknown until an authorized measurement. Returning two pixels does not imply downloading only two pixels.

| Route | One lookup | 30 daily lookups and seven-day retention |
|---|---|---|
| Cloud whole object | P listings + 1 object, B bytes and C compute | 30(P+1) operations, 30B transfer, 30C compute, up to 7(B+R) retained |
| NCEI order | One order plus delivery of B, unknown queue | 30 orders, 30B transfer, same retention if identical files |
| Display | One page plus K images of I bytes | 30 page fetches plus 30K images, no equivalent numeric result |
| Local archive | Zero network, C compute | 30C compute, existing B plus 7R derived retention |

Public archive access is the simplest candidate no-charge data route. No trial-credit assumption is used. No account-specific compute, egress or storage price is quoted. A USD total requires service rates dated at execution; where rate p applies multiply by the corresponding bytes, requests or compute. Stop if quotas, billable eligibility or required terms remain unknown. No verified paid route offers improved field fidelity here. Provider payload redistribution, derived-image credits and commercial storage rights require product terms review. Software licences do not grant data rights.

## Mapping and evidence

Map provider to NOAA, product/version to exact ABI level and processing version, variable to band or product, grid to sector/projection and valid interval to scan start/end. Preserve creation time as creation evidence, never assume it is publication. First complete retrieval is adapter-generated received evidence. Unknown publication and revision order remain explicit. A URI identifies an object location; retain a payload identity and checksum when permitted. Two mirrors require equivalence evidence before one canonical identity is assigned.

These are observations with no forecast member. #16's forecast selection rules need an observation/context extension for #24. Missing quality, scan time or platform prevents use. Receipt manifests enable operational replay; newly acquired archives alone cannot establish historical availability. Original scale, units, flags, rights and retention must survive client conversion.

Run `python3 -B docs/experiments/source-goes/proof.py`. [Fixture](fixture.json) is invented. The proof checks mirrors, band separation, missing receipt, late correction, RGB rejection and unavailable/over-quota fallback. Expected output is PASS. #24 must verify actual product fields, footprint, quality and client behavior before using this comparison. No observed sky accuracy or minute-level nowcast is claimed.

## Native contracts

| Service | Contract and examples |
|---|---|
| Public S3 | [GET listing and object, SDK recipe and native array sidecar](s3/README.md) |
| NCEI, STAR and unverified mirrors | [Portal coverage and API gaps](portals/README.md) |

The S3 example manifest and OpenAPI validate offline. XML parsing, pagination and disabled-network guards are checked by the root proof. The NODD registry now supplies explicit use and attribution terms for its distributed data, documented in the S3 notes. Portal-specific terms remain a gap.

## Availability recommendation

Keep native GOES observations as departure context and STAR for human inspection. Use NCEI for historical analysis and defer unidentified mirrors. The [availability review](availability.md) distinguishes historical platform changes, scan cadence, receipt evidence and the absence of future forecasts. [Route dispositions](dispositions.csv) and [offline checks](availability_check.py) extend the existing proof.
