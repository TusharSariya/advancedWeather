"""Independent retained source registration, heights, wrap and void assertions."""
import copy
import json
from export import ROOT, export, module
rows=export()
assert [(r['latitude'],r['longitude']) for r in rows]==[(47.56,-52.71),(47.42,-53.55)]
raw=json.loads((ROOT/'docs/experiments/20-elevation-coverage/observed.json').read_text())
c=rows[0]['terrain_cell']
for role,key in [('dtm','ground_m'),('dsm','surface_m')]:
 s=next(s for s in raw['samples'] if s['item']==c['item_id'] and s['role']==role and (s['lat'],s['lon'])==(47.56,-52.71))
 assert s['valid'][5][5] and c[key]==s['values'][5][5]
assert rows[1]['terrain_cell'] is None
coarse=module('coarse','docs/experiments/21-horizon-mask/coarse.py')
p=json.loads((ROOT/'docs/experiments/21-horizon-mask/coarse-profiles.json').read_text())
for r in rows:
 original=p[r['site']]
 assert len(r['bearings'])==48
 assert r['bearings'][0][1]==original['response']['outputs']['horizon_profile'][0]['H_hor']
 for mutate in ['coordinate','void']:
  bad=copy.deepcopy(original)
  if mutate=='coordinate':bad['response']['inputs']['location']['latitude']+=0.01
  else:bad['response']['outputs']['horizon_profile'][1]['H_hor']=None
  try:coarse.normalized(bad,r['site'])
  except (ValueError,TypeError):pass
  else:raise AssertionError('bad input accepted')
assert json.loads((ROOT/'poc/map/web/src/extensions/m4-terrain/evidence.json').read_text())==rows
print('PASS exact anchors, source heights, missing coverage, azimuth registration, malformed inputs, deterministic export')
