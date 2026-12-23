"""Read-only WN3 paired-member surface projection. No transport."""
import json
import math
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key, CacheError

METHOD = 'Bolton 1980 over liquid water; mean of 64 member RH values'

def rh(temperature, dewpoint):
    """Percent over liquid water within the chosen -35..35 C domain."""
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (temperature, dewpoint)):
        return None
    t, d = temperature - 273.15, dewpoint - 273.15
    if not (-35 <= t <= 35 and -35 <= d <= 35) or d > t:
        return None
    return 100 * math.exp(17.67 * (d / (243.5 + d) - t / (243.5 + t)))

def stamp(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('UTC instant required')
    return dt.astimezone(timezone.utc)

def project(p, field, valid, receipt=None):
    if field not in ('humidity', 'temperature') or p['members'] != list(range(64)) or p['leads'] != [25, 26, 27] or p['expires'] <= time.time():
        raise ValueError('Unsupported or stale projection')
    init = stamp(p['initialization'])
    target = stamp(valid)
    h = [(init + timedelta(hours=x)) for x in p['leads']].index(target)
    cells = p['cells']
    if len(cells) != 546:
        raise ValueError('Incomplete grid')
    for i, c in enumerate(cells):
        if c['index'] != i or abs(c['lon'] - (-54.5 + (i % 26) * .1)) > 1e-6 or abs(c['lat'] - (48.5 - (i // 26) * .1)) > 1e-6:
            raise ValueError('Mismatched grid')
    t = p['fields']['temperature_2m']
    d = p['fields']['dewpoint_temperature_2m']
    for a in (t, d):
        if len(a) != 64 or any(len(m) != 3 or any(len(frame) != 546 for frame in m) for m in a):
            raise ValueError('Incomplete paired members')
    result = []
    for i, c in enumerate(cells):
        vals = [rh(t[m][h][i], d[m][h][i]) if field == 'humidity' else t[m][h][i] for m in range(64)]
        good = all(type(x) in (int, float) and math.isfinite(x) for x in vals)
        if field == 'temperature':
            good = good and all(150 <= x <= 350 for x in vals)
        x, y = c['lon'], c['lat']
        result.append(dict(c, value=sum(vals)/64 if good else None, corners=[[x-.05,y-.05],[x+.05,y-.05],[x+.05,y+.05],[x-.05,y+.05]]))
    return dict(cells=result, sites=dict(stjohns=252, whitbourne=295), receipt=receipt or p['receipt'], initialization=init.isoformat(), valid=target.isoformat(), source='Google WeatherNext 3', units='%' if field=='humidity' else 'K', statistic='ensemble mean', derived=field=='humidity', method=METHOD if field=='humidity' else 'mean of 64 native temperature members', expires=p['expires'], release=p.get('release'), missingPolicy='Any missing or invalid member masks the cell')

def grid_at(field, valid, *, reader=None):
    try:
        reader = reader if reader is not None else Reader(CAMPAIGN_CACHE)
        rows = reader.catalogue(source='wn3-display-461')
        if len(rows) != 1:
            raise ValueError('Projection unavailable')
        record = reader.get(Key(**rows[0]['key']))
        if record is None:
            raise ValueError('Projection expired')
        p = json.loads(record['payload'])
        parents = [reader.get(Key(**r['key'])) for r in reader.catalogue(source='wn3-native-460')]
        parents = [r for r in parents if r is not None]
        needed = set(p['digests'])
        if not needed or not needed.issubset({r['digest'] for r in parents}):
            raise ValueError('Parent record missing or expired')
        required = [r for r in parents if r['digest'] in needed]
        result = project(p, field, valid, max((r['receipt'] for r in required), key=stamp))
        result.update(expires=min(p['expires'], record['expires'], *(r['expires'] for r in required)),
                      revision=record['key']['revision'], digest=record['digest'],
                      recordReceipt=record['receipt'],
                      parentReceipts=[dict(field=r['key']['field'].split('/res_0p1/')[-1].split('/c/')[0],
                                           receipt=r['receipt'], release=r['key']['release'],
                                           digest=r['digest'], role='native member source')
                                      for r in required])
        return result
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, CacheError, sqlite3.Error, OSError):
        return dict(why='WN3 paired native records unavailable for this field and time')

def grid(field, hour):
    if type(hour) is not int or hour not in range(4):
        return dict(why='Unsupported replay hour')
    return grid_at(field, f'2026-12-23T0{hour}:00:00Z')
