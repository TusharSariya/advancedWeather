"""Recheck redacted layout and byte aggregates from retained metadata only."""

import json

import numpy as np
from numcodecs import Zstd

from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
from m4.wn3 import chunk_range, decode_index
from m4.wn3.native import P, R

from estimate import AXES, INDEX_BYTES, PRESSURE, SURFACE


def main():
    cache = Reader(CAMPAIGN_CACHE)
    rows = cache.catalogue(source='wn3-native-460')
    fields = {row['key']['field']: row['key'] for row in rows}

    def get(name):
        record = cache.get(Key(**fields[name]))
        if record is None:
            raise SystemExit('Retained metadata expired or unavailable')
        return record

    metadata = get(P + 'zarr.json')['payload']
    arrays = json.loads(metadata)['consolidated_metadata']['metadata']
    for group, field_names, dims, outer, inner in [
        ('res_0p1', SURFACE, ['init_time', 'sample', 'lead_time', 'lat', 'lon'],
         [1, 64, 24, 405, 360], [1, 64, 3, 45, 45]),
        ('res_0p25', PRESSURE, ['init_time', 'sample', 'lead_time', 'level', 'lat', 'lon'],
         [1, 64, 24, 1, 405, 360], [1, 64, 3, 1, 45, 45]),
    ]:
        for field in field_names:
            array = arrays[group + '/' + field]
            assert array['dimension_names'] == dims
            assert array['data_type'] == 'float32'
            assert array['chunk_grid']['configuration']['chunk_shape'] == outer
            codec, = array['codecs']
            assert codec['name'] == 'sharding_indexed'
            config = codec['configuration']
            assert config['chunk_shape'] == inner and config['index_location'] == 'end'
            assert [c['name'] for c in config['index_codecs']] == ['bytes', 'crc32c']
            assert [c['name'] for c in config['codecs']] == ['bytes', 'blosc']
        if group == 'res_0p25':
            assert arrays[group + '/level']['shape'] == [13]
    axes = {}
    for axis in AXES:
        name, = [name for name in fields if name.startswith(R + axis + '/c/0-axis-')]
        axes[axis] = get(name)['payload']
    lead = arrays['res_0p1/lead_time']
    assert lead['attributes']['units'] == 'hours'
    assert np.array_equal(np.frombuffer(Zstd().decode(axes['lead_time']), dtype=lead['data_type']),
                          np.arange(1, 361))

    selected_sizes = []
    west_sizes = []
    for field in SURFACE:
        name, = [name for name in fields if name.startswith(R + field + '/') and name.endswith('-suffix')]
        record = get(name)
        assert len(record['payload']) == INDEX_BYTES
        assert str(record['rights']['generation']).isdigit()
        index = decode_index(record['payload'], (8, 9, 8))
        object_size = record['rights']['objectSize']
        expected_span = f'bytes {object_size - INDEX_BYTES}-{object_size - 1}/{object_size}'
        assert record['rights']['contentRange'] == expected_span
        for lead_chunk in range(8):
            for column, lengths in [(4, selected_sizes), (3, west_sizes)]:
                offset, length = map(int, index[lead_chunk, 3, column])
                chunk_range(offset, length, object_size=object_size,
                            index_start=object_size - INDEX_BYTES, index_end=object_size - 1,
                            cap=object_size)
                lengths.append(length)
    print('PASS: 8 surface and 5 pressure field layouts, hour positions 1–360, 8 index checksums')
    print('Consolidated metadata and seven surface axis bodies:', len(metadata) + sum(map(len, axes.values())))
    print('Ranges in leads 25–48, town tile:', len(selected_sizes), 'total bytes:', sum(selected_sizes))
    print('Ranges in leads 25–48, adjacent western tile:', len(west_sizes), 'total bytes:', sum(west_sizes))


if __name__ == '__main__':
    main()
