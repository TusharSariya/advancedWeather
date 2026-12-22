"""Synthetic directional lighting evidence; no sky-magnitude conversion."""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo


def instant(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('timezone required')
    return result


def sector_contains(heading, start, end):
    """Clockwise true bearings, half-open sector, including the north seam."""
    if not all(isfinite(x) for x in (heading, start, end)):
        raise ValueError('finite bearings required')
    return (heading - start) % 360 < (end - start) % 360


def available(record, decision, target):
    return bool(record and record.get('received_utc') and
                instant(record['received_utc']) <= decision and
                (not record.get('issued_utc') or instant(record['issued_utc']) <= decision) and
                instant(record['valid_start_utc']) <= target < instant(record['valid_end_utc']))


def evaluate(site, heading, altitude, decision_utc, target_utc):
    """Keep regional proxy, direct lamp exposure and target masking independent."""
    if not isfinite(heading) or not isfinite(altitude) or not -90 <= altitude <= 90:
        raise ValueError('invalid target direction')
    decision, target = instant(decision_utc), instant(target_utc)
    regional, lamp, horizon = (site.get(k) for k in ('regional', 'lamp', 'horizon'))
    radiance = None
    if available(regional, decision, target) and regional.get('quality') == 'valid':
        radiance = regional.get('value')
    glare = None
    if available(lamp, decision, target):
        glare = sector_contains(heading, *lamp['sector_deg'])
    masked = None
    if available(horizon, decision, target) and sector_contains(heading, *horizon['sector_deg']):
        masked = altitude <= horizon['elevation_deg']
    return dict(site=site['name'], synthetic=True, heading_deg=heading,
                target_altitude_deg=altitude, target_utc=target_utc,
                target_local=target.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                regional_value=radiance, regional_unit='arbitrary radiance-like units',
                lamp_sector_exposure=glare, lamp_unit='boolean sector membership',
                target_masked=masked, horizon_unit='degrees',
                evidence={k: site.get(k) for k in ('regional', 'lamp', 'horizon')},
                real_radiance_coverage='unavailable', actual_glare='unknown',
                directional_sky_brightness='unknown', safe_parking='unknown')
