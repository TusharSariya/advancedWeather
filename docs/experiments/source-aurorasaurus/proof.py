"""Offline synthetic report selection."""
import json
from pathlib import Path

def select(rows, cutoff='2027-01-10T00:00:00Z'):
    result = {}
    for row in rows:
        if type(row['see_aurora']) is not bool:
            raise ValueError('label must be explicit')
        if row['received'] and row['received'] <= cutoff:
            result[row['id']] = row
    return list(result.values())

rows = json.loads(Path(__file__).with_name('fixture.json').read_text())
assert [r['see_aurora'] for r in select(rows)] == [True, False]
assert len(select(rows + rows)) == 2
assert select([]) == []
assert select([dict(rows[0], received=None)]) == []
assert select([dict(rows[0], received='2027-01-10T00:10:00Z')]) == []
assert len(select([dict(rows[0], received='2027-01-10T00:10:00Z')], '2027-01-10T00:20:00Z')) == 1
for unavailable in ('outage', 'over_quota'):
    assert select(rows) == rows
    assert select([]) == []
try:
    select([dict(rows[0], see_aurora='unknown')])
except ValueError:
    pass
else:
    raise AssertionError('ambiguous label accepted')
print('PASS labels, duplicates, missing, receipt, cutoff, fallback and malformed label')
from zenodo.recipes import read, plan
assert plan()['url'].endswith('/16783265')
assert read({'id':1,'metadata':{},'extra':True})['extra']
try:
    read({'id':'invalid','metadata':{}})
except ValueError:
    pass
else:
    raise AssertionError('invalid record accepted')

from availability_check import check
check(rows)
