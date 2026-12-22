"""Local evidence only. OVATION intensity is not observing success probability."""
import json
from datetime import datetime

SOURCE = 'swpc-ovation'
ROWS = [(23,'OVATION','short-range model'),(24,'Solar wind','upstream measurements'),(25,'SWPC bulletins','forecast context'),(26,'STJ','magnetic observations'),(27,'OMNI','retrospective research'),(28,'Calibrated cameras','camera measurements'),(29,'Aurorasaurus','community reports'),(46,'DONKI','event context'),(47,'Historical reports','retrospective research')]

def stamp(value):
    date = datetime.fromisoformat(value.replace('Z','+00:00'))
    if date.tzinfo is None:
        raise ValueError('UTC offset required')
    return date.timestamp()

def evidence(cache, target, setup, cutoff, method):
    t, s, c = map(stamp, (target, setup, cutoff))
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
    records = cache.versions(source=SOURCE, region='global', valid=target, cutoff=cutoff, now=max(s,c))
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
        for cell in coordinates:
            if len(cell)!=3 or any(type(x) not in (int,float) for x in cell) or not (-180<=cell[0]<=360 and -90<=cell[1]<=90 and 0<=cell[2]<=100):
                raise ValueError()
        rows[0].update(status='supporting evidence',reason='Driver method unknown; no confirmed forecast lead or local visibility',
                       observationAgeMinutes=(s-observation)/60, receipt=record['receipt'], initialization=record['key']['initialization'],
                       release=record['key']['release'], valid=target, digest=record['digest'])
    except (ValueError,TypeError,KeyError):
        rows[0]['reason']='Malformed or retrospective OVATION sample'
    return result
