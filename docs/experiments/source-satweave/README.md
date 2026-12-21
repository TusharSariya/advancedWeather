# SatWeave access comparison

Checked 2026-12-21 UTC for #63, parent #50, handoff #24 and #25. Recommend the provider’s obstore, Zarr and Xarray recipe for bounded cloud reads, with a validated local cache as fallback. A failed or over-quota read with no eligible cache requires abstention.

[Google’s guide](https://developers.google.com/weathernext/guides/satweave) documents GCS Zarr v3, a Google Cloud account prerequisite and CC BY 4.0. The archive through 2025 has half-hour timestamps, while the 2026 onward stores are hourly with roughly one-hour latency. Named bands use reflectance percent or brightness temperature kelvin. Missing coverage is NaN, including unavailable historical sensors. Longitude uses 0–360 and latitude descends. SatWeave also feeds WeatherNext 3, so their errors cannot be assumed independent. The guide’s example shows global spatial chunks, making tiny output potentially expensive. This is documentation evidence, not a measured transfer.

| Route | Identifier and shape | Limits |
|---|---|---|
| [Historical archive](cloud-storage/README.md) | gs://satweave_1/zarr/2016_to_2025/mosaic.zarr | Named variables on time, latitude, longitude |
| [Hourly objects](cloud-storage/README.md) | gs://satweave_1/zarr/2026_to_present/DATE/mosaic.zarr | One timestamp per store, preserve date and band |
| [Local cache reader](cloud-storage/recipes.py) | Retained store or subset with manifest | Requires receipt history and matching schema |

No Earth Engine, BigQuery or point API is established by the guide. No anonymous access guarantee, numerical quota or free allowance was verified. Catalogue discovery remains a documentation gap. Retain original variable names rather than positional channel indexes. A missing band, NaN or incomplete chunk yields unknown. Do not fabricate intermediate samples.

# Clients and costs

The provider recipe supplies the product-specific integration evidence. All repository links below were checked on the report date. They expose maintained source and release histories, but compatible versions were not installed or pinned in this research.

| Client | Ownership, licence and maintenance evidence | Role |
|---|---|---|
| Python obstore | Development Seed, MIT, [repository and releases](https://github.com/developmentseed/obstore) | Retrieves GCS objects through GCSStore, account configuration must be validated |
| Python Zarr | Zarr Developers, MIT, [repository and releases](https://github.com/zarr-developers/zarr-python) | ObjectStore bridges remote objects and array decoding |
| Python Xarray | Xarray developers, Apache-2.0, [repository and releases](https://github.com/pydata/xarray) | Named selection and local reading through open_zarr |

No dedicated SatWeave SDK was established from the provider guide and its linked recipe. A guessed Google Research repository could not be accessed. Prefer the documented library combination. Generic raw HTTP offers no demonstrated benefit. Preserve attributes and coordinate arrays after selection, check requested timestamps and bands before materializing, then record complete receipt. Handle authentication, timeout, quota and decoding failures as unavailable. This remains untested integration pseudocode.

    store = obstore.store.GCSStore(bucket="satweave_1", prefix=verified_prefix)
    ds = xr.open_zarr(zarr.storage.ObjectStore(store), chunks={})
    result = ds[required_bands].sel(latitude=site_lat, longitude=site_lon % 360, method="nearest")

For live use verify sampled grid positions and freshness. For historical replay preserve a snapshot received before the decision. The archive’s observation time alone cannot prove availability.

Dry workload is two sites, two times, one float32 band. Returned values occupy 16 bytes before metadata. Thirty daily lookups return 480 bytes, seven retained results 112 bytes. Under the documented global chunk example a band-time decodes to 1801×3600×4 = 25,934,400 bytes, so two times can decode 51,868,800 bytes per lookup. Shared chunks should be fetched once for both sites. Compressed sizes and historical chunk layout remain unknown. Do not equate decoded bytes with network bytes.

Let R be actual metadata, list and chunk requests, B compressed bytes and C compute cost per lookup. Thirty days cost 30×(R×request price + B×transfer price + C), plus seven-result retention. Full copying adds all chunks and retained bytes, while local cache reuse avoids repeated remote reads but consumes local storage. [GCS pricing](https://cloud.google.com/storage/pricing), checked 2026-12-21, separates operations, location-dependent storage and network charges. Currency basis is USD. Account eligibility, region, payer and quota reset are unresolved, so no dollar bound or recurring free tier is claimed. Trial credits cannot establish sustainable access. No paid calls were made.

# Mapping and proof

Map dataset identity and object path to product/version and content identity, named band to variable, attributes to units/grid and time to valid observation instant. Preserve source projection and original coordinates. Issue, publication and revision ordering remain unknown without evidence. First receipt, digest and manifest are adapter-generated. Model run and ensemble member are inapplicable for an observation, exposing a gap in #16’s forecast-oriented slot. Never assign a member number or infer publication from valid time. Retain licence and attribution with any later permitted snapshot. Full redistribution and underlying third-party terms need review before reuse.

[Fixture](fixture.json) and [proof](proof.py) use invented records. Run python3 -B docs/experiments/source-satweave/proof.py from the root. Checks preserve separate half-hours and channel identity, reject hourly substitution, missing bands, unknown receipts and late revisions, and require an eligible cache on failure. Current-year half-hour expectations deliberately fail. No real provider request, weather skill or SDK execution was validated.

#24 should verify native quality fields, local sensor coverage and actual chunk layout. #25 should separate cadence regimes and retain receipt evidence. Full rights, billing and client compatibility remain adoption gates.

The [service contract](cloud-storage/README.md) adds native layouts, OpenAPI, bound examples and opt-in client recipes. The original research and cadence fixture remain the evidence baseline.

The [availability review](availability.md) recommends historical-only archive evaluation, keeping hourly observations as context, and a receipt-qualified cache fallback. The [route dispositions](dispositions.csv) and [offline availability checks](availability_check.py) separate these purposes from future forecasts.

The [route-by-route dry cost comparison](costs.md) addresses the 2026-12-21 review. It separates archive, hourly and synthetic cache requests, downloaded versus decoded bytes, returned values, compute and seven-day retention. The local-cache inventory and disposition now cite the synthetic fixture and mark network terms inapplicable. Existing audit dates are preserved.

Correction verification on 2026-12-21 reproduced all three proof PASS messages for cadence/fallback, native units and two-site availability. CSV column counts, relative Markdown links and `git diff --check` passed. The optional shared OpenAPI validator could not run in the available Python environments because `jsonschema` was missing. No dependency was installed and no service contract changed.
