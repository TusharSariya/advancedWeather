# Private WeatherNext 3 expanded cache

[#761](https://github.com/TusharSariya/advancedWeather/issues/761) imports the completed
[#737](https://github.com/TusharSariya/advancedWeather/issues/737) paired-town bands for
[#701](https://github.com/TusharSariya/advancedWeather/issues/701) and
[#702](https://github.com/TusharSariya/advancedWeather/issues/702).
The cache is separate from the [M4 reader](../reader/README.md). Coverage measures native
samples retained for this experiment. Forecast skill and trip outcomes are outside this test.

## Local import and replay

Run from the repository root using a Python environment with NumPy, Numcodecs and
google-crc32c. Point the environment variables at the private #737 archive and its
completed-band output. Use `--rights-verified` only when the original rights authorize
this private copy for the owner's personal experiment until the original expiry.

```sh
export PYTHONPATH="poc/map/server${PYTHONPATH:+:$PYTHONPATH}"
python -B -m m4.wn3.expanded --archive "$WN3_ARCHIVE" --output "$WN3_BANDS" --rights-verified
python -B -m m4.wn3.expanded --archive "$WN3_ARCHIVE" --output "$WN3_BANDS" --rights-verified
python -B -m unittest m4.wn3.test_expanded m4.wn3.test_trajectories
```

The first command builds `~/.local/state/advancedWeather/m5-wn3.sqlite` with mode
0600. A different database can be selected with `--database` under a private directory
outside the checkout. The importer opens only named parents of completed bands. It
checks source metadata, member and time axes, native units, town grid centers,
generation-pinned objects, exact range and content hashes, readiness, actual receipt,
expiry and every decoded value and mask against the band. Import works one band, one
field and one native chunk at a time. Incomplete files with the final band name or
missing intermediate bands reject the transaction. A shorter terminal band is valid
when it declares contiguous leads and all fields, members, sites and parents for
that interval. A second import verifies the source again, returns the same revision
and reuses the stored rows. Adding bands creates a new pinned revision while preserving
prior revisions.

The importer and query make zero provider requests. Keep the database, band files,
archive and any downstream forecast values private. The reader refuses samples at the
original expiry and the owner must remove the expired SQLite file along with the
restricted inputs. The cache never extends source retention.

## Read contract

`ExpandedIndex(path=DEFAULT_DB)` opens SQLite read-only as a context manager.
`snapshots()` returns candidate pinned revisions with run, original readiness,
actual latest band receipt, expiry, available lead numbers, native units and cells
(`id`, `alias`, `lat`, `lon`). Choose a run and revision explicitly. Compare the
per-band receipt to the decision cutoff through the query before using samples.

`query(run=..., revision=..., cutoff=..., cell_ids=..., fields=..., start=..., end=...)`
accepts an inclusive whole-hour UTC interval of up to 360 hours, up to two canonical
cells and any subset of the eight native fields. Arrays are indexed by member,
lead, field and cell in that order. Requested field and cell order is preserved.
The response includes original units, UTC valid times, readiness, the latest eligible
receipt, expiry, parent references for eligible samples, and `release=None` because
a provider release time was unavailable. `masks` and `gap_reasons` align with
`values`. Relevant reasons include `native_mask`, `band_not_retained`,
`lead_not_ready`, `late_parent` and `expired_parent`. A missing sample remains
`None`, including for member 63. Member completeness is calculated over the exact
requested window and selection.

This offline query checks the complete pinned interval twice without opening any #737
files. It also checks that a decision cutoff at initialization cannot see later data.

```sh
python -B - <<'PY'
from datetime import datetime, timedelta
from m4.wn3 import FIELDS
from m4.wn3.expanded import ExpandedIndex

with ExpandedIndex() as index:
    for snapshot in index.snapshots():
        start = datetime.fromisoformat(snapshot['run']) + timedelta(hours=1)
        end = start + timedelta(hours=359)
        selection = dict(run=snapshot['run'], revision=snapshot['revision'],
                         cutoff=snapshot['receipt'], fields=FIELDS,
                         cell_ids=[cell['id'] for cell in snapshot['cells']],
                         start=start.isoformat(), end=end.isoformat())
        first = index.query(**selection)
        assert first == index.query(**selection)
        early = index.query(**(selection | {'cutoff': snapshot['run']}))
        assert early['counts']['present'] == 0
        print(len(snapshot['available_leads']), first['counts']['present'],
              first['counts']['expected'])
PY
```

## Verified replay

On 2026-12-23 UTC, the real private archive supplied 15 completed bands and 960
native chunks. Both towns, all eight fields, all 64 members and every hourly lead
from 1 through 360 were present. The decoded and queried results agreed with the
acquisition bands for all 368,640 values and masks. Real lead 24 remained available
at the first band's receipt while lead 25 was masked as late. Lead 361 was outside
the native horizon. The prior 240-lead revision remained pinned and reported lead
241 as unretained even after the 360-lead import.

On the local workstation the 360-lead import took 5.7 seconds. Reimport took 4.8
seconds, returned the same revision and reused the SQLite rows. A full SQLite query
took about 0.07 seconds, and a repeat query plus equality check took about 0.09
seconds. The standalone offline reimport peaked at about 88 MiB resident memory.
The combined verification process peaked at about 214 MiB while comparing two
full query results. SQLite integrity and database mode 0600 were checked.

Synthetic tests exercised an exact member 63 gap at the 24/25 boundary, changed
generation, corrupt parent payload, incomplete band values, false receipt, missing
rights and expired input. A failed import preserved the prior revision. The warm test
moved both archive directories out of reach before querying. Real member 63 gaps
were absent from this one run. Independent downstream verification remains with
[#702](https://github.com/TusharSariya/advancedWeather/issues/702).
