"""Read-only retained native ensemble display."""
import json, math, time, sqlite3
from datetime import datetime,timedelta
from m4.cache import campaign_cache,Key,CacheError,CAMPAIGN_CACHE
from m4.wn3 import FIELDS
from m4.aurora import Reader
SOURCE='wn3-display-461'
def retain():
    from m4.wn3.native import extract_native,projection
    c=campaign_cache(); p=projection(extract_native(c))
    k=Key(SOURCE,p['initialization'],p['initialization'],'native-v1','all','all','native','grid','avalon')
    return c.acquire(k,rights=dict(store=True,free=True,role='private derived native projection',parents=p['digests']),expires=p['expires'],fetch=lambda:json.dumps(p,allow_nan=False,separators=(',',':')).encode())
def view(valid,field='total_cloud_cover',statistic='member-0'):
    unavailable=dict(status='unavailable',source='WeatherNext 3 native ensemble')
    try:
        if field not in FIELDS:raise ValueError()
        c=Reader(CAMPAIGN_CACHE); rows=c.catalogue(source=SOURCE)
        if len(rows)!=1:raise ValueError()
        r=c.get(Key(**rows[0]['key']))
        if r is None:raise ValueError()
        p=json.loads(r['payload'])
        parents=c.catalogue(source='wn3-native-460')
        parent_records=[c.get(Key(**x['key'])) for x in parents]
        present={x['digest'] for x in parent_records if x is not None}
        sentinels=[json.loads(x['payload']) for x in parent_records if x is not None and x['key']['field']=='zarr/sentinels/2026-12-22T00/res_0p1/success']
        if len(sentinels)!=1:raise ValueError()
        sentinel_created=sentinels[0].get('timeCreated')
        if not set(p['digests']).issubset(present):raise ValueError()
        if p['members']!=list(range(64)) or p['leads']!=[25,26,27] or p['expires']<=time.time():raise ValueError()
        times=[(datetime.fromisoformat(p['initialization'])+timedelta(hours=h)).isoformat() for h in p['leads']]
        t=times.index(datetime.fromisoformat(valid.replace('Z','+00:00')).isoformat())
        a=p['fields'][field]
        if len(a)!=64 or any(len(m)!=3 or any(len(h)!=546 for h in m) for m in a):raise ValueError()
        member=int(statistic[7:]) if statistic.startswith('member-') else None
        if member is not None and (not 0<=member<64 or statistic!=f'member-{member}'):raise ValueError()
        if member is None and statistic not in ('mean','p10','p50','p90','spread'):raise ValueError()
        def value(i):
            v=[a[m][t][i] for m in range(64)]
            if any(x is None for x in v):return None
            if any(type(x) not in (int,float) or not math.isfinite(x) for x in v):raise ValueError()
            if member is not None:x=v[member]
            elif statistic=='mean':x=sum(v)/64
            else:
                v.sort()
                def quant(q):
                    z=q*63;l=int(z);return v[l]+(v[min(63,l+1)]-v[l])*(z-l)
                x=quant(.9)-quant(.1) if statistic=='spread' else quant(int(statistic[1:])/100)
            return x*100 if field.endswith('cloud_cover') else (x-273.15 if 'temperature' in field and statistic!='spread' else x)
        cells=[dict(**cell,value=value(i)) for i,cell in enumerate(p['cells'])]
        if 'wind_10m' in field and statistic in ('mean',*(f'member-{i}' for i in range(64))):
            for axis,name in [('u','u_component_of_wind_10m'),('v','v_component_of_wind_10m')]:
                a=p['fields'][name]
                for i,cell in enumerate(cells):cell[axis]=value(i)
        return dict(status='available',source=p['source'],field=field,statistic=statistic,units='%' if field.endswith('cloud_cover') else ('°C' if 'temperature' in field else 'm/s'),valid=times[t],initialization=p['initialization'],receipt=p['receipt'],expires=p['expires'],digest=r['digest'],release=None,revision=r['digest'],readiness='complete',sentinelCreated=sentinel_created,members=p['members'],times=times,cells=cells,sites={'st-johns':252,'whitbourne':295})
    except (ValueError,KeyError,TypeError,IndexError,CacheError,sqlite3.Error):return unavailable
if __name__=='__main__':
    retain();print('Retained private projection without provider requests.')
