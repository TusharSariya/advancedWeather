"""Read retained CAMS crops with standard-library NPY decoding."""
import ast,json,math,sqlite3,struct,time,re
from datetime import datetime,timedelta,timezone
from m4.cache import CAMPAIGN_CACHE,Cache,Key

def unpack(payload):
    if payload[:8]!=b'\x93NUMPY\x01\x00':raise ValueError('NPY version')
    size=struct.unpack('<H',payload[8:10])[0]
    meta=ast.literal_eval(payload[10:10+size].decode('latin1'))
    names=[n for n,t in meta['descr']]
    if meta['shape']!=(6,8) or meta['fortran_order'] or len(names)!=20 or any(t!='<f4' for n,t in meta['descr']):raise ValueError('NPY shape')
    if names[10:]!=[n+'_1' for n in names[:10]]:raise ValueError('masks')
    values=list(struct.iter_unpack('<20f',payload[10+size:]))
    if len(values)!=48:raise ValueError('pixel count')
    return names[:10],values

def view(path=CAMPAIGN_CACHE):
    reader=object.__new__(Cache)
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        records=[(json.loads(k),reader._get(db,Key(**json.loads(k)),time.time())) for k, in db.execute("SELECT key FROM objects WHERE source='cams-467'")]
    assets={}
    for key,r in records:
        if r and key['field']=='metadata':
            for a in json.loads(r['payload']).get('assets',[]):assets[a['name'].split('/')[-1]]=(a,r)
    frames=[]
    for key,r in records:
        tag=key['field']
        if tag not in ('20261221T12F036','20261221T12F039') or not r:continue
        a,m=assets[tag];bands,values=unpack(r['payload'])
        asset='projects/earthengine-public/assets/ECMWF/CAMS/NRT/'+tag
        if a['name']!=asset or r['rights'].get('attribution')!=asset or r['rights'].get('route')!='computePixels':raise ValueError('asset binding')
        instant=lambda v:datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(timezone.utc)
        if instant(m['receipt'])>instant(r['receipt']):raise ValueError('receipt order')
        props=a['properties'];init=props['model_initialization_datetime']
        if init!='2026-12-21T12:00:00' or props['model_initialization_hour']!=12 or props['model_forecast_hour']!=int(tag[-3:]):raise ValueError('run and lead')
        if instant(init+'Z')+timedelta(hours=props['model_forecast_hour'])!=instant(a['startTime']):raise ValueError('forecast timing')
        expected='2026-12-23T00:00:00Z' if tag.endswith('036') else '2026-12-23T03:00:00Z'
        if a['startTime']!=expected:raise ValueError('native valid time')
        if len(set(bands))!=10 or any('aerosol_optical_depth_at_' not in b for b in bands):raise ValueError('band meaning')
        native={b['id']:b['grid'] for b in a['bands']}
        if any(native[b]!=native[bands[0]] for b in bands):raise ValueError('band grids')
        if native[bands[0]]['dimensions']!={'width':901,'height':451}:raise ValueError('native dimensions')
        grid=native[bands[0]]['affineTransform']
        if grid!={'scaleX':.4,'translateX':-180.2,'scaleY':-.4,'translateY':90.2}:raise ValueError('grid')
        if not all(b in [i['id'] for i in a['bands']] for b in bands):raise ValueError('bands')
        layers=[]
        for j,band in enumerate(bands):
            cells=[]
            for i,row in enumerate(values):
                mask=row[j+10];v=row[j]
                if mask not in (0,1):raise ValueError('mask')
                if mask and (not math.isfinite(v) or v<0):raise ValueError('AOD')
                cells.append(dict(longitude=-180.2+(313+i%8+.5)*.4,latitude=90.2-(104+i//8+.5)*.4,value=v if mask else None,mask=mask))
            layers.append(dict(band=band,units='1',level='atmospheric column',wavelengthNm=int(re.search(r'at_(\d+)nm',band)[1]),species=band.split('_aerosol_optical_depth')[0],cells=cells))
        frames.append(dict(asset=tag,sourceAsset=asset,forecastHour=props['model_forecast_hour'],expires=min(r['expires'],m['expires']),usageRights={'role':r['rights'].get('role'),'terms':r['rights'].get('terms'),'store':True},valid=a['startTime'],initialization='2026-12-21T12:00:00Z',release=None,receipt=r['receipt'],digest=r['digest'],layers=layers))
    return dict(frames=frames,attribution='Copernicus Atmosphere Monitoring Service / ECMWF, via Google Earth Engine',uncertainty='Forecast AOD. Error bounds and local optical performance unknown.',sourceRequests=0)
