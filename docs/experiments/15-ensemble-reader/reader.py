"""Synthetic local-only Zarr v3 prototype. Never accepts remote stores."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import math
import numpy as np
import zarr

DIMS = ('init_time', 'sample', 'lead_time', 'lat', 'lon')
FIELDS = {'total_cloud_cover': '1', 'low_cloud_cover': '1', 'temperature_2m': 'K'}
BASE = datetime(2026, 12, 20, 0, tzinfo=timezone.utc)

def fixture(path, axes=DIMS, reverse=False, missing=False, nan=False):
    g = zarr.open_group(str(path), mode='w', zarr_format=3)
    coords = {'init_time': [0, 6, 12], 'sample': list(range(63 if missing else 64)),
              'lead_time': list(range(361)), 'lat': [47., 48.], 'lon': [306., 307.]}
    if reverse:
        coords['lat'].reverse()
    g.attrs.update({'synthetic': True, 'kind': 'members', 'base': BASE.isoformat(),
                    'available_hours': [2, 8, 14], 'release_hours': [1, 7, 13]})
    for name, values in coords.items():
        g.create_array(name, data=np.array(values), dimension_names=(name,))
    for name, values in [('is_processed', [True, True, False]), ('max_lead_hours', [360, 48, 360])]:
        g.create_array(name, data=np.array(values), dimension_names=('init_time',))
    shape = tuple(len(coords[d]) for d in DIMS)
    # Encodes latitude/site, member and lead without leaving fraction domain.
    a = np.zeros(shape, dtype='float32')
    for j, lat in enumerate(coords['lat']):
        a[:, :, :, j, :] = ((lat-47)*100000 + np.arange(shape[1])[:, None, None]*1000
                            + np.arange(361)[None, :, None]) / 200000
    if nan:
        a[:] = np.nan
    for name, units in FIELDS.items():
        data = a + 250 if units == 'K' else a
        arr = g.create_array(name, data=data.transpose(tuple(DIMS.index(d) for d in axes)),
                             chunks=tuple({'init_time':1,'sample':64,'lead_time':3,'lat':1,'lon':1}[d] for d in axes),
                             dimension_names=axes, fill_value=float('nan'))
        arr.attrs['units'] = units

class Reader:
    def __init__(self, path):
        if not isinstance(path, Path) or not path.is_dir():
            raise ValueError('existing local Path required')
        self.g = zarr.open_group(str(path), mode='r')
        self.payload_reads = 0

    def read(self, sites, as_of, valid_hours, byte_limit):
        g = self.g
        if not g.attrs.get('synthetic') or g.attrs['kind'] != 'members':
            raise ValueError('requires synthetic member data, not summaries')
        if as_of.tzinfo is None or as_of.utcoffset() != timedelta(0):
            raise ValueError('as_of must be UTC')
        if not valid_hours or any(t.tzinfo is None or t.utcoffset() != timedelta(0) for t in valid_hours):
            raise ValueError('valid times must be UTC')
        if not sites or len(valid_hours) > 72:
            raise ValueError('full-run extraction prohibited; at most 72 selected hours')
        if not math.isfinite(byte_limit) or byte_limit < 0:
            raise ValueError('invalid budget')
        samples = g['sample'][:].tolist()
        if sorted(samples) != list(range(64)):
            raise ValueError('missing member')
        leads = g['lead_time'][:].tolist()
        candidates = []
        for release, available in zip(g.attrs['release_hours'], g.attrs['available_hours']):
            if release is None or available is None or release > available:
                raise ValueError('unknown or conflicting availability')
        for i, offset in enumerate(g['init_time'][:]):
            init = BASE + timedelta(hours=int(offset))
            requested = [(t-init).total_seconds()/3600 for t in valid_hours]
            if (g['is_processed'][i] and BASE + timedelta(hours=g.attrs['available_hours'][i]) <= as_of
                    and init <= as_of and all(h in leads and 0 <= h <= g['max_lead_hours'][i] for h in requested)):
                candidates.append((init, i, requested))
        if not candidates:
            raise ValueError('incomplete coverage or unavailable run')
        init, run, requested = max(candidates)  # latest eligible init, then index
        locations = []
        for site, (lat, lon) in sites.items():
            if not (-90 <= lat <= 90 and -180 <= lon <= 360):
                raise ValueError('invalid coordinates')
            y = int(np.argmin(abs(g['lat'][:] - lat)))
            x = int(np.argmin(abs(g['lon'][:] - (lon % 360))))
            locations.append((site, lat, lon, y, x))
        # Charge every scalar-slice decode, even repeated chunks; metadata already local.
        chunks = []
        for name in FIELDS:
            a = g[name]
            for _, _, _, y, x in locations:
                for h in requested:
                    idx = dict(init_time=run, sample=0, lead_time=leads.index(h), lat=y, lon=x)
                    key = tuple(idx[d]//c for d,c in zip(a.metadata.dimension_names, a.chunks))
                    chunks.append((name, key))
        estimate = sum(math.prod(g[n].chunks)*g[n].dtype.itemsize for n,_ in chunks)
        if estimate > byte_limit:
            raise ValueError('decoded byte budget exceeded before payload')
        rows = []
        for site, lat, lon, y, x in locations:
            for h in requested:
                for name, units in FIELDS.items():
                    a = g[name]
                    idx = dict(init_time=run, sample=slice(None), lead_time=leads.index(h), lat=y, lon=x)
                    values = a[tuple(idx[d] for d in a.metadata.dimension_names)]
                    self.payload_reads += 1
                    for member, value in zip(samples, values):
                        missing = bool(np.isnan(value))
                        if not missing and (not np.isfinite(value) or units == '1' and not 0 <= value <= 1):
                            raise ValueError('invalid field domain')
                        rows.append(dict(site=site, provider='synthetic-wn3', run=init.isoformat(),
                            release=(BASE+timedelta(hours=g.attrs['release_hours'][run])).isoformat(),
                            available=(BASE+timedelta(hours=g.attrs['available_hours'][run])).isoformat(),
                            sample=member, lead=h, valid=(init+timedelta(hours=h)).isoformat(),
                            quantity=name, units=units, value=None if missing else float(value),
                            missing=missing, requested=[lat,lon], selected=[float(g['lat'][y]),float(g['lon'][x])]))
        return rows
