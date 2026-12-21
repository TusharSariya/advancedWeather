"""Synthetic evidence classification; not an access decision for real visitors."""
from datetime import datetime, timezone

VISIT = datetime(2026, 12, 22, 23, 30, tzinfo=timezone.utc)
REQUIRED = {'after_dark', 'current_surface', 'return_access'}
POLICY = {'year_round_grounds', 'shared_access', 'conditional_plowing'}


def missing_checks(records):
    verified = set()
    for r in records:
        if r['kind'] in POLICY or r['expires'] < VISIT:
            continue
        if r['kind'] == 'visit_confirmation':
            verified.update(r['confirms'])
    return REQUIRED - verified


def record(kind, confirms=(), expired=False):
    return dict(kind=kind, confirms=set(confirms),
                expires=datetime(2026, 12, 12 if expired else 24, tzinfo=timezone.utc))


cases = [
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
