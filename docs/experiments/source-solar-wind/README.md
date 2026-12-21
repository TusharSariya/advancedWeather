# Solar wind access comparison

Checked 2026-12-21 UTC for #78, parent #50 and consumer #28. Prefer a tested SWPC client that retains each spacecraft and measurement time. Keep the raw response and complete receipt evidence. This report uses documentation and synthetic checks only.

## Routes and fields

The [NOAA product page](https://www.swpc.noaa.gov/products/real-time-solar-wind) now redirects to a solar-wind page. It describes upstream spacecraft measurements. A display alone cannot establish a machine schema or an archive. Exact current spacecraft selection, latency and historical retention need verification.

The [2026 format notice](https://www.weather.gov/media/notification/pdf_2026/scn26-21_Data_Format_Changes_Impacting_SWPC_Products.pdf) is indexed with legacy mag-2-hour and summary endpoints, but the PDF could not be opened. Treat legacy table-array headers and current object records as distinct versions until verified. Do not infer current compatibility from an old filename. Magnetic and plasma feeds must preserve UTC time, source spacecraft, active-source flag, frame, quality, Bz in nT and speed in km/s. Density and temperature require their own units. Missing values remain unknown. Neither pagination nor an unlimited archive is established. A rolling window is an overwrite risk.

Current JSON routes are documented by the client sources below as rtsw_mag_1m.json and rtsw_wind_1m.json under /json/rtsw/. Those are candidates for anonymous access. No registered, paid or self-hosted data tier was verified. A locally retained matching pair is a fallback only while its measurement age remains within an explicit application limit. Forecasting the 02:00 local observing opportunity from current solar wind requires a separate model.

## SDK comparison

Evidence checked on the report date.

| Client | Maintenance, licence and access | Decision |
|---|---|---|
| Python swpc-kit, Tabrigos | [Repository](https://github.com/Tabrigos/swpc-kit) documents beta 0.3.0, tests, changelog and MIT licence. Optional HTTP client, public NOAA feeds | Candidate retrieval and parser. Verify deployed format compatibility before adoption |
| Python solar-mcp, qso-graph | [PyPI](https://pypi.org/project/solar-mcp/) documents anonymous access, GPL-3.0-or-later and solar_wind tool. Retrieved page listed May 2026 while search indexed later versions | Convenience server. Resolve release and metadata fidelity before selection |
| Python standard library json | [Documentation](https://docs.python.org/3/library/json.html), Python core, PSF licence | Local reader for retained records only |

The swpc-kit README names rtsw_mag_1m and rtsw_wind_1m client methods and pure parsers. Its models retain source and active status, with a latest_active helper. It documents data-time separately and errors for rate limiting and incomplete sources. Preserve raw responses to validate any normalization. No package was installed or exercised here.

A future client trace calls those two methods, retains the original bytes and receipt times, then joins validated samples by UTC instant and compatible source. Inspect bz_gsm and speed while retaining units. Reject missing, mixed-frame or stale samples. On RateLimited or SourceNotReady, use a compatible cached pair or abstain. Search of provider documentation, PyPI and GitHub found no provider-owned packaged SDK. Standard transport is a fallback only if the candidate clients lose required provenance.

## Costs and rights

For one lookup let magnetic and plasma transfer sizes be M and P bytes. Two requests and M+P transferred bytes are expected for separate full responses. One daily lookup over 30 days gives 60 requests and 30(M+P) bytes. Seven retained daily snapshots use at most 7(M+P) before compression. Parsing costs scale with row count. Hosting, storage and egress rates depend on deployment and are unknown. All figures are dry formulas in a USD budget dated 2026-12-21, with no purchased service.

Anonymous availability does not establish quota, service guarantee or redistribution rights. Provider limits, billing policy and payload reuse terms were not confirmed. No free trial or recurring allowance is assumed. Stop on throttling or unknown entitlement. All measured charges here are zero because only public documentation and synthetic files were used.

## Comparable route budget, checked 2026-12-21

The following dry estimates use one lookup daily for 30 days and seven daily snapshots retained. They assume full successful responses with no retries. Transfer sizes, compression ratios and compute times are unknown. A lookup serves both illustrative site decisions because the upstream observations are shared. No geographic duplicate request is needed. These are workload formulas, with USD as the comparison currency and no verified provider tariff or numerical price.

| Route and scope | Requests per lookup / 30 days | Bytes read and returned per lookup / 30 days | Seven-day retained bytes | Compute, charges and limits |
|---|---|---|---|---|
| Current JSON, one magnetic and one plasma response | 2 / 60 | Full client response bodies M+P / 30(M+P). Provider internal reads and wire overhead unknown. A selected sample is smaller than the downloaded files | 7(M+P), plus provenance | Parse both files and join their rows. CPU time and local storage/egress rates unknown. Anonymous candidate, billing requirement and quota/reset policy unverified. Stop on throttling, unexpected authentication or fee requirements |
| Legacy windows, one selected magnetic/plasma window pair | 2 / 60 if the selected legacy routes still exist | Full bodies Lm+Lp / 30(Lm+Lp). Internal reads, compression and present payload sizes unknown | 7(Lm+Lp) | Parse both selected windows. No assumption that a longer window costs the same bytes as current JSON. Requesting k window pairs multiplies counts and sums their bytes. Current compatibility, tariff, quotas and overage policy unknown. Defer acquisition pending a current contract |
| Product display and one optional text or PNG export | N / 30N, N unknown and includes page assets, data calls and refreshes during a fixed viewing session | Browser bytes D / 30D, including refreshes. Internal source reads unknown. Export E is a separate retained file. If generated locally it adds no request, otherwise its request/transfer belongs in N and D | 7E if retaining only exports, plus provenance. Retaining browser assets would require a separate allowance | Browser rendering and export CPU depend on selected range and resolution. Automatic refresh makes an unbounded open tab unsuitable for this estimate. No verified tariff, allowance, quota or billing condition. Disable refresh or bound session duration before measuring |
| Local synthetic fixture, one offline proof | 0 / 0 network requests | Local file reads F / 30F if run daily. Network read, return and egress terms inapplicable | F for one unchanged fixture, or at most 7F for seven distinct synthetic editions, plus proof files | Local interpreter CPU and disk use only, unmeasured. No remote authentication, billing account, quota reset, trial or overage. The repository fixture specification defines the records |

For a chosen deployment, estimate 30-day cost as request charges plus compute hours times its hourly rate, transfer GB times applicable egress rate, and retained GB-month times storage rate. Seven daily snapshots give a steady-state storage ceiling from the table. Starting empty gives lower first-month average storage. Rates, storage metadata overhead, export sizes and run times remain unknown. Caller-side filtering cannot reduce the bytes already downloaded. Neither an HTTP error nor a quota retry is a free operation by assumption, so failed attempts must enter any future request and transfer ledger.

The [NOAA Solar Wind documentation](https://www.spaceweather.gov/products/solar-wind), rechecked 2026-12-21, documents separate magnetic/plasma JSON, automatic display refresh and text/PNG exports. It supplies no request-price or quota table used here. Only that documentation was opened for this follow-up. No feed, export or archive was requested. Legacy windows remain subject to the earlier inaccessible format notice. The [local fixture](fixture.json) defines the synthetic workload and has no provider transport terms. Retention and redistribution of future downloaded data or exports require source-specific rights evidence before collection. A locally readable payload alone does not establish those rights.

## Mapping and proof

Map source spacecraft and product to provenance, measurement time to observation validity, frame and units to variable metadata, flags to quality. Issue, publication and revision order may be missing. Record complete receipt locally. Member and model run are inapplicable to direct measurements. Adapter-generated IDs cannot prove provider revision order. #16 needs an observation policy and explicit freshness threshold, with no reconstruction of past receipt from today's feed.

[fixture.json](fixture.json) supplies Bz −5 nT in GSM and contemporaneous 400 km/s speed. [proof.py](proof.py) uses a five-minute freshness limit only as a synthetic assumption. It rejects frame mismatch, old speed, unknown receipt and late data, while equality permits the new version. Outage/quota fallback uses the same eligibility checks.

Run python3 -B docs/experiments/source-solar-wind/proof.py. Expected and observed result is PASS. CSV shape, local links and whitespace checks pass. Actual schema, spacecraft behavior, SDK integration, rights and quotas remain unverified. #28 receives these gaps with the proposed client comparison.

## Native service detail

| Route | Contract |
|---|---|
| Current magnetic and plasma JSON | [SWPC operations, examples and local SDK recipe](swpc/README.md) |
| Legacy windows | Format notice inaccessible, current compatibility unverified |
| Product display | Human interface, no numeric API contract inferred |
| Local fixture | [Synthetic records](fixture.json) and tested local reader |

The SWPC folder adds a standalone OpenAPI 3.1 subset and named operation-bound examples. It records which requirements come from client evidence and which transport behaviors remain unknown. The shared offline validator and native failure checks passed on 2026-12-21. Full SDK execution and provider schema confirmation remain outstanding.

## Availability recommendation

Keep current JSON for upstream observation context, defer legacy ingestion and use the display for historical context only. The [availability review](availability.md) documents the 24-hour window, SOLAR-1 transition, archive limits and two-hour decision failure. [Route dispositions](dispositions.csv) cover every original route. The synthetic fixture remains a test resource, not a live source.
