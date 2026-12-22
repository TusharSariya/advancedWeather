"""Local radiance inspection using retained native samples."""
import ast,json,math,struct
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key
SITES={'st-johns':(-52.71,47.56),'whitbourne':(-53.55,47.42)}
BANDS={'daily':['DNB_BRDF_Corrected_NTL','Gap_Filled_DNB_BRDF_Corrected_NTL','Latest_High_Quality_Retrieval','Mandatory_Quality_Flag','Snow_Flag','QF_Cloud_Mask'],'monthly':['avg_rad','cf_cvg'],'annual':['median_masked','cf_cvg','cvg']}
def decode(b,bands):
 if b[:8]!=b'\x93NUMPY\x01\x00':raise ValueError('NPY')
 n=struct.unpack_from('<H',b,8)[0];h=ast.literal_eval(b[10:10+n].decode('ascii'))
 if h['shape']!=(49,49) or h['fortran_order'] or [x[0] for x in h['descr']]!=bands+[x+'_1' for x in bands]:raise ValueError('layout')
 types={'<f8':'d','<f4':'f','|u1':'B','<u2':'H'}
 fmt='<'+''.join(types[x[1]] for x in h['descr']);size=struct.calcsize(fmt)
 if len(b)!=10+n+2401*size:raise ValueError('length')
 return [dict(zip([x[0] for x in h['descr']],v)) for v in struct.iter_unpack(fmt,b[10+n:])]
def sector(site,product,day,bearing=0):
 if site not in SITES or product not in BANDS or not math.isfinite(bearing):raise ValueError('selection')
 bearing%=360;c=Reader(CAMPAIGN_CACHE);rows=c.catalogue(source='viirs-'+product+'-404')
 def get(field):
  keys=[r['key'] for r in rows if r['key']['field']==field and r['key']['valid'][:10]==day]
  if len(keys)!=1:raise ValueError('record')
  r=c.get(Key(**keys[0]))
  if not r:raise ValueError('expired')
  return r
 m=get('metadata');r=get(site+'-'+day);asset=json.loads(m['payload'])['assets'][0]
 expected={'daily':'NASA/VIIRS/002/VNP46A2/','monthly':'NOAA/VIIRS/DNB/MONTHLY_V1/VCMCFG/','annual':'NOAA/VIIRS/DNB/ANNUAL_V22/'}[product]+day.replace('-','_' if product=='daily' else '')
 if asset['id']!=expected or asset['startTime'][:10]!=day:raise ValueError('date')
 tr=asset['bands'][0]['grid']['affineTransform'];dx=tr['scaleX'];dy=tr['scaleY']
 if asset['bands'][0]['grid']['crsCode']!='EPSG:4326' or tr.get('shearX') or tr.get('shearY'):raise ValueError('grid')
 lon,lat=SITES[site];x=int((lon-tr['translateX'])/dx)-24;y=int((lat-tr['translateY'])/dy)-24
 cells=[];groups=[[] for _ in range(4)]
 for i,v in enumerate(decode(r['payload'],BANDS[product])):
  if any(not math.isfinite(v[k]) or not 0<=v[k]<=1 for k in v if k.endswith('_1')):raise ValueError('mask')
  row,col=divmod(i,49);la=tr['translateY']+(y+row+.5)*dy;lo=tr['translateX']+(x+col+.5)*dx
  p,q=map(math.radians,(lat,la));delta=math.radians(lo-lon)
  az=math.degrees(math.atan2(math.sin(delta)*math.cos(q),math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(delta)))%360
  dist=6371.0088*2*math.asin(math.sqrt(min(1,math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(delta/2)**2)))
  def val(k):return v[k] if k in v and v[k+'_1']>0 and math.isfinite(v[k]) else None
  eligible=all(val(k) is not None for k in BANDS[product])
  quality=val('Mandatory_Quality_Flag');cloud=val('QF_Cloud_Mask');snow=val('Snow_Flag')
  if product=='daily':eligible=eligible and quality==0 and snow==0 and ((int(cloud or 0)>>6)&3)==0
  else:eligible=eligible and (val('cf_cvg') or 0)>0
  age=val('Latest_High_Quality_Retrieval')
  if age is not None and (age<0 or age>=255 or age!=int(age)):age=None
  inside=abs((az-bearing+180)%360-180)<=30
  cell=dict(row=row,col=col,lat=la,lon=lo,radiance=val(BANDS[product][0]),eligible=bool(eligible),reason='accepted' if eligible else 'masked or excluded by retrieval quality',ageDays=age,quality=quality,cloudMask=cloud,snow=snow,gapFilled=val('Gap_Filled_DNB_BRDF_Corrected_NTL'),coverage=val('cf_cvg'),inSector=inside,distanceKm=dist,azimuth=az)
  cells.append(cell)
  area=6371.0088**2*abs(math.radians(dx)*(math.sin(math.radians(la+dy/2))-math.sin(math.radians(la-dy/2))))
  if inside:groups[0 if dist<2 else 1 if dist<5 else 2 if dist<10 else 3].append((cell,area))
 def summary(g):
  good=[(v,a) for v,a in g if v['eligible']];ages=[v['ageDays'] for v,a in good if v['ageDays'] is not None];weight=sum(a for v,a in good)
  return dict(total=len(g),eligible=len(good),mean=sum(v['radiance']*a for v,a in good)/weight if weight else None,ageMin=min(ages) if ages else None,ageMax=max(ages) if ages else None)
 allcells=[v for g in groups for v in g]
 return dict(site=site,product=product,day=day,bearing=bearing,source=asset['id'],units='nW/sr/cm²',receipt=max(m['receipt'],r['receipt']),expires=min(m['expires'],r['expires']),digest=r['digest'],attribution='NASA Black Marble / Earth Observation Group / Google Earth Engine',limitations='Upward satellite radiance. Local sky brightness and glare unknown. Bounded crop with partial edge coverage. Gap-filled values excluded. Terrain and source height assumptions remain unknown.',sourceRequests=0,cells=cells,bands=[dict(label=label,**summary(g)) for label,g in zip(['0-2','2-5','5-10','10+'],groups)],**summary(allcells))
