"""Non-mutating M4 cache access for API consumers."""
from contextlib import contextmanager
import json
import sqlite3
import time
from datetime import datetime
# Legacy cache uses the top-level m4 import when launched as a package.
import sys
import importlib
sys.modules.setdefault('m4', importlib.import_module(__package__.rsplit('.', 1)[0]))
from ..cache import Cache, CAMPAIGN_CACHE, Key
try:
    from ...extensions.m3_packages import number
except ImportError:
    from extensions.m3_packages import number

class ReadOnlyCache(Cache):
    def __init__(self, path=CAMPAIGN_CACHE):
        from pathlib import Path
        self.path = Path(path).absolute()
    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        try:
            db.execute('BEGIN')
            yield db
        finally:
            db.rollback()
            db.close()

def read(key, cutoff, cache=None, now=None):
    if key.source not in ('wn3','hrdps','rdps-astro','aviation','eccc-hourly'):
        raise ValueError('source')
    result = (cache or ReadOnlyCache()).get(key, cutoff=cutoff, now=time.time() if now is None else now)
    if result is None:
        raise ValueError('unavailable')
    if result['rights'].get('display_schema') != 'm4-weather-v1':
        raise ValueError('display rights')
    raw = json.loads(result['payload'])
    if raw['units'] not in ('%', 'K', 'm/s', 'm', 'Pa', 'kg/m²'):
        raise ValueError('units')
    cells = []
    for c in raw['cells']:
        if type(c['index']) is not int or c['index'] < 0 or not number(c['lat']) or not -90 <= c['lat'] <= 90 or not number(c['lon']) or not -180 <= c['lon'] <= 180 or (c['value'] is not None and not number(c['value'])):
            raise ValueError('cell')
        cells.append({k:c[k] for k in ('index','lat','lon','value')})
    if len({c['index'] for c in cells}) != len(cells):
        raise ValueError('duplicate')
    return {'key': key.normalized(), 'cutoffUtc': cutoff, 'fullReceiptUtc': result['receipt'], 'units':raw['units'], 'cells':cells, 'sites':{k:v for k,v in raw.get('sites',{}).items() if k in ('stjohns','whitbourne') and type(v) is int}, 'digest':result['digest'], 'ageSeconds':max(0,(datetime.fromisoformat(cutoff.replace('Z','+00:00'))-datetime.fromisoformat(result['receipt'].replace('Z','+00:00'))).total_seconds()), 'missingCount':sum(c['value'] is None for c in cells)}

def budget_snapshot(path=None):
    from ..budget import CAMPAIGN_PATH, TOTAL_BYTES, TOTAL_MINOR
    from pathlib import Path
    path = Path(path or CAMPAIGN_PATH)
    try:
        if path.with_suffix('.initialized').read_text() != str(path.stat().st_ino):
            raise ValueError()
        with sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True) as db:
            db.execute('BEGIN')
            if db.execute('PRAGMA user_version').fetchone()[0] != 45701:
                raise ValueError()
            requests, size, cost = db.execute('SELECT count(*), coalesce(sum(bytes),0), coalesce(sum(cost),0) FROM entries').fetchone()
            pending = db.execute("SELECT count(*) FROM entries WHERE state!='complete'").fetchone()[0]
        return dict(status='available',providerRequests=requests,providerBytes=size,spend=cost/100,currency='USD',pendingReservations=pending,remainingBytes=TOTAL_BYTES-size,remainingMinor=TOTAL_MINOR-cost)
    except Exception:
        return dict(status='unknown',providerRequests=None,providerBytes=None,spend=None,currency='USD')

def catalogue(cutoff, cache=None):
    cache = cache or ReadOnlyCache()
    items=[]
    with cache.transaction() as db:
        keys=db.execute('SELECT key FROM objects ORDER BY key LIMIT 1000').fetchall()
    for (raw,) in keys:
        try:
            item=read(Key(**json.loads(raw)),cutoff,cache)
            items.append({k:v for k,v in item.items() if k not in ('cells','sites')})
        except Exception:
            continue
    return items

def preflight(keys, cutoff, cache=None):
    if not isinstance(keys,list) or not 1 <= len(keys) <= 100:
        raise ValueError('bounded set required')
    missing=[]
    for raw in keys:
        key=Key(**raw)
        key.normalized()
        try: read(key,cutoff,cache)
        except Exception: missing.append(key.normalized())
    return dict(requested=len(keys),cached=len(keys)-len(missing),missingSubset=missing,admitted=False,reason='Acquisition disabled; no provider calls')
