"""Read retained ERA5 history with native masks. No acquisition."""
import ast,json,math,sqlite3,struct,time
from m4.cache import Cache,Key
from datetime import datetime
BANDS=['total_cloud_cover','low_cloud_cover','medium_cloud_cover','high_cloud_cover','temperature_2m','dewpoint_temperature_2m','u_component_of_wind_10m','v_component_of_wind_10m']
def decode(payload):
    if payload[:8]!=b'\x93NUMPY\x01\x00':raise ValueError('NPY version')
    n=struct.unpack('<H',payload[8:10])[0]
    if n>4096:raise ValueError('header')
    h=ast.literal_eval(payload[10:10+n].decode('ascii'))
    if h!={'descr':[(b,'<f4') for b in BANDS+[b+'_1' for b in BANDS]],'fortran_order':False,'shape':(9,11)}:raise ValueError('schema')
    raw=payload[10+n:]
    if len(raw)!=99*64:raise ValueError('size')
    cells=[]
    for i,v in enumerate(struct.iter_unpack('<16f',raw)):
        if any(not math.isfinite(m) or not 0<=m<=1 for m in v[8:]):raise ValueError('mask')
        values=[v[j] if v[8+j]>0 and math.isfinite(v[j]) and (j>=4 or 0<=v[j]<=1) else None for j in range(8)]
        cells.append(dict(lon=-54.5+(i%11)*.25,lat=48.5-(i//11)*.25,values=values,masks=list(v[8:])))
    return cells
def history(path):
    try:
        reader=object.__new__(Cache)
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
            records={}
            for (k,) in db.execute("SELECT key FROM objects WHERE source='era5-463'"):
                key=Key(**json.loads(k))
                r=reader._get(db,key,time.time())
                if r:records[key.field]=r
        frames=[]
        for tag in [f'20251223T{h:02}' for h in range(4)]+[f'{y}1223T01' for y in range(2016,2025)]:
            r=records.get(tag)
            if not r:continue
            m=records.get('metadata' if tag in ('20251223T00','20251223T01') else 'meta-'+tag)
            if not m:continue
            data=json.loads(m['payload']);assets=data.get('assets',[data])
            prefix='projects/earthengine-public/assets/ECMWF/ERA5/HOURLY'
            name=prefix+'/'+tag
            asset=next(a for a in assets if a['name']==name)
            if r['rights'].get('attribution')!=name or m['rights'].get('attribution')!=(prefix if 'assets' in data else name):
                raise ValueError('attribution')
            if r['rights'].get('route')!='computePixels':raise ValueError('pixel route')
            valid=f'{tag[:4]}-12-23T{tag[-2:]}:00:00Z'
            if asset['startTime']!=valid:raise ValueError('time')
            utc=lambda v:datetime.fromisoformat(v.replace('Z','+00:00'))
            if not utc(valid)<=utc(m['receipt'])<=utc(r['receipt'])<=datetime.now().astimezone():raise ValueError('receipt order')
            grids=[next(b['grid'] for b in asset['bands'] if b['id']==name) for name in BANDS]
            g=grids[0]
            if any(x!=g for x in grids) or g['crsCode']!='EPSG:4326' or g['affineTransform']!={'scaleX':.25,'translateX':-180.125,'scaleY':-.25,'translateY':90.125}:raise ValueError('grid')
            frames.append(dict(valid=valid,receipt=r['receipt'],digest=r['digest'],cells=decode(r['payload'])))
        if not frames:raise ValueError('no frames')
        baseline=[f for f in frames if f['valid'][11:13]=='01']
        mean=[]
        for i in range(99):
            samples=[f['cells'][i]['values'][0] for f in baseline if f['cells'][i]['values'][0] is not None]
            mean.append(dict(dates=[f['valid'] for f in baseline if f['cells'][i]['values'][0] is not None],count=len(samples),value=sum(samples)/len(samples) if samples else None))
        return dict(status='historical-only',fields=BANDS,units=['fraction']*4+['K','K','m/s','m/s'],frames=frames,baseline=mean,baselineDescription='December 23 at 01 UTC, 2016–2025. Ten-year example including 2025. Not a climate normal.',attribution='ECMWF ERA5 via Google Earth Engine')
    except Exception:
        return dict(status='unavailable',frames=[],baseline=[])
