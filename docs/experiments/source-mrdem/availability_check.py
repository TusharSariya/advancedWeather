"""Offline static-context availability illustration for #59."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
KEY = HEADER[:4]


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate identity')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('coverage differs')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['route'] == 'wms' and row['disposition'] != 'Rejected':
            raise ValueError('rendered image cannot supply numeric heights')


def select(records, cutoff, choose):
    result = []
    for site in ('St Johns', 'Whitbourne'):
        candidates = [r for r in records if r['site'] == site and r['kind'] == 'DTM'
                      and r['paired_source'] and r['suitable']]
        picked = choose(candidates, cutoff)
        if picked is None:
            return []
        result.append(picked)
    return result


def check(choose, fixture):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('evidence', ' '), ('access', 'invented')]:
        changed = deepcopy(proposed)
        changed[0][field] = value
        invalid.append(changed)
    changed = deepcopy(proposed)
    next(r for r in changed if r['route'] == 'wms')['disposition'] = 'Keep'
    invalid.append(changed)
    for rows in invalid:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')
    early = [dict(fixture['records'][0], site=site, kind='DTM', paired_source=True, suitable=True)
             for site in ('St Johns', 'Whitbourne')]
    late = [dict(r, **fixture['records'][1]) for r in early]
    cutoff = fixture['cutoff']
    assert select(early, cutoff, choose) == early
    assert select(early + late, cutoff, choose) == early
    assert select(early + late, '2027-01-10T00:10:00Z', choose) == late
    assert select(list(reversed(early + late)), cutoff, choose) == early
    assert select(early[:-1], cutoff, choose) == []
    for field, value in [('received', None), ('received', '2027-01-10T00:10:00Z'),
                         ('site', 'other'), ('kind', 'DSM'), ('paired_source', False), ('suitable', False)]:
        assert select([dict(r, **{field: value}) for r in early], cutoff, choose) == []
    print('PASS availability: seven route identities, negative tables, two-site static receipt and suitability')
