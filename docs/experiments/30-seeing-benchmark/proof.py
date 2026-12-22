"""Offline policy examples, not a GRIB decoder or measured forecast skill."""
from datetime import datetime, timedelta
from copy import deepcopy

def dt(s):
    result = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('timezone required')
    return result

DECISION = dt('2026-12-22T20:00:00Z')
SESSION = [dt('2026-12-22T22:00:00Z'), dt('2026-12-22T23:00:00Z')]

def evaluate(run):
    if not run.get('issue'):
        return 'missing_issue', None
    try:
        issue = dt(run['issue'])
    except (ValueError, TypeError, AttributeError):
        return 'malformed_issue', None
    age = (DECISION - issue).total_seconds() / 3600
    if age < 0:
        return 'future_issue', age
    if age > 9:
        return 'stale_issue', age
    if not run.get('receipt'):
        return 'missing_receipt', age
    try:
        receipt = dt(run['receipt'])
        valid = [dt(v) for v in run['valid']]
    except (ValueError, TypeError, AttributeError, KeyError):
        return 'malformed_time', age
    if receipt < issue:
        return 'receipt_before_issue', age
    if receipt > DECISION:
        return 'unavailable_at_decision', age
    if not run['complete']:
        return 'incomplete_run', age
    if not all(t in valid for t in SESSION):
        return 'session_not_covered', age
    return 'eligible', age

base = dict(issue='2026-12-22T18:00:00Z', receipt='2026-12-22T19:00:00Z',
            complete=True, valid=['2026-12-22T22:00:00Z', '2026-12-22T23:00:00Z'], http=200)
cases = [
    ('old_success', {'issue': '2025-11-04T00:00:00Z'}, ('stale_issue', 9932)),
    ('wrong_session', {'valid': ['2026-12-23T22:00:00Z']}, ('session_not_covered', 2)),
    ('missing_time', {'issue': None}, ('missing_issue', None)),
    ('partial', {'complete': False}, ('incomplete_run', 2)),
    ('fresh', {}, ('eligible', 2)),
    ('early_receipt', {'receipt': '2026-12-22T17:00:00Z'}, ('receipt_before_issue', 2)),
    ('bad_issue', {'issue': 'broken'}, ('malformed_issue', None)),
    ('naive_issue', {'issue': '2026-12-22T18:00:00'}, ('malformed_issue', None)),
    ('bad_receipt', {'receipt': 'broken'}, ('malformed_time', 2)),
    ('bad_valid', {'valid': ['broken']}, ('malformed_time', 2)),
    ('late', {'receipt': '2026-12-22T20:00:01Z'}, ('unavailable_at_decision', 2)),
    ('unknown_receipt', {'receipt': None}, ('missing_receipt', 2)),
    ('boundary', {'issue': '2026-12-22T11:00:00Z'}, ('eligible', 9)),
    ('expired', {'issue': '2026-12-22T10:00:00Z'}, ('stale_issue', 10)),
]
if __name__ == '__main__':
    for name, patch, expected in cases:
        run = deepcopy(base)
        run.update(patch)
        result = evaluate(run)
        assert result == expected, (name, result, expected)
        print(f'{name}: {result[0]}; age_hours={result[1]}')
    print('PASS: 14 synthetic freshness cases')
