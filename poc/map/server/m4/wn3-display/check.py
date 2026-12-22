"""Offline comparison with private retained native records. Prints counts only."""
import copy,json,math
from importlib import import_module
from unittest.mock import patch
from m4.cache import CAMPAIGN_CACHE,Key
from m4.aurora import Reader
from m4.wn3.native import extract_native
m=import_module('m4.wn3-display')
c=Reader(CAMPAIGN_CACHE)
r=c.get(Key(**c.catalogue(source=m.SOURCE)[0]['key']))
p=json.loads(r['payload']);native=extract_native(c)
count=0
for field,array in native['arrays'].items():
    for site,index in [('st-johns',252),('whitbourne',295)]:
        y,x=native['sites'][site]
        for member in range(64):
            for hour in range(3):
                expected=float(array[member,hour,y,x]);actual=p['fields'][field][member][hour][index]
                assert (actual is None and math.isnan(expected)) or actual==expected
                count+=1
for hour in range(3):
    d=m.view(f'2026-12-23T0{hour+1}:00:00Z')
    assert d['status']=='available'
    for index in [252,295]:assert d['cells'][index]['value']==p['fields']['total_cloud_cover'][0][hour][index]*100
# Mutate an in-memory copy only. Real cache and restricted payloads stay untouched.
class Mutated:
    def __init__(self,projection):self.projection=projection
    def catalogue(self,**kw):return c.catalogue(**kw)
    def get(self,key):
        v=c.get(key)
        return dict(v,payload=json.dumps(self.projection).encode()) if key.source==m.SOURCE else v
missing=copy.deepcopy(p);missing['fields']['total_cloud_cover'].pop()
with patch.object(m,'Reader',return_value=Mutated(missing)):
    assert m.view('2026-12-23T01:00:00Z')['status']=='unavailable'
gap=copy.deepcopy(p);gap['fields']['total_cloud_cover'][17][1][252]=None
with patch.object(m,'Reader',return_value=Mutated(gap)):
    assert m.view('2026-12-23T02:00:00Z')['cells'][252]['value'] is None
for name in ['member-+1','member-01','member-64','member--1']:
    assert m.view('2026-12-23T01:00:00Z',statistic=name)['status']=='unavailable'
print(count,'native member/site/hour/field comparisons passed; three real views; missing member and cell gaps; canonical selectors')
