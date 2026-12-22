"""Offline forecast frames and coverage from retained source captures."""
import json, math
from datetime import datetime,timedelta,timezone
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key,CacheError
from timeline_index import build_index
SOURCE='wx654-frames'
ANCHOR='2026-12-22T22:00:00Z'
def rows(reader,source):
    result=[];after=None
    while True:
        batch=reader.catalogue(source=source,after=after)
        result.extend(batch)
        if len(batch)<100:return result
        r=batch[-1];after=(r['receipt'],json.dumps(r['key'],sort_keys=True))
def grid_at(model,field,valid):
    reader=Reader(CAMPAIGN_CACHE)
    try:
        instant=datetime.fromisoformat(valid.replace('Z','+00:00'))
        if instant.tzinfo is None:raise ValueError()
        if model=='wn' and field=='precipitation':
            from wn_precip import grid_at as native
            result=native(field,valid)
            if 'why' not in result:return result
        candidates=[r for r in rows(reader,SOURCE) if r['key']['field']==field and r['key']['member']==model and datetime.fromisoformat(r['key']['valid'])==instant]
        candidates.sort(key=lambda r:r['key']['initialization'],reverse=True)
        for row in candidates:
            r=reader.get(Key(**row['key']))
            if r is None:continue
            d=json.loads(r['payload'])
            if any(reader.get(Key(**k)) is None for k in d['parentKeys']):continue
            return d
        if model=='wn' and field=='precipitation':
            from wn_precip import grid_at as native
            return native(field,valid)
        if model=='wn' and field in ('temperature','humidity'):
            from wn_humidity import grid_at as native
            return native(field,valid)
        if model=='hr':
            if field=='precipitation':from hr_precip import grid_at as native
            else:from hr_surface import grid_at as native
            return native(field,valid)
        return dict(why='No retained frame for this model and time')
    except (ValueError,KeyError,TypeError,CacheError):return dict(why='Retained frame unavailable')
def catalogue(anchor=ANCHOR,cutoff=None,now=None):
    now=now or datetime.now(timezone.utc).isoformat();cutoff=cutoff or now
    reader=Reader(CAMPAIGN_CACHE);records=[]
    for row in rows(reader,SOURCE):
        r=reader.get(Key(**row['key']))
        if r is None:continue
        d=json.loads(r['payload']);k=row['key']
        if any(reader.get(Key(**p)) is None for p in d['parentKeys']):continue
        rec=dict(model=k['member'],field=k['field'],statistic='mean',grid='avalon',source=d['source'],initialization=k['initialization'],revision=r['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(r['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']])
        if k['field']=='precipitation':rec['intervals']={k['valid']:[d['intervalStart'],d['intervalEnd']]}
        records.append(rec)
    for row in rows(reader,'wx652-wn3-precipitation'):
        k=row['key'];d=grid_at('wn','precipitation',k['valid'])
        if 'why' in d:continue
        records.append(dict(model='wn',field='precipitation',statistic='mean',grid='avalon',source=d['source'],initialization=d['initialization'],revision=row['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(d['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']],intervals={k['valid']:[d['intervalStart'],d['intervalEnd']]}))
    return build_index(records,anchor=anchor,cutoff=cutoff,now=now)
