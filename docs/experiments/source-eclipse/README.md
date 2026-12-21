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

## Review completion, 2026-12-21

The following comparison supplements the original audit. No native archive was acquired. The [client trace](client-trace.md) specifies how a future local decode must preserve native fields and fail on unresolved metadata.

| Route and client choice | Maintainer, language, maintenance and licence evidence | Authentication, cost and coverage |
|---|---|---|
| Catalogue and calculator, provider browser documentation | NASA GSFC. No provider SDK or generated service specification found in the linked catalogue key, calculator key or [NASA API directory](https://api.nasa.gov/), searched 2026-12-21 | Anonymous documentation. API-key tiers in that directory cannot be transferred to these static products. Automated contacts deferred |
| Shadow and retained archive, GeoPandas `read_file` | GeoPandas contributors, Python. [Releases](https://github.com/geopandas/geopandas/releases) lists v1.2.1 and [repository](https://github.com/geopandas/geopandas) identifies BSD-3-Clause, checked 2026-12-21 | Local file decoding needs no credentials or service fee. Local CPU/storage remain unknown. Reads attributes and CRS through its GDAL engine, without establishing clock meaning or event identity |
| Catalogue and computed local circumstances, community EclipseKit candidate | Boncan Dragos-Eduard-Gabriel, Python. [Registry](https://pypi.org/project/eclipsekit/) lists 0.1.0a1, 2026-11-25, Apache-2.0 | Local computation candidate, authentication inapplicable for retained inputs. Compute/input acquisition costs unknown. Alpha validation pending. No evidence it retrieves the SVS archive or preserves NASA edition/receipt, so adoption deferred |
| General community wrapper nasapy | [aschleg/nasapy](https://github.com/aschleg/nasapy), Python, inspected 2026-12-21 | Its documented NASA API coverage did not establish these four routes. Maintenance/licence compatibility for adoption left unverified because route coverage fails first. No recommendation to install |
| Imagery | Browser viewing of SVS explanation | No numeric contact extraction client verified. Retain provenance for human context only |

Search `NASA eclipse catalogue API SDK python generated client Besselian` also found [MontuPython](https://montupythob.readthedocs.io/en/latest/examples/MontuPython-SolarEclipses.html), which describes a derived catalogue and computation. Its release, licence and exact edition mapping were not verified, so it remains a deferred candidate. No generated client for the four named routes was found in the provider pages or API directory. This bounded search cannot establish universal absence. Prefer documented local GeoPandas reading for an independently verified shadow archive, manual catalogue context and abstention from automated contacts until native metadata is established. Software licences do not settle asset redistribution rights.

### Comparable dry budgets

Each row models one cold lookup daily for 30 days and seven days of retention. Sizes are unknown variables, measured in bytes. Redirects and retries add requests and transfer. These are planning formulas, with zero provider reads performed.

| Route | One lookup requests and returned bytes | 30 daily cold lookups | Seven retained daily versions | Local compute |
|---|---|---|---|---|
| Catalogue | 1 table plus 1 interpretation page, C+K | 60 requests, 30(C+K) | 7(C+K), or C+K for unchanged content | HTML/table parsing, unmeasured |
| Calculator | 1 HTML plus J script/data assets, H+S | 30(1+J) requests, 30(H+S) | 7(H+S+O), O is saved output | Browser computation per site, unmeasured |
| Shadow | 1 documentation page plus 1 ZIP, M+B | 60 requests, 30(M+B) | 7(M+B+U), U is optional unpacked representation | ZIP decompression and vector decode, unmeasured |
| Imagery | 1 page plus 1 chosen image/video, M+I | 60 requests, 30(M+I) | 7(M+I) | Display/decode, unmeasured |
| Local synthetic or retained reuse | 0 requests, 0 network bytes | 0 requests, 30 local reads | One deduplicated retained edition plus receipts | Local read cost, unmeasured |

Provider storage bytes read cannot be inferred from returned bytes for any external route. Local file bytes read may exceed selected output, including whole ZIP decompression. No external route has a verified price schedule, currency, price date, quota/reset, billable account requirement or overage trigger in this audit. Anonymous access alone supplies no monetary guarantee. Registered-free, trial and paid tiers are unverified, so no invented tier rows are added. Local synthetic reuse has inapplicable provider billing, quota and authentication terms. Monetary estimate for each external row is requests × unknown request rate + returned bytes × unknown transfer rate + retained byte-months × local storage rate + CPU time × local rate. A seven-version steady retention upper bound is seven times daily payload, applied for one month. Persistent unchanged archives can deduplicate to one copy. Stop remote use on denied access, quota or unresolved charge conditions and use only a compatible retained edition. Rights and permissible retention must be checked per asset before actual retention.

### Complete snapshot mapping disposition

| #16 fields | Native evidence and adapter gap |
|---|---|
| schema_version, policy_version, snapshot_id | Adapter-generated immutable identifiers, absent in source and synthetic sidecar |
| kind | Static computed event geometry has no matching enum in #16's forecast/observation proposal. Preserve this incompatibility |
| provider, product, product_version | NASA GSFC/SVS, named catalogue or archive, evidenced edition. File name alone cannot prove a revision |
| grid | Catalogue location or vector CRS/footprint. Shadow CRS and height reference await native inspection. Calculator observer position/elevation are separate inputs |
| run, member | Forecast run/member inapplicable. Preserve computation/model edition separately, deterministic calculation label only where evidenced |
| variable, units | Catalogue quantities retain native names and units. Shadow coordinates require CRS units. Contact type and limb model remain distinct. Imagery has no numeric contact variable |
| valid | Catalogue greatest eclipse TD and delta T, calculator clock convention, or native shadow sample time. Preserve original text/scale, reject UTC join until conversion evidenced |
| issued, published, received | Computation and page publication unknown when absent. Complete local receipt must be independently recorded. HTTP modification time cannot replace issue or receipt |
| revision | Provider ordering unknown. Synthetic edition labels establish only fixture order |
| content_id, checksum | Adapter records exact retained payload identifier, digest algorithm and representation. Sidecar currently omits them |
| flags | Adapter records clock conflict, missing CRS, corrupt/partial archive and missing publication. Native quality encoding unverified |
| rights, retention | Asset-specific attribution and permission evidence unresolved. No indefinite retention inferred |
| receipt_event | New immutable receipt event for each complete fetch, preserving first receipt. Absent in sidecar |
| decision | Adapter manifest must retain cutoff, requested event/time/site, policy, selected content IDs, exclusions, evidence mode and software revision. Proof exercises selection only |

The synthetic fixture remains a small eligibility example, with the gaps above explicit. It is not a complete #16 ingestion record. No native-to-UTC conversion or precise limb contact has been verified.
