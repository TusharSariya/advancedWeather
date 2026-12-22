"""Offline route constraints; fictional timings never establish real permission."""
from datetime import datetime, timedelta

DECISION = datetime.fromisoformat('2026-12-23T01:00:00+00:00')


def compare(case='missing', deadline_minutes=240):
    if case not in ('missing', 'stale', 'malformed', 'gate', 'fixture'):
        raise ValueError('unknown case')
    if type(deadline_minutes) is not int or not 0 <= deadline_minutes <= 360:
        raise ValueError('invalid deadline')
    deadline = DECISION + timedelta(minutes=deadline_minutes)
    rows = []
    for name, delay, drive in [('Home', 0, 0), ('Leave now', 0, 60), ('Wait 30 minutes', 30, 60)]:
        # All durations are deliberately fictional, including home setup.
        ready = DECISION + timedelta(minutes=delay + drive + 20)
        exit_time = ready + timedelta(minutes=30 + 10)
        returned = exit_time + timedelta(minutes=drive)
        status, reason = 'eligible', 'Synthetic constraints satisfied'
        if returned > deadline:
            status, reason = 'ineligible', 'Return deadline exceeded'
        elif drive and case == 'gate' and exit_time > DECISION + timedelta(minutes=100):
            status, reason = 'ineligible', 'Gate closes before complete exit'
        elif case in ('missing', 'stale', 'malformed'):
            status, reason = 'unknown', {'missing': 'Permission / parking / road evidence missing', 'stale': 'Access evidence expired', 'malformed': 'Access evidence rejected'}[case]
        rows.append(dict(option=name, departure=(DECISION + timedelta(minutes=delay)).isoformat(), ready=ready.isoformat(), exit=exit_time.isoformat(), returned=returned.isoformat(), deadline=deadline.isoformat(), status=status, reason=reason))
    return dict(synthetic=True, case=case, rows=rows, source_release=None, complete_receipt=None,
                note='No real route, sailing, gate schedule or permission verified. Setup 20 min; observing 30 min; packing 10 min; fictional one-way drive 60 min.')
