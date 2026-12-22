"""Synthetic timing experiment; no network or optical prediction."""
import json
from datetime import datetime, timedelta
from pathlib import Path


def time(value):
    if value is None:
        return None
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, TypeError, AttributeError):
        return None
    return result if result.utcoffset() == timedelta(0) else None


def available(record, cutoff):
    observed, issued, received = (time(record.get(k)) for k in ('observed', 'issued', 'received'))
    return bool(observed and issued and received and observed <= issued <= received <= cutoff
                and record.get('quality') in ('good', 'provisional'))


def evaluate(record, cutoff, drive, setup, duration=60):
    if min(drive, setup, duration) < 0:
        raise ValueError('negative duration')
    ready = cutoff + timedelta(minutes=drive + setup)
    end = ready + timedelta(minutes=duration)
    target = time(record.get('target'))
    result = dict(ready=ready.isoformat(), decision_minutes=None, ready_minutes=None,
                  overlap_minutes=None, status='unknown')
    if target:
        result.update(decision_minutes=(target-cutoff).total_seconds()/60,
                      ready_minutes=(target-ready).total_seconds()/60)
    if not available(record, cutoff) or not target or record.get('mode') not in ('solar_wind', 'kp'):
        return result
    if record['mode'] == 'kp' and target != time(record['observed']):
        return result  # contradictory positive-lead fallback
    finish = time(record.get('valid_end'))
    if record.get('valid_end') is not None and finish is None:
        return result
    if finish:
        if finish <= target:
            return result
        result['overlap_minutes'] = max(0, (min(end, finish)-max(ready, target)).total_seconds()/60)
        result['status'] = 'expired' if finish <= ready else 'future-only' if target >= end else 'usable'
    else:
        result['status'] = 'expired' if target < ready else 'future-only' if target >= end else 'usable'
    return result


if __name__ == '__main__':
    records = json.loads(Path(__file__).with_name('examples.json').read_text())
    cutoff = time('2027-01-10T21:00:00Z')
    oval = records['oval']
    short = evaluate(oval, cutoff, 20, 10)
    long = evaluate(oval, cutoff, 120, 10)
    assert (short['decision_minutes'], short['ready_minutes'], short['status']) == (60, 30, 'usable')
    assert (long['ready_minutes'], long['status']) == (-70, 'expired')
    assert short['overlap_minutes'] is None
    assert evaluate(records['kp'], cutoff, 20, 10)['status'] == 'expired'
    assert evaluate(dict(oval, target=None), cutoff, 20, 10)['status'] == 'unknown'
    assert evaluate(dict(oval, mode='unknown'), cutoff, 20, 10)['status'] == 'unknown'
    assert evaluate(dict(oval, received=None), cutoff, 20, 10)['status'] == 'unknown'
    assert evaluate(dict(oval, quality='bad'), cutoff, 20, 10)['status'] == 'unknown'
    assert evaluate(oval, cutoff, 0, 0, 30)['status'] == 'future-only'
    assert evaluate(dict(oval, valid_end='2027-01-10T22:30:00Z'), cutoff, 20, 10)['overlap_minutes'] == 30
    assert not available(records['stj_delayed'], cutoff)
    assert available(records['solar_wind'], cutoff)
    later = time('2027-01-10T21:30:00Z')
    assert available(records['stj_delayed'], later)
    assert not available(records['update'], cutoff)
    assert evaluate(records['update'], later, 0, 0)['ready_minutes'] == 60
    assert evaluate(oval, cutoff, 120, 10) == long
    assert evaluate(dict(oval, received='2027-01-10T23:00:00Z'), later, 0, 0)['status'] == 'unknown'
    # Missing required fields and unexpected values must fail closed.
    for field in ('mode', 'quality', 'observed', 'issued', 'received', 'target'):
        missing = {k: v for k, v in oval.items() if k != field}
        assert evaluate(missing, cutoff, 20, 10)['status'] == 'unknown', field
        assert evaluate(dict(oval, **{field: 'unrecognized'}), cutoff, 20, 10)['status'] == 'unknown', field
    for field in ('observed', 'issued', 'received', 'target', 'valid_end'):
        for malformed in ('bad-date', '2027-01-10T21:00:00', '2027-01-10T21:00:00+01:00', 123):
            assert evaluate(dict(oval, **{field: malformed}), cutoff, 20, 10)['status'] == 'unknown', (field, malformed)
    assert evaluate(dict(oval, mode='observation'), cutoff, 20, 10)['status'] == 'unknown'
    print(json.dumps({'short': short, 'long': long, 'checks': 'all assertions passed'}, indent=2))
