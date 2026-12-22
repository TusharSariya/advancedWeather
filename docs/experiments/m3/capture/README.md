# One HRDPS four-hour capture (#370)

Status: one real capture completed on 2026-12-22. The selected run is 2026-12-22 00 UTC, leads 024–027, valid 2026-12-23 00–03 UTC (December 22, 20:30–23:30 America/St_Johns). This is a single forecast sample, not measured forecast skill.

The [intake matrix](../intake/README.md) governs retention. The manual CLI rechecks the two exact ECCC licence/usage-policy documents, displays them for review against that matrix, and stops unless unchanged rights and free ad hoc service are confirmed. Four exact dated HTTPS Datamart TCDC GETs follow; no discovery, HEAD, redirects, retries, credentials or paid operations. Six requests are expected, bounded by twelve requests, 32 MiB of response bodies and 180 seconds including review and decoding. Headers and TLS overhead are outside the body-byte counter. The global alarm additionally bounds blocking operations. A persistent attempt marker prohibits another attempt after a failed session.

All four complete originals are staged before decoding. Complete originals were copied outside Git for independent verification with a seven-day maximum retention deadline; transient decoder copies were automatically removed. The orchestrator independently verified the original hashes, all 4,200 retained native values, and eight point and area API comparisons, then initiated removal of the recovery originals. Only the geographic crop, attribution, applicable terms and manifest enter the external local PackageStore. Each file is strictly decoded by the pinned #368 decoder. #369 verifies native grid geometry, compares later coordinate fingerprints to the first and selects the two illustrative town cells. Independently, ecCodes nearest lookup must match both expected indices and values on each of four files. Complete receipt must precede every valid instant. Provider issue/publication times remain unknown (`null`); the GRIB initialization is recorded as `runUtc`.

From the repository root, using the environment provisioned for #368:

```sh
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -B -m m3.capture
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -B -m unittest m3.capture.test_capture m3.budget.test_budget -v
```

The first command prints the dry manifest and never connects. This capture session is complete and must not be repeated. The default store is `~/.advancedWeather/m3`, overrideable by `M3_STORE` outside Git. Replay the retained package with a transport that always raises, so missing local evidence cannot trigger acquisition:

```sh
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -B - <<'PYTHON'
import os
from pathlib import Path
from m3.capture import capture
from m3.packages import PackageStore

def offline_only(*args):
    raise RuntimeError("Offline replay forbids network access")

root = Path(os.environ.get("M3_STORE", Path.home() / ".advancedWeather" / "m3"))
package = capture(PackageStore(root), offline_only)
assert package["id"] == "73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5"
print(package["id"], "verified offline")
PYTHON
```

Delete stored records through PackageStore's explicit delete operation if requested or rights change.

Synthetic transport tests exercise unknown/changed/rejected terms, malformed payload, missing file and no-fetch cache reuse. The upstream budget tests cover unknown cost, unapproved hosts, redirect, request/byte/time exhaustion. Real acquisition evidence is recorded below. Existing local compute/storage are used, with no new infrastructure spending.


## Measured capture

All six requests returned HTTP 200, with no retries. The two applicable documents totalled 9,078 bytes; four originals totalled 12,158,264 bytes, aggregate 12,167,342 bytes. Complete receipt was **2026-12-22T10:14:37.210127Z**, over 13 hours before the first validity. Package sealing finished at 10:14:43.616568Z, within the 180-second alarm. Aggregate HTTP request duration was 3.547 seconds; manual terms review and decoding are additional. Source issue/publication time and publication-to-receipt latency are unknown. Initialization-to-receipt is 10:14:37.210127.

The immutable local package ID is `73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5`. An offline replay injected a transport that raises on every call: same verified ID, **zero fetch calls**. Raw originals are excluded from that package and from Git.

| Lead / valid UTC Dec 23 | St. John's cloud % | Whitbourne cloud % | Original bytes |
|---|---:|---:|---:|
| 024 / 00:00 | 67.725 | 95.500 | 3,033,202 |
| 025 / 01:00 | 98.975 | 82.775 | 3,031,444 |
| 026 / 02:00 | 83.400 | 78.275 | 3,041,183 |
| 027 / 03:00 | 90.725 | 87.700 | 3,052,435 |

Data Source: Environment and Climate Change Canada. These are native forecast values, not observations or calibrated probabilities. Eight independent ecCodes lookups matched the derived crop values exactly before rounding for this table. Indices were 2552475 and 2494042, centres (47.558944, -52.704780) and (47.408556, -53.552440). All ordered grid fingerprints matched `b17c9e93f53bada674df6ce247d7a3e56f9b9e77cf03a17ccde5b985e9532e82`. Original SHA256, full request logs, exact independent values, terms and original sizes are retained in the local package manifest.

The terms were rechecked during this capture: [licence](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/licence/readme_en.md) SHA256 `28067ac532d52e5be46d63c23b199ef634afa2f54d5ea9392f5648c388fbeec2`, [usage policy](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/usage-policy/readme_en.md) SHA256 `5299386e349ae5f5bf80d4cb10d2955aed176bd8938e1cdba66acdd7b498cd71`. Review confirmed the #364 rights and free ad hoc service, including the documented licence version discrepancy. Actual provider/cloud spending was $0: anonymous free HTTPS, no billing account, credentials, cloud resources, paid endpoint or paid operation. Existing local hardware/storage costs are not a measured tariff.

Environment: Python 3.13.12, ecCodes Python distribution 2.51.0 (verified with `importlib.metadata.version("eccodes")`), C API 2.50.2, NumPy 2.5.5. Twelve focused capture/budget tests passed. This demonstrates one permitted forecast acquisition and replay only; availability reliability, forecast accuracy and calibration remain unmeasured. A clean checkout can repeat dry tests; actual replay additionally requires the retained external package. It must not redownload this completed session.
