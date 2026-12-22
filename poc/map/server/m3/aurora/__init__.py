"""Offline synthetic aurora timing eligibility, not optical visibility."""
from ..schema import utc, display_date


def evaluate(record, decision_utc, option):
    """Evaluate one immutable decision and explicit setup-complete option.

    Intervals are half-open; absent end means a point, never cadence-derived.
    Caller supplies readiness after travel/access/setup constraints are resolved.
    """
    decision = utc(decision_utc)
    ready = utc(option['setupCompleteUtc'])
    if ready < decision:
        raise ValueError('readiness precedes decision')
    result = dict(optionId=option['id'], sourceId=record.get('id'),
                  decisionUtc=decision_utc, setupCompleteUtc=option['setupCompleteUtc'],
                  localDate=display_date(option['setupCompleteUtc']),
                  issueUtc=record.get('issued'), fullReceiptUtc=record.get('received'),
                  targetStartUtc=record.get('target'), targetEndUtc=record.get('valid_end'),
                  remainingLeadMinutes=None, arrivalSupport=False,
                  kind='unknown', localVisibility='unknown', recheckReason='invalid metadata')
    try:
        observed, issue, receipt = (utc(record.get(k)) for k in ('observed', 'issued', 'received'))
        target = utc(record['target']) if record.get('target') is not None else None
        end = utc(record['valid_end']) if record.get('valid_end') is not None else None
    except (ValueError, KeyError):
        return result
    if not observed <= issue <= receipt or record.get('quality') not in ('good', 'provisional'):
        return result
    if receipt > decision:
        result['recheckReason'] = 'received after decision; requires a new decision'
        return result
    mode = record.get('mode')
    if mode == 'observation':
        result.update(kind='contemporaneous', recheckReason='observation has no forecast arrival coverage')
        return result
    if mode not in ('solar_wind', 'kp') or target is None:
        result['recheckReason'] = 'missing target or unsupported forecast mode'
        return result
    if target < observed or (end is not None and end <= target):
        return result
    result['remainingLeadMinutes'] = (target - ready).total_seconds() / 60
    if mode == 'kp':
        if target != observed or end is not None:
            return result
        result.update(kind='contemporaneous', recheckReason='zero-lead activity cannot support future arrival')
        return result
    result['kind'] = 'forecast'
    supported = target <= ready < end if end else ready == target
    result['arrivalSupport'] = supported
    result['recheckReason'] = ('recheck activity and local optical conditions before observing' if supported
        else 'coverage expired before setup completion' if ready >= (end or target)
        else 'setup precedes supported target; recheck at target')
    return result
