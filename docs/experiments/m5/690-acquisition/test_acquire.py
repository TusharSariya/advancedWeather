from datetime import timedelta
from email.message import Message
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from acquire import Archive, BLOSC, DIMS, FIELDS, INDEX, INNER, OUTER, Request, field_layout, read_body
from budget import Budget, initialize


class Response:
    def __init__(self, status, headers, payload):
        self.status = status
        self.headers = Message()
        for key, value in headers:
            self.headers[key] = value
        self.payload = payload
        self.read_calls = []

    def read(self, size):
        self.read_calls.append(size)
        return self.payload[:size]


class AcquisitionChecks(unittest.TestCase):
    def test_range_refusals_do_not_read(self):
        req = Request("fixture", 3, "123", 4, 6, 20)
        baseline = [("Content-Length", "3"), ("Content-Range", "bytes 4-6/20"),
                    ("x-goog-generation", "123")]
        for status, changes in ((200, []), (206, [("Content-Length", "3")]),
                                (206, [("Content-Encoding", "gzip")]),
                                (206, [("Transfer-Encoding", "chunked")])):
            with self.subTest(status=status, changes=changes):
                response = Response(status, baseline + changes, b"abc")
                with self.assertRaises(ValueError):
                    read_body(response, req)
                self.assertEqual(response.read_calls, [])
        changed = Response(206, baseline[:-1] + [("x-goog-generation", "125")], b"abc")
        with self.assertRaises(ValueError):
            read_body(changed, req)
        self.assertEqual(changed.read_calls, [])
        good = Response(206, baseline, b"abc")
        self.assertEqual(read_body(good, req), b"abc")
        self.assertEqual(good.read_calls, [3])
        with self.assertRaises(ValueError):
            read_body(Response(206, baseline, b"ab"), req)

    def test_offline_replay_missing_corrupt_and_expired(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            expiry = time.time() + 60
            first = Request("fixture")
            calls = []
            def transport(request):
                calls.append(request)
                return b"fixture payload"
            self.assertEqual(Archive(path, expiry, transport)(first), b"fixture payload")
            replay = Archive(path, expiry)
            self.assertEqual(replay(first), b"fixture payload")
            self.assertEqual(calls, [first])
            with self.assertRaisesRegex(ValueError, "archive miss"):
                replay(Request("absent"))
            with self.assertRaisesRegex(ValueError, "expired"):
                Archive(path, time.time() - 1)(first)
            record = path / (first.identity + ".json")
            data = json.loads(record.read_bytes())
            data["digest"] = "corrupted"
            record.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "invalid cache record"):
                replay(first)

    def test_budget_refuses_overlap_unverified_and_over_cap(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "m5.sqlite"
            with self.assertRaises(FileNotFoundError):
                Budget(path, "first")
            initialize(path)
            with self.assertRaises(FileExistsError):
                initialize(path)
            budget = Budget(path, "first")
            with self.assertRaisesRegex(ValueError, "no active reservation"):
                budget.admit(1)
            end = int(time.time()) + 60
            budget.reserve(cents=1220, attempts=2, byte_limit=20, deadline=end)
            with self.assertRaises(sqlite3.IntegrityError):
                budget.reserve(cents=1, attempts=2, byte_limit=20, deadline=end)
            with self.assertRaisesRegex(ValueError, "aggregate ceiling"):
                Budget(path, "second").reserve(cents=781, attempts=1, byte_limit=1, deadline=end)
            ordinal, _ = budget.admit(12)
            with self.assertRaisesRegex(ValueError, "unfinished attempt"):
                budget.admit(1)
            budget.record(ordinal, 9)
            with self.assertRaisesRegex(ValueError, "ceiling reached"):
                budget.admit(12)
            budget.admit(11)
            budget.stop()
            with self.assertRaisesRegex(ValueError, "no active reservation"):
                budget.admit(1)
            self.assertEqual(budget.report(), dict(attempts=2, response_bytes=9, unresolved=1))

    def test_layout_refuses_unsupported_codecs(self):
        meta = dict(dimension_names=DIMS, shape=[78912, 64, 360, 1801, 3600],
                    data_type="float32",
                    chunk_key_encoding={"name": "default", "configuration": {"separator": "/"}},
                    chunk_grid={"name": "regular", "configuration": {"chunk_shape": OUTER}},
                    codecs=[{"name": "sharding_indexed", "configuration": {
                        "index_location": "end", "chunk_shape": INNER, "codecs": BLOSC,
                        "index_codecs": INDEX}}])
        field_layout(meta)
        meta["codecs"][0]["configuration"]["index_location"] = "start"
        with self.assertRaisesRegex(ValueError, "unsupported field layout"):
            field_layout(meta)

    def test_two_bands_use_shared_ranges_and_replay_identically(self):
        import base64
        import google_crc32c
        import numpy as np
        from numcodecs import Blosc, Zstd
        from acquire import ARRAYS, BUCKET, EPOCH, GROUP, INDEX_BYTES, ROOT, acquire, encoded

        initialization = EPOCH + timedelta(hours=6)
        axes = dict(init_time=np.arange(78912, dtype="<i8"), sample=np.arange(64, dtype="<i4"),
                    lead_time=np.arange(1, 361, dtype="<i8"), lat=(np.arange(1801)/10-90).astype("<f4"),
                    lon=(np.arange(3600)/10).astype("<f4"), is_processed=np.ones(78912, dtype="i1"),
                    max_lead_hours=np.full(78912, 360, dtype="<f4"))
        axis_units = dict(init_time="hours since 2024-01-01 00:00:00", lead_time="hours",
                          max_lead_hours="hours")
        metadata = {}
        objects = {}
        for name, array in axes.items():
            chunk_size = len(array)//2 if name in ("init_time", "max_lead_hours") else len(array)
            metadata["res_0p1/" + name] = dict(
                shape=[ARRAYS[name]], dimension_names=["init_time" if name in
                        ("is_processed", "max_lead_hours") else name],
                chunk_grid=dict(configuration=dict(chunk_shape=[chunk_size])),
                codecs=[{"name": "bytes", "configuration": {"endian": "little"}},
                        {"name": "zstd"}], data_type=str(array.dtype),
                attributes={"units": axis_units.get(name)})
            objects[GROUP + name + "/c/0"] = Zstd().encode(array[:chunk_size])
        for name in FIELDS:
            units = "1" if name.endswith("cloud_cover") else "K" if "temperature" in name else "m/s"
            metadata["res_0p1/" + name] = dict(
                attributes={"units": units}, dimension_names=DIMS, shape=[78912, 64, 360, 1801, 3600],
                data_type="float32", chunk_key_encoding={"name": "default", "configuration": {"separator": "/"}},
                chunk_grid={"name": "regular", "configuration": {"chunk_shape": OUTER}},
                codecs=[{"name": "sharding_indexed", "configuration": {"index_location": "end",
                         "chunk_shape": INNER, "codecs": BLOSC, "index_codecs": INDEX}}])
        objects[ROOT + "zarr.json"] = encoded(dict(zarr_format=3, node_type="group",
                                                   consolidated_metadata=dict(metadata=metadata)))
        objects[f"zarr/sentinels/{initialization:%Y-%m-%dT%H}/res_0p1/success"] = b""
        array = np.zeros(INNER, dtype="<f4")
        array[0, 1, :, :, :] = 0.25
        array[0, 2, 0, :, :] = np.nan
        payload = Blosc(cname="zstd", clevel=5, shuffle=Blosc.SHUFFLE).encode(array)
        index = np.zeros((8, 9, 8, 2), dtype="<u8")
        for i in range(8):
            index[i, 3, 4] = (i * len(payload), len(payload))
        index = index.tobytes()
        shard = payload * 8 + index + google_crc32c.value(index).to_bytes(4, "little")
        for field in FIELDS:
            for block in (0, 1):
                objects[GROUP + f"{field}/c/6/0/{block}/3/8"] = shard

        attempts = []
        def fake(request):
            attempts.append(request)
            content = objects[request.name]
            if request.generation is None:
                return encoded(dict(name=request.name, bucket=BUCKET, storageClass="STANDARD",
                                    generation="123", size=str(len(content)),
                                    timeCreated="2024-01-01T14:00:00Z",
                                    crc32c=base64.b64encode(google_crc32c.Checksum(content).digest()).decode()))
            if request.start is None:
                return content
            return content[request.start:request.end + 1]

        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            expiry = time.time() + 120
            live = []
            acquire(Archive(cache, expiry, fake), initialization, 25, lambda _, data: live.append(data))
            self.assertEqual(len(attempts), 17 + 16 + 16 + 72)
            self.assertEqual(sum(r.size == INDEX_BYTES for r in attempts), 16)
            self.assertEqual(live[0]["values"][FIELDS[0]][1][0], [0.25, 0.25])
            self.assertEqual(live[0]["values"][FIELDS[0]][2][0], [None, None])
            offline = []
            acquire(Archive(cache, expiry), initialization, 25, lambda _, data: offline.append(data))
            self.assertEqual(live, offline)
            self.assertEqual(len(attempts), 121)


if __name__ == "__main__":
    unittest.main()
