"""Offline source-specific availability checks."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSES = {'provincial-page': 'manual camera discovery',
            'camera-metadata': 'automatic current-condition interpretation',
            'retained-metadata': 'time-qualified historical replay'}


def validate(original, rows):
    def keys(items):
        result = [tuple(row[k] for k in KEY) for row in items]
        if len(set(result)) != len(result):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('route mismatch')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or extra field')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['purpose'] != PURPOSES[row['route']] or row['checked_utc'] != '2026-12-21':
            raise ValueError('purpose or review date')


def check(select):
    with (ROOT / 'routes.csv').open() as stream:
        original = list(csv.DictReader(stream))
    with (ROOT / 'dispositions.csv').open() as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, rows[::-1])
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'future sky prediction'),
                         ('evidence', ''), ('checked_utc', '')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'camera-metadata')[field] = value
        invalid.append(changed)
    for candidate in invalid:
        try:
            validate(original, candidate)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendations accepted')
    records = [dict(camera=camera, view=1, frame='2027-01-09T23:55:00Z',
                    received='2027-01-09T23:56:00Z') for camera in ('synthetic-stjohns', 'synthetic-whitbourne')]
    required = {(r['camera'], r['view']) for r in records}
    def paired(items):
        chosen = select(items)
        return chosen if {(c, v) for c, v, _ in chosen} == required else set()
    early = paired(records)
    assert len(early) == 2
    late = [dict(r, frame='2027-01-09T23:59:00Z', received='2027-01-10T00:10:00Z') for r in records]
    assert paired(records + late) == early
    assert not paired(late)
    for field, value in [('received', None), ('frame', None), ('camera', 'wrong-camera'),
                         ('view', 99), ('frame', '2027-01-09T20:00:00Z')]:
        assert not paired([dict(records[0], **{field: value}), records[1]])
    assert not select(records, '2027-01-10T02:00:00Z')
    print('PASS availability table integrity and two-site receipt, identity and target-time checks')
