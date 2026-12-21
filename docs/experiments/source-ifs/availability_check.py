"""Synthetic IFS bracket selection and recommendation integrity, no network."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('route coverage')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing metadata')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        purpose = 'operational vintage evaluation' if r['route'] == 'historical archive' else 'member forecast context'
        if r['purpose'] != purpose:
            raise ValueError('purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def check(select, stamp):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    proposed = list(csv.DictReader((ROOT / 'dispositions.csv').open()))
    assert list(proposed[0]) == HEADER
    validate(original, proposed)
    validate(original, proposed[::-1])
    bad = [proposed[:-1], proposed + [proposed[0]]]
    for key, value in [('disposition', 'Live'), ('purpose', 'observations'), ('evidence', ''), ('checked_utc', 'unknown')]:
        altered = deepcopy(proposed)
        altered[0][key] = value
        bad.append(altered)
    for rows in bad:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')

    cutoff = '2027-01-10T00:00:00Z'
    run = '2027-01-09T12:00:00Z'
    required = {(site, lead) for site in ('St Johns', 'Whitbourne') for lead in (12, 15)}
    early = [dict(model='ifs', type='pf', member=7, grid='0p25', field='msl',
                  run=run, lead=lead, site=site, revision=1, value=101325,
                  received='2027-01-09T20:00:00Z') for site, lead in sorted(required)]

    def pair(rows, time, needed):
        # Existing selector deduplicates field messages, so select each site/lead separately.
        selected = []
        for site, lead in sorted(needed):
            matches = select([r for r in rows if r['site'] == site and r['lead'] == lead and r['run'] == run], time)
            if len(matches) != 1:
                return []
            selected.extend(matches)
        if len({r['revision'] for r in selected}) != 1:
            return []
        return selected

    assert pair(early, cutoff, required) == early
    assert pair(early[::-1], cutoff, required) == early
    assert pair(early[:-1], cutoff, required) == []
    late = [dict(r, revision=2, received='2027-01-10T00:10:00Z', value=100000) for r in early]
    assert pair(early + late, cutoff, required) == early
    assert pair(early + late, '2027-01-10T00:10:00Z', required) == late
    for change in ({'received': None}, {'received': '2027-01-10T00:10:00Z'}, {'run': '2027-01-08T12:00:00Z'}, {'type': 'fc'}, {'model': 'aifs'}, {'member': 8}, {'grid': '0p1'}):
        assert pair([dict(r, **change) for r in early], cutoff, required) == []
    exact = {(site, 14) for site in ('St Johns', 'Whitbourne')}
    assert pair(early, cutoff, exact) == []
    assert stamp(run) + timedelta(hours=14) == stamp('2027-01-10T02:00:00Z')
    assert {stamp(run) + timedelta(hours=r['lead']) for r in early} == {stamp('2027-01-10T00:00:00Z'), stamp('2027-01-10T03:00:00Z')}
    print('PASS route parity, negative tables, paired sites, receipts, revisions and exact-hour abstention')
