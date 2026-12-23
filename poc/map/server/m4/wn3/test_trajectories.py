"""Synthetic adjacent WeatherNext blocks, with genuine codecs and indexing."""
import copy
import hashlib
import json
import time
import unittest
from datetime import datetime, timedelta

import google_crc32c
import numpy as np
from numcodecs import Blosc, Zstd

from . import FIELDS
from .native import AXES, BLOSC, BYTE_CODEC, INDEX_CODECS, INNER, OUTER, P, R, SOURCE
from .trajectories import TrajectoryIndex

RUN = '2024-01-01T06:00:00+00:00'
START = '2024-01-02T05:00:00+00:00'
END = '2024-01-02T08:00:00+00:00'
EARLY = '2024-01-01T09:00:00+00:00'
CUTOFF = '2024-01-01T12:00:00+00:00'
CELLS = (5 * 3600 + 7, 6 * 3600 + 8)


class Fixture:
    def __init__(self, *, hole=False, corrupt=None):
        self.records = []
        self.corrupt = corrupt
        axes = ([0, 6], range(1, 31), range(64), np.arange(1801) / 10 - 90,
                np.arange(3600) / 10, [0, 1], [0, 27])
        metadata = {}
        for (name, (dtype, declared, units)), values in zip(AXES.items(), axes, strict=True):
            dim = 'init_time' if name in ('is_processed', 'max_lead_hours') else name
            metadata['res_0p1/' + name] = dict(
                codecs=[dict(name='bytes') if name == 'is_processed' else BYTE_CODEC, dict(name='zstd')],
                data_type=declared, dimension_names=[dim], shape=[len(values)],
                attributes=dict(units=units, calendar='proleptic_gregorian'),
                chunk_grid=self.grid([len(values)]))
            self.add(R + name + '/c/0-axis-fixture', Zstd().encode(np.asarray(values, dtype=dtype)))
        marker = 'zarr/sentinels/2024-01-01T06/res_0p1/success'
        self.add(marker, json.dumps(dict(name=marker, generation='42')).encode())
        for f, field in enumerate(FIELDS):
            metadata['res_0p1/' + field] = dict(
                codecs=[dict(name='sharding_indexed', configuration=dict(
                    chunk_shape=list(INNER), index_location='end', codecs=[BYTE_CODEC, BLOSC],
                    index_codecs=INDEX_CODECS))],
                fill_value='NaN', data_type='float32',
                dimension_names=['init_time', 'sample', 'lead_time', 'lat', 'lon'],
                shape=[2, 64, 30, 1801, 3600], chunk_grid=self.grid(list(OUTER)),
                attributes=dict(units='1' if f < 4 else 'K' if f < 6 else 'm s**-1'))
            for outer in (0, 1):
                data = np.broadcast_to((np.arange(64) / 100 + f / 100)[:, None, None, None],
                                       INNER[1:]).astype('<f4')
                data[:, :, 6, 8] += 0.1
                data[:, :, :, :] += outer / 10
                if hole and outer == 1:
                    data[63, 0, 6, 8] = np.nan
                target = R + field + f'/c/1/0/{outer}/0/0'
                receipt = '2024-01-01T10:00:00+00:00' if outer else '2024-01-01T08:00:00+00:00'
                self.add_block(target, data, slot=0 if outer else 7, receipt=receipt,
                               fault=corrupt if f == outer == 0 else None)
        self.add(P + 'zarr.json', json.dumps(dict(consolidated_metadata=dict(metadata=metadata))).encode())

    @staticmethod
    def grid(chunk_shape):
        return dict(configuration=dict(chunk_shape=chunk_shape))

    def add(self, field, payload, *, revision='fixture', receipt='2024-01-01T08:00:00+00:00', **rights):
        self.records.append(dict(
            key=dict(source=SOURCE, initialization=RUN, valid=RUN, revision=revision,
                     member='all', field=field, level='surface', geometry='res_0p1', region='fixture',
                     release=None),
            payload=bytes(payload), digest=hashlib.sha256(payload).hexdigest(),
            receipt=receipt, expires=time.time() + 3600, rights=dict(store=True, free=True, **rights)))

    def add_block(self, target, data, *, slot, receipt, fault):
        payload = Blosc(cname='zstd', clevel=5, shuffle=1).encode(data)
        index = np.full((8, 9, 8, 2), 2**64 - 1, dtype='<u8')
        index[slot, 0, 0] = (0, len(payload) + int(fault == 'bounds'))
        raw = index.tobytes()
        checksum = google_crc32c.value(raw) ^ int(fault == 'checksum')
        suffix = raw + checksum.to_bytes(4, 'little')
        total = len(payload) + len(suffix)
        self.add(target + '-suffix', suffix, receipt=receipt, generation='42', objectSize=total,
                 contentRange=f'bytes {len(payload)}-{total - 1}/{total}')
        if fault == 'duplicate':
            self.records.append(copy.deepcopy(self.records[-1]))
        self.add(f'{target}-inner-(0, {len(payload) - 1})-fixture', payload,
                 revision='41' if fault == 'generation' else '42', receipt=receipt)

    def catalogue(self, *, source, limit):
        return [r for r in self.records if r['key']['source'] == source][:limit]

    def get(self, key):
        return next(r for r in self.records if r['key'] == key.normalized())


class TrajectoriesTest(unittest.TestCase):
    def stage(self, index):
        return index.stage(run=RUN, cell_ids=CELLS, fields=FIELDS, start=START, end=END)

    def query(self, index, revision, cutoff=CUTOFF, **options):
        selection = dict(cutoff=cutoff, run=RUN, revision=revision, cell_ids=CELLS,
                         fields=FIELDS, start=START, end=END)
        return index.query(**(selection | options))

    def test_boundary_and_late_parents(self):
        with TrajectoryIndex(Fixture()) as index:
            rev = self.stage(index)
            full = self.query(index, rev)
            early = self.query(index, rev, EARLY)
            unknown = self.query(index, 'other')
            unready = self.query(index, rev, start='2024-01-02T10:00:00Z', end='2024-01-02T10:00:00Z')
            reversed_sites = self.query(index, rev, cell_ids=CELLS[::-1])
        self.assertEqual(full['leads'], [23, 24, 25, 26])
        self.assertEqual(full['members'], list(range(64)))
        self.assertEqual(full['counts'], dict(expected=4096, present=4096,
                                              complete_members=64, complete_member_ids=list(range(64))))
        self.assertAlmostEqual(full['values'][63][1][0][0], 0.63)
        self.assertAlmostEqual(full['values'][63][2][0][0], 0.73)
        self.assertAlmostEqual(full['values'][63][2][0][1], 0.83)
        self.assertEqual(full['values'][63][2][0][0], reversed_sites['values'][63][2][0][1])
        self.assertNotEqual(full['block_ids'][1][0][0], full['block_ids'][2][0][0])
        self.assertEqual(full['units'][FIELDS[-1]], 'm s**-1')
        self.assertEqual(early['counts']['present'], 2048)
        self.assertEqual(early['counts']['complete_members'], 0)
        self.assertEqual(early['gap_reasons'][63][2][0][1], 'late_parent')
        self.assertNotIn(full['block_ids'][2][0][1], early['parents'])
        self.assertEqual(unknown['gap_reasons'][0][0][0][0], 'revision_not_indexed')
        self.assertEqual(unready['gap_reasons'][0][0][0][0], 'block_not_indexed')

    def test_missing_one_boundary_sample_keeps_identity(self):
        with TrajectoryIndex(Fixture(hole=True)) as index:
            rev = self.stage(index)
            result = self.query(index, rev)
        self.assertEqual(result['run'], RUN)
        self.assertEqual(result['revision'], rev)
        self.assertEqual(result['counts']['complete_member_ids'], list(range(63)))
        self.assertEqual(result['counts']['complete_members'], 63)
        self.assertEqual(result['counts']['present'], 4088)
        for field in range(len(FIELDS)):
            self.assertIsNone(result['values'][63][2][field][1])
            self.assertTrue(result['masks'][63][2][field][1])
            self.assertEqual(result['gap_reasons'][63][2][field][1], 'native_mask')
            self.assertFalse(result['masks'][63][2][field][0])

    def test_reject_duplicate_corrupt_range_checksum_and_wrong_generation(self):
        for fault, message in (('duplicate', 'duplicate'), ('bounds', 'overlapping chunk'),
                               ('checksum', 'checksum'), ('generation', 'generation')):
            with self.subTest(fault=fault), TrajectoryIndex(Fixture(corrupt=fault)) as index:
                with self.assertRaisesRegex(ValueError, message):
                    self.stage(index)
                self.assertEqual(index.db.execute('SELECT count(*) FROM snapshots').fetchone(), (0,))

    def test_ready_horizon_and_expiry(self):
        with TrajectoryIndex(Fixture()) as index:
            start = end = '2024-01-02T10:00:00Z'
            revision = index.stage(run=RUN, cell_ids=CELLS, fields=FIELDS, start=start, end=end)
            result = self.query(index, revision, start=start, end=end)
            self.assertEqual(result['gap_reasons'][0][0][0][0], 'lead_not_ready')

            revision = self.stage(index)
            after_expiry = (datetime.fromisoformat(CUTOFF) + timedelta(days=10000)).isoformat()
            result = self.query(index, revision, after_expiry)
            self.assertEqual(result['gap_reasons'][0][0][0][0], 'expired_parent')
            self.assertEqual(result['counts']['present'], 0)


if __name__ == '__main__':
    unittest.main()
