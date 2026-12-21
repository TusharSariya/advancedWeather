# MRDEM availability for observing decisions

Keep MRDEM as a coarse terrain fallback, not a forecast. Review checked 2026-12-21 for #59. No provider payloads or live clients were exercised. Recommendations apply to distant terrain at St. John's and Whitbourne, not nearby tree clearance or access.

## Time and editions

The [NRCan specification](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/MRDEM_MNEMR/CanElevation-MRDEM-Product-Specifications.pdf), edition 1.2 dated 2025-06-20, records first edition 1.0 on 2024-02-28 and edition 1.1 on 2025-03-19. These are the earliest and latest documented edition dates in this review, not verified archive bounds. Version 1.1 changed vertical transformation and DSM inputs. Version 1.2 corrected horizontal offsets in HRDEM-derived areas. Old and new editions must not be mixed silently.

DTM represents ground, DSM surface objects and DTMS source categories. All are static context. None supplies forecast vintages, nowcasts, event predictions, hourly resolution or a future horizon. Acquisitions vary across the mosaic. An edition date does not date every observation or establish first delivery. Release cadence is irregular and no schedule, delivery SLA or measured latency was established. Future observing windows can use retained context subject to suitability, not an invented valid time.

## Routes and retention

[Official discovery guidance](https://nrcan.github.io/CanElevation/stac-dem-mosaics/) has no publication date displayed, checked 2026-12-21. It identifies `mrdem-30`, STAC discovery and COG range reads with standard Python clients. Follow returned item and asset identifiers rather than constructing a dated archive URL. The [usage guide](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/MRDEM_MNEMR/CanElevation-MRDEM-Usage-Guide.pdf) version 1.1 dated 2026-07-15 supplies file extraction recipes. Its hillshade assets are visual context, not numeric heights. The licence page again failed retrieval on 2026-12-21. The existing [contracts](README.md#native-contracts-and-recipes) retain exact request examples and unresolved endpoints.

| Route | Disposition for this study | Backfill and limits |
|---|---|---|
| STAC | Keep for discovery | PySTAC-Client JSON items and assets locate current coverage, not a proven edition archive. Preserve pages and chosen asset identity. |
| COG window | Keep for numeric coarse terrain | Rasterio reads DTM and matching DTMS windows. DSM is separate surface context, not a substitute for ground. Freeze transform, masks, datum and edition. |
| Whole COG | Deferred for two-site retrieval | Same numeric product with larger transfer. Reconsider for a justified regional offline cache. No independent history supplied. |
| VRT | Fallback for numeric mosaics | Rasterio/GDAL XML dependencies may change. Retain every referenced asset or immutable subset before claiming replay. |
| WMS | Rejected for numeric elevation | Rendered imagery cannot supply the required raw elevation and source mask. May be reconsidered separately for display. |
| WCS | Deferred for numeric subsets | No current verified request contract or archive found. Require documentation and bounded validation before promotion. |
| Local subset | Fallback for replay | Use retained GeoTIFF and receipt manifest, no SDK network call. Missing prior capture means historical decision unavailable. |

No reviewed route establishes complete historical editions, guaranteed retention or gap-free coverage. A current download of revised terrain reconstructs context, not what was available at departure. For exact backfill, look up the local decision manifest and its immutable subset with matching source grid and edition. If absent, report unavailable. Public STAC or file discovery can support a separately labelled reconstruction only. Mirrors are not independent evidence.

Anonymous public examples do not establish unlimited entitlement or zero infrastructure cost. No subscription tier was verified. Preserve asset-specific attribution and confirm retention and redistribution rights before provider capture. The earlier [rights and dry cost audit](README.md#dry-cost-and-rights) remains relevant. Whole files and VRT dependencies need separate byte budgets. This review spends nothing and changes no retention policy.

## Synthetic cutoff example

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare both sites for 02:00 UTC. This target does not become DEM validity. [proof.py](proof.py) extends the existing synthetic A/B records to separate site identities and runs [availability_check.py](availability_check.py).

A matching ground/source subset received completely at 23:50 UTC is eligible as coarse context. A revision received at 00:10 cannot alter the midnight decision. Missing receipt, the wrong site, DSM supplied as ground, an incomplete source pair or known unsuitable terrain is rejected. Both sites must be present. Unknown tree height remains unknown. There is no invented universal expiry age for static terrain. Known changed terrain makes an old subset unsuitable even if its receipt passes.

Record edition and release evidence when known, actual first complete receipt, revision ordering, content identity, original asset URLs and STAC metadata, acquisition evidence, site footprint, grid registration, datum, masks, source codes and suitability review. Forecast run, member and time-step validity are inapplicable. Preserve the decision cutoff, target window and exclusions separately. Missing native release time stays missing and needs the proposed static-context policy, not a fabricated forecast issue time.

## Handoff and pruning

[dispositions.csv](dispositions.csv) covers all seven original routes without changing their access claims. Keep discovery and window reads, retain VRT and local fallback, defer whole files and WCS, and prune WMS from numeric calculations. #20 must establish actual pixel coverage, paired provenance, licence and registration. #21 must bound distant-horizon use and investigate nearby obstructions independently. Parent #50 receives the comparison, not a measured skill claim. Better immutable edition history, a verified subset contract or a regional cache requirement can change these priorities. Missing receipt evidence remains a replay blocker even if archive access improves.
