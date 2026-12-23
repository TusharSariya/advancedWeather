"""Synthetic #737 envelopes with real controls, shard ranges and codecs."""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import google_crc32c
import numpy as np
from numcodecs import Blosc, Zstd

from . import expanded as e


class Fixture:
    def __init__(self, root):
        self.archive = root / 'archive'
        self.output = root / 'bands'
        self.db = root / 'expanded.sqlite'
        self.archive.mkdir(mode=0o700)
        self.output.mkdir(mode=0o700)
        self.run = e.EPOCH + 6 * e.HOUR
        self.ready = self.run + e.HOUR
        self.first = self.ready + e.HOUR
        self.second = self.first + e.HOUR
        self.now = (self.second + e.HOUR).timestamp()
        self.expires = int(self.now + 3600)
        self.digests = {}
        self.meta = {}
        y_axis = np.arange(1801) / 10 - 90
        x_axis = np.arange(3600) / 10
        self.centers = [(1376, 3073), (1374, 3064)]
        self.cells = [y * 3600 + x for y, x in self.centers]
        marker = f'zarr/sentinels/{self.run:%Y-%m-%dT%H}/res_0p1/success'
        self.store(marker, e._encode(self.descriptor(marker, b'')), self.first)
        axes = [np.arange(78912), np.arange(64), np.arange(1, 361), y_axis, x_axis,
                np.ones(78912, dtype='i1'), np.full(78912, 360)]
        for (name, count), axis in zip(e.AXES.items(), axes, strict=True):
            indexed = name in ('init_time', 'is_processed', 'max_lead_hours')
            size = count // 2 if indexed else count
            unit = 'hours since 2024-01-01 00:00:00' if name == 'init_time' else 'hours'
            self.meta['res_0p1/' + name] = dict(
                data_type=axis.dtype.name, shape=[count], dimension_names=['init_time' if indexed else name],
                chunk_grid=self.grid([size]), codecs=[e.BYTE_CODEC, dict(name='zstd')],
                attributes=dict(units=unit))
            self.media(f'{e.R}{name}/c/0', Zstd().encode(axis[:size]), self.first)
        self.units = {}
        for i, field in enumerate(e.FIELDS):
            units = '1' if i < 4 else 'K' if i < 6 else 'm s**-1'
            self.units[field] = units
            self.meta['res_0p1/' + field] = dict(
                data_type='float32', dimension_names=list(e.DIMS), shape=[e.AXES[axis] for axis in e.DIMS],
                chunk_grid=self.grid(list(e.OUTER)), attributes=dict(units=units),
                fill_value='NaN', codecs=[dict(name='sharding_indexed', configuration=dict(
                    chunk_shape=list(e.INNER), index_location='end',
                    codecs=[e.BYTE_CODEC, e.BLOSC], index_codecs=e.INDEX_CODECS))])
        self.media(e.P + 'zarr.json', e._encode(dict(zarr_format=3, node_type='group',
                   consolidated_metadata=dict(metadata=self.meta))), self.first)
        self.controls = self.digests.copy()

    @staticmethod
    def grid(shape):
        return dict(configuration=dict(chunk_shape=shape))

    @staticmethod
    def descriptor(name, payload):
        return dict(name=name, bucket=e.BUCKET, generation='42', size=str(len(payload)),
                    storageClass='STANDARD', timeCreated='2024-01-01T07:00:00+00:00',
                    crc32c=base64.b64encode(google_crc32c.Checksum(payload).digest()).decode())

    def store(self, name, payload, receipt, size=16_384, generation=None, span=None, total=None):
        start, end = span or (None, None)
        request = dict(name=name, size=size, generation=generation, start=start, end=end, total=total)
        digest = e._sha(payload)
        record = dict(payload=base64.b64encode(payload).decode(), digest=digest, request=request,
                      expires=self.expires, receipt=receipt.timestamp())
        record['record_digest'] = e._sha(e._encode(record))
        key = e._sha(e._encode(request))
        self.digests[key] = digest
        path = self.archive / (key + '.json')
        path.write_bytes(e._encode(record))
        path.chmod(0o600)
        return path

    def media(self, name, payload, receipt):
        self.store(name, e._encode(self.descriptor(name, payload)), receipt)
        self.store(name, payload, receipt, len(payload), '42')

    def band(self, block):
        length, receipt = (24, self.first) if block == 0 else (1, self.second)
        leads = list(range(block * 24 + 1, block * 24 + length + 1))
        values, parents = {}, {}
        for field in e.FIELDS:
            native = np.broadcast_to((np.arange(64) / 100)[:, None, None, None],
                                     e.INNER[1:]).astype('<f4')
            native += block / 10
            if block == 1 and field == e.FIELDS[0]:
                y, x = self.centers[1]
                native[63, 0, y % 45, x % 45] = np.nan
            payloads = [Blosc(cname='zstd', clevel=5, shuffle=1).encode(native)
                        for _ in range((length + 2) // 3)]
            y, x = self.centers[0]
            shard = np.full((8, 9, 8, 2), 2**64 - 1, dtype='<u8')
            ranges = []
            offset = 0
            for i, payload in enumerate(payloads):
                shard[i, (y % 405) // 45, (x % 360) // 45] = (offset, len(payload))
                ranges.append((offset, offset + len(payload) - 1))
                offset += len(payload)
            suffix = shard.tobytes() + google_crc32c.value(shard.tobytes()).to_bytes(4, 'little')
            name = f'{e.R}{field}/c/6/0/{block}/{y // 405}/{x // 360}'
            total = offset + len(suffix)
            descriptor = self.descriptor(name, b'') | {'size': str(total)}
            self.store(name, e._encode(descriptor), receipt)
            self.store(name, suffix, receipt, len(suffix), '42', (offset, total - 1), total)
            for span, payload in zip(ranges, payloads, strict=True):
                self.last_parent = self.store(name, payload, receipt, len(payload), '42', span, total)
            parents[field] = dict(object=name, generation='42', size=total, ranges=ranges,
                                  index_digest=e._sha(suffix), payload_digests=list(map(e._sha, payloads)))
            chosen = np.stack([native[:, :, y % 45, x % 45] for y, x in self.centers], axis=-1)
            paired = np.concatenate([chosen] * len(payloads), axis=1)[:, :length]
            values[field] = np.where(np.isnan(paired), None, paired).tolist()
        doc = dict(initialization=self.run.isoformat(), readiness=self.ready.isoformat(), release=None,
                   receipt=receipt.isoformat(), expires=datetime.fromtimestamp(self.expires, timezone.utc).isoformat(),
                   source=e.SOURCE, attribution=e.ATTRIBUTION,
                   leads=leads, members=list(e.MEMBERS), town_aliases=list(e.ALIASES),
                   valid=[(self.run + lead * e.HOUR).isoformat() for lead in leads],
                   centers=[[y / 10 - 90, x / 10] for y, x in self.centers],
                   control_digests=self.controls, parents=parents, units=self.units, values=values)
        path = self.output / f'band-{block:02d}.json'
        path.write_bytes(e._encode(doc))
        path.chmod(0o600)
        return path

    def load(self, rights_verified=True):
        return e.import_archive(archive=self.archive, output=self.output, path=self.db,
                                rights_verified=rights_verified)

    def query(self, revision, cutoff=None, **options):
        args = dict(run=self.run.isoformat(), revision=revision, cutoff=(cutoff or self.second).isoformat(),
                    cell_ids=self.cells, fields=e.FIELDS,
                    start=(self.run + 24 * e.HOUR).isoformat(), end=(self.run + 26 * e.HOUR).isoformat())
        with e.ExpandedIndex(self.db) as reader:
            return reader.query(**(args | options))


class ExpandedTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.fixture = Fixture(Path(temp).resolve())
        self.enterContext(patch.object(e.time, 'time', return_value=self.fixture.now))
        self.fixture.band(0)

    def test_boundary_late_member_63_and_idempotent_import(self):
        f = self.fixture
        early_revision = f.load()['revision']
        f.band(1)
        full = f.load()
        revision = full['revision']
        self.assertNotEqual(revision, early_revision)
        self.assertEqual(f.load()['revision'], revision)
        self.assertTrue(f.load()['reused'])
        self.assertEqual(f.db.stat().st_mode & 0o777, 0o600)
        f.archive.rename(f.archive.with_name('offline'))
        f.output.rename(f.output.with_name('offline-bands'))
        result = f.query(revision, end=(f.run + 25 * e.HOUR).isoformat())
        self.assertEqual(result['leads'], [24, 25])
        self.assertEqual(result['counts']['complete_member_ids'], list(range(63)))
        self.assertAlmostEqual(result['values'][63][0][0][1], 0.63)
        self.assertAlmostEqual(result['values'][63][1][0][0], 0.73)
        self.assertIsNone(result['values'][63][1][0][1])
        self.assertEqual(result['gap_reasons'][63][1][0][1], 'native_mask')
        self.assertEqual(f.query(revision, f.first)['gap_reasons'][63][1][0][1], 'late_parent')
        self.assertEqual(f.query(revision)['gap_reasons'][0][2][0][0], 'band_not_retained')
        self.assertEqual(f.query(early_revision)['gap_reasons'][0][1][0][0], 'band_not_retained')

    def test_corrupt_generation_payload_and_unfinished_band_rollback(self):
        f = self.fixture
        pinned = f.load()['revision']
        path = f.band(1)
        good = path.read_bytes()
        doc = json.loads(good)
        doc['parents'][e.FIELDS[0]]['generation'] = '43'
        path.write_bytes(e._encode(doc))
        with self.assertRaisesRegex(ValueError, 'parent or generation'):
            f.load()
        doc = json.loads(good)
        doc['receipt'] = f.first.isoformat()
        path.write_bytes(e._encode(doc))
        with self.assertRaisesRegex(ValueError, 'wrong band receipt'):
            f.load()
        path.write_bytes(good)
        original = f.last_parent.read_bytes()
        damaged = json.loads(original)
        damaged['payload'] = base64.b64encode(b'damaged').decode()
        f.last_parent.write_bytes(e._encode(damaged))
        with self.assertRaisesRegex(ValueError, 'corrupt or expired archive parent'):
            f.load()
        f.last_parent.write_bytes(original)
        doc = json.loads(good)
        doc['values'][e.FIELDS[-1]].pop()
        path.write_bytes(e._encode(doc))
        with self.assertRaisesRegex(ValueError, 'incomplete band values'):
            f.load()
        with e.ExpandedIndex(f.db) as reader:
            self.assertEqual([snap['revision'] for snap in reader.snapshots()], [pinned])
        self.assertEqual(f.query(pinned)['counts']['present'], 1024)

    def test_rights_and_expiry(self):
        f = self.fixture
        with self.assertRaisesRegex(ValueError, 'verified private purpose'):
            f.load(rights_verified=False)
        self.assertFalse(f.db.exists())
        revision = f.load()['revision']
        with patch.object(e.time, 'time', return_value=f.expires):
            with self.assertRaisesRegex(ValueError, 'expired'):
                f.load()
            with e.ExpandedIndex(f.db) as reader:
                self.assertEqual(reader.snapshots(), [])
            result = f.query(revision)
        self.assertEqual(result['counts']['present'], 0)
        self.assertEqual(result['gap_reasons'][63][0][0][0], 'expired_parent')


if __name__ == '__main__':
    unittest.main()
