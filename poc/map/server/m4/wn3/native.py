"""Offline native-member extraction from retained generation-pinned ranges."""
import hashlib
import json
import math
import struct
import time
from datetime import datetime, timedelta, timezone

from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key, permission, utc

from . import FIELDS, SITES, chunk_range, decode_index

P = 'zarr/predictions.zarr/'
R = P + 'res_0p1/'
SOURCE = 'wn3-native-460'
EPOCH = datetime(2024, 1, 1, tzinfo=timezone.utc)
AXES = {
    'init_time': ('<i8', 'int64', 'hours since 2024-01-01 00:00:00'),
    'lead_time': ('<i8', 'int64', 'hours'),
    'sample': ('<i4', 'int32', '1'),
    'lat': ('<f4', 'float32', 'degrees_north'),
    'lon': ('<f4', 'float32', 'degrees_east'),
    'is_processed': ('i1', 'int8', None),
    'max_lead_hours': ('<f4', 'float32', 'hours'),
}
OUTER = (1, 64, 24, 405, 360)
INNER = (1, 64, 3, 45, 45)
BYTE_CODEC = dict(name='bytes', configuration=dict(endian='little'))
INDEX_CODECS = [BYTE_CODEC, dict(name='crc32c')]
BLOSC = dict(name='blosc', configuration=dict(
    typesize=4, cname='zstd', clevel=5, shuffle='shuffle', blocksize=0))
MAX_BYTES = 8 * 1024**2


def campaign_cache():
    return Reader(CAMPAIGN_CACHE)


class MissingParent(ValueError):
    pass


def rights_digest(rights):
    return hashlib.sha256(json.dumps(rights, sort_keys=True).encode()).hexdigest()


def parent_ref(record):
    key = record['key']
    return dict(key=key, digest=record['digest'], receipt=record['receipt'],
                expires=record['expires'], rights_digest=rights_digest(record['rights']),
                generation=record['rights'].get('generation'),
                content_range=record['rights'].get('contentRange'))


class NativeReader:
    """Decode a pinned run's verified axes and selected bounded native blocks."""

    def __init__(self, run, cache=None):
        import numpy as np

        self.run = utc(run)
        self.cache = campaign_cache() if cache is None else cache
        rows = self.cache.catalogue(source=SOURCE, limit=1000)
        if len(rows) >= 1000:
            raise ValueError('native catalogue exceeds inspection bound')
        self.rows = [r for r in rows if r['key']['initialization'] == self.run]
        self.used = {}
        meta = self._read(P + 'zarr.json')
        self.info = json.loads(meta['payload'])['consolidated_metadata']['metadata']
        axes = self.axes = {}
        for name in AXES:
            axes[name] = self._axis(name)
        hours = (datetime.fromisoformat(self.run) - EPOCH).total_seconds() / 3600
        if not np.all(np.diff(axes['init_time']) > 0):
            raise ValueError('initialization axis order')
        matches = np.flatnonzero(axes['init_time'] == hours)
        if len(matches) != 1:
            raise ValueError('initialization absent from retained axis')
        self.init_index = int(matches[0])
        if self.init_index >= min(len(axes['is_processed']), len(axes['max_lead_hours'])):
            raise ValueError('run readiness outside retained axes')
        if not np.array_equal(axes['sample'], np.arange(64)):
            raise ValueError('member identity or order')
        if axes['lead_time'][0] < 0 or not np.all(np.diff(axes['lead_time']) == 1):
            raise ValueError('lead axis order')
        if (axes['lat'].shape != (1801,) or axes['lon'].shape != (3600,)
                or not np.allclose(axes['lat'], np.arange(1801) / 10 - 90, rtol=0, atol=4e-6)
                or not np.allclose(axes['lon'], np.arange(3600) / 10, rtol=0, atol=2e-5)):
            raise ValueError('coordinate identity or order')
        self.maximum = float(axes['max_lead_hours'][self.init_index])
        if (axes['is_processed'][self.init_index] != 1 or not math.isfinite(self.maximum)
                or self.maximum < axes['lead_time'][0] or self.maximum > axes['lead_time'][-1]
                or not self.maximum.is_integer()):
            raise ValueError('incomplete run or invalid ready horizon')
        sentinel = datetime.fromisoformat(self.run).strftime('zarr/sentinels/%Y-%m-%dT%H/res_0p1/success')
        marker = json.loads(self._read(sentinel)['payload'])
        if marker['name'] != sentinel or not str(marker['generation']).isdecimal():
            raise ValueError('readiness sentinel identity')
        self.controls = tuple(parent_ref(r) for r in self.used.values())
        self.units = {field: self._field(field) for field in FIELDS}

    def _read(self, name, *, prefix=False):
        rows = [r for r in self.rows if (r['key']['field'].startswith(name) if prefix else r['key']['field'] == name)]
        if len(rows) > 1:
            raise ValueError('duplicate retained object')
        if not rows:
            raise MissingParent('missing retained object')
        row, = rows
        key = Key(**row['key'])
        if key.field in self.used:
            return self.used[key.field]
        record = self.cache.get(key)
        if record is None:
            raise MissingParent('expired retained object')
        permission(record['rights'])
        if not math.isfinite(record['expires']) or record['expires'] <= time.time():
            raise MissingParent('expired retained object')
        if (record['key'] != key.normalized()
                or any(record[k] != row[k] for k in ('digest', 'receipt', 'expires', 'rights'))
                or hashlib.sha256(record['payload']).hexdigest() != record['digest']):
            raise ValueError('retained identity or checksum')
        self.used[key.field] = record
        return record

    def _axis(self, name):
        import numpy as np
        from numcodecs import Zstd

        dtype, declared, units = AXES[name]
        meta = self.info['res_0p1/' + name]
        codecs = meta['codecs']
        byte_codec = dict(name='bytes') if name == 'is_processed' else BYTE_CODEC
        dimension = 'init_time' if name in ('is_processed', 'max_lead_hours') else name
        if (len(codecs) != 2 or codecs[0] != byte_codec or codecs[1]['name'] != 'zstd'
                or meta['data_type'] != declared or meta['dimension_names'] != [dimension]
                or meta['attributes'].get('units') != units):
            raise ValueError('coordinate metadata')
        length, = meta['shape']
        bound, = meta['chunk_grid']['configuration']['chunk_shape']
        if not 0 < bound <= length <= 100_000:
            raise ValueError('coordinate shape')
        record = self._read(f'{R}{name}/c/0-axis-', prefix=True)
        if len(record['payload']) > MAX_BYTES:
            raise ValueError('coordinate byte bound')
        # Decode only the retained prefix. The run must be present in that prefix.
        values = np.frombuffer(Zstd().decode(record['payload']), dtype=dtype)
        if len(values) != bound or (name not in ('init_time', 'max_lead_hours') and bound != length):
            raise ValueError('coordinate length')
        if name == 'init_time' and meta['attributes'].get('calendar') != 'proleptic_gregorian':
            raise ValueError('initialization calendar')
        return values

    def _field(self, name):
        meta = self.info['res_0p1/' + name]
        units = meta['attributes']['units']
        expected = {'1'} if name.endswith('cloud_cover') else (
            {'K'} if 'temperature' in name else {'m/s', 'm s-1', 'm s**-1'})
        dims = ('init_time', 'sample', 'lead_time', 'lat', 'lon')
        if (units not in expected or meta['dimension_names'] != list(dims)
                or meta['shape'] != [self.info['res_0p1/' + axis]['shape'][0] for axis in dims]
                or meta['data_type'] != 'float32' or meta['fill_value'] != 'NaN'):
            raise ValueError('field units or shape')
        codec, = meta['codecs']
        profile = dict(chunk_shape=list(INNER), index_location='end',
                       codecs=[BYTE_CODEC, BLOSC], index_codecs=INDEX_CODECS)
        if (meta['chunk_grid']['configuration']['chunk_shape'] != list(OUTER)
                or codec != dict(name='sharding_indexed', configuration=profile)):
            raise ValueError('field shard layout or codecs')
        return units

    def centre(self, cell_id):
        y, x = divmod(cell_id, len(self.axes['lon']))
        return dict(id=cell_id, lat=float(self.axes['lat'][y]), lon=float(self.axes['lon'][x]))

    def block(self, field, position, y, x):
        """Select a three-lead block by axis positions, returning values and parents."""
        import numpy as np
        from numcodecs import Blosc

        if field not in FIELDS or not (0 <= position < len(self.axes['lead_time'])
                and 0 <= y < len(self.axes['lat']) and 0 <= x < len(self.axes['lon'])):
            raise ValueError('native selection outside axes')
        t_outer, t_inner = divmod(position, OUTER[2])
        y_outer, y_inner = divmod(y, OUTER[3])
        x_outer, x_inner = divmod(x, OUTER[4])
        obj = f'{R}{field}/c/{self.init_index}/0/{t_outer}/{y_outer}/{x_outer}'
        index = self._read(obj + '-suffix')
        grid = decode_index(index['payload'], tuple(o // i for o, i in zip(OUTER[2:], INNER[2:])))
        coordinate = (t_inner // INNER[2], y_inner // INNER[3], x_inner // INNER[4])
        offset, length = map(int, grid[coordinate])
        total = index['rights'].get('objectSize')
        generation = index['rights'].get('generation')
        if type(total) is not int or not isinstance(generation, str) or not generation.isdecimal():
            raise ValueError('shard size or generation')
        index_start = total - len(index['payload'])
        if index['rights'].get('contentRange') != f'bytes {index_start}-{total - 1}/{total}':
            raise ValueError('shard suffix bounds')
        if offset == length == 2**64 - 1:
            raise MissingParent('native chunk fill')
        span = chunk_range(offset, length, object_size=total, index_start=index_start,
                           index_end=total - 1, cap=MAX_BYTES)
        for other in np.ndindex(grid.shape[:-1]):
            if other != coordinate:
                start, size = map(int, grid[other])
                if start < total and size > 0 and start <= span[1] and start + size > span[0]:
                    raise ValueError('overlapping shard index ranges')
        payload = self._read(f'{obj}-inner-{span}-', prefix=True)
        if (payload['key']['revision'] != generation or len(payload['payload']) != length
                or payload['rights'].get('source') != index['rights'].get('source')):
            raise ValueError('payload generation, object identity or range')
        encoded = payload['payload']
        decoded_size = math.prod(INNER) * 4
        if len(encoded) < 16 or struct.unpack_from('<I', encoded, 4)[0] != decoded_size:
            raise ValueError('decoded size')
        raw = Blosc().decode(encoded)
        if len(raw) != decoded_size:
            raise ValueError('decoded length')
        array = np.frombuffer(raw, dtype='<f4').reshape(INNER[1:])
        finite = array[np.isfinite(array)]
        if np.isinf(array).any() or (field.endswith('cloud_cover') and ((finite < 0).any() or (finite > 1).any())):
            raise ValueError('native values')
        suffix = parent_ref(index)
        inner = dict(parent_ref(payload), generation=generation,
                     content_range=f'bytes {span[0]}-{span[1]}/{total}')
        return array, (suffix, inner), encoded


def extract_native(cache=None):
    """Compatibility projection for the retained three-hour explorer view."""
    import numpy as np

    run = NativeReader('2026-12-22T00:00:00+00:00', cache)
    # The explorer still displays the original three-hour observation window.
    starts_at = datetime(2026, 12, 23, 1, tzinfo=timezone.utc)
    first = int((starts_at - datetime.fromisoformat(run.run)).total_seconds() // 3600)
    position = int(np.searchsorted(run.axes['lead_time'], first))
    leads = list(map(int, run.axes['lead_time'][position:position + INNER[2]]))
    if position % INNER[2] or len(leads) != INNER[2] or leads[0] != first or leads[-1] > run.maximum:
        raise ValueError('unavailable explorer window')
    origin = (1350, 3060)
    sites = {}
    for name, targets in zip(('st-johns', 'whitbourne'), SITES):
        offsets = []
        for axis, target, start in zip(('lat', 'lon'), targets, origin):
            distances = np.abs(run.axes[axis].astype(np.float64) - target)
            # Float32 rounding can perturb an exact half-cell tie.
            offsets.append(int(np.flatnonzero(distances <= float(distances.min()) + 2e-5)[0]) - start)
        if any(not 0 <= offset < 45 for offset in offsets):
            raise ValueError('site outside explorer chunk')
        sites[name] = tuple(offsets)
    arrays, compressed = {}, {}
    for field in FIELDS:
        arrays[field], _, compressed[field] = run.block(field, position, *origin)
    used = run.used.values()
    return dict(arrays=arrays, compressed=compressed, members=list(range(64)), leads=leads,
                initialization=run.run, receipt=max(r['receipt'] for r in used),
                expires=min(r['expires'] for r in used), digests=[r['digest'] for r in used],
                sites=sites)


def projection(result):
    """JSON-ready local crop. Missing western cells retain null masks."""
    cells=[dict(index=y*26+x,lat=48.5-y*.1,lon=-54.5+x*.1) for y in range(21) for x in range(26)]
    fields={}
    for f,a in result['arrays'].items():
        values=[]
        for member in range(len(result['members'])):
            hours=[]
            for hour in range(len(result['leads'])):
                row=[]
                for c in cells:
                    y=int(round((c['lat']-45)*10));x=int(round((c['lon']+54)*10))
                    v=float(a[member,hour,y,x]) if 0<=y<45 and 0<=x<45 else math.nan
                    row.append(v if math.isfinite(v) else None)
                hours.append(row)
            values.append(hours)
        fields[f]=values
    return dict(source='WeatherNext 3 native ensemble',members=result['members'],leads=result['leads'],
                initialization=result['initialization'],receipt=result['receipt'],expires=result['expires'],
                digests=result['digests'],release=None,cells=cells,fields=fields)

def main():
    import argparse
    import os
    from pathlib import Path
    parser=argparse.ArgumentParser(description='Write an operator-only private member projection without provider access.')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    path=Path(args.output).expanduser().resolve()
    repository=Path(__file__).resolve().parents[5]
    if path.is_relative_to(repository):
        parser.error('output must be outside the repository')
    result=projection(extract_native())
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:
        json.dump(result,stream,allow_nan=False,separators=(',',':'))
    print('Private native projection written. No provider requests.')

if __name__=='__main__':
    main()
