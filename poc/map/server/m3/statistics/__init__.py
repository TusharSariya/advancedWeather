"""Offline synthetic summary adapter. Never constructs member records."""
from copy import deepcopy
import math
from poc.map.server.m3.schema import utc, display_date

SITES = {'st-johns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}
LEVEL = {'type': 'surface', 'value': 0, 'units': 'm'}


def normalize(rows, expected_run, cutoff):
    """Normalize decoded local rows; reject unavailable or incompatible input.

    Coordinates are explicit town anchors, not verified provider grid centers.
    Output is a separate summary envelope, incompatible with member schema v1.
    """
    run, decision = utc(expected_run), utc(cutoff)
    if not isinstance(rows, list) or not rows:
        raise ValueError('nonempty local row list required')
    output, keys = [], set()
    for row in rows:
        if not isinstance(row, dict) or 'releaseUtc' not in row or 'missingReason' not in row:
            raise ValueError('explicit metadata required')
        if 'member' in row or 'memberId' in row or row.get('kind') != 'summary':
            raise ValueError('summary identity required; members forbidden')
        if row.get('source') != 'weathernext-synthetic' or row.get('runUtc') != expected_run:
            raise ValueError('source or run mismatch')
        if row.get('field') != 'cloud_total' or row.get('statistic') not in ('mean', 'standard_deviation'):
            raise ValueError('unsupported field or statistic')
        if row.get('level') != LEVEL or row.get('units') != 'fraction':
            raise ValueError('wrong level or ambiguous units')
        if row.get('resolutionDegrees') != 0.1:
            raise ValueError('unsupported resolution')
        issue = utc(row.get('issueUtc'))
        release = utc(row['releaseUtc']) if row.get('releaseUtc') is not None else None
        receipt = utc(row.get('fullReceiptUtc'))
        if not run <= issue <= receipt <= decision or (release and not issue <= release <= receipt):
            raise ValueError('unavailable or inconsistent times')
        valid = utc(row.get('validUtc'))
        lead = row.get('leadHours')
        if type(lead) not in (float, int) or not math.isfinite(lead) or lead < 0 or (valid-run).total_seconds() != lead*3600:
            raise ValueError('lead mismatch')
        order = row.get('coordinateOrder')
        if order not in ('lat_lon', 'lon_lat'):
            raise ValueError('explicit coordinate order required')
        coords = tuple(row.get('coordinates', []))
        if order == 'lon_lat':
            coords = coords[::-1]
        if row.get('site') not in SITES or coords != SITES[row['site']]:
            raise ValueError('wrong town anchor')
        value = row.get('value')
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1):
            raise ValueError('invalid fraction statistic')
        if value is None and not row.get('missingReason'):
            raise ValueError('missing value needs reason')
        if value is not None and row.get('missingReason') is not None:
            raise ValueError('populated value has missing reason')
        key = (row['site'], row['validUtc'], row['statistic'])
        if key in keys:
            raise ValueError('duplicate summary')
        keys.add(key)
        result = {k: deepcopy(row[k]) for k in ('source', 'runUtc', 'issueUtc', 'releaseUtc', 'fullReceiptUtc', 'validUtc', 'leadHours', 'level', 'field', 'statistic', 'resolutionDegrees', 'site', 'missingReason')}
        result.update(coordinates=list(coords), coordinateOrder='lat_lon', units='%', value=None if value is None else value*100, localDate=display_date(row['validUtc']))
        output.append(result)
    return {'coverage': 'summary-only', 'fullMemberCapability': False,
            'records': sorted(output, key=lambda r: (r['site'], r['validUtc'], r['statistic']))}
