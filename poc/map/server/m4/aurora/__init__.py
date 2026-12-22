"""Local evidence only. OVATION intensity is not observing success probability."""
import json
import time
import sqlite3
from contextlib import contextmanager
from m4.cache import Cache
from datetime import datetime

class Reader(Cache):
    def __init__(self, path):
        self.path = path.resolve()

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        try:
            db.execute('PRAGMA query_only=ON')
            yield db
        finally:
            db.close()

SOURCE = 'swpc-ovation'
ROWS = [(23,'OVATION','short-range model'),(24,'Solar wind','upstream measurements'),(25,'SWPC bulletins','forecast context'),(26,'STJ','magnetic observations'),(27,'OMNI','retrospective research'),(28,'Calibrated cameras','camera measurements'),(29,'Aurorasaurus','community reports'),(46,'DONKI','event context'),(47,'Historical reports','retrospective research')]

def stamp(value):
    date = datetime.fromisoformat(value.replace('Z','+00:00'))
    if date.tzinfo is None:
        raise ValueError('UTC offset required')
    return date.timestamp()

def evidence(cache, target, setup, cutoff, method, *, now=None):
    now = time.time() if now is None else now
    t, s, c = map(stamp, (target, setup, cutoff))
    if s < c:
        raise ValueError('setup precedes cutoff')
    if c > now:
        raise ValueError('future cutoff')
    if method not in ('camera','visual','telescope'):
        raise ValueError('unknown observing method')
    rows = [dict(row=n, name=name, role=role, status='unavailable', reason='No qualified local sample') for n,name,role in ROWS]
    result = dict(rows=rows, target=target, setup=setup, cutoff=cutoff, method=method,
                  outcome='Unknown: no calibrated observing success estimate', sourceRequests=0)
    if t < s:
        rows[0]['reason'] = 'Target is past at readiness'
        return result
    if cache is None:
        return result
    records = cache.versions(source=SOURCE, region='global', valid=target, cutoff=cutoff, now=max(now,s,c))
    if not records:
        rows[0]['reason'] = 'Missing, expired or unavailable before decision cutoff'
        return result
    record = records[0]
    try:
        data = json.loads(record['payload'])
        observation, forecast = stamp(data['Observation Time']), stamp(data['Forecast Time'])
        coordinates = data['coordinates']
        if forecast != t or observation > c or forecast <= observation or not isinstance(coordinates,list) or not coordinates:
            raise ValueError()
        if len(coordinates) != 65160:
            raise ValueError()
        seen = set()
        for cell in coordinates:
            if not isinstance(cell, list) or len(cell)!=3 or any(type(x) not in (int,float) for x in cell) or not (-180<=cell[0]<=360 and -90<=cell[1]<=90 and 0<=cell[2]<=100):
                raise ValueError()
            if type(cell[0]) is not int or type(cell[1]) is not int or not (0 <= cell[0] < 360 and -90 <= cell[1] <= 90):
                raise ValueError()
            seen.add((cell[0],cell[1]))
        if len(seen) != 65160:
            raise ValueError()
        anchors = []
        for name, lon, lat in [('St. John’s',307.29,47.56),('Whitbourne',306.45,47.42)]:
            cell = min(coordinates, key=lambda x: (min(abs(x[0]-lon),360-abs(x[0]-lon)))**2+(x[1]-lat)**2)
            anchors.append(dict(site=name, longitude=cell[0], latitude=cell[1], nativeIntensity=cell[2]))
        regional = [dict(longitude=lon-360, latitude=lat, nativeIntensity=value)
                    for lon,lat,value in coordinates if 300 <= lon <= 315 and 42 <= lat <= 58]
        rows[0].update(regional=regional, gridSpacingDegrees=1, anchors=anchors, originalReceipt=record['rights'].get('source_receipt'),
                       observationUtc=data['Observation Time'], retentionExpires=record['expires'],status='supporting evidence',reason='Driver method unknown; no confirmed forecast lead or local visibility',
                       observationAgeMinutes=(s-observation)/60, receipt=record['receipt'], initialization=record['key']['initialization'],
                       release=record['key']['release'], valid=target, digest=record['digest'])
    except (ValueError,TypeError,KeyError):
        rows[0]['reason']='Malformed or retrospective OVATION sample'
    return result
