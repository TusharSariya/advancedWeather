"""Offline optical-condition qualification; no production source is eligible."""
from copy import deepcopy
import math
from zoneinfo import ZoneInfo
from ..schema import utc

SPECS = {
    'seeing': ('atmospheric blur', 'integrated atmosphere', 'arcsec', ('telescope',)),
    'transparency': ('synthetic transparency index', 'total column', 'index 0–1',
                     ('visual', 'camera', 'telescope')),
}


def qualify(record, cutoff, valid_at, method):
    """Qualify one fixture independently, using half-open validity intervals."""
    decision, target = utc(cutoff), utc(valid_at)
    result = dict(record=deepcopy(record), indicator=None, coverage='unknown',
                  reasons=[], localTime=target.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                  evidenceDate='2026-12-22', successProbability=None)
    reasons = result['reasons']
    field = record.get('field')
    if field not in SPECS:
        reasons.append('unsupported quantity; cloud fraction cannot establish seeing')
        return result
    quantity, level, units, methods = SPECS[field]
    result['explanation'] = ('Telescope detail depends on atmospheric blur; focus, tracking and optics remain separate.'
        if field == 'seeing' else 'Transparency describes clarity, not telescope image steadiness or success odds.')
    if record.get('synthetic') is not True or record.get('source') != 'synthetic-optics-v1':
        reasons.append('unsupported source: 2026-12-22 #30 verified no current numerical seeing benchmark; real optical feeds not enabled')
    for key, expected in [('quantity', quantity), ('level', level), ('units', units)]:
        if record.get(key) != expected:
            reasons.append('missing or wrong ' + key)
    if record.get('cadenceVerified') is not True:
        reasons.append('unverified feed cadence')
    if method not in methods or method not in record.get('methods', []):
        reasons.append('not applicable to observing method')
    value = record.get('value')
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (field == 'transparency' and value > 1):
        reasons.append('missing or invalid value')
    try:
        issue, receipt = utc(record.get('issueUtc')), utc(record.get('completeReceiptUtc'))
        start, end = utc(record.get('validFromUtc')), utc(record.get('validUntilUtc'))
        if receipt < issue or receipt > decision or issue > decision:
            reasons.append('unavailable at decision')
        if start >= end:
            reasons.append('invalid validity interval')
        elif target >= end:
            reasons.append('expired')
        elif target < start:
            reasons.append('not yet valid')
    except (ValueError, TypeError):
        reasons.append('missing or invalid UTC metadata')
    if not reasons:
        result.update(indicator=dict(value=value, units=units), coverage='synthetic-valid')
    elif 'expired' in reasons:
        result['coverage'] = 'expired'
    return result
