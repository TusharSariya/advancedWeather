"""Read-only qualified 48-hour HRDPS projection, cached locally by source digest."""
import json
from datetime import datetime,timedelta,timezone
from m4.cache import Key,CAMPAIGN_CACHE
from m4.aurora import Reader
from .hr_surface import decode,vector,FIELDS
RUN=datetime(2026,12,22,18,tzinfo=timezone.utc)
SOURCE='b04-hrdps-projection'
def key(field,lead,source='HRDPS'):
    code,level,*_=FIELDS[field]
    return Key(source,RUN.isoformat(),(RUN+timedelta(hours=lead)).isoformat(),'1','deterministic',code,level,'hrdps-continental','full-grid' if source=='HRDPS' else 'avalon')
def project(field,lead,cache):
    raw=cache.get(key(field,lead))
    if raw is None:raise ValueError('Missing source')
    cells,sites,geometry=decode(raw,field,lead,RUN)
    parents=[raw]
    if field=='wind':
        dk=Key(**dict(key(field,lead).__dict__,field='WDIR'))
        direction=cache.get(dk)
        if direction is None:raise ValueError('Missing direction')
        dc,ds,dg=decode(direction,'direction',lead,RUN)
        if ds!=sites or dg!=geometry:raise ValueError('Different wind geometry')
        for c,d in zip(cells,dc):
            if c['index']!=d['index']:raise ValueError('Different wind index')
            c['u'],c['v']=vector(c['value'],d['value'])
        parents.append(direction)
    return dict(cells=cells,sites=sites,units=FIELDS[field][-1],source='HRDPS',field=field,valid=(RUN+timedelta(hours=lead)).isoformat(),initialization=RUN.isoformat(),receipt=max(p['receipt'] for p in parents),expires=min(p['expires'] for p in parents),statistic='deterministic',parentKeys=[p['key'] for p in parents],parentDigests=[p['digest'] for p in parents])
def _grid_at(field,valid,reader):
    if field not in ('cloud','wind','humidity','temperature'):return None
    try:dt=datetime.fromisoformat(valid.replace('Z','+00:00'))
    except (ValueError,AttributeError):return dict(why='Invalid forecast time')
    if dt.tzinfo is None:return dict(why='Timezone required')
    h=(dt-RUN).total_seconds()/3600
    if h!=int(h) or not 1<=h<=48:return None
    reader=reader if reader is not None else Reader(CAMPAIGN_CACHE)
    r=reader.get(key(field,int(h),SOURCE))
    if r is None:return dict(authoritative=True,why='HRDPS projection missing or expired')
    try:d=json.loads(r['payload'])
    except (ValueError,TypeError):return dict(authoritative=True,why='HRDPS projection invalid')
    if not valid_parents(d,field,int(h)):return dict(authoritative=True,why='Invalid source identity')
    parents = []
    for k,digest in zip(d['parentKeys'],d['parentDigests']):
        parent=reader.get(Key(**k))
        if parent is None or parent['digest']!=digest:return dict(authoritative=True,why='HRDPS source expired or changed')
        parents.append(parent)
    d.update(expires=min(d['expires'], r['expires'], *(p['expires'] for p in parents)),
             release=r['key']['release'], revision=r['key']['revision'], digest=r['digest'],
             recordReceipt=r['receipt'],
             parentReceipts=[dict(field=p['key']['field'], receipt=p['receipt'],
                                  release=p['key']['release'], digest=p['digest']) for p in parents])
    return d
def records():
    reader=Reader(CAMPAIGN_CACHE)
    result=[]
    for field in ('cloud','wind','humidity','temperature'):
        for lead in range(1,49):
            try:
                r=reader.get(key(field,lead,SOURCE))
                if r is None:continue
                d=json.loads(r['payload'])
                if not valid_parents(d,field,lead):continue
                parents=[reader.get(Key(**k)) for k in d['parentKeys']]
                if any(p is None or p['digest']!=digest for p,digest in zip(parents,d['parentDigests'])):continue
                cells={c['index']:c for c in d['cells']}
                result.append(dict(model='hr',field=field,pointValues=[cells[d['sites'][n]]['value'] for n in ('stjohns','whitbourne')],statistic='deterministic',grid='avalon',source='HRDPS',initialization=d['initialization'],revision=r['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(r['expires'],timezone.utc).isoformat(),ready=True,validTimes=[d['valid']],cachedTimes=[d['valid']]))
            except (ValueError,KeyError,TypeError,RuntimeError):
                continue
    return result

def valid_parents(d,field,lead):
    expected=[key(field,lead).__dict__]
    if field=='wind':expected.append(dict(expected[0],field='WDIR'))
    valid=(RUN+timedelta(hours=lead)).isoformat()
    return d.get('field')==field and d.get('initialization')==RUN.isoformat() and d.get('valid')==valid and d.get('parentKeys')==expected and len(d.get('parentDigests',[]))==len(expected)

def grid_at(field,valid,*,reader=None):
    try:return _grid_at(field,valid,reader)
    except (ValueError,KeyError,TypeError,RuntimeError):return dict(authoritative=True,why='HRDPS projection failed qualification')
