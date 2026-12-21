# ERA5 access comparison

Checked 2026-12-21 UTC for #68, parent #50, consumers #23 and #35. Documentation and synthetic evidence only. No provider request or installed dependency.

Prefer CDS through its Python client for a bounded historical extract. Retain provisional and final versions separately. ERA5 can provide historical context and evaluation covariates, subject to leakage controls. It cannot supply an operational forecast of the upcoming observing window.

## Routes and semantics

[Time series](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries) supports CSV/NetCDF and nearest grid point extraction. Atmospheric resolution is 0.25°, hourly, from 1940. Preserve requested and selected coordinates. The current listing describes approximately five days of delay for ERA5T and final release after two to three months. A current export cannot establish past receipt.

[Gridded CDS](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels) provides a regridded subset of native ERA5. Select product, variable, date, hours and geographic bounds, then verify returned coordinates and metadata. Full fields permit spatial comparison but read more bytes. The ensemble and summary products need separate identities. A change in format or route does not create independent evidence.

The [old AWS mirror](https://registry.opendata.aws/ecmwf-era5/) is deprecated. Its replacement, [NCAR curated ERA5](https://registry.opendata.aws/nsf-ncar-era5/), describes CF NetCDF4 files and 0.25° atmosphere. Exact cloud variable coverage, parity with CDS revisions, object sizes, access charges and SDK behavior remain unverified. Keep it an unselected candidate. The interactive ERA Explorer linked by CDS supports inspection, without establishing a reproducible numeric export.

Expected data shape is time × latitude × longitude for a gridded field, or time and chosen coordinates for point series. Require total cloud fraction, dimensionless units, valid UTC, quality/missing codes and edition. Native names, dtype, fill code and cloud availability in the point product require a future permitted sample. Decode masks before interpreting zero. Catalogue publication dates describe datasets, not individual payload availability. Queue failure, missing variable, partial download and quota rejection produce an unavailable result.

## Clients and trace

Dated SDK review used provider API guidance and repositories.

| Client | Evidence and maintenance | Role and limits |
|---|---|---|
| Python cdsapi, ECMWF | [Setup guide](https://cds.climate.copernicus.eu/how-to-api) recommends >=0.7.7. [Repository](https://github.com/ecmwf/cdsapi) has examples, tests and Apache-2.0 licence | Recommended retrieval for CDS. Personal token and accepted dataset terms required. No client fee. Capture completed result and request metadata |
| Python ecmwf-datastores-client, ECMWF | [Repository](https://github.com/ecmwf/ecmwf-datastores-client) documents Graduated maturity, tests and Apache-2.0 licence | Advanced job/catalogue access. Same service eligibility. Exact installed release and integration untested |
| Python cfgrib/ecCodes, ECMWF | [Repository](https://github.com/ecmwf/cfgrib) documents Xarray integration and Apache-2.0 | Local GRIB reader only. Requires decoder dependencies. No retrieval or service credentials |
| Local CSV | Python standard library csv | Reads a saved point extract. No network terms for the synthetic example. No product validation supplied |
| NCAR mirror | No product client verified in registry review | Generic object clients alone cannot prove field or revision fidelity. No raw implementation proposed |

Untested pseudocode follows the provider method. Generate the exact selection from the selected product form before execution.

```python
client = cdsapi.Client()
client.retrieve("reanalysis-era5-single-levels", validated_request, local_target)
# Verify complete file, required variable, units, coordinates and edition.
# Record successful receipt and retain request/job identity.
```

Do not record receipt when the job is merely queued. Preserve errors and a bounded retry policy. No hand-written CDS HTTP is justified while the official client covers the route. Exact client timeout and quota behavior still need integration tests.

## Dry costs and rights

For one daily lookup of two sites, three hours and one four-byte field, numeric output is 24 bytes by assumption. Thirty lookups yield 720 bytes and seven retained daily extracts 168 bytes, excluding headers, metadata and compression. One point job per site implies two jobs per lookup and 60 per month, plus unknown polls/downloads. A gridded request implies one job plus polls and download, returning 4 × 3 × selected grid cells bytes before encoding. Remote scanned bytes and queue CPU remain unknown.

The CDS listings expose a CC-BY licence and registered access. Verify exact terms and attribution before retaining or redistributing payloads. No per-request charge, paid priority tier, trial credit, billing-account requirement or numeric quota was established in reviewed pages. Record these as unknown, without assuming unlimited free use. Local disk and compute costs equal retained bytes × storage rate and runtime × compute rate. Mirror request, transfer, compute and storage prices require a dated provider quote or calculator before use. No USD spend occurred. Stop if a request would exceed an agreed limit or if costs cannot be bounded. Cached compatible evidence can support historical context on outage or quota rejection, otherwise abstain.

## Mapping and evidence

Provider ECMWF/C3S, product ID and release map to provenance. Valid hour maps to UTC valid instant. Requested/selected position, grid and units remain explicit. First receipt is adapter-generated evidence. Publication and revision order can be unknown, never inferred from valid time or file modification alone. ERA5T/final status is an edition flag. A deterministic analysis does not become a forecast ensemble member. #16 needs an explicit reanalysis/context role and handling of editions lacking numeric revision order. Retain licence, attribution, payload identity and original time scale with each permitted snapshot.

Run `python3 -B docs/experiments/source-era5/proof.py`. Expected and observed are PASS for historical 0.4, forecast exclusion, late version, missing receipt and outage/quota fallback. [Fixture](fixture.json) is invented and does not establish actual future coverage. [Routes](routes.csv) records supported documentation and unresolved adoption. Hand off to #23/#35 with live ingestion, SDK integration, field parity, prices and retained historical availability still unverified.

## Native interface coverage

| Route | Contract | Gap |
|---|---|---|
| CDS gridded | [Processing API](cds/README.md), submission, monitor and results | Actual constraints and payload untested |
| CDS point series | Same service with distinct selection | Point selection vocabulary unverified |
| NCAR mirror | CF NetCDF candidate | Stable object path and variable schema unverified |
| Legacy and Explorer | Deprecated archive or inspection | No new API asserted |

## Availability extension

Retain ERA5 for historical context only. The [availability review](availability.md) separates retrospective editions from operational forecast vintages and recommends pruning the deprecated mirror for maintained backfill. [Route dispositions](dispositions.csv) cover every original route. Run the existing proof command for additional offline receipt, identity and table-integrity checks.

## Review remediation

The [2026-12-21 cost and mapping follow-up](remediation.md) compares each route under one workload and explicitly dispositions every #16 field, including metadata absent from the synthetic fixture. It also records a client-maturity documentation discrepancy. All three offline proof groups, local relative links, CSV structure and whitespace checks passed after this documentation update.
