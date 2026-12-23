# Fixed-weight Avalon weather paths

[Issue #724](https://github.com/TusharSariya/advancedWeather/issues/724) · December 23, 2026 UTC

[Scenario paths](../../../../../poc/map/server/avalon/scenario_paths.py) takes the [version 1 pinned input manifest](../inputs/README.md) and a source-to-provider and family assignment. It returns a version 1 result with the cutoff, clock, requested field and UTC window. A path has one canonical provider, model, initialization, revision and member or deterministic ID. Its family and fixed weight apply to the entire path. Each path carries the native positions, records and their parent references, plus hour-by-hour values or missing states and masks. The result also gives separate source and family comparisons.

Equal weight goes to each represented family, then to each distinct provider/model within that family, then to each path within that model. An alias mapped to the same canonical provider and model cannot add weight to a path with the same run, revision and track ID. The alias's source and parent references stay attached. Aliases with conflicting data or competing pinned runs fail explicitly. Repeated track labels from distinct providers remain distinct paths. Input records identify shared data ancestry where there is a common parent, such as when an explorer projection or mirror derives from the same native records. The records here do not establish meteorological independence or a shared upstream analysis between HRDPS and WeatherNext. Family assignments express that uncertainty. Shared-family sensitivity is compatible with distinct provider/member identities.

Pass, fail and unknown are carried as separate weight totals. The threshold is inclusive. Any known cloudy hour fails the whole window. A window with only clear and unknown hours remains unknown until every required hour is clear. Summary-only sources appear as withheld and contribute no member weight. With a single eligible deterministic source, the result reports that source with full weight. The mixture is withheld when all inputs are summaries, missing or otherwise ineligible.

M5.6.3 can use the baseline's whole-window mass and hourly masks. M5.6.5 can use the returned path identities and weights as its parents. Use the same parents and weights across additional fields, carrying absent samples as unknown. This implementation consumes one pinned total-cloud manifest and does not link other fields.

## Synthetic replay

The [cloud overlay](synthetic-cloud.json) extends the [M3 paired-member fixture](../../../m3/members/fixture.json). It retains the two independent member IDs and the UTC leads. The test reverses the inland rows when adapting the M3 fixture and separately reverses the inland slots in the serialized manifest. A total-cloud fraction at or below **0.25** is clear. Member A clears hour one, B clears hours two and three, and HRDPS is cloudy throughout. These are simulated values and model weights. They imply neither calibrated forecast skill nor a count of independent draws.

| Case | Expected and observed |
| --- | --- |
| Two families | A 0.25, B 0.25 and HRDPS 0.5. At both sites each hour has 0.25 pass weight. Whole-window pass is zero. |
| Separate source comparison | WeatherNext has 0.5 pass weight each hour and zero whole-window pass. HRDPS fails throughout. |
| Duplicate WeatherNext feed | Three paths and the original weights. The duplicate feed's references are retained. A conflicting duplicate is rejected. |
| B's inland hour-two mask | At that hour, 0.25 unknown and 0.75 failed. B still fails the whole window from hour one. |
| Later B revision repairs the mask | A complete receipt one second after cutoff leaves the original replay identical. A new decision at that receipt can see the repair. |
| Unknown whole window | If B is clear on both observed hours and the middle sample is missing, 0.25 stays unknown for the whole inland window. |
| One shared family sensitivity | A 0.25, B 0.25 and HRDPS 0.5 again, because there is one model in each of the original two families and two models in the shared family. A synthetic sibling in one of two families exercises the model split and gives 0.125 to each of four member paths. |
| Summary-only input | No paths and mixture withheld. |
| Shared record parent, separate providers | Both provider paths remain and carry the shared parent reference, even with the same member label and model version. |

From the repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest avalon.test_scenario_paths avalon.test_scenario_inputs -v
python3 -B -m unittest discover -s tests -v
```

Expected and observed were 15 scenario tests and eight repository preflight tests passing. The scenarios need only the standard library and the two checked-in fixtures.

## Retained coverage audit

The [#462 run](../../../m4/hrdps/README.md) used the December 22 00 UTC initialization and December 23 00–02 UTC valid times. Its total-cloud evidence comes from the earlier [#370 four-hour crop](../../../m3/capture/README.md). The independent read below verified finite native cloud at both town cells for all three #462 hours from that crop. The cache still carries the crop's original 10:14:37.210127 UTC complete December 22 receipt. The matching original raw TCDC keys were unavailable in the M4 SQLite reader.

The [retained WeatherNext member inventory](../../../wn3-trajectories/inventory/README.md) has December 23 01–03 UTC member leads. At the December 22 23:33 UTC replay cutoff the two sources therefore share **01:00 and 02:00 UTC** inside the #462 window, or four matched point-hours at the two towns. **00:00 UTC has no WeatherNext member path**. The same #370 crop also has 03:00 UTC, beyond #462's selected window. The later B04 HRDPS run overlaps the WeatherNext member window at all three instants, or six matched point-hours, independently of #462. No provider values or private cache details were emitted.

The audit requires the previously retained stores, current retention eligibility, and the approved public-town crop. It performs no writes or acquisition. It prints dates and counts only. Actual publication times and real production manifest assembly remain open. Coverage at these two anchors and a single sample window leaves field validation and forecast skill unmeasured. Provider requests, transferred bytes and spend were zero.

```sh
PYTHONPATH=poc/map/server python3 -B - <<'PY'
import json
import math
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from importlib import import_module
from pathlib import Path

from avalon import hr_full
from avalon.timeline_index import stamp, utc
from m3.capture import ANCHORS, IDENTITY, RUN
from m3.packages import PackageStore
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key

@contextmanager
def immutable(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        yield db

class ImmutableStore(PackageStore):
    def __init__(self, root):
        self.root = root
        self.blobs = root / 'blobs'

    def _db(self):
        return immutable(self.root / 'catalogue.sqlite3')

class ImmutableReader(Reader):
    def transaction(self):
        return immutable(self.path)

cutoff = '2026-12-22T23:33:00Z'
ids = {point: index for point, (_, _, index) in ANCHORS.items()}
root = Path(os.environ.get('M3_STORE', Path.home() / '.advancedWeather' / 'm3')).resolve()
package_id = '73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5'
package = ImmutableStore(root).get(package_id)
assert package['identity'] == IDENTITY
manifest = package['manifest']
assert manifest['units'] == '%' and stamp(manifest['fullReceiptUtc']) <= stamp(cutoff)
old_times = set()
for frame in manifest['frames']:
    crop = json.loads(package['files'][frame['file']])
    assert frame['sites'] == ids
    values = {cell['index']: cell['value'] for cell in crop}
    assert all(math.isfinite(values[cell]) for cell in ids.values())
    old_times.add(frame['validUtc'])

reader = ImmutableReader(CAMPAIGN_CACHE)
display = import_module('m4.wn3-display')
display.Reader = ImmutableReader
row, = reader.catalogue(source=display.SOURCE)
projection = reader.get(Key(**row['key']), cutoff=cutoff)
assert projection is not None
weather_next = json.loads(projection['payload'])
required_parents = set(weather_next['digests'])
parents = [reader.get(Key(**p['key']), cutoff=cutoff)
           for p in reader.catalogue(source='wn3-native-460') if p['digest'] in required_parents]
assert required_parents <= {parent['digest'] for parent in parents if parent is not None}
assert weather_next['members'] == list(range(64))
cloud = weather_next['fields']['total_cloud_cover']
wn_times = set()
for index, lead in enumerate(weather_next['leads']):
    valid = utc(stamp(weather_next['initialization']) + timedelta(hours=lead))
    view = display.view(valid)
    assert view['status'] == 'available' and view['digest'] == projection['digest']
    assert view['sites'] == {'st-johns': 252, 'whitbourne': 295}
    assert all(math.isfinite(member[index][cell])
               for member in cloud for cell in view['sites'].values())
    hr = hr_full.grid_at('cloud', valid, reader=reader)
    assert 'why' not in hr and hr['units'] == '%' and hr['sites'] == ids
    assert stamp(hr['receipt']) <= stamp(hr['recordReceipt']) <= stamp(cutoff)
    cells = {cell['index']: cell['value'] for cell in hr['cells']}
    assert all(math.isfinite(cells[cell]) for cell in ids.values())
    wn_times.add(valid)

baseline = set()
for lead in (24, 25, 26):
    valid = RUN + timedelta(hours=lead)
    baseline.add(utc(valid))
    key = Key('HRDPS', RUN.isoformat(), valid.isoformat(), '1',
              'deterministic', 'TCDC', 'Sfc', 'hrdps-continental', 'full-grid')
    assert reader.get(key, cutoff=cutoff) is None

assert baseline <= old_times and len(baseline & wn_times) == 2
assert len(wn_times) == 3 and wn_times <= old_times
print('#462 cloud crop at both towns:', *sorted(baseline))
print('#462 / WeatherNext member overlap:', *sorted(baseline & wn_times))
print('B04 / WeatherNext member overlap:', *sorted(wn_times))
PY
```
