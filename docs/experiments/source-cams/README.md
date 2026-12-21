# CAMS access comparison

Checked 2026-12-21 UTC for #64, parent #50, handoff #27. Documentation and synthetic evidence only. No data requests, packages installed or spending.

Prefer the provider's Python cdsapi client for bounded ADS jobs. Use a previously retained, semantically compatible result received before the cutoff during an outage. Otherwise abstain. A chart cannot supply a numerical optical depth. Regional air-quality forecasts and global reanalysis require separate product identities.

## Routes and native contract

The [dataset page](https://ads.atmosphere.copernicus.eu/datasets/cams-global-atmospheric-composition-forecasts?tab=overview), checked on the date above, identifies gridded global composition forecasts, 0.4° spacing, 2015 onward, twice-daily initializations, five-day range, and GRIB with optional NetCDF conversion. Single-level output is hourly. Model upgrades change the science even when the catalogue presents one version. Retain model cycle evidence.

| Route | Contract | Limits |
|---|---|---|
| ADS web form | Choose product, variable, date, cycle, lead and format, then download job result | Manual numeric baseline. Retain generated request and actual receipt |
| ADS jobs via cdsapi | Dataset slug cams-global-atmospheric-composition-forecasts, selection dictionary, target file | Same underlying product. Polling, queue and download completion affect availability |
| Advanced datastore client | Catalogue and asynchronous job interfaces | Extra job control, no independent scientific evidence |
| CAMS charts | Rendered aerosol forecasts linked by the [provider data page](https://atmosphere.copernicus.eu/data) | Visual context only. No numeric pixel extraction recommended |
| Local retained file | Identical request, model and field identity with receipt manifest | Permitted retention must be confirmed. Current re-download cannot prove historical possession |

Expected decoded structure includes initialization time, forecast step, validity, latitude, longitude and field arrays. Keep dimension order, grid coordinates, missing masks and original metadata. Optical depth is dimensionless and wavelength-specific. Preserve 550 nm explicitly. Surface concentration in mass/volume has a different meaning. A missing wavelength, missing sample or incomplete result blocks this comparison. Parameter identifiers, numeric dtype, fill values, conversion parity and current request spelling require a generated request and sample validation before adoption.

## SDK evidence

All links checked 2026-12-21.

| Client | Maintainer, maintenance and licence | Role |
|---|---|---|
| [cdsapi](https://github.com/ecmwf/cdsapi), Python | ECMWF, current provider instructions require >=0.7.7 and recommend latest, Apache-2.0 repository | Recommended retrieval client, token and accepted dataset terms required |
| [ecmwf-datastores-client](https://github.com/ecmwf/ecmwf-datastores-client), Python | ECMWF repository and current provider guidance, exact pinned release and licence need confirmation | Advanced job and metadata client, same account requirements |
| [cfgrib](https://github.com/ecmwf/cfgrib), Python/ecCodes | ECMWF repository, tests and changelog, Apache-2.0 | Local GRIB reader, no retrieval. CAMS parameter handling must be verified |
| NetCDF reader | No specific additional package selected | Reader and conversion field parity remain to be tested |
| Browser | Provider web form | Manual access and request generation |

The [ADS setup guide](https://ads.atmosphere.copernicus.eu/how-to-api) documents account/token setup, manual terms acceptance, generated Python requests and the advanced client. Its raw REST option is designated unsupported. These maintained provider clients remove the need for custom HTTP here. No community or generated alternative is needed for the stated route. This search covered provider setup, catalogue and linked client repositories.

Documented pseudocode, never executed here:

```python
# request is copied from the current ADS form after selecting the exact product.
client = cdsapi.Client()
client.retrieve("cams-global-atmospheric-composition-forecasts", request, target)
# Decode the retained file with cfgrib, preserve original metadata and receipt.
# Validate wavelength, units, validity and completeness before use.
```

Submission success alone does not establish receipt. Preserve job identifiers separately from dataset/revision identity. Authentication failure, exhausted quota, failed job, corrupt output and timeouts yield unavailable. Retries need a bounded policy. Queue time, latency guarantees, request limits and quota reset scope were not established in the documentation reviewed.

## Cost and rights

Registered ADS is the candidate no-charge baseline. Exact dataset licence, retention, redistribution, commercial use and effective account terms must be verified through the accepted licence before adoption. The attempted public terms URL was inaccessible. No paid tier, trial allowance, billing prerequisite or guaranteed free quota was verified. Do not infer permission from availability.

Dry workload assumes two points, three leads and one 550 nm variable, one lookup daily for 30 days. At an illustrative four-byte value, selected numeric payload is 24 bytes per lookup, 720 bytes total and 168 bytes for seven retained daily results. A gridded download can be much larger.

| Route | One lookup | 30 days / seven-day retention |
|---|---|---|
| Form / cdsapi / advanced client | One submitted job, P polls, one download of B bytes. Backend scan/compute unknown | 30 jobs, 30P polls, 30B transferred, at most 7B stored if retaining whole files |
| Chart | One view and unknown image bytes I | 30I bytes, unsuitable numeric replacement |
| Retained result | One local lookup, zero provider requests | Local reads, retain provenance and licence |

P, B, compression, queue delay, egress and local hosting rates remain unknown. USD cost formula is requests × request price + bytes × transfer price + compute + retained bytes × storage price. No numeric service charge or overage trigger is asserted. A budget cannot be cleared until unknown terms are bounded. GRIB versus NetCDF may change B and metadata fidelity. Test that difference before choosing conversion.

## Mapping and acceptance evidence

Provider is CAMS/ECMWF. Product identifier, model cycle, variable and grid map to #16 identity. Initialization and lead determine valid time. Publication and actual complete receipt are distinct, and missing publication remains unknown. Deterministic output has no interchangeable ensemble member. Job ID is adapter metadata, never an evidenced ordered scientific revision. Preserve wavelength and column semantics alongside units, which #16 alone does not encode. Record rights and content identity only with evidence.

The synthetic fixture uses a 12 UTC run with 14-hour lead, valid at Jan 10 02:00 UTC. It makes no claim that this run actually arrived by midnight. Two invented revisions exercise receipt timing. Unknown receipt, unknown wavelength, wrong units and surface particulate matter cause abstention. #27 needs spectral and semantic validation before interpreting optical depth as observing quality.

Run `python3 -B docs/experiments/source-cams/proof.py`. Expected and actual are PASS for value preservation, semantic rejection, cutoff/equality, missing receipt and outage/quota fallback. [Fixture](fixture.json) and [route matrix](routes.csv) are synthetic and documentation-based respectively. Live SDK behavior, conversion parity, latency and rights remain unverified.

## Native service artifacts

The [ADS service folder](ads/README.md) contains a scoped execution contract, named request/success/error examples and an opt-in cdsapi recipe. Web selection and advanced-client jobs use the same service. Charts remain visual-only. Local GRIB/NetCDF output retains its format-specific decoder and verification gaps. No synthetic HTTP service is assigned to the chart or local fixture.

Run the shared OpenAPI validator as documented in the service README. The schema deliberately exposes unverified product selection and HTTP-status details for review before integration.

## Availability extension

Keep cdsapi for candidate column aerosol forecasts, with retained-file fallback. See the [dated availability review](availability.md) and [route dispositions](dispositions.csv) for archive limits, delivery clocks, pruning and the two-site replay proof.
