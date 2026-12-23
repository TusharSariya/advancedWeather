"""Bounded cell profiles over the same qualified frames used by the Avalon map."""
from array import array
from collections import OrderedDict
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import lru_cache
import math
import sqlite3
import threading
import time
from datetime import timedelta

from m4.cache import CAMPAIGN_CACHE, CacheError
from .geometry import GRIDS, frame_grid_version, geometry_at
from .range_cache import MemoReader, catalogue, fingerprint, grid_at
from .timeline_index import stamp

UNITS = dict(cloud='%', low='%', mid='%', high='%', humidity='%',
             wind='m/s', temperature='K', precipitation='mm')
EVIDENCE = ('source', 'units', 'statistic', 'receipt', 'recordReceipt', 'initialization',
            'release', 'published', 'expires', 'intervalStart', 'intervalEnd', 'derived',
            'method', 'parentReceipts', 'parentDigests', 'parents', 'revision', 'digest',
            'missingPolicy', 'directionReason', 'unitsEvidence', 'decoderUnits')
LAYER_LIMIT = 16
PROFILE_LIMIT = 64
_layer_cache = OrderedDict()
_profile_cache = OrderedDict()
_cache_lock = threading.Lock()
# The model/field pair comes from an allowlist, so lock cardinality is fixed.
_layer_locks = {(model, field): threading.Lock() for model in ('hr', 'wn') for field in UNITS}


class InvalidCell(ValueError):
    pass


class SnapshotChanged(RuntimeError):
    pass


@dataclass
class Layer:
    expiry: float
    frames: list


def _remember(cache, key, value, cap):
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > cap:
        cache.popitem(last=False)


@lru_cache(maxsize=len(GRIDS))
def cell_columns(version):
    geometry = geometry_at(version)
    if geometry is None:
        return None
    return {cell['index']: column for column, cell in enumerate(geometry['cells'])}


def _components(cell, field):
    keys = ('value', 'u', 'v') if field == 'wind' else ('value',)
    return tuple(v if type(v) in (int, float) and math.isfinite(v) else math.nan
                 for v in (cell.get(key) for key in keys))


def _qualification(frame, valid, field, now):
    """Require exact retained identity, freshness and attached source evidence."""
    if 'why' in frame:
        return 'expired_or_missing_frame' if frame.get('authoritative') else 'missing_frame'
    try:
        if stamp(frame['valid']) != stamp(valid):
            return 'time_mismatch'
        if frame['units'] != UNITS[field] or not frame['source'] or not frame['statistic']:
            return 'unqualified_source'
        initialization = stamp(frame['initialization'])
        if initialization > stamp(valid):
            return 'time_mismatch'
        expires = frame['expires']
        if type(expires) not in (int, float) or not math.isfinite(expires):
            return 'unqualified_source'
        if expires <= now:
            return 'expired'
        times = [initialization.timestamp(), stamp(frame['receipt']).timestamp()]
        for key in ('release', 'published', 'recordReceipt'):
            if frame.get(key):
                times.append(stamp(frame[key]).timestamp())
        for parent in [*frame.get('parentReceipts', []), *frame.get('parents', [])]:
            if isinstance(parent, str):
                times.append(stamp(parent).timestamp())
            else:
                times.append(stamp(parent['receipt']).timestamp())
                if parent.get('release'):
                    times.append(stamp(parent['release']).timestamp())
        if max(times) > now:
            return 'after_cutoff'
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return 'unqualified_source'
    if field == 'precipitation':
        try:
            if (stamp(frame['intervalEnd']) != stamp(valid)
                    or stamp(frame['intervalStart']) != stamp(valid) - timedelta(hours=1)):
                return 'invalid_interval'
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            return 'invalid_interval'
    return 'available'


def _build_layer(model, field, version):
    reader = MemoReader(CAMPAIGN_CACHE)
    index = catalogue()
    # The catalogue determines the visible UTC steps and may change on expiry.
    expiry = min((stamp(row['expires']).timestamp() for row in index['records']), default=time.time() + 5)
    now = time.time()
    supported = any(g.model == model and field in g.fields for g in GRIDS.values())
    frames = []
    for valid in index['steps']:
        if not supported:
            frames.append((dict(valid=valid, status='unsupported_field'), None))
            continue
        frame = grid_at(model, field, valid, reader=reader, version=version)
        status = _qualification(frame, valid, field, now)
        if status != 'available':
            if status == 'after_cutoff':
                expiry = min(expiry, now + 1)
            frames.append((dict(valid=valid, status=status), None))
            continue
        grid = frame_grid_version(model, field, frame)
        if grid is None:
            frames.append((dict(valid=valid, status='missing_footprint'), None))
            continue
        columns = cell_columns(grid)
        size = 3 if field == 'wind' else 1
        values = array('d', [math.nan]) * (size * len(columns))
        for cell in frame['cells']:
            start = size * columns[cell['index']]
            for offset, value in enumerate(_components(cell, field)):
                values[start + offset] = value
        evidence = {key: frame[key] for key in EVIDENCE if key in frame}
        frames.append((dict(evidence, valid=valid, status='available', gridVersion=grid), values))
        expiry = min(expiry, frame['expires'])
    return Layer(expiry, frames)


def _project(layer, grid, column, field):
    frames = []
    size = 3 if field == 'wind' else 1
    for evidence, values in layer.frames:
        valid = evidence['valid']
        if values is None:
            frames.append(dict(valid=valid, status=evidence['status'], value=None))
        elif evidence['gridVersion'] != grid:
            frames.append(dict(valid=valid, status='identity_mismatch', value=None))
        else:
            value, *wind = values[size * column:size * (column + 1)]
            frame = dict(evidence, value=value if math.isfinite(value) else None)
            if frame['value'] is None:
                frame['status'] = 'masked_cell'
            if size == 3:
                frame.update(zip(('u', 'v'), (v if math.isfinite(v) else None for v in wind)))
            frames.append(frame)
    return frames


def _cell_profile(model, field, grid, cell_id, column):
    with _layer_locks[model, field]:
        version = fingerprint()
        layer_key = (version, model, field)
        key = (version, grid, cell_id, field, model)
        with _cache_lock:
            hit = _profile_cache.get(key)
            if hit and hit['expires'] > time.time():
                _profile_cache.move_to_end(key)
                return hit
            layer = _layer_cache.get(layer_key)
            if layer and layer.expiry > time.time():
                _layer_cache.move_to_end(layer_key)
        if layer is None or layer.expiry <= time.time():
            layer = _build_layer(model, field, version)
        frames = _project(layer, grid, column, field)
        result = dict(model=model, field=field, gridVersion=grid, cellId=cell_id,
                      expires=layer.expiry, frames=frames)
        if fingerprint() != version or layer.expiry <= time.time():
            raise SnapshotChanged()
        with _cache_lock:
            _remember(_layer_cache, layer_key, layer, LAYER_LIMIT)
            _remember(_profile_cache, key, result, PROFILE_LIMIT)
        return result


def cell_profile(model, field, grid, cell_id):
    if (type(grid) is not str or grid not in GRIDS or model != GRIDS[grid].model
            or type(field) is not str or field not in UNITS or type(cell_id) is not int
            or not 0 <= cell_id < 2540 * 1290):
        raise InvalidCell()
    columns = cell_columns(grid)
    if columns is None:
        # A missing cold geometry probe cannot qualify a client-supplied cell.
        cell_columns.cache_clear()
        raise SnapshotChanged()
    if cell_id not in columns:
        raise InvalidCell()
    try:
        return _cell_profile(model, field, grid, cell_id, columns[cell_id])
    except SnapshotChanged:
        return _cell_profile(model, field, grid, cell_id, columns[cell_id])


def member_profile(data):
    """Project one native member or a separately selected local statistic."""
    import re
    from m4.cache import utc
    from m4.wn3 import FIELDS
    from m4.wn3.trajectories import _hour
    from .range_cache import MEMBER_CELLS, MEMBER_RUN, query_member_paths

    if type(data) is not dict or data.keys() != {
        'cache', 'run', 'revision', 'cutoff', 'cellIds', 'field', 'member', 'statistic', 'start', 'end'
    }:
        raise InvalidCell()
    cache, run, revision, cutoff, cells, field, member, statistic, start, end = (
        data[k] for k in ('cache', 'run', 'revision', 'cutoff', 'cellIds', 'field',
                          'member', 'statistic', 'start', 'end')
    )
    if (cache not in ('expanded', 'original') or field not in FIELDS
            or statistic not in ('member', 'mean') or type(member) is not int or not 0 <= member < 64
            or type(cells) is not list or not 1 <= len(cells) <= 2
            or any(type(c) is not int or c not in MEMBER_CELLS for c in cells)
            or len(set(cells)) != len(cells)
            or any(type(t) is not str or not 20 <= len(t) <= 32 for t in (run, cutoff, start, end))
            or type(revision) is not str or not re.fullmatch(r'[0-9a-f]{64}', revision)):
        raise InvalidCell()
    try:
        run, start, end = (_hour(t).isoformat() for t in (run, start, end))
        cutoff = utc(cutoff)
    except (ValueError, OverflowError):
        raise InvalidCell() from None
    if (cache == 'original' and run != MEMBER_RUN
            or not timedelta(0) <= stamp(end) - stamp(start) < timedelta(hours=360)
            or stamp(cutoff).timestamp() > time.time()):
        raise InvalidCell()
    result = query_member_paths(cache, run=run, revision=revision, cutoff=cutoff,
                                cell_ids=cells, fields=[field], start=start, end=end)
    expires = result['expires']
    if isinstance(expires, str):
        expires = stamp(expires).timestamp()
    expired = expires is not None and expires <= max(time.time(), stamp(cutoff).timestamp())
    frames = []
    for i, valid in enumerate(result['valid']):
        samples = []
        for j, cell in enumerate(cells):
            value = result['values'][member][i][0][j]
            reason = result['gap_reasons'][member][i][0][j]
            if statistic == 'mean':
                values = [path[i][0][j] for path in result['values']]
                gaps = [path[i][0][j] for path in result['gap_reasons']]
                reason = next((gap for gap in gaps if gap), None)
                if reason and any(gap is None for gap in gaps):
                    reason = 'incomplete_ensemble'
                value = None if reason else math.fsum(values) / len(values)
            if expired:
                value, reason = None, 'expired_parent'
            samples.append(dict(cellId=cell, value=value, masked=reason is not None, reason=reason))
        frames.append(dict(valid=valid, samples=samples))
    return dict(model='WeatherNext 3', cache=cache, run=run, revision=revision, cutoff=cutoff,
                field=field, units=result['units'][field], member=member, statistic=statistic,
                expires=expires, frames=frames)


class _ImmutableDirectionReader(MemoReader):
    @contextmanager
    def transaction(self):
        uri = self.path.as_uri() + '?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute('PRAGMA query_only=ON')
            yield db


def _directional_frame(valid):
    """Read the campaign projection from a stable, local SQLite database."""
    from .hr_full import grid_at as retained_frame

    version = fingerprint()
    if version[0] is None or version[1] is not None:
        return dict(why='A stable retained snapshot is unavailable')
    frame = retained_frame('cloud', valid, reader=_ImmutableDirectionReader(CAMPAIGN_CACHE))
    if fingerprint() != version:
        return dict(why='Retained snapshot changed during inspection')
    return frame or dict(why='No retained frame for the exact UTC instant')


def directional_profile(spec, valid, mode, *, now=None, terrain=None):
    """Join one target bearing and qualified total-cloud frame at the exact UTC."""
    from datetime import datetime, timezone
    from .event_geometry import utc
    from .geometry import CONTEXT_DISTANCE_M, bearing_cells, directional_position, horizon_trace

    now = datetime.now(timezone.utc) if now is None else now
    when = utc(valid)
    cutoff = min(utc(spec.cutoff_utc), when, now)
    position, position_gap = directional_position(spec, valid, mode, now)
    if spec.setup_utc and when < utc(spec.setup_utc):
        position, position_gap = None, 'Selected instant is before setup is complete.'
    horizon = horizon_trace(spec.site, spec.target, valid, position, terrain)
    cloud = dict(model='HRDPS', field='total cloud cover', units='%', role='context',
                 interception='unknown', status='missing_direction', overhead=None,
                 cells=[], distance_m=CONTEXT_DISTANCE_M, evidence=None)
    result = dict(horizon=horizon, position_gap=position_gap, cloud=cloud,
                  effective_weather_cutoff_utc=cutoff.isoformat())
    if position is None:
        return result

    try:
        frame = _directional_frame(valid)
    except (OSError, CacheError, sqlite3.Error):
        frame = dict(why='Retained forecast unavailable')
    status = _qualification(frame, valid, 'cloud', cutoff.timestamp())
    if status == 'available' and frame['expires'] <= now.timestamp():
        status = 'expired'
    cloud['status'] = status
    if status != 'available':
        return result
    if (frame.get('source'), frame.get('field'), frame.get('statistic')) != ('HRDPS', 'cloud', 'deterministic'):
        cloud['status'] = 'unqualified_source'
        return result
    grid = frame_grid_version('hr', 'cloud', frame)
    if grid is None:
        cloud['status'] = 'missing_footprint'
        return result
    try:
        anchor, gap, segments = bearing_cells(frame['cells'], spec.site, position['azimuth_deg'])
    except ValueError:
        cloud['status'] = 'invalid_footprint'
        return result

    values = {cell['index']: cell.get('value') for cell in frame['cells']}

    def sample(cell_id, gap):
        value = values.get(cell_id)
        if gap is None and (type(value) not in (int, float) or not 0 <= value <= 100):
            gap = 'masked_cell'
        return dict(cell_id=cell_id, cloud_percent=value if gap is None else None, gap=gap)

    cloud.update(overhead=sample(anchor, gap),
                 cells=[segment | sample(segment['cell_id'], segment['gap']) for segment in segments],
                 evidence={key: frame[key] for key in EVIDENCE if key in frame},
                 grid_version=grid)
    return result
