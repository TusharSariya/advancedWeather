"""Offline WeatherNext 3 hourly precipitation adapter. No acquisition side effects."""
import json
import math
from datetime import datetime, timedelta, timezone

SOURCE = 'wx652-wn3-precipitation'
FIELD = 'total_precipitation_1hr_mean'

def stamp(value):
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('timezone required')
    return d.astimezone(timezone.utc)

def convert(record, valid):
    """Convert a qualified retained native-hour snapshot to the map contract."""
    target = stamp(valid)
    if record['field'] != FIELD or record['units'] != 'm' or record['statistic'] != 'mean':
        raise ValueError('wrong precipitation product')
    if stamp(record['valid']) != target or stamp(record['intervalStart']) != target-timedelta(hours=1):
        raise ValueError('wrong accumulation interval')
    if stamp(record['initialization']) >= target:
        raise ValueError('invalid lead')
    stamp(record['receipt'])
    cells=[]
    seen=set()
    for c in record['cells']:
        if c['index'] in seen or not (-180<=c['lon']<=180 and -90<=c['lat']<=90):
            raise ValueError('invalid grid')
        seen.add(c['index'])
        v=c['value']
        value=v*1000 if type(v) in (float,int) and math.isfinite(v) and v>=0 else None
        cells.append(dict(c,value=value))
    if not cells or not set(record['sites'].values()).issubset(seen):
        raise ValueError('missing towns')
    return dict(cells=cells,sites=record['sites'],receipt=record['receipt'],valid=target.isoformat(),
                initialization=record['initialization'],source='WeatherNext 3',units='mm',
                statistic='provider ensemble mean',field=FIELD,intervalStart=record['intervalStart'],
                intervalEnd=target.isoformat())

def grid_at(field,valid):
    if field!='precipitation':
        return dict(why='Unsupported WeatherNext 3 field')
    try:
        from m4.cache import campaign_cache, Key
        c=campaign_cache()
        target=stamp(valid)
        rows=[r for r in c.catalogue(source=SOURCE) if stamp(r['key']['valid'])==target]
        if len(rows)!=1:
            return dict(why='WeatherNext 3 precipitation is not cached for this hour')
        rec=c.get(Key(**rows[0]['key']))
        if rec is None:
            return dict(why='WeatherNext 3 precipitation cache expired')
        data=json.loads(rec['payload'])
        parents=data.get('parents',[])
        raw=c.catalogue(source='wx652-wn3-statistics')
        present={r['digest'] for row in raw if (r:=c.get(Key(**row['key']))) is not None}
        if not parents or not set(parents).issubset(present):
            return dict(why='WeatherNext 3 precipitation parent record unavailable')
        return convert(data,valid)
    except (ValueError,KeyError,TypeError,OverflowError):
        return dict(why='WeatherNext 3 precipitation record unavailable or incompatible')

def grid(field,hour):
    if type(hour) is not int or not 0<=hour<=3:
        return dict(why='Unsupported replay hour')
    return grid_at(field,f'2026-12-23T0{hour}:00:00Z')
