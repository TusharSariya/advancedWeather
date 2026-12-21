"""Offline availability policy examples, never provider measurements."""
import csv
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSES = {'FDSN': 'station magnetic context',
            'hourly archive': 'provisional hourly covariates',
            'review forecast': 'future magnetic guidance',
            'local JSON': 'offline regression'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate identity')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage differs')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing evidence')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSES[r['route']] or r['checked_utc'] != '2026-12-21':
            raise ValueError('purpose or date')


def check(select, stamp, original_record, correction, cutoff):
    with (ROOT / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, rows[::-1])
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'future magnetic guidance'), ('disposition', 'Ready'),
                         ('evidence', ''), ('checked_utc', 'unknown'), ('access', 'live'),
                         (None, ['extra'])]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'FDSN')[field] = value
        invalid.append(changed)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')

    def context(records, decision):
        eligible = [r for r in records if timedelta(0) <= stamp(decision) - stamp(r['valid']) <= timedelta(hours=2)]
        return select(eligible, decision)

    for site in ('St Johns', 'Whitbourne'):
        assert site and context([original_record, correction], cutoff) == original_record
        assert context([correction], cutoff) is None
        assert context([original_record, correction], correction['received']) == correction
        for change in ({'received': None}, {'station': 'OTT'}, {'unit': 'counts'},
                       {'valid': '2027-01-09T20:00:00Z'},
                       {'valid': '2027-01-10T02:00:00Z'}, {'kind': 'forecast'}):
            assert context([dict(original_record, **change)], cutoff) is None
        assert context([correction, original_record], cutoff) == original_record
    print('PASS availability route parity, negative tables, two-site context freshness and receipt replay')
