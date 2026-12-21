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

# Native examples and recipe opt-in boundaries, without optional SDK imports.
import importlib.util
import tempfile

def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / name / 'recipes.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

files = module('files')
native = files.read_sidecar(ROOT / 'files' / 'decoded-example.json')
assert native['values'][0] == [52, -32767]
assert native['source'][0] == [1, 0]
with tempfile.TemporaryDirectory() as folder:
    bad = Path(folder) / 'bad.json'
    bad.write_text(json.dumps(dict(native, width=3)))
    try:
        files.read_sidecar(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('Malformed dimensions accepted')
for call in (lambda: files.read_window('unused', []), lambda: module('stac').discover()):
    try:
        call()
    except PermissionError:
        pass
    else:
        raise AssertionError('Network guard failed')
for service in ('stac', 'files'):
    spec = json.loads((ROOT / service / 'openapi.json').read_text())
    assert spec['openapi'] == '3.1.0'
    samples = json.loads((ROOT / service / 'examples.json').read_text())
    ops = {op['operationId']:op for path in spec['paths'].values() for op in path.values()}
    for sample in samples:
        media = ops[sample['operationId']]['responses'][sample['status']]['content'][sample['mediaType']]
        assert media['examples'][sample['id']]['value'] == sample['value']
for readme in ROOT.rglob('README.md'):
    for target in re.findall(r'\]\(([^)]+)\)', readme.read_text()):
        if '://' not in target:
            assert (readme.parent / target).exists(), target
print('PASS: native sidecar, negative shape, opt-in guards, bound examples and service links')

import runpy
runpy.run_path(str(ROOT / 'availability_check.py'))['check'](choose, f)
for target in re.findall(r'\]\(([^)]+)\)', (ROOT / 'availability.md').read_text()):
    if '://' not in target:
        assert (ROOT / target.split('#')[0]).exists(), target
