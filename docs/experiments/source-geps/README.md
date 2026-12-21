# Canadian GEPS access comparison

Checked 2026-12-21 UTC for #61, parent #50, consumers #23 and #35. Public documentation and synthetic fixtures only. No provider data retrieval, package installation or spending.

Prefer member GRIB2 delivery using Sarracenia followed by a validated ecCodes/cfgrib decoder. An archived, identical member field is the fallback. If that is unavailable, withhold the trajectory. Probability maps can answer a different descriptive question but cannot supply member 7.

## Routes and evidence

The [official catalogue](https://open.canada.ca/data/en/dataset/6d9dd2f8-202e-58cb-a110-e2168832aacb), checked today, identifies Datamart GRIB2, AMQP and GeoMet WMS. The weather and meteo hostnames deliver the same provider evidence. Catalogue metadata is discovery material. A WMS probability layer such as GEPS.DIAG.24_PRMM.ERGE1 is a derived product. No numeric member-preserving WCS route was established.

The [Datamart documentation](https://eccc-msc.github.io/open-data/msc-data/nwp_geps/readme_geps-datamart_en/) search index confirms AMQP retrieval and parameter tables. Direct page retrieval failed in this review, so exact current file naming, cycle coverage, missing-value encoding, grid and lead ranges remain unverified. Do not construct an operational URI from an old example. Require actual discovery and a future bounded decoder test.

The [GEPS change log](https://eccc-msc.github.io/open-data/msc-data/nwp_geps/changelog_geps_en/) indexed text records an October 2024 update. [September 2026 notice](https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/dd_info%40comm.collab.science.gc.ca/2026/9/) describes a future transition from 25 km to 15 km. The inventory associates the REPS withdrawal with that future cycle. Full notice verification remains pending. Neither a proposed resolution nor retirement schedule establishes current endpoint availability. Store model edition and actual dissemination grid separately.

For GRIB2 retain centre/subcentre, generating process, reference time, forecast step, step type, parameter discipline/category/number, level, grid definition, member number, bitmap and missing values. Dimensions may include member, step, level, latitude and longitude. Numeric dtypes and local decoder tables need verification. Wind requires units and component orientation. A 5 m/s member value must retain member, run and grid. Publication and first complete receipt require independent evidence. No cursor is assumed for files. A truncated GRIB message, absent member, changed grid or undecodable parameter invalidates the selected slot. WMS retrieval needs layer, time, CRS, BBOX, dimensions, format and style. Preserve legends and time, but never infer member fields from colours.

## SDKs

Dated review of provider documentation, official catalogue and client repositories found these candidates. No dedicated GEPS SDK was verified.

| Route | Client, maintenance and licence | Authentication and cost | Coverage |
|---|---|---|---|
| AMQP and Datamart files | Python [MetPX Sarracenia](https://github.com/MetPX/sarracenia), provider project with tests and development activity, GPL-2.0 as displayed | Public broker connection configuration and any broker credentials must be verified from the current subscription example. HTTP file access is public. No package purchase identified. Notification traffic, file transfer and local storage incur host costs. Service quotas and reset periods remain unknown. | Retrieves files following notifications. Confirm topic and filter configuration before operation. |
| Local GRIB2 from either delivery route | Python [ECMWF cfgrib](https://github.com/ecmwf/cfgrib), tests and release history, Apache-2.0 | Local decoding needs no service account or credential. No package charge identified. CPU, disk and ecCodes installation are local costs. Provider tariffs apply separately to acquisition. | Decoder backed by ecCodes. Extra keys can be retained. Canadian table support remains untested. |
| GeoMet WMS | Python [OWSLib](https://github.com/geopython/OWSLib), GeoPython community, BSD-3-Clause. Repository has tests, CI workflows and a documented release procedure. [Development documentation](https://owslib.readthedocs.io/en/latest/usage.html) identifies 0.37.dev0 on this review date. An exact latest stable release was not established. | Anonymous for the documented GeoMet capability example, no key in the recipe. No package charge identified. Provider quota and service price remain unverified. Host request, transfer and parse costs apply. | Standard WMS discovery and imagery. No member retrieval. |
| Catalogue | Standard browser for discovery, no dedicated GEPS catalogue SDK verified | Public documentation without account. No verified provider tariff or quota. Host metadata transfer costs apply. | No numeric member data. |
| Saved fixture | Python standard library json, Python core maintainers, [PSF licence](https://docs.python.org/3/license.html), bundled with maintained Python releases | Local file access only. Network authentication, provider pricing, quota and overage are inapplicable. Local CPU/storage only. | Offline reader of the [synthetic specification](fixture.json). |

This SDK follow-up was checked on 2026-12-21 UTC. The named provider catalogue, Datamart documentation, MetPX repository, ECMWF repository and GeoPython documentation were searched for route coverage. No dedicated GEPS SDK or generated member client was established. The OWSLib repository supplies licence and maintenance evidence, but no live GEPS compatibility test was conducted. An attempted opening of the provider AMQP documentation failed in this follow-up, so exact broker authentication stays explicitly unverified. This does not block the offline recommendation. Before acquisition, verify that connection configuration and any account requirements match the selected broker.

Pseudocode for a later authorized integration is to configure Sarracenia's subscription for verified GEPS member file topics, wait for a complete local file, then call cfgrib.open_datasets(local_path, backend_kwargs={"read_keys": ["perturbationNumber", "dataDate", "dataTime"]}). Inspect every returned group, units, grid and step. Reject absent requested member or incomplete leads. Preserve the original file and decoder version. The method is documented by cfgrib but Canadian field fidelity and error propagation are untested. Use the standard client before introducing custom transport. An HTTP fallback needs a separate justified plan if Sarracenia cannot retrieve a required archive.

## Costs and rights

Anonymous catalogue and map access is a baseline for discovery. No registered premium, trial credit or paid member tier was verified. No cloud account is needed for the proposed local synthetic study. Provider price, quota reset, maximum concurrency and commercial redistribution terms remain unresolved until the full service terms can be inspected. Public listing alone grants no retention rights. Catalogue licensing metadata must be retained with each adopted dataset.

Dry workload is two points, three leads, one member wind field per day. Let F be unique files needed after deduplication, B total encoded bytes, R retained subset bytes and C decode CPU seconds. One lookup costs F data requests plus notification/discovery overhead, reads B bytes and returns R. Thirty daily lookups use 30F requests, 30B bytes and 30C CPU seconds. Seven days retain at most 7R plus provenance, or 7B if raw retention is permitted. Mirrors add no independent information. A map workload needs up to six point/time images with size M each, but loses member identity. Catalogue discovery adds metadata requests without weather values.

At assumed float32 six values need 24 bytes before metadata, but download B may be many orders larger. Storage, transfer and CPU prices depend on the host. USD estimates checked today remain formulas: 30B × transfer rate + 30C × CPU rate + 7R × storage rate. No effective price or free allowance was measured. Stop before unknown or excess cost, throttling or unsupported permissions. Sarracenia/ecCodes runtime costs remain even with free software.

## Mapping and tests

Map provider/product to ECCC/GEPS, model version from provenance, grid from GRIB section 3, member from ensemble metadata, run from reference time, validity from reference plus lead and interval semantics, units from decoded field, quality from bitmap/decoder flags. Record complete receipt in the adapter. Publication, revision ordering and issue semantics remain unknown unless evidenced. Never use file modification time as historical possession. Checksums identify retained bytes. Rights and retention are explicit unknowns until verified.

The #16 forecast role applies, but numeric revision ordering cannot be assumed from filenames. This proof uses invented revision numbers. Model upgrades may require separate slots. Historical replay needs archived receipts and exact payloads, which public current directories do not establish.

Run python3 -B docs/experiments/source-geps/proof.py. Expected and actual PASS covers 5 m/s member preservation, probability/notice rejection, missing receipt, late update, equality, changed grid and unavailable/over-quota fallback. [Fixture](fixture.json) is synthetic and [routes](routes.csv) records known gaps. #23 should verify fields and local performance. #35 needs retained historical inputs. No forecast skill or actual coverage has been established.

## Native contract package

| Route | Contract |
|---|---|
| GeoMet capability discovery | [XML operation, examples and OWSLib recipe](geomet/README.md) |
| GRIB2 files and AMQP notifications | [Native layout, decoded key schema and local reader](files/README.md) |
| Catalogue and probability imagery | Discovery/display only. Member retrieval remains unsupported. |

The GeoMet operation is a reviewed subset with synthetic XML bodies. Download paths and AMQP topics remain unverified, so the native-format package records the gap. Validate body contracts with `python -B scripts/source_contracts/validate.py docs/experiments/source-geps/geomet` using the shared tools available on master. The root proof runs offline on this branch. JSON Schema validation of the decoded native sample requires jsonschema. XML structure and opt-in behavior are tested by the root proof.

## Availability extension

Keep GEPS as a candidate member benchmark through AMQP with GRIB2 fallback. The [availability review](availability.md) distinguishes rolling retention from paid historical retrieval and records the two-site cutoff limits. [Dispositions](dispositions.csv) prune WMS from member trajectories while retaining discovery and synthetic testing. Earlier unresolved file and retention statements above are qualified by this dated documentation review, not by live retrieval.

## Remediation verification

On 2026-12-21 UTC the SDK comparison gained route-specific authentication and cost treatment plus OWSLib licence and maintenance evidence. The local route now cites its invented JSON specification, uses a synthetic version, and marks all network terms inapplicable. The matching disposition identity was updated with it. Existing historical audit dates remain intact.

Expected and actual results from the offline proof are three PASS lines covering member provenance and cutoff/fallback, native shapes and errors, and route integrity with immutable earlier replay. CSV widths, relative file links and `git diff --check` also pass. Live decoding, exact broker configuration, archived receipt completeness and measured forecast skill remain unverified.
