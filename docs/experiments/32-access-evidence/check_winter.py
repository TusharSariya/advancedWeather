"""Synthetic evidence classification; not an access decision for real visitors."""
from datetime import datetime, timedelta, timezone

VISIT = datetime(2026, 12, 22, 23, 30, tzinfo=timezone.utc)
VISIT_END = VISIT + timedelta(hours=2)
REQUIRED = {'after_dark', 'current_surface', 'return_access'}
POLICY = {'year_round_grounds', 'shared_access', 'conditional_plowing'}


def is_time(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def missing_checks(records, decision=VISIT, start=VISIT, end=VISIT_END):
    if not all(is_time(t) for t in (decision, start, end)) or end <= start:
        raise ValueError('Occupied interval must have aware times and positive duration')
    verified = set()
    for r in records:
        if r['kind'] in POLICY:
            continue
        if not all(is_time(r.get(k)) for k in ('available', 'effective_from', 'expires')):
            continue
        if r['available'] > decision or r['effective_from'] > start or r['expires'] < end:
            continue
        if r['kind'] == 'visit_confirmation':
            verified.update(r['confirms'])
    return REQUIRED - verified


def record(kind, confirms=(), expired=False):
    return dict(kind=kind, confirms=set(confirms), available=VISIT, effective_from=VISIT,
                expires=datetime(2026, 12, 12 if expired else 24, tzinfo=timezone.utc))


cases = [
    ('expiry during visit', [record('visit_confirmation', REQUIRED) | {'expires': VISIT + timedelta(minutes=30)}], REQUIRED),
    ('expiry exactly at exit', [record('visit_confirmation', REQUIRED) | {'expires': VISIT_END}], set()),
    ('late receipt', [record('visit_confirmation', REQUIRED) | {'available': VISIT + timedelta(seconds=1)}], REQUIRED),
    ('missing receipt', [record('visit_confirmation', REQUIRED) | {'available': None}], REQUIRED),
    ('late effective start', [record('visit_confirmation', REQUIRED) | {'effective_from': VISIT + timedelta(seconds=1)}], REQUIRED),
    ('Cape Spear grounds', [record('year_round_grounds', REQUIRED)], REQUIRED),
    ('Cape Spear expired construction', [record('visit_confirmation', REQUIRED, True)], REQUIRED),
    ('Sandy Pond shared access', [record('shared_access', REQUIRED)], REQUIRED),
    ('Sandy Pond conditional plowing', [record('conditional_plowing', REQUIRED)], REQUIRED),
    ('Sandy Pond combined policies', [record('shared_access', REQUIRED), record('conditional_plowing', REQUIRED)], REQUIRED),
    ('surface alone insufficient', [record('visit_confirmation', {'current_surface'})], {'after_dark', 'return_access'}),
    ('complete synthetic confirmation', [record('visit_confirmation', REQUIRED)], set()),
]
for name, records, expected in cases:
    actual = missing_checks(records)
    assert actual == expected, (name, actual, expected)
    print(f'SIMULATED {name}: missing={sorted(actual)}')
print(f'PASS: {len(cases)} winter evidence checks; zero field observations')

try:
    missing_checks([], end=VISIT)
except ValueError:
    pass
else:
    raise AssertionError('Empty occupied interval accepted')
