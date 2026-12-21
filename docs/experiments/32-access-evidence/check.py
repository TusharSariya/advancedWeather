"""Synthetic contract examples only; no network, locations or observed trips."""
from datetime import datetime, timedelta, timezone

T = datetime(2026, 12, 22, 23, 30, tzinfo=timezone.utc)
BASE = dict(simulated=True, origin=None, graph_link=True, available=T,
            expires=T + timedelta(hours=3), permission=True, closed=False,
            arrival=T, exit=T + timedelta(hours=2), gate=T + timedelta(hours=3),
            ferry_arrival=None, ferry_cutoff=None, camera_required=False,
            camera_capture=None)


def is_time(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def decide(r, decision=T):
    if not is_time(decision) or any(not is_time(r.get(k)) for k in ('arrival', 'exit')):
        return 'INVALID_VISIT'
    if r['exit'] <= r['arrival']:
        return 'INVALID_VISIT'
    if not is_time(r.get('available')) or r['available'] > decision:
        return 'UNKNOWN_ACCESS'
    if r['closed']:
        return 'ACCESS_CLOSED'
    if not is_time(r.get('expires')) or r['expires'] < r['exit']:
        return 'STALE_EVIDENCE'
    if not r['permission']:
        return 'UNKNOWN_ACCESS'
    if not is_time(r.get('gate')):
        return 'UNKNOWN_ACCESS'
    if r['exit'] > r['gate']:
        return 'GATE_RETURN_BLOCKED'
    if r.get('ferry_cutoff') is not None or r.get('ferry_arrival') is not None:
        if not all(is_time(r.get(k)) for k in ('ferry_cutoff', 'ferry_arrival')):
            return 'FERRY_TIME_UNKNOWN'
        if r['ferry_arrival'] > r['ferry_cutoff']:
            return 'FERRY_MISSED'
    if r['camera_required']:
        capture = r.get('camera_capture')
        if not is_time(capture) or capture > decision:
            return 'CAMERA_TIME_UNKNOWN'
        if decision - capture > timedelta(minutes=10):
            return 'CAMERA_STALE'
    return 'ACCESS_VERIFIED'


CASES = [
    ('open', {}, 'ACCESS_VERIFIED'),
    ('reversed visit', {'exit': T - timedelta(minutes=1)}, 'INVALID_VISIT'),
    ('empty visit', {'exit': T}, 'INVALID_VISIT'),
    ('missing availability', {'available': None}, 'UNKNOWN_ACCESS'),
    ('missing expiry', {'expires': None}, 'STALE_EVIDENCE'),
    ('missing ferry arrival', {'ferry_cutoff': T}, 'FERRY_TIME_UNKNOWN'),
    ('missing ferry cutoff', {'ferry_arrival': T}, 'FERRY_TIME_UNKNOWN'),
    ('fresh camera', {'camera_required': True, 'camera_capture': T - timedelta(minutes=10)}, 'ACCESS_VERIFIED'),
    ('stale camera', {'camera_required': True, 'camera_capture': T - timedelta(days=10)}, 'CAMERA_STALE'),
    ('future camera', {'camera_required': True, 'camera_capture': T + timedelta(seconds=1)}, 'CAMERA_TIME_UNKNOWN'),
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
