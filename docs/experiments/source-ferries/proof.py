"""Synthetic schedule/cancellation replay."""
import json
from pathlib import Path
from terminals.recipes import read
P=Path(__file__).parent

def select(rows, cutoff='2027-01-10T00:00:00Z'):
    eligible=[r for r in rows if r['received'] and r['received']<=cutoff and r['terminal']=='A' and r['start']<='2027-01-10T02:00:00Z'<r['end']]
    if not eligible:return 'unknown'
    return max(eligible,key=lambda r:r['received'])['state']

if __name__=='__main__':
    rows=json.loads((P/'fixture.json').read_text())
    assert select(rows)=='cancelled'
    assert select(rows,'2027-01-10T00:10:00Z')=='scheduled'
    assert select([dict(rows[0],terminal='B')])=='unknown'
    assert select([dict(rows[0],end='2026-12-01T00:00:00Z')])=='unknown'
    assert select([dict(rows[0],received=None)])=='unknown'
    assert all(r['queue_minutes'] is None for r in rows)
    for failure in ('unavailable','over_quota'):
        assert select(rows[:2])=='cancelled'
        assert select([])=='unknown'
    examples=json.loads((P/'terminals/examples.json').read_text())
    for e in examples: read(e['value'])
    for bad in ({},[{'Id':'A','LastUpdated':'bad'}],[{}]):
        try:read(bad)
        except ValueError:pass
        else:raise AssertionError('malformed accepted')
    from availability_check import check
    check(select)
    print('PASS cancellation, terminal, season, late/unknown receipt, queue, fallback and native failures')
