# Pinned inputs for an Avalon weather comparison

[Issue #723](https://github.com/TusharSariya/advancedWeather/issues/723) · December 23, 2026 UTC

The [version 1 manifest](synthetic-manifest.json) freezes one eligible run and revision per source across the same three UTC hours at St. John's and Whitbourne. It preserves each model's native positions and track IDs. A missing hour remains a gap for the pinned revision.

## Manifest contract

[build_manifest](../../../../../poc/map/server/avalon/scenario_inputs.py) takes qualified, run-level catalogue rows. An adapter supplies one row for each stable source, initialization and revision. It supplies the raw or projected record receipt, verified parent identities and receipts, original expiry, and actual provider publication time as `published`. An unknown publication time is `null`. A known publication after the cutoff, a late receipt, or an unverified run or parent receipt excludes the revision. Complete receipt is the latest of the record and parent receipts. Effective expiry is the earliest record or parent expiry, checked against the actual cache clock. An eligible revision can contain native coverage gaps. Catalogue `ready` refers to the supplied revision and its provenance.

Within each source, the latest eligible initialization wins, followed by latest complete receipt within that initialization. A duplicated identity or a tie in eligible revision rank fails explicitly. A run is pinned before testing field suitability or scanning the requested hours. The [Avalon timeline catalogue](../../../../../poc/map/server/avalon/timeline_index.py) supplies UTC and local-time conventions. Its per-frame cache digests can identify record parents. A source adapter must establish a stable run-level revision before grouping those frames. The calculation operates independently of layer overrides and the display's latest-frame selector.

Field descriptors require matching physical meaning, layer, cadence and time support. Cloud-cover percent converts to fraction by division by 100. Other units require an exact match. Requested time and bounds must match native support exactly. Instantaneous values use `[valid, valid]`. Intervals end at the requested valid time and span the requested cadence. The displayed local window uses `America/St_Johns`.

The [#674 footprint lookup](../../../../../poc/map/server/avalon/point_selection.mjs) supplies a result per comparison point and native grid version. Each source has its own cell ID, longitude/latitude centre and grid version. Two rows align spatially through the same point ID resolved on both grids. The fixtures provide the lookup result shape. Adapters own the actual lookup, registration, privacy and source qualification. No selected coordinates enter the manifest.

For [M5.6.2](https://github.com/TusharSariya/advancedWeather/issues/724), join on the manifest's point IDs and UTC window. Keep each path's source, model, initialization, revision and track ID together. The field-level track list applies even to a missing step. A present slot contains explicit track masks and missing-sample states. A gap has no values and retains its reason. A summary statistic remains labelled separately from a member or deterministic track.

## Simulation

The [synthetic catalogue](synthetic-catalogue.json) uses invented values, timings and native cells.

| Acceptance case | Expected and observed |
| --- | --- |
| One pinned run across both points and all hours | HRDPS `hr-pinned` has the first and third hours. Hour two returns `missing_step` at both towns even though an older eligible run and a newer late run carry that time. The same points have distinct source-specific grid versions, cell IDs and centres. |
| Late or unverified revision | The newer revision's last parent arrived at cutoff plus one second. The other newer revision has an unverified receipt. Both are excluded at cutoff. Replaying one second later pins `hr-late`, which has only the middle hour. |
| Semantics and masks | A low-cloud field cannot meet the total-cloud request. An incompatible interval, a missing member sample and a masked cell retain distinct states. The first synthetic HRDPS sample records 25% native and 0.25 normalized. |

From the repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest avalon.test_scenario_inputs -v
node --test poc/map/server/avalon/test_point_selection.mjs
```

Expected and observed results were eight focused Python passes, including a byte-for-byte manifest replay with both catalogue orders, and three synthetic native point-lookup passes.

## Retained source overlap

A separate read-only audit checked both public town cells for December 23 at 01:00, 02:00 and 03:00 UTC. At a hypothetical 23:33 UTC decision on December 22, both audited total-cloud projections were locally complete for the three hours. The B04 projection arrived after the Avalon catalogue's 22:00 UTC display anchor. The older HRDPS raw cloud items returned unavailable in this audit. Historical `#462` cloud evidence remains documented with its original window and qualification.

| Field | M5.1 WeatherNext 3 | HRDPS #462 and B04 | Shared input status |
| --- | --- | --- | --- |
| Total cloud | December 22 00 UTC initialization. #698 verified 64 member samples at both towns for all three hours. Latest required native receipt 18:21:24.078023 UTC. Explorer projection receipt 18:34:38.020216 UTC. [M5.1 inventory](../../../wn3-trajectories/inventory/README.md) | December 22 18 UTC B04 initialization, leads +7 to +9. Parent-backed deterministic percent at both towns for all three hours. Latest parent receipt 23:29:29.485047 UTC, latest projection receipt 23:32:42.299606 UTC. [B04 retained run](../../../map-first-review/prototype/B04.md) | Three common hourly instants at both points for the 23:33 UTC cutoff. WN3 explorer cells 252 and 295, HRDPS native cells 2552475 and 2494042. Actual release remains unknown for both. |
| Cloud sublayers | #698 retained low, middle and high cloud at the same three instants. | #462 qualified total cloud. Cloud sublayers are unavailable in its product. [#462 report](../../../m4/hrdps/README.md) | No shared qualified layer. |
| Humidity | #698 verified native temperature and dew point. Avalon humidity is a derived quantity. | #462 and B04 have native 2 m relative humidity. | No matched native humidity descriptor in this handoff. |
| Wind | #698 verified 10 m wind components. | #462 qualified 10 m speed. B04 has speed and direction with reconstructed components. | Matching conventions, derived values and masks was outside this audit. |

The audit below checks intact, unexpired projections and their source parents through the existing readers. It checks all 64 projected WeatherNext tracks at both town cells and finite HRDPS values on its own grid. It prints coverage and receipt times only. The retained records are subject to their original expiry.

```sh
PYTHONPATH=poc/map/server python3 -B - <<'PY'
import json
import math
import sqlite3
from contextlib import closing, contextmanager
from importlib import import_module

from avalon import hr_full
from avalon.timeline_index import stamp
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key

@contextmanager
def transaction(self):
    with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        yield db

Reader.transaction = transaction
reader = Reader(CAMPAIGN_CACHE)
display = import_module("m4.wn3-display")
row, = reader.catalogue(source=display.SOURCE)
key = Key(**row["key"])
cutoff = "2026-12-22T23:33:00Z"
stored = reader.get(key, cutoff=cutoff)
assert stored is not None and stored["key"]["release"] is None
projection = json.loads(stored["payload"])
cloud = projection["fields"]["total_cloud_cover"]
assert len(cloud) == 64
receipts = []
for lead_index, hour in enumerate((1, 2, 3)):
    valid = f"2026-12-23T0{hour}:00:00Z"
    wn = display.view(valid)
    assert wn["status"] == "available" and wn["sites"] == {"st-johns": 252, "whitbourne": 295}
    assert wn["digest"] == stored["digest"] and wn["units"] == "%"
    assert all(math.isfinite(member[lead_index][cell])
               for member in cloud for cell in wn["sites"].values())
    hr = hr_full.grid_at("cloud", valid, reader=reader)
    assert "why" not in hr and hr["release"] is None
    assert hr["sites"] == {"stjohns": 2552475, "whitbourne": 2494042}
    assert hr["units"] == "%" and hr["initialization"] == "2026-12-22T18:00:00+00:00"
    h = hr_full.key("cloud", 7 + lead_index, hr_full.SOURCE)
    assert reader.get(h, cutoff="2026-12-22T22:00:00Z") is None
    assert stamp(hr["receipt"]) <= stamp(hr["recordReceipt"]) <= stamp(cutoff)
    values = {cell["index"]: cell["value"] for cell in hr["cells"]}
    assert all(math.isfinite(values[cell]) for cell in hr["sites"].values())
    receipts.append((hr["receipt"], hr["recordReceipt"]))
    print(valid, "64 WN3 members and 1 HRDPS track at both towns")
print("WeatherNext projection receipt", stored["receipt"])
print("Latest HRDPS parent and projection receipts", *max(receipts))
PY
```

Expected and observed coverage was six point-hours for each source. The audit used the existing qualified projections and #698's independent native decoder evidence. A production adapter that groups live catalogue records into eligible version 1 manifests, a real replay of the baseline #462 window, expanded member coverage, field validation and forecast skill remain open. Provider requests, acquired bytes and spend were zero.
