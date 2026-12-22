def read_replay(path):
    """Exact read-only cache lookup, using shared integrity and permission checks."""
    import sqlite3
    import json
    import time
    from dataclasses import replace
    from m4.cache import Cache
    from m4.alternatives.project import KEY
    if not path.is_file():
        return {'status': 'missing', 'points': []}
    try:
        reader = object.__new__(Cache)
        with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
            raw = reader._get(db, KEY, time.time())
            derived = reader._get(db, replace(KEY, field='tcc-points'), time.time())
        if raw is None or derived is None:
            return {'status':'missing-or-stale','points':[]}
        result = json.loads(derived['payload'])
        if (result.get('rawDigest') != raw['digest'] or result.get('rawKey') != KEY.normalized()
                or result.get('receipt') != raw['receipt'] or result.get('valid') != KEY.valid
                or result.get('initialization') != KEY.initialization or result.get('release') is not None
                or result.get('member') != KEY.member or result.get('status') != 'retained-capture'
                or derived['rights'] != raw['rights'] or derived['expires'] > raw['expires']):
            raise ValueError('projection identity mismatch')
        points=result['points']
        if len(points)!=2 or {p['site'] for p in points}!={'st-johns','whitbourne'}:
            raise ValueError('paired anchors required')
        return result
    except Exception:
        return {'status':'unavailable-or-malformed','points':[]}
