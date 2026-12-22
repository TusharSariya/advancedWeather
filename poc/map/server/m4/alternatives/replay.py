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
            regional_key=replace(KEY,field='tcc-regional')
            regional_present=db.execute('SELECT 1 FROM objects WHERE key=?',(regional_key.identity(),)).fetchone() is not None
            derived = reader._get(db, regional_key if regional_present else replace(KEY,field='tcc-points'), time.time())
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
        if not regional_present:
            result['regional']=[]
            result['regionalStatus']='not-projected'
            return result
        import math
        cells=result['regional']
        expected={(round(lat/4,2),round(lon/4,2)) for lat in range(184,197) for lon in range(-220,-203)}
        if len(cells)!=221 or {(c['lat'],c['lon']) for c in cells}!=expected or result['spacingDegrees']!=0.25:
            raise ValueError('regional coverage mismatch')
        if any(c['value'] is not None and (type(c['value']) not in (int,float) or not math.isfinite(c['value']) or not 0<=c['value']<=100) for c in cells):
            raise ValueError('invalid regional value')
        return result
    except Exception:
        return {'status':'unavailable-or-malformed','points':[]}
