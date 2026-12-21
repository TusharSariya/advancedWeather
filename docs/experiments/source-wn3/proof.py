"""Synthetic contract proof; no network or third-party dependencies."""
import csv
import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent

def select(records, cutoff, required):
    eligible = [r for r in records if r['received'] is not None and
                r['received'] <= cutoff and r['complete'] and r['kind'] == 'member']
    for revision in sorted({r['revision'] for r in eligible}, reverse=True):
        run = [r for r in eligible if r['revision'] == revision]
        slots = {(r['run'], r['lead'], r['member'], r['site']) for r in run}
        if slots == required:
            return run
    return []

def fallback(status, cache, cutoff, required):
    if status not in ('unavailable', 'over_quota'):
        raise ValueError('unexpected status')
    return select(cache, cutoff, required)

def main():
    if not __debug__:
        raise RuntimeError('run without -O')
    spec = json.loads((ROOT / 'fixture.json').read_text())
    rows = []
    for site in spec['sites']:
        for lead in spec['leads']:
            rows.append(dict(run=spec['run'], lead=lead, member='7', site=site,
                             value=0.25, kind='member', complete=True, revision=1,
                             received='2027-01-09T23:50:00Z', published=None))
    slots = {(r['run'], r['lead'], r['member'], r['site']) for r in rows}
    late = deepcopy(rows)
    for r in late:
        r.update(revision=2, received='2027-01-10T00:10:00Z', value=0.75)
    selected = select(rows + late, spec['cutoff'], slots)
    assert len(selected) == 6 and all(r['value'] == .25 and r['member'] == '7' for r in selected)
    assert all(r['published'] is None for r in selected)
    assert all(r['revision'] == 2 for r in select(rows + late, '2027-01-10T00:10:00Z', slots))
    assert select(rows[:-1], spec['cutoff'], slots) == []
    summaries = deepcopy(rows)
    for r in summaries:
        r.update(kind='mean', member=None)
    assert select(summaries, spec['cutoff'], slots) == []
    mirrored = summaries + deepcopy(summaries)
    assert len({(r['run'], r['lead'], r['site'], r['kind'], r['revision']) for r in mirrored}) == 6
    unknown = deepcopy(rows)
    for r in unknown:
        r['received'] = None
    assert select(unknown, spec['cutoff'], slots) == []
    for status in ('unavailable', 'over_quota'):
        assert fallback(status, summaries, spec['cutoff'], slots) == []
        assert fallback(status, rows, spec['cutoff'], slots) == selected
    run = datetime.fromisoformat(spec['run'].replace('Z', '+00:00'))
    assert (run + timedelta(hours=3)).isoformat() == '2027-01-10T02:00:00+00:00'
    assert datetime.fromisoformat(spec['cutoff'].replace('Z', '+00:00')).astimezone(ZoneInfo('America/St_Johns')).isoformat() == '2027-01-09T20:30:00-03:30'
    with (ROOT / 'routes.csv').open(newline='') as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames == 'source,route,product_version,role,access,cost_basis,live,replay,evidence,checked_utc,limitation'.split(',')
        for row in reader:
            assert None not in row and all(v for v in row.values())
            assert row['live'] in ('supported', 'limited', 'unsupported', 'unknown')
            assert row['replay'] in ('supported', 'limited', 'unsupported', 'unknown')
    from availability_check import check
    check(select)
    print('PASS: identity, completeness, summary rejection, deduplication, cutoff, unknown, fallback, time and CSV')

if __name__ == '__main__':
    main()
