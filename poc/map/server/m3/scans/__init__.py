"""Synthetic scan-index experiment; no native GOES validation."""
from datetime import datetime, timezone
from math import isfinite
from zoneinfo import ZoneInfo


def utc(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('timezone required')
    return result.astimezone(timezone.utc)


def select(records, cutoff, channel, site, max_age_seconds):
    """Latest complete scan, then latest received revision; no quality fallback.

    quality_mask maps illustrative sites to 0 (good) or other values (bad).
    footprint is synthetic [west, south, east, north]. Real inputs abstain.
    """
    if not isfinite(max_age_seconds) or max_age_seconds < 0:
        raise ValueError('finite nonnegative age limit required')
    cutoff = utc(cutoff)
    candidates, gaps = [], []
    for row in records:
        if row['channel'] != channel:
            continue
        reason = None
        if row.get('evidence') != 'synthetic':
            reason = 'real_navigation_unverified'
        elif not row.get('received_at'):
            reason = 'missing_receipt'
        else:
            start, end, receipt = map(utc, (row['start'], row['end'], row['received_at']))
            if end <= start:
                reason = 'empty_interval'
            elif receipt < end:
                reason = 'receipt_before_scan_end'
            elif receipt > cutoff or end > cutoff:
                reason = 'not_yet_available'
            else:
                candidates.append((end, receipt, row['revision'], row))
        if reason:
            gaps.append({'id': row['id'], 'revision': row['revision'], 'reason': reason})
    base = {'evidence': 'synthetic', 'cutoff_utc': cutoff.isoformat(),
            'cutoff_local': cutoff.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
            'max_age_seconds': max_age_seconds, 'excluded': gaps}
    if not candidates:
        return dict(base, status='gap', reason=gaps[0]['reason'] if len(gaps) == 1 else 'no_eligible_scan')
    # Input order must not choose between conflicting versions.
    candidates.sort(key=lambda item: item[:3], reverse=True)
    end, receipt, revision, row = candidates[0]
    if len(candidates) > 1 and candidates[1][:3] == candidates[0][:3]:
        return dict(base, status='gap', reason='ambiguous_revision')
    age = (cutoff-end).total_seconds()
    west, south, east, north = row['footprint']
    lat, lon = site
    reason = ('excessive_age' if age > max_age_seconds else
              'outside_footprint' if not (south <= lat <= north and west <= lon <= east) else
              'bad_pixel' if row['quality_mask'].get(f'{lat},{lon}') != 0 else None)
    return dict(base, status='gap' if reason else 'available', reason=reason,
                scan=row, age_seconds=age)
