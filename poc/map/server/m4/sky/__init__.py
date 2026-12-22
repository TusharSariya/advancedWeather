"""Read-only bundled static evidence; no filesystem writes or acquisition."""
import hashlib
import json
import sqlite3
from m4.cache import CacheError
from functools import lru_cache
from extensions.track import ROOT, SITES, parse_track, utc


@lru_cache(maxsize=2)
def bundled(site):
    raw = (ROOT / (SITES[site][0] + '.json')).read_bytes()
    return parse_track(site, json.loads(raw)), hashlib.sha256(raw).hexdigest()


def sample(site, valid, target='jupiter'):
    if site in SITES and target in ('sun','moon'):
        from .retained import sample as retained
        try:
            return retained(site,utc(valid),target)
        except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, sqlite3.Error, CacheError):
            return dict(status='unavailable',reason='retained source missing, expired or invalid',record=None)
    if site not in SITES or target != 'jupiter':
        return dict(status='unavailable', reason='unsupported site or target; no qualified retained elements', record=None)
    key = utc(valid)
    hits = bundled.cache_info().hits
    rows, digest = bundled(site)
    record = rows.get(key)
    return dict(status='ready' if record else 'unavailable',
                reason=None if record else 'no exact computed sample', record=record,
                cacheHit=bundled.cache_info().hits > hits, contentSHA256=digest,
                initializationUTC=None,
                cacheScope='read-only bundled static records; process memoization; no forecast initialization')
