# Offline WeatherNext 3 trajectory reader (#700)

The query matches all 3,072 samples in the three-hour retained two-town baseline. A separate synthetic fixture crosses an outer shard boundary and preserves all 64 member identities. Removing one member’s boundary hour at one site leaves 63 complete paired paths.

## Read-only handoff

Use [`TrajectoryIndex`](../../../../poc/map/server/m4/wn3/trajectories.py) as a context manager in a private local process. `stage(run=..., cell_ids=..., fields=..., start=..., end=...)` reads the retained cache in read-only mode and returns the revision of that bounded selection. `query` takes the same arguments plus that exact `revision` and a decision `cutoff`. Both bounds are inclusive UTC hours. The index keeps decoded samples in private in-memory SQLite and drops the index on close. It makes zero provider calls and creates no cache or index file.

- The value and mask arrays are ordered member × lead × field × cell. Fields and cells follow caller order. A true mask accompanies a null value and an explicit gap reason. Complete members have every requested sample across the whole selection. A missing member value never borrows another member or switches runs.
- Cell IDs are `latitude_axis_index * 3600 + longitude_axis_index`. Centres use native degrees north and east on the 0–360° longitude axis. The retained pass maps the two town IDs to the [legacy explorer crop indices](../inventory/README.md). Those crop indices use a separate namespace.
- The decoder verifies axis order, readiness, ready lead horizon, units, key identity and SHA-256, shard CRC32C, generation and selected byte ranges. The query returns the pinned run and revision, original units, UTC valid times, availability and retention, and parent references. It checks current catalogue identity and storage rights at query time. Shared controls and individual blocks must qualify by cutoff. Eligible provenance includes per-object generation and byte range. Provider release is null where it is unknown.
- Gap reasons distinguish unavailable revision, run after cutoff, late or expired parents, parents removed or changed since indexing, absent or fill chunks, leads beyond the ready axis, positions outside the staged selection, and masks encoded in the native values. Corrupt or duplicate retained records fail staging before a snapshot is written.
- Intervals are limited to 360 hours, one million requested member samples and 64 native blocks per staging call. The indexed fields are total, low, medium and high cloud fractions, 2 m temperature and dew point, and both 10 m wind components. Derived humidity and precipitation are excluded.

## Offline rerun

From the repository root with the local Python environment containing NumPy, numcodecs, google-crc32c and Blosc2:

```sh
PYTHONPATH=poc/map/server python -B -m unittest m4.wn3.test_trajectories -v
PYTHONPATH=poc/map/server python -B docs/experiments/wn3-trajectories/inventory/replay.py --native-check
PYTHONPATH=poc/map/server python -B -m m4.wn3-display.check
PYTHONPATH=poc/map/server python -B docs/experiments/wn3-trajectories/inventory/replay.py | cmp - docs/experiments/wn3-trajectories/inventory/retained-trace.json
```

| Evidence | Expected and observed |
|---|---|
| Retained native leads +25, +26 and +27 | All 3,072 values match the explorer comparison in native units. At complete receipt the query returns 64 complete paths. One microsecond earlier it returns zero complete paths. The independent Blosc2 decoder and existing display comparison pass. The existing redacted inventory trace is byte-identical. |
| Synthetic leads +23 through +26 | All 4,096 samples present and 64 complete paths across the boundary. The same member's values and cell order are preserved. |
| Synthetic member 63 masked at the second site on lead +25 | 4,088 samples and 63 complete paths in the pinned run and revision. The first site retains member 63's value. |
| Synthetic invalid inputs | Duplicate suffix, overlapping byte extent, bad index checksum and wrong payload generation fail staging. A late adjacent shard yields 2,048 eligible earlier samples and zero complete paths. An expired parent and a lead beyond the ready horizon yield explicit gaps. |

The retained data contain one three-hour native block per field at the two selected sites. Actual member availability across a real adjacent boundary, actual provider release, wider runs and cells, and repeated-run behavior are still open. The decoder implements the reviewed `res_0p1` profile and reads the available prefix of the initialization and readiness axes. Unexpired retained data are required to repeat the retained check. The synthetic fixture covers the stitching and cutoff rules without measuring forecast skill. Keep raw values, private coordinates and full parent references in the operator process.
