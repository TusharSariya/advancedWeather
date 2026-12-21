# Eclipse interface research

Checked 2026-12-21 for #70 and parent #50. Handoff to #19. Recommend retaining the original April 2024 shadow archive and reading it locally with GeoPandas after validating its metadata. No provider data, native archive or measured accuracy was tested.

[Shadow download](shadow/README.md), [routes](routes.csv), [synthetic fixture](fixture.json), [local schema](record.schema.json) and [proof](proof.py) provide the handoff. The HTTP contract covers a documented static ZIP. Catalogue and calculator machine-query APIs were not verified.

| Route | Native shape and limit |
|---|---|
| [Catalogue key](https://eclipse.gsfc.nasa.gov/SEcat5/catkey.html) | Tables include event number, date, greatest-eclipse TD, delta T seconds, Saros, type, gamma, magnitude, location and duration. Preserve time scale and calendar convention. Greatest eclipse cannot supply local contacts. |
| [Local calculator](https://eclipse.gsfc.nasa.gov/JSEX/JSEX-key.html) | Browser calculator based on Besselian elements. Remote query API unverified. Site, elevation, clock and limb assumptions require preservation. |
| [April 2024 archive](https://svs.gsfc.nasa.gov/5123/) | ZIP with shapefile layers. DBF attribute names, CRS and clock encoding require inspection before adoption. |
| [Shadow explanation](https://svs.gsfc.nasa.gov/5366/) | Educational visualization. Numeric contact API unverified. |
| Local retained archive | Requires original files, edition and receipt. Supports a dated comparison only. |

The [limb guidance](https://eclipse.gsfc.nasa.gov/help/limb.html) explains the effect of lunar topography on contact timing. Preserve limb model and contact type independently. A centreline cannot establish limb contact. Coverage at the illustrative St. John's and Whitbourne coordinates remains untested. No January 2027 eclipse is asserted.

## Clients and costs

Provider catalogue, calculator and SVS documentation were searched for a retrieval SDK. None was verified. [GeoPandas I/O](https://geopandas.org/en/stable/docs/user_guide/io.html) documents local reading through GDAL-backed engines. Python GeoPandas is a decoder candidate. Documentation version 1.2.1 was visible on the audit date. Its [repository](https://github.com/geopandas/geopandas), installed version and BSD licensing require release verification before adoption. No dependency was installed. A future recipe can call geopandas.read_file on the retained archive's umbra_lo.shp layer, preserving attributes and CRS. Local decoding requires no authentication. The committed recipe reads a synthetic JSON sidecar.

Anonymous access is the baseline candidate. Registered free, paid, trial and billing-account requirements were not evidenced. Quota scope, reset and rate limits remain unknown. Verify asset-specific reuse terms and contributor attribution before redistribution.

For archive size B and metadata M, one cold lookup uses at least two requests and transfers B+M bytes. Thirty cold lookups use at least 60 requests and 30(B+M). Seven-day retention of an unchanged edition uses B+M bytes, or 7(B+M) for seven editions. Local reuse adds no network requests. Server bytes read, parsing CPU and memory are unknown. Egress/storage unit price, currency, price date and overage trigger remain unknown. Stop on unexpected billing or quota. A compatible retained edition is the only automatic fallback.

## Time and evidence

For #16, event ID and asset identify a static calculation. Shadow time supplies valid time only after clock verification. Model and edition identify revision. Page publication, computation time and adapter receipt remain separate. Receipt is locally generated UTC, with missing values unknown. Member identity is inapplicable. Source release and actual historical availability remain unresolved.

The fixture invents its polygon and time. It tests archive eligibility at the January 10 2027 00:00 UTC cutoff, corresponding to January 9 20:30 in America/St_Johns. Expected and observed checks preserve event and timed geometry, reject a future-event substitution and centreline contact inference, exclude a 00:10 receipt, reject unknown receipt and require compatible fallback. No contact or geographic coverage calculation is performed.

Run python3 -B docs/experiments/source-eclipse/proof.py. Use scripts/source_contracts/validate.py for the shadow folder and JSON Schema Draft 2020-12 for record.schema.json against fixture.json. Native DBF schema, archive parsing, SDK interoperability, rights and clock verification remain open.

The [availability review](availability.md) and [route dispositions](dispositions.csv) recommend keeping catalogue planning, deferring automated local contacts, retaining timed 2024 shadows for historical comparison and rejecting imagery as numeric contact input. Forward calendar coverage is distinct from delivery and retained revision evidence.
