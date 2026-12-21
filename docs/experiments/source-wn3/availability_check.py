"""Offline route integrity and synthetic decision-time examples for #51."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}


def validate_routes(original, recommendations):
    def keys(rows):
        values = [tuple(row[k] for k in KEY) for row in rows]
        if len(values) != len(set(values)):
            raise ValueError('duplicate route/tier')
        return set(values)
    if keys(original) != keys(recommendations):
        raise ValueError('route/tier coverage differs')
    for row in recommendations:
        if row['disposition'] not in ALLOWED:
            raise ValueError('unknown disposition')
        if row['purpose'] not in {'members', 'summary', 'unknown'}:
            raise ValueError('unknown purpose')
        if None in row or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('missing review evidence')
        source = next(r for r in original if all(r[k] == row[k] for k in KEY))
        expected = {'original': 'members', 'alternate layout': 'members',
                    'summary': 'summary', 'summary mirror': 'summary',
                    'summary subset': 'summary', 'unverified candidate': 'unknown'}
        if row['purpose'] != expected[source['role']]:
            raise ValueError('route loses or invents member identity')


def check(select):
    with (ROOT / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open(newline='') as f:
        proposed = list(csv.DictReader(f))
    validate_routes(original, proposed)
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'members')]:
        changed = deepcopy(proposed)
        next(row for row in changed if row['purpose'] == 'summary')[field] = value
        invalid.append(changed)
    for field, value in [('evidence', '  '), (None, ['unexpected'])]:
        changed = deepcopy(proposed)
        changed[0][field] = value
        invalid.append(changed)
    validate_routes(original, list(reversed(proposed)))
    for rows in invalid:
        try:
            validate_routes(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid route table accepted')

    cutoff = '2027-01-10T00:00:00Z'
    early = [dict(run='2027-01-09T12:00:00Z', lead=lead, member='7',
                  site=site, kind='member', complete=True, revision=1,
                  received='2027-01-09T19:50:00Z', value=.25)
             for site in ('St Johns', 'Whitbourne') for lead in (13, 14, 15)]
    required = {(r['run'], r['lead'], r['member'], r['site']) for r in early}
    assert select(early, cutoff, required) == early
    assert select(early[:-1], cutoff, required) == []
    late = [dict(r, revision=2, received='2027-01-10T00:10:00Z', value=.75)
            for r in early]
    assert select(early + late, cutoff, required) == early
    assert select(early + late, '2027-01-10T00:10:00Z', required) == late
    for receipt in (None, '2027-01-10T00:10:00Z'):
        assert select([dict(r, received=receipt) for r in early], cutoff, required) == []
    assert select([dict(r, kind='mean', member=None) for r in early], cutoff, required) == []
    recent = [dict(r, run='2027-01-09T18:00:00Z', lead=r['lead']-6,
                   received=None) for r in early]
    recent_required = {(r['run'], r['lead'], r['member'], r['site']) for r in recent}
    assert select(recent, cutoff, recent_required) == []
    for run, lead in [('2027-01-09T12:00:00+00:00', 14),
                      ('2027-01-09T18:00:00+00:00', 8)]:
        assert (datetime.fromisoformat(run) + timedelta(hours=lead)).isoformat() == '2027-01-10T02:00:00+00:00'
    start = datetime.fromisoformat('2027-01-09T18:00:00+00:00')
    assert (start + timedelta(hours=7, minutes=45)).isoformat() == '2027-01-10T01:45:00+00:00'
    assert (start + timedelta(hours=8, minutes=10)).isoformat() == '2027-01-10T02:10:00+00:00'
    print('PASS availability: route parity, duplicates, dispositions, summary rejection and receipt clock cases')
