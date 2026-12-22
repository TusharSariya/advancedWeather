"""Offline retained regression and isolated adverse inputs."""
import copy,json
from unittest.mock import patch
from m4.lighting import sector
from m4.lighting import snow
from m4.aurora import Reader
from m4.cache import Key
for site in ('st-johns','whitbourne'):
 for day in ('2025-01-01','2026-01-01'):
  a=sector(site,'daily',day,0);b=sector(site,'daily',day,360)
  assert a==b and len(a['cells'])==2401
 for product,day in [('monthly','2026-04-01'),('annual','2024-01-01')]:
  assert len(sector(site,product,day)['bands'])==4
 assert len(snow.view(site,'2026-03-16')['cells'])==2401
with patch.object(Reader,'get',return_value=None):
 for fn,args in [(sector,('st-johns','daily','2026-01-01')),(snow.view,('whitbourne','2026-03-16'))]:
  try:fn(*args)
  except ValueError:pass
  else:raise AssertionError('missing accepted')
original=snow.decode
for mode in ('mask','conflict'):
 def bad(*args):
  rows=original(*args);r=rows[0]
  if mode=='mask':r['NDSI_Snow_Cover_1']=float('nan')
  else:r.update(NDSI_Snow_Cover=50,NDSI_Snow_Cover_1=1,NDSI_Snow_Cover_Class=250,NDSI_Snow_Cover_Class_1=1)
  return rows
 with patch.object(snow,'decode',bad):
  try:snow.view('whitbourne','2026-03-16')
  except ValueError:pass
  else:raise AssertionError(mode)
print('PASS real windows, wrap, missing records, malformed snow masks and conflicting class')
original_get=Reader.get
for mode in ('expired','identity'):
 def altered(self,key):
  r=original_get(self,key,now=10**11) if mode=='expired' else original_get(self,key)
  if mode=='identity' and key.field=='metadata':
   j=json.loads(r['payload']);j['assets'][0]['id']='unsupported'
   r=dict(r,payload=json.dumps(j).encode())
  return r
 with patch.object(Reader,'get',altered):
  for fn,args in [(sector,('st-johns','daily','2026-01-01')),(snow.view,('whitbourne','2026-03-16'))]:
   try:fn(*args)
   except ValueError:pass
   else:raise AssertionError(mode)
print('PASS expired cache and changed asset identity')
