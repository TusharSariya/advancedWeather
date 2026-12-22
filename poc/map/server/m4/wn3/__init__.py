"""Offline canonical WN3 paired-site extraction; never opens remote stores."""
from pathlib import Path

FIELDS = ('total_cloud_cover', 'low_cloud_cover', 'medium_cloud_cover',
          'high_cloud_cover', 'temperature_2m', 'dewpoint_temperature_2m',
          'u_component_of_wind_10m', 'v_component_of_wind_10m')
SITES = ((47.56, 307.29), (47.42, 306.45))


def chunk_range(offset, length, *, object_size, index_start, index_end, cap):
    """Inclusive Range from a decoded shard index; reject fill/malformed offsets."""
    if any(type(v) is not int for v in (offset, length, object_size, index_start, index_end, cap)):
        raise ValueError('integer offsets required')
    end = offset + length - 1
    if not (0 <= index_start <= index_end < object_size and 0 <= offset <= end < object_size
            and 0 < length <= cap and (end < index_start or offset > index_end)):
        raise ValueError('missing, oversized or overlapping chunk')
    return offset, end


def extract(path, *, init_index, expected_init, expected_members, expected_leads,
            sentinel_present, release_utc, receipt_utc):
    """Read a complete local Zarr res_0p1 group, preserving native member order.

    Caller must supply decoded coordinate expectations from reviewed metadata.
    No fabricated release time and no automatic latest-run fallback.
    """
    import numpy as np
    import zarr
    from datetime import datetime, timedelta
    for value in (release_utc, receipt_utc):
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.utcoffset() != timedelta(0):
            raise ValueError('UTC timestamps required')
    if datetime.fromisoformat(release_utc.replace('Z', '+00:00')) > datetime.fromisoformat(receipt_utc.replace('Z', '+00:00')):
        raise ValueError('release after receipt')
    root = Path(path).resolve(strict=True)
    group = zarr.open_group(store=zarr.storage.LocalStore(root, read_only=True), mode='r')
    if sentinel_present is not True or group['is_processed'][init_index] != True:
        raise ValueError('incomplete run')
    if group['init_time'][init_index] != expected_init:
        raise ValueError('stale or wrong initialization')
    members = np.asarray(group['sample'][:])
    if len(members) != 64 or len(set(members.tolist())) != 64 or not np.array_equal(members, expected_members):
        raise ValueError('missing or shuffled members')
    leads = np.asarray(group['lead_time'][:])
    maximum = group['max_lead_hours'][init_index]
    if leads.ndim != 1 or not np.issubdtype(leads.dtype, np.number) or not np.all(np.isfinite(leads)) or not np.all(np.diff(leads) == 1) or not np.isfinite(maximum):
        raise ValueError('invalid lead metadata')
    indexes = []
    if len(expected_leads) != 3 or not np.all(np.diff(expected_leads) == 1):
        raise ValueError('three consecutive hourly leads required')
    for lead in expected_leads:
        matches = np.flatnonzero(leads == lead)
        if len(matches) != 1 or lead > group['max_lead_hours'][init_index]:
            raise ValueError('unavailable lead')
        indexes.append(int(matches[0]))
    coords = [np.asarray(group[n][:]) for n in ('lat', 'lon')]
    for c, limits in zip(coords, ((-90, 90), (0, 360))):
        if c.ndim != 1 or not np.all(np.isfinite(c)) or not np.all(np.diff(c) > 0) or c[0] < limits[0] or c[-1] > limits[1]:
            raise ValueError('unsupported native coordinates')
    if any(not coords[0][0] <= lat <= coords[0][-1] or not coords[1][0] <= lon <= coords[1][-1] for lat,lon in SITES):
        raise ValueError('site outside retained grid')
    cells = [(int(np.argmin(abs(coords[0]-lat))), int(np.argmin(abs(coords[1]-lon)))) for lat, lon in SITES]
    output = {}
    for name in FIELDS:
        array = group[name]
        expected_units = '1' if name.endswith('cloud_cover') else ('K' if 'temperature' in name else 'm/s')
        if array.attrs.get('units') != expected_units:
            raise ValueError('unverified native units')
        dims = tuple(array.metadata.dimension_names or ())
        if set(dims) != {'init_time', 'lead_time', 'sample', 'lat', 'lon'} or len(dims) != 5:
            raise ValueError('unsupported dimensions')
        sizes = dict(init_time=group['init_time'].shape[0], lead_time=len(leads), sample=64, lat=len(coords[0]), lon=len(coords[1]))
        if array.shape != tuple(sizes[d] for d in dims):
            raise ValueError('shape mismatch')
        values = np.empty((64, 3, 2))
        for t, lead in enumerate(indexes):
            for s, (lat, lon) in enumerate(cells):
                selection = dict(init_time=init_index, lead_time=lead, sample=slice(None), lat=lat, lon=lon)
                values[:, t, s] = array[tuple(selection[d] for d in dims)]
        if not np.all(np.isfinite(values)) or (name.endswith('cloud_cover') and np.any((values < 0) | (values > 1))):
            raise ValueError('missing or invalid native values')
        output[name] = values
    return dict(values=output, members=members, cells=cells, release_utc=release_utc, receipt_utc=receipt_utc)


def decode_index(payload, chunks_per_shard):
    """Native v3 little-endian bytes + CRC32C index profile; no compression."""
    import numpy as np
    import google_crc32c
    import math
    if not chunks_per_shard or any(type(n) is not int or n <= 0 for n in chunks_per_shard):
        raise ValueError('invalid index shape')
    size = math.prod(chunks_per_shard) * 16
    if size > 16 * 1024**2 or len(payload) != size + 4:
        raise ValueError('index size mismatch')
    if google_crc32c.value(payload[:-4]) != int.from_bytes(payload[-4:], 'little'):
        raise ValueError('index checksum mismatch')
    return np.frombuffer(payload[:-4], dtype='<u8').reshape((*chunks_per_shard, 2))


def select_ranges(index, selections, *, object_size, index_start, index_end, cap):
    """Select inner chunk coordinates; preserve mapping while deduplicating reads."""
    result = {}
    for coordinate in selections:
        if len(coordinate) != index.ndim-1 or any(type(x) is not int or not 0 <= x < size for x,size in zip(coordinate,index.shape[:-1])):
            raise ValueError('inner coordinate outside shard')
        offset, length = map(int, index[coordinate])
        result[tuple(coordinate)] = chunk_range(offset, length, object_size=object_size,
            index_start=index_start, index_end=index_end, cap=cap)
    return result


def decode_raw_chunk(payload, shape, *, endian='little'):
    """Verified raw float32 bytes profile. Other declared codecs must stop."""
    import numpy as np
    import math
    if endian not in ('little', 'big') or not shape or any(type(n) is not int or n <= 0 for n in shape):
        raise ValueError('unsupported chunk metadata')
    if math.prod(shape)*4 != len(payload):
        raise ValueError('chunk length mismatch')
    return np.frombuffer(payload, dtype='<f4' if endian == 'little' else '>f4').reshape(shape)


def display_pair(result, field, member, hour, latitudes, longitudes):
    """Boundary projection for #459; caller supplies retained native grid axes."""
    if field not in FIELDS or not 0 <= member < 64 or not 0 <= hour < 3:
        raise ValueError('invalid selection')
    cloud = field.endswith('cloud_cover')
    units = '%' if cloud else ('K' if 'temperature' in field else 'm/s')
    cells = []
    for site, (lat, lon) in enumerate(result['cells']):
        value = float(result['values'][field][member,hour,site])
        cells.append(dict(index=site, lat=float(latitudes[lat]),
                          lon=(float(longitudes[lon])+180)%360-180,
                          value=value*100 if cloud else value))
    return dict(units=units, cells=cells, sites=dict(stjohns=0, whitbourne=1))


class FixtureReader:
    """In-memory response only; no arbitrary transport callback is accepted."""
    def __init__(self, payload, *, status=206, length=None, content_range='bytes 0-3/8', generation='123'):
        self.payload = payload
        self.status = status
        self.length = len(payload) if length is None else length
        self.content_range = content_range
        self.generation = generation
        self.reads = []

    def read(self, count):
        self.reads.append(count)
        return self.payload[:count]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def read_range(*, ledger, cache, key, product, token, bounds, generation,
               object_size, reader, object_path, attestations=None, simulation=False, permission_verified=False, rights=None, expires=None):
    """Injected two-phase transport; no network implementation or implicit permission.

    reader(bounds, generation, timeout) returns a context manager response with
    status, length, content_range, generation, read(n), close via context exit.
    Headers are validated before read. Reader must enforce socket timeouts.
    """
    from m4.cache import deadline
    from m4.budget import CAMPAIGN_PATH
    import hashlib, json
    if type(reader) is not FixtureReader or simulation is not True or Path(ledger.path).resolve() == CAMPAIGN_PATH.resolve():
        raise PermissionError('offline fixture ledger only')
    if attestations != dict(price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True, cost_minor=0):
        raise PermissionError('independent zero-cost fixture attestations required')
    identity = hashlib.sha256(json.dumps([object_path, generation, bounds, object_size], separators=(',', ':')).encode()).hexdigest()
    if not object_path or key.revision != identity:
        raise ValueError('cache revision must bind object path generation range and size')
    if permission_verified is not True:
        raise PermissionError('separate provider access authorization required')
    if not isinstance(generation, str) or not generation or any(type(n) is not int for n in bounds) or len(bounds) != 2:
        raise ValueError('generation and exact range required')
    start, end = bounds
    if not 0 <= start <= end < object_size:
        raise ValueError('invalid bounds')
    limit = end-start+1
    def fetch():
        if not ledger.reserve(product, token, limit, **attestations):
            raise ValueError('reservation already consumed')
        try:
            seconds = ledger.remaining_seconds(product)
            if seconds <= 0:
                raise TimeoutError('session expired')
            with deadline(seconds), reader as response:
                ledger.guard_response(token, status=response.status, content_length=response.length,
                                      content_range=response.content_range, expected_range=bounds)
                if response.generation != generation or response.content_range != f'bytes {start}-{end}/{object_size}':
                    raise ValueError('object changed')
                payload = response.read(limit)
                if not isinstance(payload, bytes) or len(payload) != limit or ledger.remaining_seconds(product) <= 0:
                    raise ValueError('partial, oversized or late body')
                ledger.reconcile(token, len(payload), 0)
                return payload
        except BaseException:
            ledger.reject_response(token)
            raise
    return cache.acquire(key, rights=rights, expires=expires, fetch=fetch)
