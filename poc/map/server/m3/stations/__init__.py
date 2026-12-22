"""Offline station evidence; deliberately never produces observer trip labels."""
from copy import deepcopy
from math import asin, cos, radians, sin, sqrt, isfinite
from ..schema import utc, display_date


def normalize(row, anchor):
    """Normalize one explicitly expected station-time, including absent reports.

    Coordinates and anchors are (latitude, longitude) in WGS84 degrees.
    Visibility supports km and m only; censoring must be explicitly supplied.
    """
    r = deepcopy(row)
    if not isinstance(r['stationId'], str) or not r['stationId'].strip():
        raise ValueError('station identity required')
    observed = utc(r['observationUtc'])
    for key in ('issueUtc', 'releaseUtc', 'fullReceiptUtc'):
        if r[key] is not None:
            utc(r[key])
    receipt = r['fullReceiptUtc']
    known = [utc(r[k]) for k in ('issueUtc', 'releaseUtc') if r[k] is not None]
    if receipt is not None and any(t > utc(receipt) for t in [observed] + known):
        raise ValueError('receipt precedes observation or publication')
    if r['issueUtc'] and r['releaseUtc'] and utc(r['issueUtc']) > utc(r['releaseUtc']):
        raise ValueError('release precedes issue')
    def coord(pair):
        if len(pair) != 2 or any(type(x) not in (float, int) or not isfinite(x) for x in pair):
            raise ValueError('invalid coordinates')
        if not -90 <= pair[0] <= 90 or not -180 <= pair[1] <= 180:
            raise ValueError('invalid coordinates')
        return map(radians, pair)
    lat, lon = coord(r['stationCoordinates'])
    alat, alon = coord(anchor)
    a = sin((alat-lat)/2)**2 + cos(lat)*cos(alat)*sin((alon-lon)/2)**2
    r['stationDistanceKm'] = 6371.0088 * 2 * asin(sqrt(min(1, max(0, a))))
    r['anchorCoordinates'] = list(anchor)
    r['localDate'] = display_date(r['observationUtc'])
    if type(r['reportPresent']) is not bool:
        raise ValueError('report presence must be explicit')
    fields = {}
    for name, field in r['fields'].items():
        f = deepcopy(field)
        value = f['value']
        if f['censoring'] not in ('none', 'lower_bound'):
            raise ValueError('unknown censoring')
        if not r['reportPresent'] and value is not None:
            raise ValueError('absent report contains a value')
        if value is None:
            state = 'missing_field' if r['reportPresent'] else 'no_report'
        elif type(value) not in (int, float) or not isfinite(value) or (name == 'visibility' and value < 0):
            raise ValueError('invalid field value')
        elif f['qualityFlag'] not in (None, '') or r['recordFlag'] not in (None, ''):
            state = 'quarantined'
        else:
            state = 'capped' if f['censoring'] == 'lower_bound' else 'valid'
        if name == 'visibility':
            if f['units'] not in ('m', 'km'):
                raise ValueError('unsupported visibility units')
            f['sourceUnits'] = f['units']
            if value is not None and f['units'] == 'm':
                f['value'] = value / 1000
            f['units'] = 'km'
        f['state'] = state
        fields[name] = f
    r['fields'] = fields
    r['evidenceRole'] = 'station_proxy'
    return r


def partition(rows, cutoff):
    """Return independent departure and later/unknown evidence collections.

    Null receipt excludes archive evidence even when its valid time is old.
    No staleness or spatial representativeness qualification is implied.
    """
    instant = utc(cutoff)
    departure, outcomes = [], []
    for row in rows:
        r = deepcopy(row)
        receipt = r['fullReceiptUtc']
        eligible = (r['reportPresent'] and receipt is not None
                    and utc(receipt) <= instant and utc(r['observationUtc']) <= instant)
        (departure if eligible else outcomes).append(r)
    return {'departureInputs': departure, 'laterOrUnknownStationEvidence': outcomes}
