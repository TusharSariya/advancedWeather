"""Offline native-member extraction from retained generation-pinned ranges."""
import json
import struct
import math
from datetime import datetime,timedelta,timezone
from m4.cache import campaign_cache,Key
from . import FIELDS,decode_index,chunk_range
P='zarr/predictions.zarr/'
R=P+'res_0p1/'

def extract_native(cache=None):
    import numpy as np
    from numcodecs import Blosc,Zstd
    cache=cache or campaign_cache()
    entries=cache.catalogue(source='wn3-native-460')
    used=[]
    def read(predicate):
        rows=[r for r in entries if predicate(r['key']['field'])]
        if len(rows)!=1:raise ValueError('missing or ambiguous retained object')
        r=cache.get(Key(**rows[0]['key']))
        if r is None:raise ValueError('expired retained object')
        used.append(r)
        return r
    meta=read(lambda f:f==P+'zarr.json')
    info=json.loads(meta['payload'])['consolidated_metadata']['metadata']
    axes={}
    for n in ('init_time','lead_time','sample','lat','lon','is_processed','max_lead_hours'):
        m=info['res_0p1/'+n]
        if [c['name'] for c in m['codecs']]!=['bytes','zstd']:raise ValueError('coordinate codec')
        r=read(lambda f,n=n:f.startswith(R+n+'/c/0-axis-'))
        a=np.frombuffer(Zstd().decode(r['payload']),dtype=m['data_type'])
        if len(a)!=m['chunk_grid']['configuration']['chunk_shape'][0]:raise ValueError('coordinate length')
        axes[n]=a
    if info['res_0p1/init_time']['attributes']['units']!='hours since 2024-01-01 00:00:00' or info['res_0p1/lead_time']['attributes']['units']!='hours':raise ValueError('time units')
    init=datetime(2024,1,1,tzinfo=timezone.utc)+timedelta(hours=int(axes['init_time'][26064]))
    if init.isoformat()!='2026-12-22T00:00:00+00:00':raise ValueError('wrong initialization')
    if axes['is_processed'][26064]!=1 or not math.isfinite(axes['max_lead_hours'][26064]) or axes['max_lead_hours'][26064]<27:raise ValueError('incomplete run')
    if not np.array_equal(axes['sample'],np.arange(64)) or not np.array_equal(axes['lead_time'][24:27],[25,26,27]):raise ValueError('member or lead order')
    if not np.allclose(axes['lat'],np.arange(1801)/10-90) or not np.allclose(axes['lon'],np.arange(3600)/10):raise ValueError('grid')
    sentinel=read(lambda f:f=='zarr/sentinels/2026-12-22T00/res_0p1/success')
    sj=json.loads(sentinel['payload'])
    if sj['name']!='zarr/sentinels/2026-12-22T00/res_0p1/success' or not str(sj['generation']).isdigit():raise ValueError('sentinel')
    sites={}
    for name,lat,lon in [('st-johns',47.56,307.29),('whitbourne',47.42,306.45)]:
        offsets=[]
        for axis,target,origin in [(axes['lat'],lat,1350),(axes['lon'],lon,3060)]:
            distances=np.abs(axis.astype(np.float64)-target)
            # Float32 coordinate rounding can perturb an exact half-cell tie.
            candidates=np.flatnonzero(distances<=float(distances.min())+2e-5)
            offsets.append(int(candidates[0])-origin)
        if any(not 0<=x<45 for x in offsets):raise ValueError('site outside chunk')
        sites[name]=tuple(offsets)
    arrays={};compressed={}
    for f in FIELDS:
        m=info['res_0p1/'+f];q=m['codecs'][0]['configuration']
        units={'1'} if f.endswith('cloud_cover') else ({'K'} if 'temperature' in f else {'m/s','m s-1','m s**-1'})
        if m['attributes']['units'] not in units:raise ValueError('units')
        if m['dimension_names']!=['init_time','sample','lead_time','lat','lon'] or m['shape']!=[78912,64,360,1801,3600] or m['data_type']!='float32':raise ValueError('field shape')
        if m['chunk_grid']['configuration']['chunk_shape']!=[1,64,24,405,360] or m['codecs'][0]['name']!='sharding_indexed' or q['chunk_shape']!=[1,64,3,45,45] or q['index_location']!='end':raise ValueError('shard layout')
        if q['codecs']!=[{'name':'bytes','configuration':{'endian':'little'}},{'name':'blosc','configuration':{'typesize':4,'cname':'zstd','clevel':5,'shuffle':'shuffle','blocksize':0}}]:raise ValueError('codec')
        if q['index_codecs']!=[{'name':'bytes','configuration':{'endian':'little'}},{'name':'crc32c'}]:raise ValueError('index codec')
        obj=R+f+'/c/26064/0/1/3/8'
        ix=read(lambda k:k==obj+'-suffix')
        grid=decode_index(ix['payload'],(8,9,8))
        offset,length=map(int,grid[0,3,4]);total=ix['rights']['objectSize']
        span=chunk_range(offset,length,object_size=total,index_start=total-len(ix['payload']),index_end=total-1,cap=8*1024**2)
        rec=read(lambda k:k.startswith(obj+'-inner-'))
        if rec['key']['revision']!=ix['rights']['generation'] or ('-inner-'+str(span)+'-') not in rec['key']['field'] or len(rec['payload'])!=length:raise ValueError('revision or range')
        if rec['rights']['source']!=ix['rights']['source']:raise ValueError('object identity')
        if struct.unpack('<I',rec['payload'][4:8])[0]!=64*3*45*45*4:raise ValueError('decoded size')
        raw=Blosc().decode(rec['payload'])
        if len(raw)!=64*3*45*45*4:raise ValueError('decoded length')
        a=np.frombuffer(raw,dtype='<f4').reshape(64,3,45,45)
        finite=a[np.isfinite(a)]
        if np.isinf(a).any() or (f.endswith('cloud_cover') and ((finite<0).any() or (finite>1).any())):raise ValueError('native values')
        arrays[f]=a;compressed[f]=rec['payload']
    return dict(arrays=arrays,compressed=compressed,members=list(range(64)),leads=[25,26,27],
                initialization=init.isoformat(),receipt=max(r['receipt'] for r in used),
                expires=min(r['expires'] for r in used),digests=[r['digest'] for r in used],
                sites=sites)

def projection(result):
    """JSON-ready local crop. Missing western cells retain null masks."""
    cells=[dict(index=y*26+x,lat=48.5-y*.1,lon=-54.5+x*.1) for y in range(21) for x in range(26)]
    fields={}
    for f,a in result['arrays'].items():
        values=[]
        for member in range(64):
            hours=[]
            for hour in range(3):
                row=[]
                for c in cells:
                    y=int(round((c['lat']-45)*10));x=int(round((c['lon']+54)*10))
                    v=float(a[member,hour,y,x]) if 0<=y<45 and 0<=x<45 else math.nan
                    row.append(v if math.isfinite(v) else None)
                hours.append(row)
            values.append(hours)
        fields[f]=values
    return dict(source='WeatherNext 3 native ensemble',members=result['members'],leads=result['leads'],
                initialization=result['initialization'],receipt=result['receipt'],expires=result['expires'],
                digests=result['digests'],release=None,cells=cells,fields=fields)

def main():
    import argparse
    import os
    from pathlib import Path
    parser=argparse.ArgumentParser(description='Write an operator-only private member projection without provider access.')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    path=Path(args.output).expanduser().resolve()
    repository=Path(__file__).resolve().parents[5]
    if path.is_relative_to(repository):
        parser.error('output must be outside the repository')
    result=projection(extract_native())
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:
        json.dump(result,stream,allow_nan=False,separators=(',',':'))
    print('Private native projection written. No provider requests.')

if __name__=='__main__':
    main()
