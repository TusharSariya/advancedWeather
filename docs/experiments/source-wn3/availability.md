# WeatherNext 3 availability and route review

**Keep WeatherNext 3.** Recommendation for review, checked 21 December 2026. For the St. John’s and Whitbourne comparison, keep one way to follow the same ensemble member across both sites and all three hours. Keep a second, simpler way to compare summary forecasts. This review involves no operational collection or spending. The [merged service contracts](README.md) remain the reference for requests, response shapes and SDK examples.

## What can we use it for?

| Question | Evidence for WeatherNext 3.0.0 | Limit |
|---|---|---|
| Can we forecast the observing window? | Yes in principle. The 0.1° surface product has hourly steps. Runs at 00, 06, 12 and 18 UTC reach 360 hours. Other runs reach 48 hours. | Use the 0.1° cloud field. The finer station product does not supply cloud cover. Check actual arrival and completeness. |
| Can we retrieve past forecasts? | Google documents 2024 to present. The table below shows which runs each route carries. | Google dates the release to August 2026. Use earlier runs for retrospective evaluation only. Do not claim users could have received WN3 then. |
| Can we get observations of what happened? | No. WN3 predicts conditions. | Use independent observations under #17 and observing outcomes under #34. |
| Can we reproduce a past departure decision? | Only if the selected version was demonstrably available by the decision time. | A backfill today cannot recover our original receipt time. Mark missing availability as unknown and exclude the run from strict replay. |

[Google model guide](https://developers.google.com/weathernext/guides/models) · [Delivery schedule](https://developers.google.com/weathernext/guides/dissemination) · [Project replay rule](https://github.com/TusharSariya/advancedWeather/blob/78ee7a7689953a4d3444245db4bf18a04f25e3d7/docs/decisions/0001-forecast-availability.md)

## Archive coverage by delivery route

| Layout | 2024–2025 starts per UTC day | From 2026 | What survives |
|---|---|---|---|
| [Cloud Storage, canonical](https://developers.google.com/weathernext/guides/gcs) | 4 at 00, 06, 12 and 18 | 24 hourly | All 64 members in ensemble storage. Separate statistics store has summaries only. |
| [Cloud Storage, spatial](https://developers.google.com/weathernext/guides/gcs) | 8 including 03, 09, 15 and 21 | 24 hourly | Yearly archives then per-run stores. Distinguish member and statistics buckets. |
| [Earth Engine](https://developers.google.com/weathernext/guides/earth-engine) collection and export | 8 | 24 hourly | Surface summaries. Check masks and completed exports. |
| [BigQuery](https://developers.google.com/weathernext/guides/bigquery) SQL | 8 | 24 hourly | Surface summaries. Check missing rows and complete result pages. |

**Backfill example.** For a 03 UTC run in 2025, check the spatial yearly archive if the comparison needs members. The canonical store omits that cycle. Earth Engine and BigQuery can support a summary comparison only. If two services return the same statistic for the same run, count it once.

The first and last populated timestamps, gaps, past revisions and guaranteed retention period remain unverified. The canonical time axis extends through 2032 and can hold empty slots. Spatial ensemble objects move to Nearline after 60 days, which changes retrieval costs. That transition supplies no deletion date. Check each requested group, lead, member and value before accepting a run.

## Which routes should we pursue?

The machine-readable [recommendations](dispositions.csv) and table below cover all 12 entries in [routes.csv](routes.csv). They describe priorities for this two-site study. A route can have broader technical capabilities.

| Route and tier | Recommendation | Why and when to reconsider |
|---|---|---|
| Canonical ensemble range reads, Requester Pays | **Keep** | Primary candidate for member trajectories. Use Xarray, Zarr and obstore once #14 bounds reads and #15 verifies complete slots. |
| Spatial ensemble whole-store transfer, Requester Pays | **Historical only** | Covers older interim runs missing from canonical storage. Estimate transfer and retrieval costs first. Revisit current use if it fills a demonstrated gap at acceptable cost. |
| Canonical statistics, registered | **Fallback** | Use for a summary comparison after checking the run, field and statistic. |
| Spatial statistics, registered | **Fallback** | Use for older summary runs after confirming equivalent values and times. |
| Earth Engine collection, eligible noncommercial | **Keep** | Summary baseline using `earthengine-api`. Confirm registration, eligibility and quotas. |
| Earth Engine collection, commercial | **Deferred** | Revisit for a commercial use case with a bounded budget. |
| Earth Engine export, eligible noncommercial | **Deferred** | Revisit if interactive results are insufficient. Check export completeness, retained metadata and destination costs. |
| Earth Engine export, commercial | **Deferred** | Requires a bulk export need, approved charges and the same completeness checks. |
| BigQuery SQL, monthly allowance | **Fallback** | Summary queries via `google-cloud-bigquery`. Verify entitlement, bytes scanned and remaining allowance before use. |
| BigQuery SQL, paid overage | **Deferred** | Revisit if a measured SQL advantage justifies the scan budget. |
| Anonymous forecast API | **Deferred** | Require documented WN3 endpoint, authentication policy and response shape. |
| Self-hosted inference | **Deferred** | Require WN3-specific weights, execution instructions and licence evidence. |

**Rejected use.** Never replace member 7 with a mean or percentile, even if both equal 0.25. If member access fails, use a complete eligible cached version or withhold the member comparison. A separately labelled summary can still be shown.

Google requires an [access request](https://developers.google.com/weathernext/guides/access-forecast) for real-time forecasts. Historical entitlement and effective quotas remain unverified. Both full ensemble buckets use Requester Pays. The statistics buckets disable it, but compute, storage and transfer can still cost money. [Google’s terms](https://developers.google.com/weathernext/guides/disclaimers) distinguish future and recent valid times from data at least one hour old. Confirm retention and redistribution rights before capture. See the [dry cost estimates and SDK comparison](research.md).

## Would the forecast have arrived in time?

For the illustrative 10 January 2027 decision at 00:00 UTC (9 January, 20:30 in St. John’s), the target is 02:00 UTC. The receipt times below are synthetic. For the four main cycles Google targets delivery after 7 h 45 min in Cloud Storage and 8 h 10 min in Earth Engine and BigQuery. For interim cycles the targets are 7 h 10 min and 7 h 25 min respectively. Delivery can vary.

| Candidate | Evidence at departure | Decision |
|---|---|---|
| 9 January 12:00 UTC run, lead 14 h | All required members and sites received by 19:50 UTC on 9 January | Eligible if complete and otherwise valid |
| 9 January 18:00 UTC run, lead 8 h | No receipt. Expected delivery is 01:45 UTC for storage and 02:10 UTC for summary services on 10 January | Exclude at midnight |
| Correction received at 00:10 UTC on 10 January | Arrives after departure | Preserve the original decision. Consider the revision only at a later cutoff. |

**Handoff.** #14 should bound requests, bytes, egress and retrieval fees for the selected data. #15 should preserve the model version, run, target times, members or statistics, expected and received slots, readiness checks and payload identity. For #16 record publication when known, first complete receipt, revisions and the decision cutoff separately. Retain that evidence from the start of any authorized collection.

**Offline review.** The existing `proof.py` and `validate.py` passed for synthetic member identity, missing or late data, fallback, duplicate summaries and nine service operations. The worked clock example is additionally exercised by availability_check.py through proof.py. No provider data, live SDK behavior, historical completeness or forecast skill was tested. See [offline validation](README.md#offline-validation) for rerun instructions.
