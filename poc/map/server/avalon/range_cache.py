"""Offline forecast frames and coverage from retained source captures."""
import json, math, time, sqlite3
from collections import OrderedDict
from functools import lru_cache
from datetime import datetime,timedelta,timezone
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key,CacheError
from .timeline_index import build_index
SOURCE='wx654-frames'
ANCHOR='2026-12-22T22:00:00Z'
def fingerprint():
    paths = (CAMPAIGN_CACHE, CAMPAIGN_CACHE.with_name(CAMPAIGN_CACHE.name + '-wal'))
    signatures = []
    for path in paths:
        try:
            stat = path.stat()
            signatures.append((stat.st_ino, stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            signatures.append(None)
    return tuple(signatures)

@lru_cache(maxsize=8)
def metadata(source,version):
    return rows(Reader(CAMPAIGN_CACHE),source)

class MemoReader(Reader):
    """Reuse verified parent records over a bounded local profile build."""

    def __init__(self, path):
        super().__init__(path)
        self.memo = OrderedDict()
        self.pages = {}
        self.bytes = 0

    def get(self, key):
        ident = key.identity()
        if ident in self.memo:
            self.memo.move_to_end(ident)
            hit = self.memo[ident]
            return hit if hit is None or hit['expires'] > time.time() else None
        record = super().get(key)
        self.memo[ident] = record
        if record is not None:
            self.bytes += len(record['payload'])
        while len(self.memo) > 32 or self.bytes > 32 * 1024 * 1024:
            _, evicted = self.memo.popitem(last=False)
            if evicted is not None:
                self.bytes -= len(evicted['payload'])
        return record

    def catalogue(self, *, source, limit=100, after=None):
        identity = (source, limit, after)
        if identity not in self.pages:
            self.pages[identity] = super().catalogue(source=source, limit=limit, after=after)
        return self.pages[identity]

def rows(reader,source):
    result=[];after=None
    while True:
        batch=reader.catalogue(source=source,after=after)
        result.extend(batch)
        if len(batch)<100:return result
        r=batch[-1];after=r['cursor']
@lru_cache(maxsize=2)
def frame_candidates(version):
    candidates = {}
    for row in metadata(SOURCE, version):
        key = row['key']
        identity = (key['member'], key['field'], datetime.fromisoformat(key['valid']))
        candidates.setdefault(identity, []).append(row)
    for group in candidates.values():
        group.sort(key=lambda row: row['key']['initialization'], reverse=True)
    return candidates


def grid_at(model,field,valid,*,reader=None,version=None):
    if model=='hr':
        from .hr_full import grid_at as full
        result=full(field,valid,reader=reader)
        if result is not None:return result
    reader = reader if reader is not None else Reader(CAMPAIGN_CACHE)
    try:
        instant=datetime.fromisoformat(valid.replace('Z','+00:00'))
        if instant.tzinfo is None:raise ValueError()
        native_hour=instant in {datetime(2026,12,23,h,tzinfo=timezone.utc) for h in (1,2,3)}
        native_result = None
        if model=='wn' and (field=='precipitation' or (native_hour and field in ('temperature','humidity'))):
            if field=='precipitation':from .wn_precip import grid_at as native
            else:from .wn_humidity import grid_at as native
            native_result=native(field,valid,reader=reader)
            if 'why' not in native_result:
                return native_result
        version = fingerprint() if version is None else version
        candidates = frame_candidates(version).get((model, field, instant), ())
        for row in candidates:
            r=reader.get(Key(**row['key']))
            if r is None:continue
            d=json.loads(r['payload'])
            parents=[reader.get(Key(**k)) for k in d['parentKeys']]
            if any(p is None for p in parents):continue
            result={k:v for k,v in d.items() if k!='parentKeys'}
            if datetime.fromisoformat(d['valid']) != instant or datetime.fromisoformat(d['initialization']) != datetime.fromisoformat(r['key']['initialization']):
                continue
            result.update(
                expires=min(d['expires'], r['expires'], *(p['expires'] for p in parents)),
                release=r['key']['release'], revision=r['key']['revision'], digest=r['digest'],
                recordReceipt=r['receipt'],
                parentReceipts=[dict(field=p['key']['field'].split('/res_0p1/')[-1].split('/c/')[0],
                                     receipt=p['receipt'], role='forecast source chunk',
                                     release=p['key']['release'], digest=p['digest']) for p in parents],
            )
            if field=='humidity':
                result.update(derived=True,method='Bolton 1980 over liquid water, applied to provider mean temperature and dew point; -35..35 C domain')
            if field=='wind':
                result.update(statistic='provider mean wind vector',method='Speed is magnitude of the provider mean U/V vector')
            return result
        if native_result is not None:
            return native_result
        if model=='hr':
            if field=='precipitation':
                from .hr_precip import grid_at as native
                return native(field,valid,reader=reader)
            from .hr_surface import grid_at as native
            return native(field,valid,cache=reader)
        return dict(why='No retained frame for this model and time')
    except (ValueError,KeyError,TypeError,CacheError,sqlite3.Error,OSError):return dict(why='Retained frame unavailable')
@lru_cache(maxsize=2)
def catalogue_records(version):
    reader=MemoReader(CAMPAIGN_CACHE);records=[]
    for row in rows(reader,SOURCE):
        r=reader.get(Key(**row['key']))
        if r is None:continue
        d=json.loads(r['payload']);k=row['key']
        if any(reader.get(Key(**p)) is None for p in d['parentKeys']):continue
        rec=dict(model=k['member'],field=k['field'],statistic='mean',grid='avalon',source=d['source'],initialization=k['initialization'],revision=r['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(r['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']])
        if k['field']=='precipitation':rec['intervals']={k['valid']:[d['intervalStart'],d['intervalEnd']]}
        if k['member']=='wn':
            cells={c['index']:c for c in d.get('cells',[])}
            rec['pointValues']=[cells.get(d.get('sites',{}).get(n),{}).get('value') for n in ('stjohns','whitbourne')]
        records.append(rec)
    for row in rows(reader,'wx652-wn3-precipitation'):
        k=row['key'];d=grid_at('wn','precipitation',k['valid'],reader=reader,version=version)
        if 'why' in d:continue
        cells={c['index']:c for c in d.get('cells',[])}
        records.append(dict(model='wn',field='precipitation',statistic='mean',grid='avalon',pointValues=[cells.get(d['sites'].get(n),{}).get('value') for n in ('stjohns','whitbourne')],source=d['source'],initialization=d['initialization'],revision=row['digest'],receipt=d['receipt'],expires=datetime.fromtimestamp(d['expires'],timezone.utc).isoformat(),ready=True,validTimes=[k['valid']],cachedTimes=[k['valid']],intervals={k['valid']:[d['intervalStart'],d['intervalEnd']]}))
    native_rows=rows(reader,'HRDPS')
    existing={(r['key']['field'],r['key']['valid']):r for r in native_rows if r['key']['region']=='full-grid' and r['key']['initialization']=='2026-12-22T00:00:00+00:00' and r['key']['member']=='deterministic' and r['key']['geometry']=='hrdps-continental'}
    for (code,valid),r in existing.items():
        field={'RH':'humidity','TMP':'temperature','WIND':'wind','APCP':'precipitation'}.get(code)
        if not field:continue
        parents=[r]
        if field=='wind':
            direction=existing.get(('WDIR',valid))
            if direction:parents.append(direction)
        if field=='precipitation':
            previous=(datetime.fromisoformat(valid)-timedelta(hours=1)).isoformat()
            start=existing.get(('APCP',previous))
            if not start:continue
            parents.append(start)
        # Capture metadata indexes candidate frames. The grid adapter qualifies values on request.
        rec=dict(model='hr',field=field,statistic='deterministic',grid='avalon',source='HRDPS',initialization=r['key']['initialization'],revision=r['digest'],receipt=max(p['receipt'] for p in parents),expires=datetime.fromtimestamp(min(p['expires'] for p in parents),timezone.utc).isoformat(),ready=True,validTimes=[valid],cachedTimes=[valid],qualification='Native decoder runs on frame request')
        if field=='precipitation':rec['intervals']={valid:[previous,valid]}
        records.append(rec)
    from .hr_full import records as full_records
    records.extend(full_records())
    return records

def catalogue(anchor=ANCHOR,cutoff=None,now=None):
    now=now or datetime.now(timezone.utc).isoformat();cutoff=cutoff or now
    return build_index(catalogue_records(fingerprint()),anchor=anchor,cutoff=cutoff,now=now)


# Public-town cells in the canonical res_0p1 namespace. The existing Avalon
# summary crop uses a different flat-index scheme.
MEMBER_CELLS = (4956673, 4949464)
MEMBER_RUN = '2026-12-22T00:00:00+00:00'
MEMBER_START = '2026-12-23T01:00:00+00:00'
MEMBER_END = '2026-12-23T03:00:00+00:00'
REPLAY_START = '2026-12-23T00:00:00+00:00'


def original_member_selection():
    from m4.wn3 import FIELDS

    return dict(run=MEMBER_RUN, cell_ids=MEMBER_CELLS, fields=FIELDS,
                start=MEMBER_START, end=MEMBER_END)


def member_coverage():
    """List explicit pins without exporting raw parent references or geometry."""
    from m4.wn3.expanded import ExpandedIndex

    snapshots = []
    try:
        with ExpandedIndex() as index:
            for row in index.snapshots():
                leads = row['available_leads']
                if not leads or {c['id'] for c in row['cells']} != set(MEMBER_CELLS):
                    continue
                run = datetime.fromisoformat(row['run'])
                snapshots.append(dict(cache='expanded', run=row['run'], revision=row['revision'],
                                      cutoff=row['receipt'], expires=row['expires'], leads=leads,
                                      start=(run + timedelta(hours=min(leads))).isoformat(),
                                      end=(run + timedelta(hours=max(leads))).isoformat()))
    except (OSError, ValueError, sqlite3.Error):
        pass
    try:
        original = original_member_selection()
        with original_member_index() as index:
            revision = index.stage(**original)
            result = index.query(**original, revision=revision, cutoff=datetime.now(timezone.utc).isoformat())
        if result['receipt'] and result['expires'] and result['counts']['present']:
            leads = [lead for i, lead in enumerate(result['leads'])
                     if any(not mask for path in result['masks'] for field in path[i] for mask in field)]
            snapshots.append(dict(cache='original', run=MEMBER_RUN, revision=revision,
                                  cutoff=result['receipt'], expires=result['expires'],
                                  leads=leads, start=REPLAY_START, end=MEMBER_END))
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        pass
    return dict(cellIds=MEMBER_CELLS, snapshots=snapshots)


def original_member_index():
    from m4.wn3.trajectories import TrajectoryIndex

    return TrajectoryIndex(Reader(CAMPAIGN_CACHE))


def query_member_paths(cache, **selection):
    """Read the selected index at the supplied pin. Never choose another source."""
    if cache == 'expanded':
        from m4.wn3.expanded import ExpandedIndex

        with ExpandedIndex() as index:
            return index.query(**selection)

    with original_member_index() as index:
        index.stage(**original_member_selection())
        return index.query(**selection)
