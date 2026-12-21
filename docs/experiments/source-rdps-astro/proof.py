import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
if not __debug__:
    raise RuntimeError('Run without -O')
F=json.loads(Path(__file__).with_name('fixture.json').read_text())
def time(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def choose(rows, cutoff):
    eligible=[r for r in rows if r['received'] is not None
              and time(r['received'])<=time(cutoff)
              and timedelta(0)<=time(cutoff)-time(r['cycle'])<=timedelta(hours=6)
              and r['valid']==F['target']
              and all(r[k]['legend']=='synthetic-v1' for k in ('seeing','transparency'))]
    return max(eligible,key=lambda r:time(r['received'])) if eligible else None
a=F['record']
b=deepcopy(a)
b.update(id='B',received='2027-01-10T00:10:00Z',cycle='2027-01-10T00:00:00Z')
assert choose([a,b],F['cutoff'])==a
assert choose([a,b],b['received'])==b
assert a['seeing']!=a['transparency'] and a['seeing']['legend']=='synthetic-v1'
assert 'arcseconds' not in a['seeing']
assert a['published'] is None
stale=dict(a,cycle='2027-01-08T18:00:00Z',page_updated=F['cutoff'])
assert choose([stale],F['cutoff']) is None
assert choose([dict(a,received=None)],F['cutoff']) is None
bad=deepcopy(a)
bad['seeing']['legend']=None
assert choose([bad],F['cutoff']) is None
def acquire(status, primary, cache, cutoff):
    """Synthetic acquisition outcome, with no network activity."""
    if status not in {'available', 'unavailable', 'over_quota'}:
        raise ValueError('unknown acquisition status')
    selected = choose(primary, cutoff) if status == 'available' else None
    if selected is not None:
        return ('primary', selected)
    selected = choose(cache, cutoff)
    return ('cache', selected) if selected is not None else ('abstain', None)

primary = dict(a, id='primary', received='2027-01-09T23:55:00Z')
assert acquire('available', [primary], [a], F['cutoff']) == ('primary', primary)
for status in ('unavailable', 'over_quota'):
    # An eligible primary is deliberately present. Failure must suppress it.
    assert acquire(status, [primary], [a], F['cutoff']) == ('cache', a)
    for cache in ([], [stale], [dict(a, received=None)], [b], [bad]):
        assert acquire(status, [primary], cache, F['cutoff']) == ('abstain', None)
assert acquire('available', [b], [a], F['cutoff']) == ('cache', a)
try:
    acquire('unknown', [primary], [a], F['cutoff'])
except ValueError:
    pass
else:
    raise AssertionError('unknown status accepted')
print('PASS categories, legend, cutoff, stale page, unknown and fallback')
import runpy
from tempfile import TemporaryDirectory
base=Path(__file__).parent/'download'
reader=runpy.run_path(str(base/'recipes.py'))['read_sidecar']
native=reader(base/'native.json')
assert native['decoded'][0]['values']==[4,None,3]
bad=deepcopy(native)
bad['decoded'][0]['values']=[6]
with TemporaryDirectory() as directory:
    p=Path(directory)/'bad.json'
    p.write_text(json.dumps(bad))
    try:
        reader(p)
    except ValueError:
        pass
    else:
        raise AssertionError('category 6 accepted')
print('PASS native sidecar and rejection')

# Synthetic two-site completeness wraps the original freshness/legend selector.
import csv
root = Path(__file__).parent
key = ('source', 'route', 'product_version', 'access')
header = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
original = list(csv.DictReader((root/'routes.csv').open()))
with (root/'dispositions.csv').open() as stream:
    table = csv.DictReader(stream)
    assert table.fieldnames == header
    recommendations = list(table)

def validate(rows):
    keys = [tuple(r[k] for k in key) for r in rows]
    if len(keys) != len(set(keys)) or set(keys) != {tuple(r[k] for k in key) for r in original}:
        raise ValueError('route coverage')
    purposes = dict(zip(('HTTPS GRIB2', 'AMQP', 'astronomy page', 'local fixture'),
                        ('numerical seeing and transparency', 'notification acquisition',
                         'manual forecast context', 'offline regression')))
    for r in rows:
        if set(r) != set(header) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra column')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != purposes[r['route']]:
            raise ValueError('display or fixture promoted to numerical data')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
validate(recommendations)
validate(list(reversed(recommendations)))
invalid = [recommendations[:-1], recommendations + [recommendations[0]]]
for field, value in [('disposition', 'Ready'), ('evidence', ''), ('purpose', 'observations'), ('access', 'invented')]:
    rows = deepcopy(recommendations)
    rows[0][field] = value
    invalid.append(rows)
for rows in invalid:
    try:
        validate(rows)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid table accepted')

def pair(rows, cutoff):
    result = [choose([r for r in rows if r.get('site') == site], cutoff)
              for site in ('St Johns', 'Whitbourne')]
    if any(r is None for r in result) or len({r['cycle'] for r in result}) != 1:
        return []
    return result

early = [dict(a, site=site) for site in ('St Johns', 'Whitbourne')]
late = [dict(r, id='revision', cycle='2027-01-10T00:00:00Z', received='2027-01-10T00:10:00Z') for r in early]
assert pair(early, F['cutoff']) == early
assert pair(early + late, F['cutoff']) == early
assert pair(early + late, late[0]['received']) == late
assert pair(list(reversed(early)), F['cutoff']) == early
assert pair(early[:1], F['cutoff']) == []
for field, value in [('received', None), ('received', late[0]['received']),
                     ('site', 'wrong site'), ('cycle', '2025-11-04T00:00:00Z')]:
    assert pair([dict(r, **{field: value}) for r in early], F['cutoff']) == []
bad_pair = deepcopy(early)
bad_pair[1]['transparency']['legend'] = 'wrong-version'
assert pair(bad_pair, F['cutoff']) == []
print('PASS route integrity and two-site availability replay')
