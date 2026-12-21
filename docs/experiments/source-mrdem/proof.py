"""Synthetic static-context policy illustration; no provider I/O or adapter."""
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

if not __debug__:
    raise SystemExit('Run without optimization')
ROOT = Path(__file__).resolve().parent
f = json.loads((ROOT / 'fixture.json').read_text())

def choose(records, cutoff):
    eligible = [r for r in records if r['received'] is not None
                and datetime.fromisoformat(r['received']) <= datetime.fromisoformat(cutoff)]
    return max(eligible, key=lambda r: r['revision']) if eligible else None

def answer(r):
    if r is None or r['height_m'] in (None, -32767) or r['source'] == 0:
        return {'height_m': None, 'horizon': 'unknown', 'tree_height': 'unknown'}
    return dict(r, horizon='not_established', tree_height='unknown')

def route(status, primary, cache, cutoff):
    return answer(choose(primary if status == 'ok' else cache, cutoff))

a = choose(f['records'], f['cutoff'])
assert (a['height_m'], a['resolution_m'], a['label']) == (52, 30, 'coarse_fallback')
assert choose(f['records'], '2027-01-10T00:10:00Z')['id'] == 'B'
assert choose(list(reversed(f['records'])), f['cutoff']) == a
assert choose([dict(a, received=None)], f['cutoff']) is None
assert a['published'] is None
assert answer(dict(a, height_m=-32767, source=0))['horizon'] == 'unknown'
assert answer(a)['tree_height'] == 'unknown'
for status in ('unavailable', 'over_quota'):
    assert route(status, [], [a], f['cutoff'])['height_m'] == 52
    assert route(status, [], [], f['cutoff'])['horizon'] == 'unknown'
assert route('ok', f['records'], [], f['cutoff']) == route('unavailable', [], [a], f['cutoff'])
assert route('unavailable', [], [dict(a, height_m=-32767)], f['cutoff'])['horizon'] == 'unknown'
rows = list(csv.reader((ROOT / 'routes.csv').open()))
assert rows[0] == 'source,route,product_version,role,access,cost_basis,live,replay,evidence,checked_utc,limitation'.split(',')
assert all(len(r) == 11 and r[0] == 'mrdem' for r in rows[1:])
for target in re.findall(r'\]\(([^)]+)\)', (ROOT / 'README.md').read_text()):
    if '://' not in target:
        assert (ROOT / target).exists(), target
print('PASS: success, void, tree, cutoff, unknown time, outage/quota, fallback loss, CSV and links')
