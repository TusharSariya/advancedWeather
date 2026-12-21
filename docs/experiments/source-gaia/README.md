# Gaia interface research

Checked 2026-12-21 for #74 and #50. Handoff to #19 and #39. Recommend Astroquery Gaia for bounded DR3 queries and a retained result with explicit edition. This investigation deliberately pins DR3. Adoption of another release requires separate field and identifier reconciliation.

[Native TAP contract](tap/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) form the deliverable. All samples are synthetic. No provider data was retrieved.

| Route | Client and role | Evidence and limits |
|---|---|---|
| Anonymous TAP | Python Astroquery Gaia launch_job and get_results | [Maintainer guide](https://docs.astropy.org/projects/astroquery/en/latest/gaia/gaia.html) documents synchronous queries and Astropy tables. Selected CSV contract below. Runtime fidelity untested |
| Registered TAP | Same client, login and asynchronous jobs | Guide documents authentication and persistent jobs. Async lifecycle and user storage operations remain outside this scoped contract |
| Bulk tables | gzip and CSV readers | [ESA bulk-download presentation](https://wiki.ivoa.net/internal/IVOA/ParquetInAstronomy/Bulk_download_for_DR4-public.pdf) identifies the DR3 gaia_source CSV repository. Individual file listing, partition boundaries and schema comments require verification |
| Partner mirrors | Candidate standard TAP clients such as PyVO | Mirror edition, table naming, quotas and native responses were not verified. No interchangeable fallback established |
| Retained extract | Python csv local reader | Tested selected fields only. Requires exact query, release and receipt |

The [Astroquery repository](https://github.com/astropy/astroquery) and current development documentation provide maintenance evidence. Python, Astropy community, BSD-3-Clause. No pinned runtime was installed or tested. PyVO is a protocol client candidate requiring service-specific checks. Raw HTTP offers no advantage for the selected query. Standard CSV/gzip readers decode local bulk files but do not discover their complete partitions.

## Meaning and costs

The [DR3 source datamodel](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html) defines a 64-bit source identifier scoped to its release, ICRS degree positions, reference epoch in Julian years, proper motions in mas/year and G magnitude. pmra includes cos(declination). BP minus RP colour may be absent. Preserve quality columns when expanding the selected projection. This small query omits uncertainties and quality diagnostics and is insufficient for scientific motion propagation. No cross-release join on source_id is allowed without validated correspondence.

Anonymous public query is the baseline candidate. Provider price, enforced row/timeout limits, rate reset, account quota, redistribution terms and paid alternatives were not independently established. Stop on unknown entitlement. Let B be returned CSV bytes, Q server scan bytes and C server compute, all unmeasured. One sync lookup uses one request and returns B, with unknown Q and C. Thirty daily lookups use 30 requests and 30B bytes without reuse. Seven-day retention uses 7B plus provenance. Local storage and egress cost equal their unknown rates times bytes. Bulk download may require much larger compressed files F, then decode CPU and expanded storage. No currency total or zero-total-cost claim is supported. A static catalogue usually needs no daily re-download. Publication is edition-driven, with no forecast latency promise.

For #16, release/table/source identify the static asset, ref_epoch describes the astrometric reference epoch, and query plus projection identify the extract. Provider publication and local receipt are separate. Receipt is adapter-generated UTC, missing receipt remains unknown. Member and forecast lead are inapplicable. Site is not a catalogue column and the example terrestrial sites do not change the stored ICRS record. A 00:10 receipt cannot affect the 00:00 decision. Over-quota or unavailable primary can use only a compatible previously received extract, otherwise abstain. A mirror requires release and field parity before substitution.

Run `python3 -B docs/experiments/source-gaia/proof.py`. Expected and actual checks pass magnitude and motion preservation, missing colour, release mismatch, late/unknown receipt, outage and malformed motion. Validate TAP examples with `python -B scripts/source_contracts/validate.py docs/experiments/source-gaia/tap`. Native SDK execution, full-table quality, bulk partitions, mirrors and live errors remain unverified.

## Availability extension

Keep bounded DR3 TAP selections as static context and qualified retained extracts as fallback. Defer larger jobs, bulk and mirrors pending their completeness and parity evidence. The [availability review](availability.md) separates observation coverage, publication and receipt, and the [route dispositions](dispositions.csv) record each recommendation. No future-night brightness or weather forecast is supplied.
