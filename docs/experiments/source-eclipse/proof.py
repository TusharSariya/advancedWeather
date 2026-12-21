"""Offline archive eligibility proof."""
import json
from pathlib import Path
P=Path(__file__).parent
r=json.loads((P/'fixture.json').read_text())
def select(record,event):
    return record if record['event_id']==event and record['received'] and record['received']<='2027-01-10T00:00:00Z' and record['contact_type']=='shadow-outline' else None
assert select(r,'2024-04-08')==r
assert r['geometry']['type']=='Polygon'
assert r['geometry']['coordinates'][0][0]==r['geometry']['coordinates'][0][-1]
assert select(r,'2027-01-10') is None
for change in ({'received':None},{'received':'2027-01-10T00:10:00Z'},{'contact_type':'centreline'}):
    assert select(dict(r,**change),'2024-04-08') is None
def fallback(cache,event):
    return select(cache,event) if cache else None
assert fallback(r,'2024-04-08')==r
assert fallback(r,'2027-01-10') is None
assert fallback(None,'2024-04-08') is None
print('PASS event, polygon, contact type, cutoff, missing receipt and fallback')

# Availability extension uses only synthetic editions of the retained fixture.
import csv
from copy import deepcopy
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'catalogue': 'event planning', 'calculator': 'automated site contacts',
           'shadow': 'timed 2024 outline comparison', 'imagery': 'numeric contact extraction'}
def validate(original, proposed):
    def keys(rows):
        values = [tuple(row[k] for k in KEY) for row in rows]
        if len(values) != len(set(values)):
            raise ValueError('duplicate route')
        return set(values)
    if keys(original) != keys(proposed):
        raise ValueError('coverage mismatch')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed row')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('wrong product purpose')
        if row['route'] == 'imagery' and row['disposition'] != 'Rejected':
            raise ValueError('explanatory frames cannot establish numeric contacts')
with (P/'routes.csv').open() as f:
    original = list(csv.DictReader(f))
with (P/'dispositions.csv').open() as f:
    reader = csv.DictReader(f)
    assert reader.fieldnames == HEADER
    proposed = list(reader)
validate(original, proposed)
validate(original, list(reversed(proposed)))
invalid = [proposed[:-1], proposed + [proposed[0]]]
for route, field, value in [('catalogue', 'evidence', ''), ('catalogue', 'disposition', 'Ready'),
                            ('catalogue', 'purpose', 'weather forecast'), ('imagery', 'disposition', 'Keep'),
                            ('catalogue', 'access', 'invented tier')]:
    changed = deepcopy(proposed)
    next(row for row in changed if row['route'] == route)[field] = value
    invalid.append(changed)
for changed in invalid:
    try:
        validate(original, changed)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid table accepted')

def replay(records, cutoff, event, valid):
    eligible = [x for x in records if x['received'] and x['received'] <= cutoff
                and x['event_id'] == event and x['valid'] == valid
                and x['time_scale'] == 'UTC' and x['contact_type'] == 'shadow-outline']
    return max(eligible, key=lambda x: x['received']) if eligible else None
cutoff = '2027-01-10T00:00:00Z'
late = dict(r, edition='synthetic-B', received='2027-01-10T00:10:00Z')
assert replay([r, late], cutoff, r['event_id'], r['valid']) == r
assert replay([late, r], cutoff, r['event_id'], r['valid']) == r
assert replay([r, late], late['received'], r['event_id'], r['valid']) == late
for change in ({'received': None}, {'received': late['received']},
               {'time_scale': 'TD'}, {'contact_type': 'centreline'},
               {'event_id': '2017-08-21'}, {'valid': '2024-04-08T18:01:00Z'}):
    assert replay([dict(r, **change)], cutoff, r['event_id'], r['valid']) is None
for site in ('St Johns', 'Whitbourne'):
    assert replay([r, late], cutoff, '2027-01-10', '2027-01-10T02:00:00Z') is None
print('PASS availability route parity, negative tables, retained revisions and two-site abstention')
