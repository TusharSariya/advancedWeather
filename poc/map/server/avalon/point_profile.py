"""Bounded, read-only town profiles from qualified local adapters."""
import threading, time
from datetime import datetime, timedelta, timezone
from .range_cache import fingerprint, ANCHOR, grid_at, catalogue
_locks = {}
_catalogue_lock = threading.Lock()
_cache = {}
_point_cache = {}
_geometry = dict(latitudeOfSouthernPoleInDegrees=-36.08852, longitudeOfSouthernPoleInDegrees=245.305142, angleOfRotationInDegrees=0.0, latitudeOfFirstGridPointInDegrees=-12.302501, longitudeOfFirstGridPointInDegrees=345.17878, iDirectionIncrementInDegrees=0.0225, jDirectionIncrementInDegrees=0.0225, scanningMode=64)

def profile(model, field, fallback):
    if model not in ('wn', 'hr') or field not in ('cloud', 'low', 'mid', 'high', 'wind', 'humidity', 'temperature', 'precipitation'):
        raise ValueError('Unsupported profile')
    version = fingerprint()
    key = (model, field, version)
    with _locks.setdefault((model, field), threading.Lock()):
        hit = _cache.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        frames = []
        expiry = time.time() + 60
        with _catalogue_lock:
            index = catalogue()
        times = index['steps']
        records = [r for r in index['records'] if r['model'] == model and r['field'] == field and ('pointValues' in r)]
        for valid in times:
            try:
                native = field in ('temperature', 'humidity') and valid in ('2026-12-23T01:00:00Z', '2026-12-23T02:00:00Z', '2026-12-23T03:00:00Z')
                candidates = sorted((r for r in records if valid in r['cachedTimes']), key=lambda r: (r['initialization'], r['receipt']), reverse=True)
                if candidates and (model=='hr' or not native):
                    r = candidates[0]
                    d = dict(cells=[dict(index=i, value=v) for i, v in enumerate(r['pointValues'])], sites=dict(stjohns=0, whitbourne=1), receipt=r['receipt'], initialization=r['initialization'], statistic=r['statistic'], expires=datetime.fromisoformat(r['expires'].replace('Z', '+00:00')).timestamp())
                else:
                    from .hr_full import grid_at as full
                    d = full(field,valid) if model=='hr' else None
                    if d is None:
                        d = hr_point(field, valid) if model == 'hr' and field != 'cloud' else grid_at(model, field, valid)
            except Exception:
                d = {'why': 'Source frame unavailable'}
            if 'why' in d and not d.get('authoritative') and valid.startswith('2026-12-23T0') and (valid[12:13] in '0123'):
                try:
                    d = fallback(model, field, valid)
                except Exception:
                    d = {'why': 'Source frame unavailable'}
            cells = {c['index']: c for c in d.get('cells', [])}
            sites = d.get('sites', {})
            vals = [cells.get(sites.get(n, sites.get('st-johns') if n == 'stjohns' else None), {}).get('value') for n in ('stjohns', 'whitbourne')]
            frames.append(dict(valid=valid, values=vals, receipt=d.get('receipt'), initialization=d.get('initialization'), statistic=d.get('statistic'), why=d.get('why')))
            if isinstance(d.get('expires'), (int, float)):
                expiry = min(expiry, d['expires'])
        result = dict(model=model, field=field, frames=frames, expires=expiry)
        if len(_cache) > 16:
            _cache.clear()
        _cache[key] = (expiry, result)
        return result

def hr_point(field, valid):
    from m4.aurora import Reader
    from m4.cache import CAMPAIGN_CACHE
    from m4.hrdps import key, RUN
    import eccodes as ec, math
    from .hr_surface import FIELDS
    from .hr_precip import qualify, difference
    dt = datetime.fromisoformat(valid.replace('Z', '+00:00'))
    lead = (dt - RUN).total_seconds() / 3600
    if lead != int(lead) or not 1 <= lead <= 48:
        return {'why': 'HRDPS hour unavailable'}
    lead = int(lead)
    reader = Reader(CAMPAIGN_CACHE)
    code, level = ('APCP', 'Sfc') if field == 'precipitation' else FIELDS[field][:2]
    records = []
    values = []
    for h in [lead - 1, lead] if field == 'precipitation' else [lead]:
        r = reader.get(key(dict(field=code, level=level, lead=h)))
        if r is None:
            return {'why': 'HRDPS source missing'}
        records.append(r)
        identity = (r['digest'], code, h)
        if identity in _point_cache:
            values.append(_point_cache[identity])
            continue
        payload = r['payload']
        if payload[:4] != b'GRIB' or payload[-4:] != b'7777' or payload[7] != 2 or (int.from_bytes(payload[8:16], 'big') != len(payload)):
            raise ValueError('Malformed GRIB')
        g = ec.codes_new_from_message(payload)
        try:
            expected = dict(gridType='rotated_ll', Ni=2540, Nj=1290, dataDate=20261222, dataTime=0, endStep=h)
            if field == 'precipitation':
                names = 'edition discipline parameterCategory parameterNumber tablesVersion localTablesVersion centre typeOfLevel level stepType startStep endStep typeOfStatisticalProcessing gridType Ni Nj dataDate dataTime validityDate validityTime units'.split()
                qualify({n: ec.codes_get(g, n) for n in names}, h)
            else:
                _, level, cat, num, unit = FIELDS[field]
                expected.update(discipline=0, parameterCategory=cat, parameterNumber=num, typeOfLevel='heightAboveGround', level=10 if field == 'wind' else 2, stepType='instant', units={'wind': 'm s**-1', 'temperature': 'K', 'humidity': '%'}[field])
            if any((ec.codes_get(g, k) != v for k, v in expected.items())):
                raise ValueError('Metadata mismatch')
            target = RUN + timedelta(hours=h)
            if ec.codes_get(g, 'validityDate') != int(target.strftime('%Y%m%d')) or ec.codes_get(g, 'validityTime') != int(target.strftime('%H%M')):
                raise ValueError('Invalid forecast time')
            if any((abs(ec.codes_get(g, k) - v) > 1e-06 for k, v in _geometry.items())):
                raise ValueError('Unqualified point grid')
            missing = ec.codes_get(g, 'missingValue')
            vals = []
            decoded = ec.codes_get_values(g)
            for index in [2552475, 2494042]:
                v = float(decoded[index])
                vals.append(v if math.isfinite(v) and v != missing else None)
            values.append(vals)
            if len(_point_cache) > 128:
                _point_cache.clear()
            _point_cache[identity] = vals
        finally:
            ec.codes_release(g)
    if field == 'wind':
        direction = reader.get(key(dict(field='WDIR', level='AGL-10m', lead=lead)))
        if direction:
            records.append(direction)
    v = [difference(a, b) for a, b in zip(*values)] if field == 'precipitation' else values[0]
    return dict(cells=[dict(index=i, value=x) for i, x in enumerate(v)], sites=dict(stjohns=0, whitbourne=1), receipt=max((r['receipt'] for r in records)), expires=min((r['expires'] for r in records)), initialization=RUN.isoformat(), statistic='deterministic')
