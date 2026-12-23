# Avalon point evidence lookup

[Issue #703](https://github.com/TusharSariya/advancedWeather/issues/703) · 2026-12-23 UTC

Two synthetic pins on opposite sides of an invented image crop boundary resolved to WeatherNext 3 cell 298 on the retained Avalon grid. Moving east immediately cleared the fine sample. The existing Avalon weather request function produced the same cell-only request for each pin.

## Adapter interface

[point_evidence.mjs](../../../../../poc/map/server/avalon/point_evidence.mjs) exports `createPointEvidenceLookup({manifest, readTile, now})`. It uses browser Web Crypto in a secure context. `now` defaults to `Date.now` and represents the current cache clock in epoch milliseconds.

- `setSelection({coordinates, accuracyM, bearingDeg, snapshot, requestedUtc, decisionCutoffUtc})` takes a WGS84 longitude/latitude pair, an explicit nonnegative accuracy radius in metres and a clockwise true bearing normalized to one revolution. Pass `null` to clear. Any change clears all results and aborts outstanding reads. A delayed reply from an old request returns `superseded` even if the loader ignores abort or the selection returns to its original state.
- `lookup(product, edition)` resolves the selection against its product, edition and snapshot. It reads at most one tile and passes the local loader just the manifest tile ID and an `AbortSignal`. A tile ID is limited to 64 ASCII letters, digits, hyphens or underscores, beginning with a letter or digit. The loader returns raw UTF-8 JSON bytes as a `Uint8Array`, or `null` for a missing tile. The manifest allows up to 4,096 entries and a tile allows up to 1 MiB. Use a permitted local read-only loader and keep positions in browser memory.
- `current(product, edition)` exposes the latest result, including `loading`, `unavailable` after a change, and `expired` once the retained record expires. Only `value` and `masked` return a record. A masked record preserves its raw flags and decoded reason with a null value. Use `current` to check the current selection before rendering an asynchronous result.
- The trusted version-1 manifest has a `tiles` array of `{id, product, edition, snapshot, footprint, sha256}` records. The lowercase SHA-256 digest pins the exact tile bytes. The footprint is a convex WGS84 polygon with 3 to 32 vertices. The separate `nativeGeometry` in each tile carries the original CRS and corners. Adapters supply and verify the registration between the two. The index uses the rectangle enclosing the spherical accuracy circle, leaving edge contacts, overlaps and possible boundary crossings uncertain.
- The version-1 payload carries identity, native geometry, resolution with units, a scalar numeric or categorical value and its units, raw flags, decoded mask, uncertainty, gaps, and source and asset provenance. Its rights record requires an affirmative local-replay permission, licence and attribution. The manifest and permission metadata come from the trusted adapter. The lookup verifies the pinned bytes and applies the adapter's permission.
- Acquisition, release, actual receipt, validity and expiry are independent UTC fields. Release and receipt must be at or before the decision cutoff. The requested instant must lie within the inclusive validity interval, which may contain just one instant. Expiry uses the current cache clock. A static edition may carry explicit null acquisition, release or validity while still requiring actual receipt and expiry. [Synthetic records](synthetic.mjs) illustrate an image and a static terrain sample.

M5.2.2, M5.2.3 and M5.2.4 can use this interface for terrain, image pixels and lighting. Their adapters own provider-native decoding, directional or sector calculations and parent cache qualification. M5.2.5 owns the shared route and inspector wiring.

## Offline results

Node 26.5.0 and Chrome 159.0.8154.113 with Playwright 1.66.1. The Chrome context ran offline and intercepted all HTTP(S) attempts. The check ran the existing Avalon weather request function with an in-memory response stub and the retained WeatherNext geometry. The fine tiles, selections, timeline and fault responses were synthetic. No real fine tile was sent to the browser.

| Acceptance case | Expected and observed |
| --- | --- |
| Cross the fine crop edge inside one weather cell | West returned `value`. Crossing cleared it immediately and the east lookup returned `outside_coverage`. Both intercepted weather bodies contained exactly `model`, `field`, `gridVersion` and `cellId`, with the same values. |
| Accuracy intersects the crop edge | A 100 m radius returned `uncertain_footprint` and made no tile read. A zero-radius pin exactly on the edge also returned uncertainty in Node. |
| Change bearing or requested UTC during a delayed read | Both Chrome cases aborted the load, returned `superseded` for the delayed reply and kept the current sample clear. Node also exercised position, accuracy, snapshot, cutoff and A–B–A changes. |
| Expired tile | The exact expiry instant returned `expired` with no record. Node also checked expiry after a successful load. |
| Integrity and historical availability | Node rejected altered bytes, wrong identity, denied rights, an oversized tile, late release or receipt, and a mismatched valid instant. Absent tiles, overlap and a masked sample stayed explicit. |
| Transport | Chrome observed zero HTTP(S) requests. The injected reader received bounded IDs and an abort signal. The intercepted weather POSTs used the cell-only contract. |

An immutable metadata inspection found retained MRDEM and HRDEM derived terrain records, GOES-19 native products and daily, monthly and annual VIIRS records with unexpired cache entries at the time of inspection. The [terrain](../../../m4/terrain/README.md), [satellite](../../../m4/satellite/README.md) and [lighting](../../../m4/lighting/README.md) reports describe their own earlier source checks. The metadata counts establish candidate inputs. The provider-specific point decoding, transformed pixel or crop boundaries, restricted source handling and browser results from those actual fine assets remain open in the follow-up adapters. Production UI and server transport, actual device geolocation, physical accuracy, operational performance and forecast skill were outside this replay. Convex lookup polygons and conservative edge checks cover this local contract. Antimeridian and polar lookup are unsupported.

Zero provider requests, acquired bytes or spend. Existing local cache records were read with SQLite in immutable, query-only mode and their retention was preserved. Cache and budget SHA-256 sums matched before and after the retained replay, with no added cache journal or WAL.

## Rerun

From the repository root with Node and existing map dependencies available, run:

```sh
node --test poc/map/server/avalon/test_point_evidence.mjs
AVALON_PLAYWRIGHT_MODULE="$PWD/poc/map/web/node_modules/playwright/index.mjs" \
  node --test poc/map/server/avalon/test_point_evidence.mjs
```

The first command runs five checks and skips Chrome. The second runs all six using a synthetic weather cell and installed Chrome. To replay against retained WeatherNext geometry, export a geometry-only document with the command below. Use an existing Python environment with the [map dependencies](../../../../../poc/map/README.md) where needed. Stop if original expiry or rights make the frame unavailable.

```sh
export AVALON_GEOMETRY_PROBE_DIR="$(mktemp -d)"
PYTHONPATH="$PWD/poc/map/server:$PWD" python3 -B - <<'PY'
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from avalon import geometry
from m4.aurora import Reader

@contextmanager
def read_only(self):
    with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        yield db

Reader.transaction = read_only
version = "avalon-wn3-res-0p1-v1"
document = geometry.geometry_at(version)
if document is None:
    raise SystemExit("Retained WeatherNext geometry unavailable")
path = Path(os.environ["AVALON_GEOMETRY_PROBE_DIR"]) / (version + ".json")
path.write_text(json.dumps(document))
PY
AVALON_PLAYWRIGHT_MODULE="$PWD/poc/map/web/node_modules/playwright/index.mjs" \
  node --test poc/map/server/avalon/test_point_evidence.mjs
rm -r "$AVALON_GEOMETRY_PROBE_DIR"
unset AVALON_GEOMETRY_PROBE_DIR
```

The retained run passed all six focused checks with 546 audited WeatherNext footprints. The full Avalon checks passed 11 Node cases with the retained WeatherNext and both HRDPS grids, plus 48 Avalon Python cases and eight repository Python cases. Keep the temporary geometry local and use the actual cache clock during extraction.
