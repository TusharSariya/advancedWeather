"""Offline manifest admission for operator-reviewed WN3 object reads."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Read:
    object_path: str
    generation: str
    object_size: int
    start: int
    end: int
    purpose: str


def plan(reads, *, requests_used=0, bytes_used=0):
    """Deduplicate pinned ranges, including all metadata and readiness reads.

    The manifest is a bound, not access authority or a price estimate.
    Retained objects should be omitted only after their integrity and expiry
    have been checked by the operator's cache layer.
    """
    if any(type(v) is not int or v < 0 for v in (requests_used, bytes_used)):
        raise ValueError('invalid prior usage')
    unique = {}
    objects = {}
    for read in reads:
        if not isinstance(read, Read):
            raise ValueError('reviewed Read required')
        if not read.object_path or not read.generation or not read.purpose:
            raise ValueError('missing identity or purpose')
        if any(type(v) is not int for v in (read.object_size, read.start, read.end)):
            raise ValueError('integer byte bounds required')
        if not 0 <= read.start <= read.end < read.object_size:
            raise ValueError('range outside object')
        identity = (read.generation, read.object_size)
        if objects.setdefault(read.object_path, identity) != identity:
            raise ValueError('mixed object revisions')
        key = (read.object_path, read.generation, read.start, read.end)
        unique.setdefault(key, read)
    requests = requests_used + len(unique)
    byte_count = bytes_used + sum(r.end-r.start+1 for r in unique.values())
    if requests > 32 or byte_count > 256*1024**2:
        raise ValueError('session cap exceeded')
    return {'reads': tuple(unique.values()), 'requests': requests,
            'bytes': byte_count, 'seconds_limit': 180}
