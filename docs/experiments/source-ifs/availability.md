# IFS availability and pruning review

Keep IFS as a candidate member forecast source. Checked 2026-12-21 for #60 and consumers #23 and #35. Retain one primary endpoint and equivalent mirrors, and reserve MARS for historical evaluation. This is documentation research with synthetic checks, not collection authorization or measured forecast skill. See [recommendations](dispositions.csv) and [existing contracts](README.md).

## Useful future information

IFS supplies forecasts, not observing outcomes or a camera nowcast. MSL in the existing example is a pressure field, not evidence of clear sky. Cloud parameters, levels and units need their own catalogue checks before an observing score. Neither forecast output nor reanalysis is an observed success label.

The [current technical overview](https://confluence.ecmwf.int/spaces/DAC/pages/272310539/ECMWF%2Bopen%2Bdata%2Breal-time%2Bforecasts%2Bfrom%2BIFS%2Band%2BAIFS), updated 2026-11-11, lists four daily initializations at 00, 06, 12 and 18 UTC. Atmospheric ensemble output has 3-hour steps through 144 hours, then 6-hour steps through 360 hours for 00/12 runs. The 06/18 ensemble stops at 144 hours. Open control output stops at 90 hours for 06/18. Wave members are separate products. Probability summaries and cyclone tracks cannot replace member fields. Tracks depend on active cyclones. The grids are global, but site extraction and coastal representativeness remain untested.

The [dissemination schedule](https://confluence.ecmwf.int/spaces/DAC/pages/272310483/Dissemination+schedule), updated 2026-12-10, describes transfer starts, not complete receipt. For ensemble short leads the 18 UTC run starts transfer during 00:40–00:55 the next day. Its full service offers hourly short leads, which does not imply hourly public-subset coverage. The [open-data page](https://www.ecmwf.int/en/forecasts/datasets/open-data), checked this date with no displayed publication date, says the lower-resolution release follows the end of real-time dissemination and 0.1° follows two hours later. Actual latency and mirror completion have not been measured. A scheduled run must never stand in for a receipt.

## Routes, history and pruning

| Existing route | Recommendation and purpose | History and next decision |
|---|---|---|
| ECMWF index and ranges | Keep for recent member fields | Rolling window only. Preserve complete receipts locally. Reconsider if documented fields or delivery cannot serve the observing window. |
| AWS mirror | Fallback for identical fields and candidate backfill | Registry explicitly permits older versions to remain. Inspect dated coverage under future authorization before relying on an older run. |
| Azure mirror | Fallback for identical fields | Longer retention described by ECMWF but exact bounds unknown. Confirm token and coverage before use. |
| Google mirror | Fallback for identical fields | Longer retention described by ECMWF but exact bounds unknown. Confirm dated objects and costs before use. |
| historical archive | Historical only for operational forecast vintages | MARS is the longer-history route. Entitlement and precise field dates remain unresolved. Reconsider live use only with an approved delivery service need. |

The open-data page states 12 runs, roughly 2–3 days. The technical overview says approximately four days and says cloud replicas retain data longer. These descriptions conflict in window length. Plan around a short rolling portal, not a guaranteed four-day recovery window. The [AWS registry](https://registry.opendata.aws/ecmwf-forecasts/), checked 2026-12-21 with no displayed publication date, identifies `ecmwf-forecasts` in `eu-central-1` and anonymous access, but guarantees neither a starting date nor completeness. Do not transfer the portal retention limit to every cloud replica.

The [Azure catalogue](https://planetarycomputer.microsoft.com/dataset/ecmwf-forecast/) and [Google marketplace entry](https://console.cloud.google.com/marketplace/product/bigquery-public-data/open-data-ecmwf/) returned no usable coverage text in this review. Provider client documentation and ECMWF's overview establish the mirror routes, not a complete archive interval. Azure requires a short-lived SAS token according to that overview. Earliest and latest populated forecasts, deletion policies, missed cycles and historical corrections remain unknown separately for all three mirrors. No dataset listing was requested.

Open data [launched on 2022-01-25](https://www.ecmwf.int/en/about/media-centre/news/2022/ecmwf-makes-wide-range-data-openly-available) at 0.4°. The [2024-02-29 announcement](https://www.ecmwf.int/en/about/media-centre/news/2024/ecmwf-releases-much-larger-open-dataset) documents the change to 0.25°. The current overview dates 0.1° to 2026-10-20. These are release milestones, not proof that every intervening vintage remains retrievable. Older grids, parameters and model cycles must be separate evaluation strata. Latest actual stored timestamp is unverified, and 2027 coverage is hypothetical.

[MARS guidance](https://confluence.ecmwf.int/spaces/DAC/pages/228871382/MARS%2BArchive%2BData), updated 2026-09-04, distinguishes expired operational forecasts from reanalysis and experiments. It documents service-account fees and conditional research waivers. The page also retains an obsolete public-service decommissioning notice, so follow the [current archive access entry](https://www.ecmwf.int/en/forecasts/access-forecasts/access-archive-datasets), publication date not displayed, into the Archive Catalogue for the exact requested field. An account is not proof of entitlement. Earliest and latest member-7 MSL vintages, missing dates, historical grids and delivery time are not established here. A broad archive age cannot establish a specific forecast series.

## Backfill and capture

For a dated cloud backfill use provider-maintained Python `ecmwf-opendata` with an explicit source, model, date, time, grid, stream, parameter, lead and member. The [client](https://github.com/ecmwf/ecmwf-opendata), checked this date with no single documentation publication date, supplies index-based selection. Preserve its version and request. Avoid implicit latest. Cloud mirrors are copies, not independent ensemble members.

The [format guide](https://confluence.ecmwf.int/spaces/DAC/pages/738041084/ECMWF%2Bopen%2Bdata%2Bfile%2Bnaming%2Band%2Bformats), updated 2026-10-23, gives `ROOT/YYYYMMDD/HHz/ifs/RESOL/STREAM/` followed by reference time, lead, stream and file type. Member GRIB messages selected as `type=pf` may reside in aggregate `ef` files. Do not manufacture a `pf` filename from a message key. Cycle 50r1 retired `scda` and `scwv`. The 0.1° layout splits `sfc` and `pl`, whereas 0.25° combines levels. Use ecCodes 2.42.0 or newer for decoding as recommended there. Index offsets must belong to the same object version.

For older forecasts absent from mirrors, browse the Archive Catalogue for `class=od`, `stream=enfo`, `type=pf`, date/time, step, number 7, parameter and level. Generate the request there and submit through `ecmwf-api-client` only after entitlement review. GRIB is preferred for retaining identity. An area or grid conversion is a derived representation and must be recorded. The existing [archive protocol gap](archive/README.md) remains open. ERA5 or a modern reforecast is not an original operational vintage.

Open data carries CC BY 4.0 plus ECMWF terms. The public subset has no provider data-access charge, but storage, transfer and computation are not assumed free. Archive service fees, waivers and rights require verification before retrieval. Existing [dry costs](README.md#dry-costs-and-tiers) remain estimates. No cloud or API operations were executed.

Record issue time, documented publication when known, actual first complete receipt, valid times, source/model cycle, grid, member, parameter and units, object identity, index and payload provenance, revisions, decoder version, both site extractions and completeness. Keep revisions immutable. A later archive export can support retrospective forecast evaluation but cannot reconstruct our historical receipt. Unknown receipt stays unknown.

## Synthetic midnight decision

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare St. John's and Whitbourne for 02:00 UTC. The public 3-hour ladder has no exact 02:00 field for either 12 or 18 UTC initialization. No interpolation is authorized here. The [offline proof](proof.py) therefore accepts synthetic complete pairs at 00:00 and 03:00 from the January 9 12 UTC run, received at 20:00, solely as bracketing context. It abstains on an exact 02:00 request. This is not a trip recommendation.

A revision first received at 00:10 cannot change midnight's pair. Missing receipt, incomplete sites, wrong model/member/grid, or a stale run mismatching the requested identity are excluded. The 18 UTC member cannot be assumed ready at midnight from its nominal run time. The old six-hour fixture remains an intentionally artificial timestamp test, not a plausible measured delivery claim. A deterministic control cannot fill a missing member.

Consumers #23 and #35 should retain IFS for comparative experiments but prune exact-hour public-subset scoring until an explicit temporal policy or entitled hourly product is reviewed. Revisit archive priority after field-specific coverage and costs are verified. Revisit forecast usefulness only after held-out observing evidence. The proof tests selection integrity and table coverage offline, not SDK behavior, historical completeness, or forecast skill.
