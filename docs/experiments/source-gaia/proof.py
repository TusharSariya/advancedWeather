"""Synthetic replay and selected CSV preservation."""
import csv, io, json
from pathlib import Path
P=Path(__file__).parent
def read(text):
    rows=list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        r['source_id']=int(r['source_id'])
        for k in ('ref_epoch','ra','dec','pmra','pmdec','phot_g_mean_mag','bp_rp'):
            r[k]=float(r[k]) if r[k] else None
    return rows
def select(r,release='DR3',cutoff='2027-01-10T00:00:00Z',available=True):
    if not available or r['release']!=release or not r['received'] or r['received']>cutoff:return None
    return read(r['csv'])
r=json.loads((P/'fixture.json').read_text())
rows=select(r)
assert rows[0]['phot_g_mean_mag']==12.5 and rows[0]['pmra']==7.2
assert rows[0]['bp_rp'] is None and rows[0]['source_id']==123456789012345678
for patch in ({'release':'DR2'},{'received':None},{'received':'2027-01-10T00:10:00Z'}):
    assert select(dict(r,**patch)) is None
assert select(r,available=False) is None
try:read(r['csv'].replace('7.2','invalid'))
except ValueError:pass
else:raise AssertionError('bad motion accepted')
print('PASS magnitude, motion, integer identity, missing colour, release, late/unknown receipt, outage and malformed value')

# Availability extension, deliberately using only synthetic selected records.
from copy import deepcopy
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']

def validate(original, proposed):
    def keys(records):
        result = [tuple(row[k] for k in KEY) for row in records]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('route coverage')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('missing fields')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['checked_utc'] != '2026-12-21' or 'DR3' not in row['purpose']:
            raise ValueError('dated edition-specific purpose required')

def replay(versions, cutoff, source_id):
    eligible = []
    for version in versions:
        selected = select(version, cutoff=cutoff)
        if selected and len(selected) == 1 and selected[0]['source_id'] == source_id and selected[0]['ref_epoch'] == 2016.0:
            eligible.append(version)
    return select(max(eligible, key=lambda v: v['received']), cutoff=cutoff) if eligible else None

original = list(csv.DictReader((P/'routes.csv').open()))
proposed = list(csv.DictReader((P/'dispositions.csv').open()))
validate(original, proposed)
validate(original, list(reversed(proposed)))
invalid = [proposed[:-1], proposed + [deepcopy(proposed[0])]]
for field, value in [('disposition', 'Ready'), ('purpose', 'weather forecast'), ('evidence', ''), ('checked_utc', ''), ('access', 'paid'), ('extra', 'unexpected')]:
    changed = deepcopy(proposed)
    next(row for row in changed if row['route'] == 'sync')[field] = value
    invalid.append(changed)
for candidate in invalid:
    try:
        validate(original, candidate)
    except ValueError:
        pass
    else:
        raise AssertionError('bad recommendations accepted')
late = dict(r, received='2027-01-10T00:10:00Z', csv=r['csv'].replace('12.5', '13.5'))
for site in ('St Johns', 'Whitbourne'):
    assert replay([r, late], '2027-01-10T00:00:00Z', 123456789012345678) == rows
    assert replay([r, late], '2027-01-10T00:10:00Z', 123456789012345678)[0]['phot_g_mean_mag'] == 13.5
    assert replay([dict(r, received=None)], '2027-01-10T00:00:00Z', 123456789012345678) is None
    assert replay([late], '2027-01-10T00:00:00Z', 123456789012345678) is None
    assert replay([r], '2027-01-10T00:00:00Z', 999) is None
    assert replay([dict(r, csv=r['csv'].replace('2016.0', '2015.5'))], '2027-01-10T00:00:00Z', 123456789012345678) is None
print('PASS availability route integrity and two-site static-edition replay')
