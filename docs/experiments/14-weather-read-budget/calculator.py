"""Offline synthetic worksheet; no networking dependencies."""
import csv
import itertools
from pathlib import Path

ROOT = Path(__file__).parent
FIELDS = 8
CHUNK_BYTES = 64 * 3 * 45 * 45 * 4
# Synthetic upper bounds, NOT measured compressed sizes.
ENCODED = 2_000_000
INDEX = 10_000
META = 100_000


def tiles(points):
    return {(y // 45, x // 45) for y, x in points}


def estimate(points, hours, warm=False):
    spatial = tiles(points)
    chunks = {(t // 3, y, x) for t in range(hours) for y, x in spatial}
    shards = {(t // 8, y // 9, x // 8) for t, y, x in chunks}
    c, s = len(chunks) * FIELDS, len(shards) * FIELDS
    # One metadata GET, one index range per shard, one range per chunk.
    # Worst case: each request retried once in full.
    req = 0 if warm else 2 * (1 + s + c)
    transfer = 0 if warm else 2 * (META + s * INDEX + c * ENCODED)
    return dict(spatial_chunks=len(spatial), chunks=c, objects=s,
                index_requests=0 if warm else 2*s, range_requests=0 if warm else 2*c,
                requests=req, transfer_bytes=transfer,
                decoded_bytes=c*CHUNK_BYTES,
                peak_numeric_bytes=CHUNK_BYTES + len(set(points))*hours*64*FIELDS*4)


def preflight(byte_bound, request_bound, usd_bound, byte_limit, request_limit, usd_limit, call):
    """Illustrative gate. Authorization and provenance checks precede this gate."""
    import math
    values = (byte_bound, request_bound, usd_bound, byte_limit, request_limit, usd_limit)
    if any(v is None or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in values):
        raise ValueError('unknown or invalid budget')
    if byte_bound > byte_limit or request_bound > request_limit or usd_bound > usd_limit:
        raise ValueError('ceiling exceeded')
    return call()


def scenarios():
    # Round nearest grid index on synthetic -90..90 / 0..360 grid.
    site = [(1376, 3073)]
    cases = {'st_johns': site, 'towns': site + [(1374,3064)],
             'box': list(itertools.product(range(1365,1396),range(3045,3076))),
             'edge': [(1376,3059),(1376,3060)]}
    for name, points in cases.items():
        for hours in (3,24,360):
            for warm in (False,True):
                yield dict(case=name,hours=hours,cache='warm' if warm else 'cold',
                           **estimate(points,hours,warm))


if __name__ == '__main__':
    rows=list(scenarios())
    with (ROOT/'scenarios.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator="\n"); w.writeheader(); w.writerows(rows)
    print('Wrote 24 synthetic scenarios')
