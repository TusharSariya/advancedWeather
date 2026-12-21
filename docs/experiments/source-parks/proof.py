from pathlib import Path
from recipes import read, decide
import json
p = Path(__file__).parent
rows = read(p / 'fixture.json')
r = rows[0]
c = '2027-01-10T00:00:00Z'
v = '2027-01-10T02:00:00Z'
def result(rs, facility='Synthetic Pond', cutoff=c):
    return decide(rs, facility, cutoff, v)
assert result(rows) == 'excluded'
assert result([dict(r, kind='designation', allowed=None)]) == 'unknown'
assert result([dict(r, kind='hours', allowed=None)]) == 'unknown'
late = dict(r, received='2027-01-10T00:10:00Z')
assert result([late]) == 'unknown'
assert result([late], cutoff=late['received']) == 'excluded'
assert result([dict(r, received=None)]) == 'unknown'
assert result(rows, 'Another facility') == 'unknown'
assert result([dict(r, end='2027-01-10T01:30:00Z')]) == 'unknown'
for failure in ('unavailable', 'over_quota'):
    assert result(rows) == 'excluded'
    assert result([]) == 'unknown'
from recipes import instant
try:
    instant('bad')
except ValueError:
    pass
else:
    raise AssertionError('malformed timestamp accepted')
assert json.loads((p / 'record.schema.json').read_text())['items']['required']
print('PASS closure, designation, hours, cutoff, missing receipt, facility, expiry, fallback and malformed time')

# Availability extension keeps native facility identity and route purposes.
import csv
from copy import deepcopy
KEY = ('source', 'route', 'product_version', 'access')
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
PURPOSE = {'viewing': 'candidate identification', 'hours': 'facility schedule review',
           'bulletins': 'scoped restriction review', 'local-record': 'offline retained evidence'}
def validate(original, recommendations):
    def keys(rs):
        values = [tuple(row[k] for k in KEY) for row in rs]
        if len(values) != len(set(values)):
            raise ValueError('duplicate route')
        return set(values)
    if keys(original) != keys(recommendations):
        raise ValueError('coverage differs')
    for row in recommendations:
        if set(row) != set(HEADER) or not all(isinstance(x, str) and x.strip() for x in row.values()):
            raise ValueError('incomplete evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('facility context confused with permission')
with (p / 'routes.csv').open(newline='') as f:
    original = list(csv.DictReader(f))
with (p / 'dispositions.csv').open(newline='') as f:
    reader = csv.DictReader(f)
    assert reader.fieldnames == HEADER
    proposed = list(reader)
validate(original, proposed)
validate(original, list(reversed(proposed)))
invalid = [proposed[:-1], proposed + [proposed[0]]]
for field, value in [('purpose', 'nighttime permission'), ('disposition', 'Ready'),
                     ('evidence', ' '), ('access', 'registered')]:
    changed = deepcopy(proposed)
    next(row for row in changed if row['route'] == 'viewing')[field] = value
    invalid.append(changed)
for bad in invalid:
    try:
        validate(original, bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
for facility in ('St Johns', 'Whitbourne'):
    assert result(rows, facility) == 'unknown'
revision = dict(r, revision='B', received='2027-01-10T00:10:00Z')
assert result(rows + [revision]) == result(rows) == 'excluded'
assert result([revision]) == 'unknown'
assert result([dict(revision, received=None)]) == 'unknown'
assert result([revision], cutoff=revision['received']) == 'excluded'
print('PASS availability route parity, negative tables, identity and revision replay')
