"""Offline retained geometry, cached only in an isolated process temporary store."""
import json
import tempfile
import time
from m4.cache import Cache, Key
from extensions.track import lookup

_store = tempfile.TemporaryDirectory(prefix='m4-sky-')
_cache = Cache(_store.name + '/sky.sqlite')


def sample(site, valid, target='jupiter'):
    result = lookup(site, valid, target)
    if result['record'] is None:
        return result
    record = result['record']
    key = Key('retained-horizons', record['receivedUTC'], record['validUTC'],
              record['sourceVersion'], 'deterministic', 'azimuth-altitude',
              'topocentric', site, site)
    cached = _cache.get(key)
    hit = cached is not None
    if cached is None:
        cached = _cache.acquire(key, rights={'store': True, 'free': True},
                                expires=time.time() + 3600,
                                fetch=lambda: json.dumps(record).encode())
    return dict(status='ready', record=json.loads(cached['payload']), reason=None,
                cacheHit=hit, cacheReceiptUTC=cached['receipt'],
                cacheScope='process-temporary; retained file import; not source receipt')
