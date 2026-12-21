"""Synthetic contract examples only; no network, locations or observed trips."""
from datetime import datetime, timedelta, timezone

T = datetime(2026, 12, 22, 23, 30, tzinfo=timezone.utc)
BASE = dict(simulated=True, origin=None, graph_link=True, available=T,
            expires=T + timedelta(hours=3), permission=True, closed=False,
            arrival=T, exit=T + timedelta(hours=2), gate=T + timedelta(hours=3),
            ferry_arrival=None, ferry_cutoff=None, camera_required=False,
            camera_capture=None)


def decide(r, decision=T):
    if r['available'] > decision:
        return 'UNKNOWN_ACCESS'
    if r['closed']:
        return 'ACCESS_CLOSED'
    if r['expires'] < r['exit']:
        return 'STALE_EVIDENCE'
    if not r['permission']:
        return 'UNKNOWN_ACCESS'
    if r['exit'] > r['gate']:
        return 'GATE_RETURN_BLOCKED'
    if r['ferry_cutoff'] is not None and r['ferry_arrival'] > r['ferry_cutoff']:
        return 'FERRY_MISSED'
    if r['camera_required'] and r['camera_capture'] is None:
        return 'CAMERA_TIME_UNKNOWN'
    return 'ACCESS_VERIFIED'


CASES = [
    ('open', {}, 'ACCESS_VERIFIED'),
    ('closed despite graph', {'closed': True}, 'ACCESS_CLOSED'),
    ('unknown permission', {'permission': None}, 'UNKNOWN_ACCESS'),
    ('exit after gate', {'gate': T + timedelta(hours=1)}, 'GATE_RETURN_BLOCKED'),
    ('shortened visit', {'gate': T + timedelta(hours=1), 'exit': T + timedelta(minutes=45)}, 'ACCESS_VERIFIED'),
    ('missed ferry', {'ferry_arrival': T + timedelta(hours=2), 'ferry_cutoff': T + timedelta(hours=1)}, 'FERRY_MISSED'),
    ('untimestamped camera', {'camera_required': True}, 'CAMERA_TIME_UNKNOWN'),
    ('stale evidence', {'expires': T - timedelta(minutes=1)}, 'STALE_EVIDENCE'),
    ('late information', {'available': T + timedelta(seconds=1)}, 'UNKNOWN_ACCESS'),
]
for name, changes, expected in CASES:
    actual = decide(BASE | changes)
    assert actual == expected, (name, expected, actual)
    print(f'SIMULATED {name}: {actual} (expected {expected})')
print(f'PASS: {len(CASES)} synthetic checks; zero field observations')
