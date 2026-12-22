"""Offline route constraints; fictional timings never establish real permission."""
from datetime import datetime, timedelta

DECISION = datetime.fromisoformat('2026-12-23T01:00:00+00:00')


def compare(case='missing', deadline_minutes=240, decision=None):
    if case not in ('missing', 'stale', 'malformed', 'gate', 'fixture'):
        raise ValueError('unknown case')
    if type(deadline_minutes) is not int or not 0 <= deadline_minutes <= 360:
        raise ValueError('invalid deadline')
    decision = DECISION if decision is None else datetime.fromisoformat(decision.replace('Z', '+00:00'))
    if decision.tzinfo is None:
        raise ValueError('UTC offset required')
    deadline = decision + timedelta(minutes=deadline_minutes)
    rows = []
    for name, delay, drive in [('Home', 0, 0), ('Leave now', 0, 60), ('Wait 30 minutes', 30, 60)]:
        # All durations are deliberately fictional, including home setup.
        ready = decision + timedelta(minutes=delay + drive + 20)
        exit_time = ready + timedelta(minutes=30 + 10)
        returned = exit_time + timedelta(minutes=drive)
        status, reason = 'eligible', 'Synthetic constraints satisfied'
        if returned > deadline:
            status, reason = 'ineligible', 'Return deadline exceeded'
        elif drive and case == 'gate' and exit_time > decision + timedelta(minutes=100):
            status, reason = 'ineligible', 'Gate closes before complete exit'
        elif case in ('missing', 'stale', 'malformed'):
            status, reason = 'unknown', {'missing': 'Permission / parking / road evidence missing', 'stale': 'Access evidence expired', 'malformed': 'Access evidence rejected'}[case]
        rows.append(dict(option=name, departure=(decision + timedelta(minutes=delay)).isoformat(), ready=ready.isoformat(), exit=exit_time.isoformat(), returned=returned.isoformat(), deadline=deadline.isoformat(), status=status, reason=reason))
    from zoneinfo import ZoneInfo
    local = decision.astimezone(ZoneInfo('America/St_Johns'))
    season = datetime(2027, 6, 1).date() <= local.date() <= datetime(2027, 10, 8).date()
    reference = dict(source='Parks Canada', checked='2026-12-21', modified='2026-11-19',
        url='https://parks.canada.ca/lhn-nhs/nl/spear/visit/heures-hours',
        localDate=local.date().isoformat(), withinListedSeason=season,
        statement='Grounds open year-round. Listed building hours June 1 to October 8, 2027, 10:00 to 18:00.',
        limitation='Retained public reference only. Exact receipt and historical availability unknown. Building hours do not establish night gate, parking, winter surface or exit permission.',
        access='unknown')
    return dict(reference=reference, decision=decision.isoformat(), synthetic=True, case=case, rows=rows, source_release=None, complete_receipt=None,
                note='No real route, sailing, gate schedule or permission verified. Setup 20 min; observing 30 min; packing 10 min; fictional one-way drive 60 min.')
