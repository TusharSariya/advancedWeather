"""Synthetic policy proof. No provider calls or third-party dependencies."""
import copy
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

if not __debug__:
    raise RuntimeError('Run without optimization')
ROOT = Path(__file__).parent
F = json.loads((ROOT / 'fixture.json').read_text())

def difference(pair):
    if not pair['datum'] or pair['datum'] != pair['terrain_datum']:
        return 'unknown_datum'
    if pair['grid'] != pair['terrain_grid']:
        return 'unaligned'
    if pair['surface'] is None or pair['terrain'] is None:
        return 'unresolved_coverage'
    return pair['surface'] - pair['terrain']

def choose(records, cutoff):
    eligible = [r for r in records if r['received'] is not None and
                datetime.fromisoformat(r['received']) <= datetime.fromisoformat(cutoff)]
    return max(eligible, key=lambda r: r['revision']) if eligible else None

def route(status, cache, cutoff):
    if status == 'available':
        return difference(F['pair'])
    selected = choose(cache, cutoff)
    return difference(selected['pair']) if selected else 'abstain'

pair = F['pair']
assert difference(pair) == 8
for change, expected in [({'surface': None}, 'unresolved_coverage'),
                         ({'datum': None}, 'unknown_datum'),
                         ({'terrain_datum': 'other'}, 'unknown_datum'),
                         ({'terrain_grid': 'other'}, 'unaligned')]:
    bad = dict(pair, **change)
    assert difference(bad) == expected
records = F['records']
assert choose(records, F['cutoff'])['id'] == 'A'
assert choose(records, '2027-01-10T00:10:00+00:00')['id'] == 'B'
assert choose(list(reversed(records)), F['cutoff'])['id'] == 'A'
assert choose([records[2]], F['cutoff']) is None
assert choose(records, F['cutoff'])['published'] == {'state': 'missing'}
assert records[2]['received'] is None
for state in ['unavailable', 'over_quota']:
    assert route(state, records, F['cutoff']) == 8
    assert route(state, [], F['cutoff']) == 'abstain'
    coarse = copy.deepcopy(records[:1])
    coarse[0]['pair']['surface'] = None
    assert route(state, coarse, F['cutoff']) == 'unresolved_coverage'
with (ROOT / 'routes.csv').open() as stream:
    rows = list(csv.DictReader(stream))
assert list(rows[0]) == 'source,route,product_version,role,access,cost_basis,live,replay,evidence,checked_utc,limitation'.split(',')
assert all(None not in row and all(v is not None for v in row.values()) for row in rows)
assert all(row['source'] == 'hrdem' and row['live'] in {'supported','limited','unsupported','unknown'} and row['replay'] in {'supported','limited','unsupported','unknown'} for row in rows)
for link in re.findall(r'\]\(([^)]+)\)', (ROOT / 'README.md').read_text()):
    if '://' not in link:
        assert (ROOT / link.split('#')[0]).exists(), link
print('PASS: difference, void, datum, alignment, cutoff, equality, missing time, fallback, CSV and links')

# Native STAC subset and SDK default are checked without importing dependencies.
import runpy
recipe = runpy.run_path(str(ROOT / 'stac' / 'recipes.py'))
try:
    recipe['search']()
except RuntimeError:
    pass
else:
    raise AssertionError('Recipe must require opt-in')
spec = json.loads((ROOT / 'stac' / 'openapi.json').read_text())
samples = json.loads((ROOT / 'stac' / 'examples.json').read_text())
def read_features(value):
    if value.get('type') != 'FeatureCollection' or not isinstance(value.get('features'), list):
        raise ValueError('Invalid native collection')
    return value['features']
assert read_features(samples[1]['value'])[0]['assets']['dsm']['href'].startswith('https://example.invalid/')
assert read_features(samples[2]['value']) == []
try:
    read_features({'type':'FeatureCollection','features':42})
except ValueError:
    pass
else:
    raise AssertionError('Malformed native shape accepted')
for sample in samples:
    operation = next(op for path in spec['paths'].values() for method, op in path.items()
                     if method == sample['method'] and op['operationId'] == sample['operationId'])
    embedded = operation['responses'][sample['status']]['content'][sample['mediaType']]['examples']
    assert embedded[sample['id']]['value'] == sample['value']
print('PASS: STAC native shapes, malformed input, example bindings and offline SDK default')

# Availability extension uses the existing selector and arithmetic policy.
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
KEY = ('source', 'route', 'product_version', 'access')
def validate_dispositions(original, proposed):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('route coverage')
    purposes = {'catalogue': 'project discovery', 'stac': 'project discovery',
                'download': 'numeric terrain', 'cog-window': 'numeric terrain',
                'viewer-wms': 'numeric obstruction subtraction',
                'wcs': 'numeric terrain', 'local-cache': 'retained terrain'}
    for r in proposed:
        if list(r) != HEADER or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing evidence or invalid header')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != purposes[r['route']]:
            raise ValueError('wrong purpose')
        if r['route'] == 'viewer-wms' and r['disposition'] != 'Rejected':
            raise ValueError('rendered map cannot support subtraction')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
with (ROOT / 'dispositions.csv').open() as stream:
    recommendations = list(csv.DictReader(stream))
validate_dispositions(rows, recommendations)
validate_dispositions(list(reversed(rows)), list(reversed(recommendations)))
invalid = [recommendations[:-1], recommendations + [recommendations[0]]]
for field, value in [('evidence', ''), ('disposition', 'Ready'), ('purpose', 'forecast'), ('checked_utc', 'unknown')]:
    altered = copy.deepcopy(recommendations)
    altered[0][field] = value
    invalid.append(altered)
altered = copy.deepcopy(recommendations)
next(r for r in altered if r['route'] == 'viewer-wms')['disposition'] = 'Keep'
invalid.append(altered)
for bad in invalid:
    try:
        validate_dispositions(rows, bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
try:
    validate_dispositions(rows + [rows[0]], recommendations)
except ValueError:
    pass
else:
    raise AssertionError('duplicate original accepted')

def compare_sites(candidates, cutoff):
    result = {}
    for site in ('St Johns', 'Whitbourne'):
        selected = choose([r for r in candidates if r['site'] == site], cutoff)
        if selected is None or not selected['suitable']:
            return None
        value = difference(selected['pair'])
        if not isinstance(value, (int, float)):
            return None
        result[site] = value
    return result

early = [dict(copy.deepcopy(records[0]), site=site, suitable=True)
         for site in ('St Johns', 'Whitbourne')]
late = copy.deepcopy(early)
for r in late:
    r.update(id='B', revision=2, received=records[1]['received'])
    r['pair']['surface'] = 60
expected = {'St Johns': 8, 'Whitbourne': 8}
assert compare_sites(early, F['cutoff']) == expected
assert compare_sites(early + late, F['cutoff']) == expected
assert compare_sites(list(reversed(early + late)), F['cutoff']) == expected
assert compare_sites(early + late, records[1]['received']) == {'St Johns': 10, 'Whitbourne': 10}
for field, value in [('received', None), ('received', records[1]['received']),
                     ('site', 'wrong site'), ('suitable', False)]:
    bad = copy.deepcopy(early)
    bad[1][field] = value
    assert compare_sites(bad, F['cutoff']) is None
for field in ('surface', 'datum'):
    bad = copy.deepcopy(early)
    bad[1]['pair'][field] = None
    assert compare_sites(bad, F['cutoff']) is None
for link in re.findall(r'\]\(([^)]+)\)', (ROOT / 'availability.md').read_text()):
    if '://' not in link:
        assert (ROOT / link.split('#')[0]).exists(), link
print('PASS: availability table negative cases, two-site identity, suitability and immutable cutoff replay')
