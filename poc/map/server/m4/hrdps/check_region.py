"""Retained-data integration check, no acquisition."""
from datetime import datetime,timezone
from .regional import region
from . import plan,key
now=datetime.now(timezone.utc).isoformat()
for item in plan():
 if item['field']=='APCP':continue
 r=region(item['field'],key(item).valid,now)
 assert len(r['cells'])==165
 assert all(46.8<=c['lat']<=48 and -54.2<=c['lon']<=-52.6 for c in r['cells'])
 assert all(c['value'] is None or isinstance(c['value'],float) for c in r['cells'])
 print(item['field'],item['lead'],len(r['cells']))
for field,valid,cutoff in [('APCP',key(plan()[0]).valid,now),('TMP',key(plan()[0]).valid,'2020-01-01T00:00:00Z')]:
 try:region(field,valid,cutoff)
 except ValueError:pass
 else:raise AssertionError('invalid selection accepted')
