"""Bounded reads of operator-retained Zarr shards. No provider transport."""
from pathlib import Path
import hashlib
import os

from . import decode_index, select_ranges, decode_raw_chunk


class RetainedShard:
    """Pin an existing local shard by digest before interpreting its index.

    The caller supplies reviewed native metadata. Only the bytes/CRC32C index
    and raw float32 chunk profile are supported. Unsupported codecs must never
    be silently interpreted as raw data.
    """
    def __init__(self, path, *, digest, object_size, max_bytes):
        if any(type(v) is not int or v <= 0 for v in (object_size, max_bytes)):
            raise ValueError('positive byte bounds required')
        if object_size > max_bytes:
            raise ValueError('retained object exceeds inspection budget')
        self.file = Path(path).open('rb')
        self.reads = []
        try:
            stat = os.fstat(self.file.fileno())
            if stat.st_size != object_size:
                raise ValueError('object size changed')
            self.identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            self.size = object_size
            actual = hashlib.sha256()
            remaining = object_size
            while remaining:
                part = self.file.read(min(65536, remaining))
                if not part:
                    raise ValueError('partial retained object')
                actual.update(part)
                remaining -= len(part)
            if actual.hexdigest() != digest:
                raise ValueError('retained object integrity mismatch')
            self._unchanged()
        except BaseException:
            self.file.close()
            raise

    def _unchanged(self):
        stat = os.fstat(self.file.fileno())
        if self.identity != (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns):
            raise ValueError('retained object changed')

    def read(self, start, end):
        if any(type(v) is not int for v in (start, end)) or not 0 <= start <= end < self.size:
            raise ValueError('range outside retained object')
        self._unchanged()
        self.file.seek(start)
        payload = self.file.read(end-start+1)
        self._unchanged()
        if len(payload) != end-start+1:
            raise ValueError('partial retained range')
        self.reads.append((start, end))
        return payload

    def chunks(self, selections, *, chunks_per_shard, chunk_shape, index_location,
               index_codecs, chunk_codecs, cap):
        import math
        if index_codecs != ('bytes-little', 'crc32c') or chunk_codecs != ('float32-little',):
            raise ValueError('unsupported codec profile')
        if not chunks_per_shard or any(type(n) is not int or n <= 0 for n in chunks_per_shard):
            raise ValueError('invalid shard shape')
        size = math.prod(chunks_per_shard)*16+4
        if size > 16*1024**2 or size > self.size or index_location not in ('start', 'end'):
            raise ValueError('invalid index extent')
        start = 0 if index_location == 'start' else self.size-size
        end = start+size-1
        index = decode_index(self.read(start, end), chunks_per_shard)
        ranges = select_ranges(index, selections, object_size=self.size, index_start=start,
                               index_end=end, cap=cap)
        # Read each selected range once, preserving the coordinate-to-chunk map.
        decoded = {bounds: decode_raw_chunk(self.read(*bounds), chunk_shape)
                   for bounds in dict.fromkeys(ranges.values())}
        return {coordinate: decoded[bounds] for coordinate, bounds in ranges.items()}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.file.close()
