"""Offline canonical WN3 paired-site extraction; never opens remote stores."""
from pathlib import Path
import numpy as np
import zarr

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
    from datetime import datetime, timedelta
    for value in (release_utc, receipt_utc):
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.utcoffset() != timedelta(0):
            raise ValueError('UTC timestamps required')
    if datetime.fromisoformat(release_utc.replace('Z', '+00:00')) > datetime.fromisoformat(receipt_utc.replace('Z', '+00:00')):
        raise ValueError('release after receipt')
    root = Path(path).resolve(strict=True)
    group = zarr.open_group(store=zarr.storage.LocalStore(root, read_only=True), mode='r')
    if sentinel_present is not True or not bool(group['is_processed'][init_index]):
        raise ValueError('incomplete run')
    if group['init_time'][init_index] != expected_init:
        raise ValueError('stale or wrong initialization')
    members = np.asarray(group['sample'][:])
    if len(members) != 64 or len(set(members.tolist())) != 64 or not np.array_equal(members, expected_members):
        raise ValueError('missing or shuffled members')
    leads = np.asarray(group['lead_time'][:])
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
    cells = [(int(np.argmin(abs(coords[0]-lat))), int(np.argmin(abs(coords[1]-lon)))) for lat, lon in SITES]
    output = {}
    for name in FIELDS:
        array = group[name]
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
