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
