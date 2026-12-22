import json,math
from m4.lighting import SITES,decode
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key
def view(site,day):
 lon,lat=SITES[site];c=Reader(CAMPAIGN_CACHE);rows=c.catalogue(source='snow-471')
 def get(field):
  keys=[r['key'] for r in rows if r['key']['field']==field and r['key']['valid'][:10]==day]
  if len(keys)!=1:raise ValueError('record')
  r=c.get(Key(**keys[0]))
  if not r:raise ValueError('expired')
  return r
 meta=get('metadata');raw=get(site+'-'+day);a=json.loads(meta['payload'])['assets'][0]
 if a['id']!='MODIS/061/MOD10A1/'+day.replace('-','_') or a['startTime'][:10]!=day:raise ValueError('source')
 g=a['bands'][0]['grid'];tr=g['affineTransform'];dx=tr['scaleX'];dy=tr['scaleY'];radius=6371007.181
 if g['crsCode']!='SR-ORG:6974' or abs(dx-463.31271653)>.01 or abs(dy+463.31271653)>.01:raise ValueError('grid')
 x=math.floor((radius*math.radians(lon)*math.cos(math.radians(lat))-tr['translateX'])/dx)-24
 y=math.floor((radius*math.radians(lat)-tr['translateY'])/dy)-24
 bands=['NDSI_Snow_Cover','NDSI_Snow_Cover_Basic_QA','NDSI_Snow_Cover_Algorithm_Flags_QA','NDSI_Snow_Cover_Class']
 cells=[]
 for i,v in enumerate(decode(raw['payload'],bands)):
  if any(not math.isfinite(v[k]) or not 0<=v[k]<=1 for k in v if k.endswith('_1')):raise ValueError('mask')
  row,col=divmod(i,49);la=math.degrees((tr['translateY']+(y+row+.5)*dy)/radius);lo=math.degrees((tr['translateX']+(x+col+.5)*dx)/(radius*math.cos(math.radians(la))))
  def val(k):return v[k] if v[k+'_1']>0 and math.isfinite(v[k]) else None
  n,q,f,cl=[val(b) for b in bands]
  if n is not None and cl is not None:raise ValueError('conflicting class and NDSI')
  ok=n is not None and 0<=n<=100 and q in (0,1) and f is not None
  corners=[]
  for dc,dr in [(0,0),(1,0),(1,1),(0,1),(0,0)]:
   phi=(tr['translateY']+(y+row+dr)*dy)/radius
   lam=(tr['translateX']+(x+col+dc)*dx)/(radius*math.cos(phi))
   corners.append([math.degrees(lam),math.degrees(phi)])
  cells.append(dict(corners=corners,row=row,col=col,lat=la,lon=lo,ndsi=n,quality=q,flags=f,classCode=cl,eligible=ok))
 return dict(site=site,day=day,source=a['id'],receipt=max(meta['receipt'],raw['receipt']),expires=min(meta['expires'],raw['expires']),digest=raw['digest'],attribution='NASA NSIDC MODIS / Google Earth Engine',sourceRequests=0,cells=cells,center=cells[1200],limitations='Native NDSI index 0–100, no snow percentage or brightness conversion. QA 0/1 accepted; QA 2 retained separately. Cloud and night unknown. Sinusoidal native cells. Pairing with radiance requires overlapping qualified dates and cells.')
