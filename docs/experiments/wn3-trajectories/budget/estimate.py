"""Offline worksheet. All generated objects, generations and offsets are synthetic."""

import argparse
import csv
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
with (HERE / '../../14-weather-read-budget/fields.csv').open(newline='') as manifest:
    SURFACE = tuple(row['field'] for row in csv.DictReader(manifest))

PRESSURE = ('geopotential', 'temperature', 'specific_humidity',
            'u_component_of_wind', 'v_component_of_wind')
LEVELS = (50, 100, 150, 200, 250, 300, 400, 500, 600, 700, 850, 925, 1000)
TOWNS = ((1376, 3073), (1374, 3064))
AVALON = tuple(product(range(1365, 1386), range(3055, 3081)))
BOX_14 = tuple(product(range(1365, 1396), range(3045, 3076)))
AXES = ('init_time', 'lead_time', 'sample', 'lat', 'lon', 'is_processed', 'max_lead_hours')
INDEX_BYTES = 8 * 9 * 8 * 16 + 4
ENCODED_CAP = 2_000_000
DECODED_BYTES = 64 * 3 * 45 * 45 * 4
SETUP_CAP = 128 * 1024
REQUEST_CAP = 1220
BYTE_CAP = 2 * 1024**3


@dataclass(frozen=True)
class Read:
    kind: str
    object_key: tuple
    generation: str
    offset: int
    size: int


def plan(points, horizon, *, grid='res_0p1', step=1, generation='fixture-A',
         include_chunk_padding=False):
    if grid == 'res_0p1':
        fields, levels, axes = SURFACE, (None,), AXES
        if horizon not in (48, 360) or step != 1:
            raise ValueError('unsupported surface selection')
    elif grid == 'res_0p25':
        fields, levels, axes = PRESSURE, LEVELS, AXES + ('level',)
        if horizon != 360 or step not in (1, 6):
            raise ValueError('upper air requires a synoptic run')
    else:
        raise ValueError('unknown grid')

    reads = set()
    for name in ('consolidated', 'sentinel', *axes):
        obj = (grid, horizon, name)
        reads.add(Read('head', obj, generation, 0, 0))
        reads.add(Read('setup', obj, generation, 0, 0 if name == 'sentinel' else SETUP_CAP))

    spatial = {(row // 45, column // 45) for row, column in points}
    hours = range(step, horizon + 1, step)
    if include_chunk_padding:
        hours = [hour - offset for hour in hours for offset in range(3) if hour > offset]
    lead_tiles = {(hour - 1) // 3 for hour in hours}
    for field, level, lead, (row, column) in product(fields, levels, lead_tiles, spatial):
        lead_shard, lead_inner = divmod(lead, 8)
        row_shard, row_inner = divmod(row, 9)
        col_shard, col_inner = divmod(column, 8)
        obj = (grid, horizon, field, level, lead_shard, row_shard, col_shard)
        reads.add(Read('head', obj, generation, 0, 0))
        reads.add(Read('index', obj, generation, -INDEX_BYTES, INDEX_BYTES))
        # Fixed slots stand in for lengths and offsets from a real generation-pinned index.
        slot = (lead_inner * 9 + row_inner) * 8 + col_inner
        reads.add(Read('payload', obj, generation, slot * ENCODED_CAP, ENCODED_CAP))
    return reads


def totals(reads, *, retries=0, valid_cache=frozenset()):
    missing = reads - valid_cache
    # HEADs and setup are also reserved. One retry means one repeat of each miss.
    attempts = 1 + retries
    return (len(missing) * attempts, sum(read.size for read in missing) * attempts)


def rows():
    scenarios = [(name, points, horizon, 'res_0p1', 1)
                 for name, points in [('towns', TOWNS), ('avalon', AVALON), ('box14', BOX_14)]
                 for horizon in (360, 48)]
    # Nearest 0.25-degree cells for towns and the inclusive 0.25-degree centres
    # inside the Avalon display crop. Each selection is inside the same tile.
    scenarios.extend((name, points, 360, 'res_0p25', 6) for name, points in [
        ('towns', ((550, 1229), (550, 1226))),
        ('avalon', tuple(product(range(546, 555), range(1222, 1233)))),
    ])
    for name, points, horizon, grid, step in scenarios:
        reads = plan(points, horizon, grid=grid, step=step)
        indexes = sum(read.kind == 'index' for read in reads)
        payloads = sum(read.kind == 'payload' for read in reads)
        fields, levels = (len(SURFACE), 1) if grid == 'res_0p1' else (len(PRESSURE), len(LEVELS))
        output = len(points) * (horizon // step) * 64 * fields * levels * 4
        for cache, retries in [('cold', 0), ('cold', 1), ('warm', 0), ('warm', 1)]:
            requests, body_bytes = totals(reads, retries=retries,
                                          valid_cache=reads if cache == 'warm' else frozenset())
            yield dict(selection=name, grid=grid, horizon=horizon, hour_step=step, cells=len(points),
                       planned_indexes=indexes, planned_ranges=payloads, cache=cache, retries=retries,
                       requests=requests, response_bytes=body_bytes, logical_output_bytes=output,
                       decoded_chunk_bytes=payloads * DECODED_BYTES,
                       fits_proposed_caps=requests <= REQUEST_CAP and body_bytes <= BYTE_CAP)


def check():
    towns = plan(TOWNS, 360)
    assert plan(TOWNS[:1], 360) == plan(TOWNS[1:], 360) == towns
    assert totals(towns) == (1218, 1922154976)
    assert totals(plan(TOWNS, 48)) == (178, 257196096)
    assert totals(plan(AVALON, 360)) == (2178, 3842154976)
    assert totals(plan(BOX_14, 360)) == (4098, 7682154976)
    assert totals(towns, retries=1) == (2436, 3844309952)
    assert totals(towns, retries=1, valid_cache=towns) == (0, 0)
    fresh_generation = plan(TOWNS, 360, generation='fixture-B')
    payload = next(read for read in towns if read.kind == 'payload')
    assert totals(towns, valid_cache=towns - {payload}) == (1, ENCODED_CAP)
    assert totals(fresh_generation, valid_cache=towns) == totals(towns)
    assert {r.object_key for r in fresh_generation} == {r.object_key for r in towns}

    upper = plan(((550, 1229),), 360, grid='res_0p25', step=6)
    padded = plan(((550, 1229),), 360, grid='res_0p25', step=1)
    # Selecting a single hour or all three from the same chunk has identical wire cost.
    with_padding = plan(((550, 1229),), 360, grid='res_0p25', step=6,
                        include_chunk_padding=True)
    assert upper == with_padding
    assert sum(read.kind == 'payload' for read in upper) == 3900
    assert sum(read.kind == 'payload' for read in padded) == 7800
    assert totals(upper) == (5870, 7810169148)
    assert {r for r in padded - upper if r.kind != 'payload'} == set()
    try:
        plan(((550, 1229),), 48, grid='res_0p25', step=6)
    except ValueError:
        pass
    else:
        raise AssertionError('interim upper air was admitted')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', action='store_true', help='emit deterministic scenario ledger')
    args = parser.parse_args()
    check()
    if args.csv:
        data = list(rows())
        writer = csv.DictWriter(sys.stdout, fieldnames=data[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)
    else:
        print('PASS: shared town identity, generation misses, partial and exact cache, '
              'interim/360-hour bounds, upper-air padding and interim rejection')


if __name__ == '__main__':
    main()
