"""Offline HRDPS route integrity and paired-site receipt checks."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = dict(zip(('catalogue', 'datamart', 'hpfx', 'geomet-wms', 'geomet-wcs', 'local-retained'),
                   ('discovery', 'conditional numeric forecast', 'equivalent numeric forecast',
                    'numeric low cloud', 'numeric coverage', 'receipt backed replay')))


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('route coverage differs')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing evidence or malformed row')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('purpose mismatch')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def paired(records, cutoff, choose):
    run = '2027-01-09T18:00:00Z'
    target = '2027-01-10T02:00:00Z'
    result = []
    for site in ('St Johns', 'Whitbourne'):
        candidates = [r for r in records if r['site'] == site and r['run'] == run
                      and r['valid'] == target and r['lead'] == 8
                      and r['product'] == 'HRDPS-WEonG' and r['field'] == 'VISIFG'
                      and r['member'] == 'deterministic']
        selected = choose(candidates, cutoff)
        if selected is None:
            return []
        result.append(selected)
    return result


def check(choose, fixture):
    with (ROOT / 'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    bad = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'observation'),
                         ('evidence', ' '), ('checked_utc', 'unknown')]:
        changed = deepcopy(rows)
        changed[0][field] = value
        bad.append(changed)
    for candidate in bad:
        try:
            validate(original, candidate)
        except ValueError:
            pass
        else:
            raise AssertionError('bad table accepted')
    early = [dict(fixture, site=site, run='2027-01-09T18:00:00Z',
                  issued='2027-01-09T18:00:00Z', lead=8, product='HRDPS-WEonG',
                  field='VISIFG', member='deterministic')
             for site in ('St Johns', 'Whitbourne')]
    cutoff = '2027-01-10T00:00:00Z'
    late = [dict(r, revision=2, received='2027-01-10T00:10:00Z') for r in early]
    assert paired(early, cutoff, choose) == early
    assert paired(list(reversed(early)), cutoff, choose) == early
    assert paired(early + late, cutoff, choose) == early
    assert paired(early + late, late[0]['received'], choose) == late
    for change in ({'received': None}, {'received': late[0]['received']},
                   {'site': 'wrong'}, {'valid': '2027-01-10T03:00:00Z'},
                   {'run': '2027-01-07T18:00:00Z', 'lead': 56},
                   {'member': 'mean'}, {'field': 'TCDC'}, {'kind': 'map'},
                   {'fill': True}, {'complete': False}):
        assert paired([early[0], dict(early[1], **change)], cutoff, choose) == []
    print('PASS availability: six routes, negative tables, paired identities and receipt cutoffs')
