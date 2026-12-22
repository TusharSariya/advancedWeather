import tempfile
import unittest
import numpy as np
import zarr
from m4.wn3 import FIELDS, extract, chunk_range

class DecodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.g = zarr.open_group(self.tmp.name, mode='w')
        for name, data in dict(init_time=[99], lead_time=[24,25,26], sample=list(range(64)), lat=[47.4,47.6], lon=[306.4,307.3], is_processed=[True], max_lead_hours=[360]).items():
            self.g.create_array(name, data=np.array(data))
        self.expected = np.arange(64*3*2*2).reshape(1,3,64,2,2).astype('float32') / 1000
        for name in FIELDS:
            self.g.create_array(name, data=self.expected, dimension_names=('init_time','lead_time','sample','lat','lon'))
        self.args = dict(init_index=0, expected_init=99, expected_members=np.arange(64), expected_leads=[24,25,26], sentinel_present=True, release_utc='2026-12-22T08:00:00Z', receipt_utc='2026-12-22T09:00:00Z')

    def test_values(self):
        result = extract(self.tmp.name, **self.args)
        for field in FIELDS:
            # Independent direct NumPy fixture oracle, not another Zarr decoder.
            np.testing.assert_array_equal(result['values'][field][:,:,0], self.expected[0,:,:,1,1].T)
            np.testing.assert_array_equal(result['values'][field][:,:,1], self.expected[0,:,:,0,0].T)

    def test_missing_shuffled_stale_incomplete(self):
        for key, value in [('sentinel_present',False), ('expected_init',98), ('expected_members',np.arange(64)[::-1]), ('expected_leads',[24,25,27])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                extract(self.tmp.name, **(self.args | {key:value}))
        self.g['total_cloud_cover'][0,0,0,1,1] = np.nan
        with self.assertRaises(ValueError):
            extract(self.tmp.name, **self.args)

    def test_ranges(self):
        self.assertEqual(chunk_range(10,20,object_size=100,index_start=80,index_end=99,cap=32),(10,29))
        for offset, length in [(2**64-1,2**64-1),(75,10),(10,33),(-1,1)]:
            with self.assertRaises(ValueError):
                chunk_range(offset,length,object_size=100,index_start=80,index_end=99,cap=32)
