"""Non-mutating M4 cache access for API consumers."""
from contextlib import contextmanager
import json
import sqlite3
import time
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
    if raw['units'] not in ('%', 'K', 'm/s', 'm', 'Pa'):
        raise ValueError('units')
    cells = []
    for c in raw['cells']:
        if type(c['index']) is not int or c['index'] < 0 or not number(c['lat']) or not -90 <= c['lat'] <= 90 or not number(c['lon']) or not -180 <= c['lon'] <= 180 or (c['value'] is not None and not number(c['value'])):
            raise ValueError('cell')
        cells.append({k:c[k] for k in ('index','lat','lon','value')})
    if len({c['index'] for c in cells}) != len(cells):
        raise ValueError('duplicate')
    return {'key': key.normalized(), 'cutoffUtc': cutoff, 'fullReceiptUtc': result['receipt'], 'units':raw['units'], 'cells':cells, 'sites':{k:v for k,v in raw.get('sites',{}).items() if k in ('stjohns','whitbourne') and type(v) is int}, 'digest':result['digest']}
