# Avalon target bearing, horizon and total cloud

Refs #718, part of #694. Checked December 23, 2026 UTC with illustrative
public-town anchors, local fixtures and the retained campaign. In Avalon open
**More → Sky positions**, choose the observer, target, UTC instant and cutoff,
then select **Compare terrain and cloud**. The comparison uses its own selected
instant and leaves the map forecast clock in place.

## Join and bounds

The versioned `avalon-horizon/v1` trace records the observer, assumed height
and datum, exact UTC instant, true bearing clockwise from north, nominal
target altitude, terrain bounds and coverage gaps. Both sides use geometric
airless angles. Terrain inputs must bind to the same observer and height datum,
instant, bearing and refraction convention. The nominal ray is blocked below
the lower bound and uncertain within the closed interval. It clears the
qualified enclosure only above the upper bound with complete sector coverage.
The real #704 sample has no verified observer transformation or compatible
vertical error bounds. The panel leaves its horizon unknown. [Terrain adapter](../../avalon/point-evidence/terrain/README.md)

The sky adapter supplies exact retained Sun, Moon or January Jupiter rows when
their source and selected mode qualify. The #387 approximation is available
for Jupiter reference inspection at the four recorded December UTC instants
only. It omits topocentric parallax and has unquantified angular accuracy.
It does not qualify as an issued replay position. Local labels use
`America/St_Johns`. [Dated sky positions](../../avalon/event-geometry/planets/README.md),
[December approximation](../../m3/trajectory/README.md)

The endpoint reads one qualified deterministic HRDPS total-cloud frame at
the same valid UTC. It checks the projection and its source parent, the audited
native footprint, and complete receipt by the earlier of decision cutoff,
valid time and read time. The reader requires a stable SQLite file with no WAL
and uses `mode=ro&immutable=1`. The strip follows the true bearing up to
100 km of surface distance on a spherical Earth and uses the retained native
polygons. The overhead sample uses polygon containment independently of
the bearing. A masked cell, unresolved shared edge or gap outside the crop
stays visible as a gap. The focused strip can scroll with arrow keys.
Percentages show native total cloud cover. Cloud interception is unknown
because the retained total-cloud field has no cloud height. [HRDPS source evidence](../../source-hrdps/README.md)

## Expected and observed

| Evidence | Expected | Observed |
| --- | --- | --- |
| [Synthetic horizon](synthetic-trace.json) | 0.55° through 0.495°–0.591° is uncertain. 0.60° with identical bounds and complete coverage clears. A missing sector prevents clearance. | `uncertain`, `clear`, `unknown` respectively. Wrong site, datum, bearing, time or convention also withholds clearance. |
| Synthetic native cells and weather timings | Preserve 0%, a masked cell and a crop gap. Reject a late parent, expired frame or wrong valid time. | Passed. The ordered strip goes through the two native cells and retains the outside-grid interval. |
| [Retained public-town trace](retained-trace.json) | At Whitbourne on December 23 at 06:00 UTC, exact-instant Jupiter reference context and native total cloud values match local evidence. | The approximate bearing is 145.52° and the airless altitude is 51.664°. The overhead cell is 62.35%. All 47 directional values and the overhead value equal same-index values freshly decoded from the original GRIB in the immutable cache. Terrain and cloud interception remain unknown. |
| January separation | Show the January Jupiter reference position without December weather. | January 10 at 02:30 UTC has a reference position and no weather cells. December 23 at 01:00 UTC has no eligible Jupiter reference sample for this comparison. |
| Keyboard and network | Keyboard open, select, compare, scroll and close on desktop and phone without changing the forecast clock. Block external traffic. | Chrome passed at 1280×900 and 320×812 in retained and fixture mode. Fixture mode also showed masked and outside-grid entries. Both modes recorded zero external attempts. |

The synthetic angles validate interval arithmetic. The retained evidence
validates local data and delivery through the panel. Real clearance over the
target bearing still needs compatible terrain and observer height bounds,
continuous sector coverage and field validation. Sky-position accuracy,
cloud-height interception, forecast skill and observing outcomes remain open.
Any retained rerun after cache expiry depends on a separate acquisition grant.
New provider requests, downloaded bytes, production cache writes and
incremental spend were zero.

The combined fixture and regression run passed 27 checks with two optional
retained checks skipped. The required directional run passed all five checks.
The existing sky browser test passed with retained Moon replay. An independent
rerun with the full local decode dependencies passed all 29 tests, including
both retained checks. The independent browser run passed the fixture and
retained directional tests and the full member replay regression on desktop
and phone. Member replay opened both the original three-hour snapshot and the
expanded 360-lead snapshot.

## Offline rerun

From the repository root with cached dependencies, the first command runs the
fixture and regression suites. The second additionally requires the unexpired
local HRDPS campaign and its original GRIB. The third runs both retained checks
with the full local decode dependencies and requires the retained member snapshots.

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with httpx \
  python -B -m unittest poc.map.server.avalon.test_directional_profile \
  poc.map.server.avalon.test_event_geometry poc.map.server.avalon.test_ray_geometry \
  poc.map.server.avalon.test_geometry poc.map.server.avalon.test_cell_profile \
  poc.map.server.avalon.test_member_replay -v
DIRECTION_RETAINED=1 PYTHONPATH=poc/map/server uv run --offline \
  --with fastapi==0.115.12 --with httpx --with eccodes \
  python -B -m unittest poc.map.server.avalon.test_directional_profile -v
AVALON_RETAINED_MEMBER_CHECK=1 DIRECTION_RETAINED=1 PYTHONPATH=poc/map/server \
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc.map.server.avalon.test_directional_profile \
  poc.map.server.avalon.test_event_geometry poc.map.server.avalon.test_ray_geometry \
  poc.map.server.avalon.test_geometry poc.map.server.avalon.test_cell_profile \
  poc.map.server.avalon.test_member_replay -v
git diff --check
```

Run the browser test against a local server. The following runner extends
immutable reads to the existing map and sky routes used by the test.

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with uvicorn==0.34.2 \
  python -B - <<'PY'
import sqlite3

import uvicorn
from m4.cache import CAMPAIGN_CACHE
from poc.map.server.app import create_app

assert not CAMPAIGN_CACHE.with_name(CAMPAIGN_CACHE.name + '-wal').exists()
connect = sqlite3.connect

def immutable(database, *args, **kwargs):
    if str(database).endswith('mode=ro'):
        database += '&immutable=1'
    if not str(database).endswith('immutable=1'):
        raise sqlite3.OperationalError('Only immutable local reads are enabled')
    return connect(database, *args, **kwargs)

sqlite3.connect = immutable
uvicorn.run(create_app(), host='127.0.0.1', port=49718)
PY
```

In another terminal with an installed Chrome and Playwright Core:

```sh
export PLAYWRIGHT_MODULE="$PWD/../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs"
node poc/map/server/avalon/test_direction_panel.mjs
DIRECTION_RETAINED=1 node poc/map/server/avalon/test_direction_panel.mjs
BASE_URL=http://127.0.0.1:49718 node poc/map/server/avalon/test_sky_view.mjs
```

For the full member browser regression, start the standard local server with
the full decode dependencies on the same port.

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi --with httpx \
  --with numpy --with uvicorn --with numcodecs --with blosc2 --with eccodes \
  --with google-crc32c python -B -m poc.map.server.app --port 49718
```

From the terminal with Playwright configured:

```sh
AVALON_TEST_URL=http://127.0.0.1:49718 node poc/map/server/avalon/test_member_replay.mjs
```
