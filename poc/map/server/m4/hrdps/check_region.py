"""Retained-data integration check, no acquisition."""
from datetime import datetime,timezone
from .regional import region, project
from m4.cache import Cache,CAMPAIGN_CACHE
import tempfile,sqlite3
from pathlib import Path
work=tempfile.TemporaryDirectory()
path=Path(work.name)/"cache.sqlite"
with sqlite3.connect(CAMPAIGN_CACHE.as_uri()+"?mode=ro",uri=True) as source, sqlite3.connect(path) as target:source.backup(target)
cache=Cache(path)
project(cache)
from . import plan,key
now=datetime.now(timezone.utc).isoformat()
for item in plan():
 if item['field']=='APCP':continue
 r=region(item['field'],key(item).valid,datetime.now(timezone.utc).isoformat(),cache)
 assert len(r['cells'])==165
 assert all(46.8<=c['lat']<=48 and -54.2<=c['lon']<=-52.6 for c in r['cells'])
 assert all(c['value'] is None or isinstance(c['value'],float) for c in r['cells'])
 print(item['field'],item['lead'],len(r['cells']))
for field,valid,cutoff in [('APCP',key(plan()[0]).valid,now),('TMP',key(plan()[0]).valid,'2020-01-01T00:00:00Z')]:
 try:region(field,valid,cutoff,cache)
 except ValueError:pass
 else:raise AssertionError('invalid selection accepted')
import json
from .regional import derived
item=plan()[0]
with cache.transaction() as db:
 db.execute('UPDATE objects SET payload=? WHERE key=?',(b'{}',derived(item).identity()))
from m4.cache import CacheError
try:region(item['field'],key(item).valid,datetime.now(timezone.utc).isoformat(),cache)
except CacheError:pass
else:raise AssertionError('corrupted derived record accepted')
