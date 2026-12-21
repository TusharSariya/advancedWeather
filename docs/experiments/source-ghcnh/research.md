> Historical initial research. Update 2026-12-21: direct official PDF download resolved the GHCNh documentation gap. See [current contract](ghcnh-files/README.md). Statements below that describe inaccessible documentation are retained as audit history, not current blockers.

# GHCNh and ISD route comparison

Research for #58, parent #50; handoff to #17. Checked 2026-12-21 UTC. Documentation and synthetic evidence only; no provider data requests, spending or measured forecast skill.

Recommend anonymous GHCNh station/year PSV as the simplest archive baseline, with Python's local `csv.DictReader(delimiter='|')`. Adoption is **blocked** on the native specification and station crosswalk checks below. Use full ISD only as an explicitly matched historical fallback. Abstain for live departure advice and operational historical replay without captured receipt evidence. These are observations, not predictions for the synthetic target 2027-01-10 02:00 UTC.

## Routes and remaining evidence

All links in this report were checked on 2026-12-21 UTC. [routes.csv](routes.csv) records capability status; limited replay means retrospective labels only, not proof of historical possession.

| Route | Layout, discovery and use | Limits and failure policy |
|---|---|---|
| GHCNh bulk PSV / Parquet | [NCEI product](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly) documents year/location downloads and station list; station identifier generally aligns with GHCNd and HOMR. Preserve source file/version and station history. | Native [documentation PDF](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf) was inaccessible through the research tool. Exact field names, scaling, nulls, file naming and revision cadence remain unverified. Do not infer them from ISD. No pagination: partition by station/year. |
| GHCNh search/order | Same product page links dataset search/map, including certified PDFs. Useful discovery, not a machine ingestion contract. | Certified PDF is distinct from bulk data; price, order latency and machine fields unverified. No automated fallback. |
| ISD full archive | [NCEI ISD](https://www.ncei.noaa.gov/products/land-based-station/integrated-surface-database) documents ASCII bulk and subset access. [2018 format](https://www.ncei.noaa.gov/pub/data/noaa/isd-format-document.pdf): station identifier is a string, date/time plus optional sections; preserve report type and raw flags. Candidate file layout `pub/data/noaa/{year}/{USAF}-{WBAN}-{year}.gz`, to verify before retrieval. | Station/year chunks; not an immutable as-issued archive. Missing file, truncated gzip, parse failure or unknown identity means unresolved. No demonstrated latency SLA. |
| Access Data Service v1 | [API](https://www.ncei.noaa.gov/support/access-data-service-api-user-documentation): GET with dataset, stations, startDate, endDate and format. Candidate pseudorequest: `/access/services/data/v1?dataset=global-hourly&stations=<verified-id>&startDate=<UTC>&endDate=<UTC>&format=json`. | Dataset-specific availability not guaranteed. Preserve returned attributes and raw response; 400 for invalid dataTypes is documented. GHCNh dataset key/quality parity not verified. Split bounded station/date windows; response completeness and limits require validation. |
| CDO v2 | [API documentation](https://www.ncei.noaa.gov/cdo-web/webservices/v2) requires token, limits each token to 5 requests/s and 10,000/day. | Product page linking CDO is not proof that its v2 dataset preserves GHCNh/ISD fields. Pagination exists; exact product registration unverified. Daily reset timezone and overage behavior unknown. Not recommended. |
| ISD Lite / daily summaries | NCEI ISD page identifies these as derived products. | Lite removes complex flags and subhourly detail; summaries cannot replace an hourly observation. Reject visibility/quality fallback. |
| Local retained snapshot | [fixture specification](fixture.json), read by [proof.py](proof.py). No network terms apply. | Only a permitted complete retained artifact with station identity and receipt evidence can support the cutoff; retention expiry means abstention. |

NCEI currently warns of migration-related delays on the product pages. Historical coverage varies by station; neither illustrative St. John's (-52.71,47.56) nor Whitbourne (-53.55,47.42) has been matched to a real station here. Do not claim coverage on the example night. Inventory coordinates do not prove station continuity: record dated moves, identifiers, sensor changes and interval overlap. Only verified station + exact observation time/report + equal normalized value/quality may contribute one observation with both references. Same hour alone is insufficient.

## Fields and #16 gaps

Map to the [proposed contract](../16-snapshot-time/README.md) and [availability rule](../../decisions/0001-forecast-availability.md):

| Contract | Native mapping / explicit gap |
|---|---|
| provider/product/version/kind | NOAA NCEI; GHCNh or ISD DS3505; retain edition/file identity, unknown if absent; observation. Inventories are static context, outside the two-kind schema. |
| grid/site | Station string, latitude/longitude degrees, elevation; original datum/height convention unknown until documented. Station lineage separate from proximity. |
| run/member | Forecast run not applicable; member not applicable (do not fabricate an ensemble member). Requires observation-specific schema convention. |
| variable/units/flags | ISD visibility positions 79–84: integer metres, 999999 missing; 160000 cap retained as censored. Position 85 quality 2/3/6/7 suspect/erroneous: unresolved. Positions 86–87 variability and its quality remain attached. Temperature scaling is not visibility scaling. GHCNh field names/scales/null codes blocked on inaccessible PDF. |
| valid | UTC observation instant, not download or target time; preserve original text, scale and conversion evidence. No hourly rounding for deduplication. |
| issued/published/received | Archive records do not establish these. Expected absent field = missing, uncertain meaning = unknown. Receipt must be recorded by collector after complete download. File modification time is not issue time. Strict #16 unknown-issue exclusion remains a gap; fixture tests the necessary receipt gate only. |
| revision | Unknown unless order evidenced; different file content is not evidence of chronological provider revision. |
| content_id/checksum | Adapter-generated immutable artifact reference and byte checksum, not station identity or evidence of availability. |
| schema/policy/snapshot/receipt_event/decision | Adapter-generated, versioned; preserve frozen manifests and exclusion reasons. |
| rights/retention | Store dated source-specific licence evidence and payload/metadata retention separately; not supplied by observation rows. |

ISD native example shape is a variable-length ASCII record with control/mandatory fields and optional groups; the fixture is an **invented normalized PSV**, not a GHCNh payload. Missing visibility stays unknown, never zero or a failure label. Unknown timestamps stay null. Cloud/visibility cannot directly establish camera, visual or telescope success.

## Cost and rights, dry estimates

Planning date 2026-12-21, USD. No billed service selected and no trial credits counted. Public bulk download is the no-charge access baseline; no billing account is indicated by the product pages. No contractual rate allowance or reset period was established for bulk/subset access. Stop on throttling; do not convert it into paid access. Certified order pricing and product-specific redistribution rights are unresolved. Public access alone does not grant blanket redistribution of contributing agencies' material; retain synthetic fixtures until terms are verified.

Let B be one compressed station/year artifact, P one subset response, I station inventory bytes, K retained index bytes; all unknown until an approved bounded inspection. Two stations use two files. Once/day, 30 days, seven complete daily snapshots retained:

| Route/tier | One lookup | 30 days requests and returned bytes | Retained bytes / compute / total |
|---|---|---|---|
| Bulk anonymous | 2 requests, 2B returned | 60 requests, 60B; +1 inventory request and I if refreshed once | 14B+I+K; O(uncompressed records); provider reads unknown |
| Subset anonymous candidate | 1 combined request, P returned | 30 requests, 30P (plus any splitting) | 7P+K; provider scan bytes unknown |
| CDO registered free candidate | ceil(rows/page_size) requests, P total | 30 times pages; stop before token quota | 7P+K; coverage and billing terms unverified |
| Certified PDF paid/unknown | Order count and quote unknown | 30 orders only if authorized; no estimate available | Not suitable for parity; no assumed free allowance |
| Local self-hosted retained copy | 0 remote requests, local read up to 2B | 0 remote requests after authorized acquisition | 14B+I+K; hardware/storage/energy prices unknown |

Total USD = provider fee + egress_GB × egress_rate + retained_GB_month × storage_rate + CPU_hours × compute_rate. Provider access fee baseline $0 for anonymous files; local/network costs unknown, not $0. Bytes read at provider are unknown even for a small subset. No measured bytes or commercial overage price is asserted. A seventh-day expiry cannot preserve indefinite replay; retain decision metadata under a separately approved policy.

## SDK matrix and trace

Checked 2026-12-21; no packages installed. Provider product/API pages above expose file formats and REST, but no product-specific supported SDK was found there. No generated client with verified product schema was identified; this is a bounded negative search, not proof none exists.

| Package / language | Maintainer, evidence and licence | Route coverage, auth, cost, recommendation |
|---|---|---|
| Python csv / Python | PSF; [current docs](https://docs.python.org/3/library/csv.html), [source](https://github.com/python/cpython), [PSF licence](https://docs.python.org/3/license.html). Maintained standard library; pin runtime at implementation. | Local PSV/CSV reader only, no authentication or service fees. Least complex choice preserving all raw strings. Transport remains separate and unimplemented. |
| pyarrow / Python | Apache; [read_table](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.read_table.html), [repository](https://github.com/apache/arrow) Apache-2.0. Current versioned docs demonstrate maintained API; version not pinned here. | Local Parquet decoder, no NOAA retrieval proof; no auth/fee for local read. Preserve schema and metadata, avoid premature column projection. Optional when Parquet required. |
| rnoaa / R | rOpenSci; [repository](https://github.com/ropensci/rnoaa) MIT, [1.4.0 docs](https://docs.ropensci.org/rnoaa/) warn planned archival. | [isd(usaf,wban,year,additional=TRUE)](https://docs.ropensci.org/rnoaa/reference/isd.html) retrieves/parses legacy ISD. No GHCNh parity established; not chosen as maintained successor client. CDO token applies to its CDO functions, not blanket archive auth. Software free, network/storage separate. |

Offline trace: `open(fixture, newline='')` → `csv.DictReader(..., delimiter='|')` → retain raw strings → check receipt and identity → decode declared metre visibility → quarantine flags → deduplicate exact verified observations retaining references. The actual fixture JSON embeds PSV rows. Parser errors must propagate; absent fields raise rather than invent defaults. For future GHCNh: use the same documented reader only after native schema validation. For Parquet, `pyarrow.parquet.read_table(local_path)` is documented pseudocode, unexecuted. For raw HTTPS, a standard transport is justified only after the SDK gap is reviewed; do not implement endpoint assumptions now. HTTP errors, incomplete files and lost metadata must stop ingestion.

## Reproduce and handoff

Run `python3 -B docs/experiments/source-ghcnh/proof.py` from repository root. Expected and actual: PASS for matched references, late revision cutoff/equality, unknown receipt, station move, suspect/missing visibility, fallback parity and unavailable/over-quota abstention. Negative mutation of the expected observation value raises AssertionError. CSV shape, relative links and `git diff --check` checked separately.

#17 receives a conservative identity/quality gate, not a real station crosswalk or operational adapter. Reverse abstention only after native GHCNh schema/rights, station lineage, issue/receipt policy and observed endpoint behavior are evidenced. Parent #50 should preserve these gaps rather than count this as validated coverage.
