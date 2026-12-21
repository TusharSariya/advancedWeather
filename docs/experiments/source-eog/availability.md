# EOG availability review

Keep monthly radiance as a candidate lighting baseline for #26. Prune EOG from the forecast and tonight-brightness inputs. Defer automated acquisition and the unverified point query. Checked 2026-12-21 using public documentation only. The [route recommendations](dispositions.csv) preserve all four [existing routes](routes.csv). No collection, entitlement test or measured forecast skill is implied.

## Forward coverage and route decisions

All four routes concern observations or context. None supplies forecast valid steps, future runs, ensemble members or event predictions. Monthly and annual aggregation periods are not issuance schedules. Exact release hours, delivery lag and guaranteed update cadence are undocumented. Actual first complete receipt must be measured separately from the creation timestamp in a filename.

| Route | Recommendation and purpose | Coverage and backfill | Reconsideration |
|---|---|---|---|
| Monthly v1 registered | Keep for monthly lighting context | Follow the product page's Download Tiled or Download Non-tiled link, select month and configuration, retain radiance and counts. Object listing and current terminal month remain unverified. | Verify rights, matching grids and usable counts at both sites before adoption |
| Annual v2.2 registered | Fallback for long-term context only | Follow Go to Download V2.2 and preserve year, creation identifier and mask edition. Never substitute a year for a month without changing the comparison. | Prefer monthly evidence when seasonal variation matters |
| Programmatic OAuth2 paid subscriber | Deferred for recurring context acquisition | Transport for selected composites, not another independent dataset or forecast archive. Use provider Requests token and bearer-download recipe after authorization. | Require a bounded price, entitlement and documented object listing |
| Query unknown | Deferred for point extraction | No verified general point API or Newfoundland coverage. Provider profiles and demonstration displays do not prove an arbitrary-coordinate service. | Require endpoint documentation, counts, edition identity and receipt metadata |

The [product page](https://eogdata.mines.edu/products/vnl/) documents monthly history for 2012–2020 and mentions 2021 masks. It describes annual v2 input coverage for 2012–2020, including partial-year 2012 alternatives. These are documented historical ranges, not a verified newest archive date or a v2.2 completeness claim. Its page publication date is unspecified. The linked [v2.2 readme](https://eogdata.mines.edu/products/vnl/VNL_v22_readme_20230707.pptx) carries 20230707 in its filename but was inaccessible to the research browser on 2026-12-21. That identifier does not establish publication or delivery time. Latest populated dates, retention guarantees, missing months and revision retention remain unknown.

Monthly vcm and vcmsl configurations differ in stray-light treatment. Retain avg_rade9h, cf_cvg and cvg together. Annual average, median, extrema and masked variants have distinct meanings. Annual masks applied retrospectively can revise monthly context. Preserve the mask edition rather than treating reprocessed history as what was available then. Both illustrative sites lie inside the advertised geographic envelope, which does not establish usable pixel support. Cloud and seasonal illumination can leave gaps. Historical observations downloaded today are backfill, not historical forecast vintages or exact decision replay.

## Access and provenance

The [registration guidance](https://eogdata.mines.edu/products/register/), checked 2026-12-21, explicitly dates paid programmatic access to 2026-06-01. The page publication date is unspecified. Free account registration is not evidence of free automated access. Subscription amount, quota, commercial eligibility and exact product redistribution rights remain unresolved. Check the [product licence](https://eogdata.mines.edu/files/EOG_products_CC_License.pdf) before collection. No fees were incurred here.

Compressed GeoTIFF is the documented delivery format. The [existing client contract](README.md#native-file-and-client-contract) uses Rasterio for local decoding and the provider Requests recipe for transport. Neither supplies a missing archive listing or proves live access. Record source URL, satellite, configuration, product and mask edition, covered month/year, original units, grid, coordinates, counts, nodata interpretation and content checksum. Store provider creation, documented release if known, actual first complete receipt of the matching radiance/count pair, and revision separately. Preserve unknown publication as null. There is no member identity. Retain earlier bytes and metadata within verified rights because replacing a cached edition destroys replay evidence.

## Synthetic two-site decision

At 2027-01-10 00:00 UTC, target 02:00 UTC, the [proof](proof.py) extends the [synthetic pixel](fixture.json) to St. John's and Whitbourne. An explicitly synthetic December 2026 monthly pair received at 22:00 UTC the previous day may supply context. This does not assert a real December delivery or target-night coverage. Ten cloud-free observations remain ten, and zero observations leave radiance unknown.

A revision received at 00:10 cannot change the midnight choice. Missing receipt, an incomplete pair, the wrong site, the wrong month or an annual replacement yields no monthly comparison. The older timely pair remains selected when a late revision is added. The same annual input may be useful in a separately labelled long-term comparison. This conservative synthetic policy requires the requested month, not an invented provider expiry period. No brightness percentage or observing-success claim follows.

Run `python3 -B docs/experiments/source-eog/proof.py`. Tests cover existing contracts, route parity and negative recommendation tables, plus both-site selection and receipt cutoffs. #26 and #50 receive these limits and [recommendations](dispositions.csv). Adoption needs actual permitted file validation and receipt evidence. A documented query or affordable automated archive may change route priority, but cannot create future weather or lighting predictions.
