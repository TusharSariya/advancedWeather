"""Offline station METAR subset. No imports or code paths perform acquisition."""
from datetime import datetime, timezone, timedelta
from fractions import Fraction
import math
import re

ANCHORS = {'st-johns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}


def utc(value):
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('UTC Z timestamp required')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def distance(lat, lon, anchor):
    a, b = ANCHORS[anchor]
    p, q = map(math.radians, (lat, a))
    h = math.sin((q-p)/2)**2 + math.cos(p)*math.cos(q)*math.sin(math.radians(b-lon)/2)**2
    return round(6371 * 2 * math.asin(min(1, math.sqrt(h))), 2)


def parse_station(payload, *, station, latitude, longitude, receipt, cutoff, synthetic=False):
    """TGFTP date line supplies month/year; raw DDHHMMZ must agree exactly.

    Visibility subset: statute mile tokens only. Unsupported groups stay unknown.
    AUTO/COR are native report markers, not claims of passed instrument QC.
    """
    if not re.fullmatch('[A-Z]{4}', station) or type(synthetic) is not bool:
        raise ValueError('station or evidence kind invalid')
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (latitude, longitude)) or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError('invalid coordinates')
    if not isinstance(payload, bytes) or len(payload) > 65536:
        raise ValueError('bounded bytes required')
    lines = payload.decode('ascii').strip().splitlines()
    if len(lines) != 2:
        raise ValueError('expected date line and single report')
    valid = datetime.strptime(lines[0], '%Y/%m/%d %H:%M').replace(tzinfo=timezone.utc)
    raw = lines[1]
    match = re.match(r'^(?:(?:METAR|SPECI) )?'+station+r' (\d{6})Z(?: |$)', raw)
    if not match or match[1] != valid.strftime('%d%H%M'):
        raise ValueError('station/date mismatch')
    received, departure = utc(receipt), utc(cutoff)
    if received < valid:
        raise ValueError('receipt before observation')
    visibility = None
    vm = re.search(r'(?:^| )([MP]?)(\d+ \d+/\d+|\d+/\d+|\d+)SM(?: |$)', raw.split(' RMK ', 1)[0])
    if vm:
        try:
            value = sum(float(Fraction(part)) for part in vm[2].split())
        except (ValueError, ZeroDivisionError):
            raise ValueError('invalid visibility') from None
        visibility = {'value': value, 'units': 'statute_mile', 'qualifier': {'M':'less_than','P':'greater_than','':'exact'}[vm[1]]}
    age = (departure-valid).total_seconds()
    status = 'synthetic' if synthetic else 'late' if received > departure else 'future' if age < 0 else 'stale' if age > 7200 else 'available'
    return {'station':station, 'latitude':latitude,'longitude':longitude,'raw':raw,
            'validUtc':valid.isoformat().replace('+00:00','Z'),'fullReceiptUtc':receipt,
            'releaseUtc':None,'initializationUtc':None,'sensorHeightM':None,
            'visibility':visibility,'nativeFlags':[x for x in ('AUTO','COR') if x in raw.split()],
            'qc':'not independently verified','ageSeconds':age,'status':status,
            'synthetic':synthetic,'role':'station proxy, not site outcome',
            'distanceKm':{key:distance(latitude,longitude,key) for key in ANCHORS}}


def climate_archive(payload, receipt, cutoff, offset=0):
    """ECCC native hourly CSV. Newfoundland LST is fixed UTC-03:30."""
    import csv
    import io
    rows = list(csv.DictReader(io.StringIO(payload.decode('latin1'))))
    if not rows or len(rows) > 9000:
        raise ValueError('invalid annual station archive')
    parsed = []
    for row in rows:
        if row['Climate ID'] != '8403505':
            raise ValueError('unexpected station')
        valid = datetime.strptime(row['Date/Time (LST)'], '%Y-%m-%d %H:%M').replace(tzinfo=timezone(-timedelta(hours=3,minutes=30))).astimezone(timezone.utc)
        parsed.append((valid,row))
    if type(offset) is not int or offset < 0 or offset >= len(parsed):
        raise ValueError('invalid history offset')
    parsed.sort(key=lambda pair:pair[0], reverse=True)
    valid, row = parsed[offset]
    departure = utc(cutoff)
    received = datetime.fromisoformat(receipt)
    if received.tzinfo is None: raise ValueError('receipt timezone required')
    def value(field):
        raw = row[field]
        if raw == '': return None
        result = float(raw)
        if not math.isfinite(result): raise ValueError('nonfinite native value')
        return result
    lat,lon = value('Latitude (y)'),value('Longitude (x)')
    history = []
    for stamp, item in parsed[offset:offset+24]:
        values = {}
        for field, key in [('Temp (°C)', 'temperatureC'), ('Visibility (km)', 'visibilityKm')]:
            raw = item[field]
            values[key] = None if raw == '' else float(raw)
            if values[key] is not None and not math.isfinite(values[key]):
                raise ValueError('nonfinite history')
        history.append(dict(validUtc=stamp.isoformat().replace('+00:00','Z'), **values,
                            nativeFlags={'temperature':item['Temp Flag'],'visibility':item['Visibility Flag'],'record':item['Flag']}))
    return {'offset':offset,'history':history,'station':'8403505 / CYYT','latitude':lat,'longitude':lon,
            'validUtc':valid.isoformat().replace('+00:00','Z'),'nativeTimeLST':row['Date/Time (LST)'],
            'fullReceiptUtc':receipt,'releaseUtc':None,'sensorHeightM':None,
            'visibilityKm':value('Visibility (km)'),'temperatureC':value('Temp (°C)'),
            'nativeFlags':{'visibility':row['Visibility Flag'],'temperature':row['Temp Flag'],'record':row['Flag']},
            'ageSeconds':(departure-valid).total_seconds(),
            'status':'late' if received>departure else 'stale' if departure-valid>timedelta(hours=2) else 'reference-only',
            'role':'validation-only archive; never departure input','synthetic':False,
            'distanceKm':{k:distance(lat,lon,k) for k in ANCHORS},'rowCount':len(rows)}
