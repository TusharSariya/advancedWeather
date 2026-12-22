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
            self.g.create_array(name, data=self.expected, dimension_names=('init_time','lead_time','sample','lat','lon'), attributes={'units':'1' if name.endswith('cloud_cover') else ('K' if 'temperature' in name else 'm/s')})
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

class NativeTests(unittest.TestCase):
    def test_index_and_independent_chunk(self):
        import struct
        import google_crc32c
        from m4.wn3 import decode_index, select_ranges, decode_raw_chunk
        raw = struct.pack('<QQQQ', 0, 8, 8, 8)
        index = decode_index(raw + struct.pack('<I', google_crc32c.value(raw)), (2,))
        self.assertEqual(select_ranges(index, [(1,)],object_size=52,index_start=16,index_end=51,cap=8), {(1,):(8,15)})
        payload = struct.pack('<ffff', 0.25, 0.5, 0.75, 1.0)
        # Independent stdlib binary reader vs NumPy's typed array decoder.
        np.testing.assert_array_equal(decode_raw_chunk(payload,(2,2)).ravel(), struct.unpack('<ffff',payload))
        with self.assertRaises(ValueError):
            decode_index(raw+b'xxxx',(2,))

    def test_transport_gate_headers_and_cache(self):
        from m4.wn3 import read_range
        from m4.cache import Cache, Key
        from m4.budget import Ledger
        import time
        from contextlib import contextmanager
        for status,length in ((206,4),(200,4),(206,100)):
            with self.subTest(status=status,length=length), tempfile.TemporaryDirectory() as directory:
                ledger=Ledger(directory+'/budget')
                ledger.open_product('fixture')
                cache=Cache(directory+'/cache')
                import hashlib, json
                revision=hashlib.sha256(json.dumps(['fixture-object','123',(0,3),8],separators=(',', ':')).encode()).hexdigest()
                key=Key('wn3','2026-12-22T00:00:00Z','2026-12-23T00:00:00Z',revision,'all','cloud','surface','native','pair')
                from m4.wn3 import FixtureReader
                reader=FixtureReader(b'abcd',status=status,length=length)
                reads=reader.reads
                args=dict(simulation=True,object_path='fixture-object',attestations=dict(price_verified=True,permission_verified=True,taxes_verified=True,conversion_verified=True,cost_minor=0),ledger=ledger,cache=cache,key=key,product='fixture',token='one',bounds=(0,3),generation='123',object_size=8,reader=reader,rights=dict(store=True,free=True),expires=time.time()+60)
                with self.assertRaises(PermissionError):
                    read_range(**args)
                if status==206 and length==4:
                    self.assertEqual(read_range(**args,permission_verified=True)['payload'],b'abcd')
                    read_range(**args,permission_verified=True)
                    self.assertEqual(reads,[4])
                    with self.assertRaises(ValueError):
                        read_range(**(args | {'bounds':(1,4)}),permission_verified=True)
                    with self.assertRaises(PermissionError):
                        read_range(**(args | {'simulation':False}),permission_verified=True)
                    with self.assertRaises(PermissionError):
                        read_range(**(args | {'attestations':None}),permission_verified=True)
                else:
                    with self.assertRaises(Exception):
                        read_range(**args,permission_verified=True)
                    self.assertEqual(reads,[])
