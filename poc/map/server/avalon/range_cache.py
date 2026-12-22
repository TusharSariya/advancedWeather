"""Offline forecast frames and coverage from retained source captures."""
import json, math, time, sqlite3
from functools import lru_cache
from datetime import datetime,timedelta,timezone
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key,CacheError
from .timeline_index import build_index
SOURCE='wx654-frames'
ANCHOR='2026-12-22T22:00:00Z'
def fingerprint():
    paths=[CAMPAIGN_CACHE,CAMPAIGN_CACHE.with_name(CAMPAIGN_CACHE.name+"-wal")]
    return tuple((p.stat().st_ino,p.stat().st_mtime_ns,p.stat().st_size) if p.exists() else None for p in paths)

@lru_cache(maxsize=8)
def metadata(source,version):
    return rows(Reader(CAMPAIGN_CACHE),source)

class MemoReader(Reader):
    def __init__(self,path):
        super().__init__(path);self.memo={}
    def get(self,key):
        ident=key.identity()
        if ident not in self.memo:self.memo[ident]=super().get(key)
        return self.memo[ident]

def rows(reader,source):
    result=[];after=None
    while True:
        batch=reader.catalogue(source=source,after=after)
        result.extend(batch)
        if len(batch)<100:return result
        r=batch[-1];after=r['cursor']
def grid_at(model,field,valid):
    if model=='hr':
        from .hr_full import grid_at as full
        result=full(field,valid)
        if result is not None:return result
    reader=Reader(CAMPAIGN_CACHE)
    try:
        instant=datetime.fromisoformat(valid.replace('Z','+00:00'))
        if instant.tzinfo is None:raise ValueError()
        native_hour=instant in {datetime(2026,12,23,h,tzinfo=timezone.utc) for h in (1,2,3)}
        if model=='wn' and (field=='precipitation' or (native_hour and field in ('temperature','humidity'))):
            if field=='precipitation':from .wn_precip import grid_at as native
            else:from .wn_humidity import grid_at as native
            result=native(field,valid)
            if 'why' not in result:
                if field=='humidity':
                    projection=rows(reader,'wn3-display-461')
                    if len(projection)==1:
                        raw=reader.get(Key(**projection[0]['key']))
                        needed=set(json.loads(raw['payload'])['digests']) if raw else set()
                        parents=[reader.get(Key(**r['key'])) for r in rows(reader,'wn3-native-460') if r['digest'] in needed]
                        if parents and all(p is not None for p in parents):
                            result['parentReceipts']=[dict(field=p['key']['field'].split('/res_0p1/')[-1].split('/c/')[0],receipt=p['receipt'],role='native member source') for p in parents]
                            if max(p['receipt'] for p in parents)!=result['receipt']:
                                raise ValueError('Native receipt mismatch')
                return result
        candidates=[r for r in metadata(SOURCE,fingerprint()) if r['key']['field']==field and r['key']['member']==model and datetime.fromisoformat(r['key']['valid'])==instant]
        candidates.sort(key=lambda r:r['key']['initialization'],reverse=True)
        for row in candidates:
            r=reader.get(Key(**row['key']))
            if r is None:continue
            d=json.loads(r['payload'])
            parents=[reader.get(Key(**k)) for k in d['parentKeys']]
            if any(p is None for p in parents):continue
            result={k:v for k,v in d.items() if k!='parentKeys'}
            result['parentReceipts']=[dict(field=p['key']['field'].split('/res_0p1/')[-1].split('/c/')[0],receipt=p['receipt'],role='forecast source chunk') for p in parents]
            if field=='humidity':
                result.update(derived=True,method='Bolton 1980 over liquid water, applied to provider mean temperature and dew point; -35..35 C domain')
            if field=='wind':
                result.update(statistic='provider mean wind vector',method='Speed is magnitude of the provider mean U/V vector')
            return result
        if model=='wn' and field=='precipitation':
            from .wn_precip import grid_at as native
            return native(field,valid)
        if model=='wn' and native_hour and field in ('temperature','humidity'):
            from .wn_humidity import grid_at as native
            return native(field,valid)
        if model=='hr':
            if field=='precipitation':from .hr_precip import grid_at as native
            else:from .hr_surface import grid_at as native
            return native(field,valid)
        return dict(why='No retained frame for this model and time')
    except (ValueError,KeyError,TypeError,CacheError,sqlite3.Error,OSError):return dict(why='Retained frame unavailable')
@lru_cache(maxsize=2)
def catalogue_records(version):
    reader=MemoReader(CAMPAIGN_CACHE);records=[]
    for row in rows(reader,SOURCE):
        r=reader.get(Key(**row['key']))
        if r is None:continue
        d=json.loads(r['payload']);k=row['key']
        if any(reader.get(Key(**p)) is None for p in d['parentKeys']):continue
        rec=dict(model=k['member'],field=k['field'],statistic='mean',grid='avalon',source=d['source'],initialization=k['initialization'],revision=r['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(r['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']])
        if k['field']=='precipitation':rec['intervals']={k['valid']:[d['intervalStart'],d['intervalEnd']]}
        if k['member']=='wn':
            cells={c['index']:c for c in d.get('cells',[])}
            rec['pointValues']=[cells.get(d.get('sites',{}).get(n),{}).get('value') for n in ('stjohns','whitbourne')]
        records.append(rec)
    for row in rows(reader,'wx652-wn3-precipitation'):
        k=row['key'];d=grid_at('wn','precipitation',k['valid'])
        if 'why' in d:continue
        cells={c['index']:c for c in d.get('cells',[])}
        records.append(dict(model='wn',field='precipitation',statistic='mean',grid='avalon',pointValues=[cells.get(d['sites'].get(n),{}).get('value') for n in ('stjohns','whitbourne')],source=d['source'],initialization=d['initialization'],revision=row['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(d['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']],intervals={k['valid']:[d['intervalStart'],d['intervalEnd']]}))
    native_rows=rows(reader,'HRDPS')
    existing={(r['key']['field'],r['key']['valid']):r for r in native_rows if r['key']['region']=='full-grid' and r['key']['initialization']=='2026-12-22T00:00:00+00:00' and r['key']['member']=='deterministic' and r['key']['geometry']=='hrdps-continental'}
    for (code,valid),r in existing.items():
        field={'RH':'humidity','TMP':'temperature','WIND':'wind','APCP':'precipitation'}.get(code)
        if not field:continue
        parents=[r]
        if field=='wind':
            direction=existing.get(('WDIR',valid))
            if direction:parents.append(direction)
        if field=='precipitation':
            previous=(datetime.fromisoformat(valid)-timedelta(hours=1)).isoformat()
            start=existing.get(('APCP',previous))
            if not start:continue
            parents.append(start)
        # Capture metadata indexes candidate frames. The grid adapter qualifies values on request.
        rec=dict(model='hr',field=field,statistic='deterministic',grid='avalon',source='HRDPS',initialization=r['key']['initialization'],revision=r['digest'],receipt=max(p['receipt'] for p in parents),expires=datetime.fromtimestamp(min(p['expires'] for p in parents),timezone.utc).isoformat(),ready=True,validTimes=[valid],cachedTimes=[valid],qualification='Native decoder runs on frame request')
        if field=='precipitation':rec['intervals']={valid:[previous,valid]}
        records.append(rec)
    from .hr_full import records as full_records
    records.extend(full_records())
    return records

def catalogue(anchor=ANCHOR,cutoff=None,now=None):
    now=now or datetime.now(timezone.utc).isoformat();cutoff=cutoff or now
    return build_index(catalogue_records(fingerprint()),anchor=anchor,cutoff=cutoff,now=now)
