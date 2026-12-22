import hashlib
import pathlib
import struct
import tempfile
import unittest
import google_crc32c
from m4.wn3.retained import RetainedShard


class RetainedTests(unittest.TestCase):
    def test_ranges_and_independent_decode(self):
        for location in ('start', 'end'):
            with self.subTest(location=location), tempfile.TemporaryDirectory() as directory:
                offset = 36 if location == 'start' else 0
                raw = struct.pack('<QQQQ', offset, 8, offset+8, 8)
                index = raw + struct.pack('<I', google_crc32c.value(raw))
                data = struct.pack('<ffff', .25, .5, .75, 1)
                payload = index+data if location == 'start' else data+index
                path = pathlib.Path(directory)/'shard'
                path.write_bytes(payload)
                args = dict(digest=hashlib.sha256(payload).hexdigest(),object_size=len(payload),max_bytes=100)
                with RetainedShard(path, **args) as shard:
                    result = shard.chunks([(1,), (0,), (1,)], chunks_per_shard=(2,), chunk_shape=(2,), index_location=location,index_codecs=('bytes-little','crc32c'),chunk_codecs=('float32-little',),cap=8)
                    self.assertEqual(result[(1,)].tolist(),list(struct.unpack('<ff',data[8:])))
                    self.assertEqual(result[(0,)].tolist(),list(struct.unpack('<ff',data[:8])))
                    self.assertEqual(len(shard.reads),3)
                    with self.assertRaises(ValueError):
                        shard.read(0,100)
                    path.write_bytes(payload[:-1])
                    with self.assertRaises(ValueError):
                        shard.read(0,1)
                path.write_bytes(payload)
                with self.assertRaises(ValueError):
                    RetainedShard(path, **(args | {'digest':'0'*64}))
                with self.assertRaises(ValueError):
                    RetainedShard(path, **(args | {'max_bytes':10}))

    def test_unsupported_and_corrupt_index(self):
        with tempfile.TemporaryDirectory() as directory:
            path=pathlib.Path(directory)/'shard'
            payload=b'\0'*24
            path.write_bytes(payload)
            with RetainedShard(path,digest=hashlib.sha256(payload).hexdigest(),object_size=24,max_bytes=24) as shard:
                args=dict(chunks_per_shard=(1,),chunk_shape=(1,),index_location='end',index_codecs=('bytes-little','crc32c'),chunk_codecs=('float32-little',),cap=4)
                with self.assertRaises(ValueError):
                    shard.chunks([(0,)],**(args | {'chunk_codecs':('zstd',)}))
                self.assertEqual(shard.reads,[])
                with self.assertRaises(ValueError):
                    shard.chunks([(0,)],**args)
