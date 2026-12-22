"""Pure UTC forecast coverage index. Callers supply integrity-checked cache metadata."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('America/St_Johns')
IDENTITY = ('model', 'field', 'statistic', 'grid', 'initialization', 'revision', 'source')


def stamp(value):
    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('Timezone required')
    return value.astimezone(timezone.utc)


def utc(value):
    return value.isoformat().replace('+00:00', 'Z')


def local(value):
    d = stamp(value).astimezone(ZONE)
    return dict(iso=d.isoformat(), zone=d.tzname(), fold=d.fold)


def build_index(records, *, anchor, cutoff, now):
    """Exclude unavailable metadata at cutoff and expired records at now.

    Each record describes one run/revision and one field/statistic/grid.
    receipt is full source receipt, including metadata. For derived fields
    parentReceipts must contain all required source receipts. validTimes is
    confirmed native coverage; cachedTimes is the qualified local subset.
    """
    a, c, n = map(stamp, (anchor, cutoff, now))
    if c > n:
        raise ValueError('Cutoff exceeds current time')
    start = a - timedelta(hours=24)
    rows, identities = [], set()
    for original in records:
        r = dict(original)
        if any(not isinstance(r.get(k), str) or not r[k] for k in IDENTITY):
            raise ValueError('Incomplete identity')
        init, receipt, expires = map(stamp, (r['initialization'], r['receipt'], r['expires']))
        parents = [stamp(v) for v in r.get('parentReceipts', [])]
        captured = max([receipt, *parents])
        published = stamp(r['published']) if r.get('published') else None
        observed = stamp(r['observationTime']) if r.get('observationTime') else None
        if init > c or captured > c or expires <= n or (published and published > c) or r.get('ready') is not True or (observed and observed > c):
            continue
        times = sorted(set(stamp(v) for v in r['validTimes']))
        cached = set(stamp(v) for v in r.get('cachedTimes', []))
        if not cached.issubset(times) or any(t < init for t in times):
            raise ValueError('Invalid coverage')
        if not times:
            continue
        r.update(initialization=utc(init), receipt=utc(captured), expires=utc(expires),
                 published=utc(published) if published else None,
                 validTimes=[utc(t) for t in times], cachedTimes=[utc(t) for t in sorted(cached)],
                 kind='forecast', parentReceipts=[utc(t) for t in parents])
        key = tuple(r[k] for k in IDENTITY)
        if key in identities:
            raise ValueError('Duplicate run revision identity')
        identities.add(key)
        intervals = r.get('intervals', {})
        for valid, bounds in intervals.items():
            lo, hi = map(stamp, bounds)
            if stamp(valid) not in times or hi != stamp(valid) or lo >= hi:
                raise ValueError('Invalid interval')
        r['intervals'] = {utc(stamp(k)): [utc(stamp(v)) for v in b] for k, b in intervals.items()}
        rows.append(r)
    end = max([a, *(stamp(t) for r in rows for t in r['validTimes'])])
    steps = sorted({start, a, end, *(stamp(t) for r in rows for t in r['validTimes'] if start <= stamp(t) <= end)})
    return dict(start=utc(start), end=utc(end), anchor=utc(a), cutoff=utc(c), now=utc(n),
                steps=[utc(t) for t in steps], local={utc(t): local(utc(t)) for t in steps}, records=rows)


def select(index, *, model, field, valid, statistic='mean', grid=None, run=None):
    """Choose latest eligible same-model run covering the exact native instant.

    Pass run explicitly for a coherent comparison or ensemble path. Never
    substitute another model, interpolate a step, or extend a short run.
    """
    t = stamp(valid)
    if t < stamp(index['start']) or t > stamp(index['end']):
        return dict(status='outside_coverage', valid=utc(t), model=model, field=field)
    eligible = [r for r in index['records'] if r['model'] == model and r['field'] == field
                and r['statistic'] == statistic and (grid is None or r['grid'] == grid)
                and (run is None or stamp(r['initialization']) == stamp(run))]
    if len({r['grid'] for r in eligible}) > 1:
        raise ValueError('Choose a grid explicitly')
    exact = [r for r in eligible if utc(t) in r['validTimes']]
    if not exact:
        inside = any(stamp(r['validTimes'][0]) <= t <= stamp(r['validTimes'][-1]) for r in eligible)
        return dict(status='missing_step' if inside else 'outside_coverage', valid=utc(t), model=model, field=field)
    exact.sort(key=lambda r: (stamp(r['initialization']), stamp(r['receipt']), r['revision']), reverse=True)
    r = exact[0]
    cached = utc(t) in r['cachedTimes']
    return dict(status='cached' if utc(t) in r['cachedTimes'] else 'uncached', valid=utc(t),
                local=local(utc(t)), **{k: r[k] for k in IDENTITY},
                receipt=r['receipt'] if cached else None, metadataReceipt=r['receipt'], published=r['published'], observationTime=r.get('observationTime'),
                parentReceipts=r['parentReceipts'], expires=r['expires'], kind='forecast',
                interval=r['intervals'].get(utc(t)), ageSeconds=(stamp(index['now'])-stamp(r['receipt'])).total_seconds() if cached else None)
