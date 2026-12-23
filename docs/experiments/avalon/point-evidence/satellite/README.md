# GOES point evidence for the 2026-12-21 16 UTC scan group

Issue #705, part of #691. Checked 2026-12-22. The input is the [#466 retained decoder evidence](../../../m4/satellite/README.md) and the [#504 product view](../../../m4/ui/source-07/README.md). The underlying [native sample artifact](../../../24-native-scenes/native-evidence.json) reproduced byte for byte from the permitted local cache. [Retained metadata](retained-metadata.json) adds the native product version and first x/y axis coordinates read from each verified netCDF object and the cache expiry, keyed by object digest. NOAA GOES-R ABI attribution applies throughout. Incremental provider requests, acquisition and spend were zero.

## Retained point and time support

The selected point is the public St. John's C13 apparent centre at 52.717286° W, 47.570364° N. The sampler projects both angles using the file's sweep-x ellipsoid and tests the point against the native grid before checking the retained sample. The native cell spans half a step on each side of its centre, with shared edges assigned in increasing index order. It uses the containing cell and returns unavailable outside coverage or at a retained gap.

The test asks for the same observation time, 2026-12-21 16:04 UTC, under a post-receipt cutoff of 2026-12-22 15:22 UTC. The table shows the per-product scan interval as the validity window for this observation lookup, with no temporal extension. The provider's first release and individual pixel acquisition times remain unknown. The local scan begins at 12:30:20.5 NST on December 21.

| Product and native version | Row, column | Value and mask | Scan start to end UTC on Dec 21 | Created UTC on Dec 21 | Receipt UTC on Dec 22 |
| --- | --- | --- | --- | --- | --- |
| C13 CMI v01r00 | 531, 3470 | 241.410 K, DQF 0 good pixel | 16:00:20.5 to 16:09:52.4 | 16:09:56.3 | 15:21:30.004837 |
| ACM v02r01 | 531, 3470 | class 3 cloudy, DQF 0 good quality | 16:00:20.5 to 16:09:51.3 | 16:10:20.7 | 15:21:31.771267 |
| HT v02r00 | 106, 694 | 8099.496 m, DQF 0 good quality | 16:00:20.5 to 16:09:51.3 | 16:12:35.7 | 15:21:32.866806 |

| Product | Native x bounds, radians | Native y bounds, radians |
| --- | --- | --- |
| C13 and ACM | 0.042448008 to 0.042504008 | 0.122079994 to 0.122135994 |
| HT | 0.042280012 to 0.042560012 | 0.122079993 to 0.122359993 |

The C13 and ACM footprint corners in longitude and latitude degrees are (-52.742087, 47.552532), (-52.709690, 47.554257), (-52.692452, 47.588209) and (-52.724880, 47.586479). The separate HT footprint corners are (-52.839192, 47.547373), (-52.677277, 47.555985), (-52.590406, 47.726122) and (-52.753108, 47.717407).

The [retained parallax comparison](../../../24-native-scenes/comparisons.json) applies the coarser HT retrieval to the apparent C13/ACM centre as a height assumption. At 8099.496 m the cloud subpoint moves 6.469 km west and 11.644 km south, a 13.321 km displacement. The assumed 6 km and 14 km heights give 9.875 km and 22.975 km horizontal displacements. These are sensitivity cases with unmeasured height error and spatial representativeness. The lookup returns the apparent footprint and flags the unresolved parallax error bound. Projected corners are functional navigation evidence. Independent image registration, cloud base, hidden lower layers and cloud opacity are unknown.

## Offline checks and handoff

From the repository root:

```sh
node --test poc/map/server/avalon/test_satellite_samples.mjs
# While the authorized local cache is still available and unexpired:
python3 -B docs/experiments/24-native-scenes/decode.py | cmp - docs/experiments/24-native-scenes/native-evidence.json
PYTHONPATH=poc/map/server python3 -B -m unittest m4.satellite.test_satellite
python3 -B docs/experiments/24-native-scenes/comparison.py | cmp - docs/experiments/24-native-scenes/comparisons.json
```

Seven focused Node tests and four #466 tests passed. The regenerated native evidence and parallax comparison matched their committed artifacts byte for byte. The Node checks use the captured metadata and a fixed post-receipt, pre-expiry evaluation time. The decoder command uses the cache's current rights and expiry. The retained-value test checks both scan angles against decoded native coordinates.

| Case | Expected | Actual |
| --- | --- | --- |
| Retained C13 centre | 241.410 K in the eligible window | 241.410 K |
| Whitbourne | Unavailable outside the small retained sample | `outside_retained_sample` |
| C13 decision cutoff one microsecond before receipt | Unavailable | `after_cutoff` |
| Unknown version with DQF 0 | Unavailable | `unsupported_flags` |
| Optical-depth simulation, raw DQF 1, 2 and 21 | Good night, day, degraded night | Good night, good day, degraded night with twilight |

The optical-depth simulation is scoped to the DQF variable in the ABI Full Disk Cloud Optical Depth format from Table 5.7.6.1. Its declared format is the [NOAA GOES-R PUG Volume 5 v3.0 bit layout](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=265). The low two bits identify the algorithm, mask 4 marks degraded quality and mask 16 marks the twilight reason. The older [v2.5 layout](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v2.5.pdf#page=254) uses different masks and is outside the classifier's accepted format. The format test is synthetic. A real optical-depth pixel and the matched night-channel retrieval remain open under #505.

M5.2.5 can use the eligible apparent pixels with the DQFs, separate HT footprint and unresolved parallax error. M5.6.4 receives the scan and receipt times and the per-product masks. Whitbourne coverage and absent scenes remain open with #466. There is no inferred motion across missing scans or validation of a sky outcome.
