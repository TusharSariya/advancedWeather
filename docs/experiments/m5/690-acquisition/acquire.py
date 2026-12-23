"""Acquire or replay one native WN3 canonical 0.1-degree paired path."""
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.client
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
from urllib.parse import quote, urlencode

from budget import Budget, CAMPAIGN, initialize
from m4.cache import deadline
from m4.wn3 import FIELDS, SITES, decode_index, select_ranges

BUCKET = "weathernext_3_0_0_ensembles"
HOST = "storage.googleapis.com"
ROOT = "zarr/predictions.zarr/"
GROUP = ROOT + "res_0p1/"
EPOCH = datetime(2024, 1, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
OUTER = [1, 64, 24, 405, 360]
INNER = [1, 64, 3, 45, 45]
DIMS = ["init_time", "sample", "lead_time", "lat", "lon"]
INDEX_BYTES = 8 * 9 * 8 * 16 + 4
RAW_BYTES = 64 * 3 * 45 * 45 * 4
ARRAYS = {"init_time": 78912, "sample": 64, "lead_time": 360,
          "lat": 1801, "lon": 3600, "is_processed": 78912, "max_lead_hours": 78912}
BLOSC = [{"name": "bytes", "configuration": {"endian": "little"}},
         {"name": "blosc", "configuration": {"typesize": 4, "cname": "zstd",
          "clevel": 5, "shuffle": "shuffle", "blocksize": 0}}]
INDEX = [{"name": "bytes", "configuration": {"endian": "little"}}, {"name": "crc32c"}]
MAX_META = 16_384
MAX_CONTROL_MEDIA = 1_048_576


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()


def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temp, path)
        finally:
            temp.unlink()


@dataclass(frozen=True)
class Request:
    name: str
    size: int = MAX_META
    generation: str | None = None
    start: int | None = None
    end: int | None = None
    total: int | None = None

    @property
    def identity(self):
        return sha256(encoded(asdict(self))).hexdigest()

    @property
    def cap(self):
        return self.size + int(self.generation is None)


def one(headers, key):
    values = headers.get_all(key) or []
    require(len(values) <= 1, "ambiguous response header")
    return values[0] if values else None


def read_body(response, request):
    headers = response.headers
    span = request.start is not None
    require(response.status == (206 if span else 200), "unexpected response status")
    require(not one(headers, "Content-Encoding"), "transcoded response")
    expected_range = f"bytes {request.start}-{request.end}/{request.total}" if span else None
    require(one(headers, "Content-Range") == expected_range, "unexpected range")
    if request.generation is not None:
        require(one(headers, "x-goog-generation") == request.generation, "generation changed")
    length = one(headers, "Content-Length")
    transfer = one(headers, "Transfer-Encoding")
    if request.generation is None and transfer == "chunked" and length is None:
        payload = response.read(request.cap)
        require(0 < len(payload) <= request.size, "metadata body exceeds cap")
        return payload
    require(transfer is None and length is not None and length.isascii() and length.isdigit(),
            "unverified response size")
    length = int(length)
    require(0 < length <= request.size and
            (request.generation is None or length == request.size), "unexpected response size")
    payload = response.read(length)
    require(len(payload) == length, "truncated response")
    return payload


class Transport:
    def __init__(self, budget, project, credential):
        self.budget = budget
        self.project = project
        self.credential = credential

    def __call__(self, request):
        query = {"userProject": self.project}
        headers = {"Accept-Encoding": "identity", "Authorization": f"Bearer {self.credential}"}
        if request.generation is None:
            query["fields"] = "bucket,name,size,generation,storageClass,timeCreated,crc32c"
        else:
            query.update(alt="media", generation=request.generation, ifGenerationMatch=request.generation)
        if request.start is not None:
            headers["Range"] = f"bytes={request.start}-{request.end}"
        path = f"/storage/v1/b/{BUCKET}/o/{quote(request.name, safe='')}?{urlencode(query)}"
        attempt, end = self.budget.admit(request.cap)
        connection = http.client.HTTPSConnection(HOST, timeout=15)
        try:
            remaining = min(30, end - time.time())
            require(remaining > 0, "reservation deadline reached")
            with deadline(remaining):
                connection.request("GET", path, headers=headers)
                payload = read_body(connection.getresponse(), request)
            self.budget.record(attempt, len(payload))
            return payload
        except BaseException:
            self.budget.stop()
            raise
        finally:
            connection.close()


class Archive:
    def __init__(self, path, expires, transport=None):
        self.path = path
        self.expires = expires
        self.transport = transport
        self.receipts = {}
        self.digests = {}

    def __call__(self, request):
        import base64
        path = self.path / (request.identity + ".json")
        require(time.time() < self.expires, "archive expired")
        if path.exists():
            require(path.stat().st_size <= request.cap * 2 + 4096, "oversized cache envelope")
        else:
            require(self.transport is not None, "offline archive miss")
            data = self.transport(request)
            receipt = time.time()
            cache_record = {"request": asdict(request), "digest": sha256(data).hexdigest(),
                            "receipt": receipt, "expires": self.expires,
                            "payload": base64.b64encode(data).decode()}
            cache_record["record_digest"] = sha256(encoded(cache_record)).hexdigest()
            atomic_write(path, encoded(cache_record))
        record = json.loads(path.read_bytes())
        data = base64.b64decode(record["payload"], validate=True)
        record_digest = record.pop("record_digest", None)
        require(record_digest == sha256(encoded(record)).hexdigest()
                and record["request"] == asdict(request) and record["expires"] == self.expires
                and 0 < record["receipt"] <= time.time() < self.expires
                and 0 < len(data) <= request.size
                and (request.generation is None or len(data) == request.size)
                and sha256(data).hexdigest() == record["digest"], "invalid cache record")
        self.receipts[request.identity] = record["receipt"]
        self.digests[request.identity] = record["digest"]
        return data


def properties(fetch, name):
    doc = json.loads(fetch(Request(name)))
    require(doc["bucket"] == BUCKET and doc["name"] == name and doc["storageClass"] == "STANDARD"
            and re.fullmatch(r"[1-9][0-9]{0,24}", doc["generation"])
            and re.fullmatch(r"(0|[1-9][0-9]{0,10})", doc["size"]), "object identity or class")
    return doc


def media(fetch, name):
    import base64
    import google_crc32c
    doc = properties(fetch, name)
    size = int(doc["size"])
    require(0 < size <= MAX_CONTROL_MEDIA, "control object size")
    content = fetch(Request(name, size, doc["generation"]))
    require(google_crc32c.Checksum(content).digest() == base64.b64decode(doc["crc32c"],
            validate=True), "control object checksum")
    return content


def field_layout(meta):
    cfg, = meta["codecs"]
    shard = cfg["configuration"]
    require(meta["dimension_names"] == DIMS and meta["shape"] == list(ARRAYS[n] for n in DIMS)
            and meta["data_type"] == "float32"
            and meta["chunk_key_encoding"] == {"name": "default", "configuration": {"separator": "/"}}
            and meta["chunk_grid"] == {"name": "regular", "configuration": {"chunk_shape": OUTER}}
            and cfg["name"] == "sharding_indexed" and shard["index_location"] == "end"
            and shard["chunk_shape"] == INNER and shard["codecs"] == BLOSC
            and shard["index_codecs"] == INDEX, "unsupported field layout")


def load_axes(meta, fetch, init_index):
    import numpy as np
    from numcodecs import Zstd
    axes = {}
    for name, count in ARRAYS.items():
        item = meta[name]
        codecs = item["codecs"]
        dtype = np.dtype(item["data_type"])
        indexed = name in ("init_time", "max_lead_hours", "is_processed")
        chunk_size, = item["chunk_grid"]["configuration"]["chunk_shape"]
        allowed_sizes = (count, count // 2) if indexed else (count,)
        require(item["shape"] == [count] and item["dimension_names"] ==
                ["init_time" if indexed else name] and chunk_size in allowed_sizes
                and [c["name"] for c in codecs] == ["bytes", "zstd"] and dtype.kind in "buif"
                and codecs[0].get("configuration", {}).get("endian", "little") == "little"
                and ("configuration" in codecs[0] or dtype.itemsize == 1)
                and 1 <= dtype.itemsize <= 8, "unsupported axis encoding")
        chunk = init_index // chunk_size if indexed else 0
        raw = media(fetch, GROUP + name + f"/c/{chunk}")
        left = bytearray(chunk_size * dtype.itemsize)
        right = bytearray(b"\xff") * len(left)
        Zstd().decode(raw, out=left)
        Zstd().decode(raw, out=right)
        require(left == right, "short coordinate frame")
        values = np.frombuffer(left, dtype=dtype.newbyteorder("<"))
        axes[name] = values[init_index % chunk_size] if indexed else values
    return axes


def nearest(axis, target):
    import numpy as np
    distance = np.abs(axis.astype(np.float64) - target)
    return int(np.flatnonzero(distance <= distance.min() + 2e-5)[0])


def interval(fetch, name, descriptor, start, end):
    size = int(descriptor["size"])
    return fetch(Request(name, end - start + 1, descriptor["generation"], start, end, size))


def decode(payload):
    import numpy as np
    from numcodecs import Blosc
    require(len(payload) >= 16, "truncated Blosc header")
    raw_size, block_size, encoded_size = struct.unpack_from("<III", payload, 4)
    require(raw_size == RAW_BYTES and 0 < block_size <= RAW_BYTES
            and encoded_size == len(payload), "invalid Blosc envelope")
    output = np.empty(INNER, dtype="<f4")
    Blosc().decode(payload, out=output)
    return output[0]


def acquire(fetch, initialization, horizon, save):
    import numpy as np
    index = int((initialization - EPOCH) // HOUR)
    require(initialization == EPOCH + index * HOUR and initialization.hour % 6 == 0
            and 0 <= index < ARRAYS["init_time"], "select one synoptic initialization")
    sentinel = properties(fetch, f"zarr/sentinels/{initialization:%Y-%m-%dT%H}/res_0p1/success")
    readiness = datetime.fromisoformat(sentinel["timeCreated"])
    require(sentinel["size"] == "0" and readiness.utcoffset() == timedelta(0)
            and initialization <= readiness <= datetime.now(timezone.utc), "invalid readiness sentinel")
    root = json.loads(media(fetch, ROOT + "zarr.json"))
    require(root["zarr_format"] == 3 and root["node_type"] == "group", "invalid root metadata")
    meta = {name: item for path, item in root["consolidated_metadata"]["metadata"].items()
            if (name := path.removeprefix("res_0p1/")) != path}
    axes = load_axes(meta, fetch, index)
    require(meta["init_time"]["attributes"]["units"] == "hours since 2024-01-01 00:00:00"
            and meta["lead_time"]["attributes"]["units"] == "hours"
            and meta["max_lead_hours"]["attributes"]["units"] == "hours"
            and axes["init_time"] == index and axes["is_processed"] == 1
            and axes["max_lead_hours"] == 360, "unqualified initialization or horizon")
    require(np.array_equal(axes["sample"], np.arange(64))
            and np.array_equal(axes["lead_time"], np.arange(1, 361))
            and np.allclose(axes["lat"], np.arange(1801) / 10 - 90, rtol=0, atol=1e-5)
            and np.allclose(axes["lon"], np.arange(3600) / 10, rtol=0, atol=2e-5),
            "invalid member, lead or spatial coordinates")
    sites = [(nearest(axes["lat"], lat), nearest(axes["lon"], lon)) for lat, lon in SITES]
    require(len({(y // 45, x // 45) for y, x in sites}) == 1, "sites do not share an inner chunk")
    y, x = sites[0]
    fields = {}
    for field in FIELDS:
        field_layout(meta[field])
        units = meta[field]["attributes"]["units"]
        allowed = {"1"} if field.endswith("cloud_cover") else (
                  {"K"} if "temperature" in field else {"m/s", "m s-1", "m s**-1"})
        require(units in allowed, "wrong native field units")
        fields[field] = units
    control_receipt = max(fetch.receipts.values())
    control_digests = dict(fetch.digests)
    for block in range(math.ceil(horizon / 24)):
        band = str(block)
        values = {}
        parents = {}
        previously_read = set(fetch.receipts)
        for field in fields:
            name = GROUP + f"{field}/c/{index}/0/{band}/{y // 405}/{x // 360}"
            desc = properties(fetch, name)
            total = int(desc["size"])
            require(INDEX_BYTES < total <= (RAW_BYTES + 16) * 576 + INDEX_BYTES,
                    "shard size exceeds proven encoding envelope")
            suffix = interval(fetch, name, desc, total - INDEX_BYTES, total - 1)
            grid = decode_index(suffix, (8, 9, 8))
            count = math.ceil(min(24, horizon - block * 24) / 3)
            coords = [(step, (y % 405) // 45, (x % 360) // 45) for step in range(count)]
            spans = select_ranges(grid, coords, object_size=total, index_start=total - INDEX_BYTES,
                                  index_end=total - 1, cap=RAW_BYTES + 16)
            ordered = sorted(spans.values())
            require(all(a[1] < b[0] for a, b in zip(ordered, ordered[1:])),
                    "overlapping selected ranges")
            chunks = []
            digests = []
            for start, end in spans.values():
                payload = interval(fetch, name, desc, start, end)
                data = decode(payload)
                paired = np.stack([data[:, :, row % 45, col % 45] for row, col in sites], axis=-1)
                require(not np.isinf(paired).any(), "infinite native value")
                if field.endswith("cloud_cover"):
                    finite = paired[np.isfinite(paired)]
                    require(not ((finite < 0) | (finite > 1)).any(), "cloud fraction outside native range")
                chunks.append(paired)
                digests.append(sha256(payload).hexdigest())
            selected = np.concatenate(chunks, axis=1)[:, :min(24, horizon - block * 24), :]
            values[field] = np.where(np.isnan(selected), None, selected).tolist()
            parents[field] = dict(object=name, generation=desc["generation"], size=total,
                                  ranges=list(spans.values()), index_digest=sha256(suffix).hexdigest(),
                                  payload_digests=digests)
        receipt = max([control_receipt] + [instant for key, instant in fetch.receipts.items()
                                          if key not in previously_read])
        leads = list(range(block * 24 + 1, min((block + 1) * 24, horizon) + 1))
        save(block, dict(initialization=initialization.isoformat(), release=None,
                         readiness=sentinel["timeCreated"], receipt=utc(receipt),
                         expires=utc(fetch.expires), members=list(range(64)), leads=leads,
                         town_aliases=["st-johns", "whitbourne"],
                         valid=[(initialization + lead * HOUR).isoformat() for lead in leads],
                         centers=[[float(axes["lat"][row]), float(axes["lon"][col])]
                                  for row, col in sites], units=fields, values=values, parents=parents,
                         control_digests=control_digests, source=f"gs://{BUCKET}/{GROUP}",
                         attribution="Google WeatherNext 3"))


def outside_repository(path):
    resolved = path.expanduser().resolve()
    require(not resolved.is_relative_to(Path(__file__).resolve().parents[4]),
            "private path must be outside the checkout")
    return resolved


def private(path):
    path = outside_repository(path)
    stat = path.stat()
    require(stat.st_uid == os.getuid() and stat.st_mode & 0o077 == 0, "private path permissions")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("ledger-init", "reserve", "live", "replay"))
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "ledger-init":
        initialize(CAMPAIGN)
        return
    require(args.plan is not None, "private plan required")
    doc = json.loads(private(args.plan).read_bytes())
    initialization = datetime.fromisoformat(doc["initialization"])
    horizon, end, expires = (doc[k] for k in ("horizon", "deadline_epoch", "expiry_epoch"))
    archive_input = Path(doc["archive"])
    require(archive_input.is_absolute(), "archive path must be absolute")
    archive_path = private(archive_input)
    require(archive_path.is_dir() and initialization.utcoffset() == timedelta(0)
            and type(horizon) is int and 1 <= horizon <= 360
            and type(end) is int and type(expires) is int and end < expires <= end + 604800
            and re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", doc["billing_project"])
            and doc["billing_and_rights_verified"] is True, "unreviewed or invalid private plan")
    reservation = sha256(encoded(doc)).hexdigest()
    if args.action == "reserve":
        now = time.time()
        require(now < end <= now + 1800 and expires <= now + 604800,
                "session or retention window exceeds cap")
        Budget(CAMPAIGN, reservation).reserve(cents=1220, attempts=1220,
                                               byte_limit=2 * 1024**3, deadline=end)
        return

    require(args.output is not None, "private output directory required")
    output_dir = private(args.output)
    require(output_dir.is_dir() and output_dir != archive_path, "invalid output directory")
    budget = None
    transport = None
    if args.action == "live":
        require(time.time() < end, "reservation expired")
        credential = sys.stdin.readline(4096).strip()
        require(re.fullmatch(r"[A-Za-z0-9_.~-]{20,4095}", credential), "invalid credential input")
        budget = Budget(CAMPAIGN, reservation)
        transport = Transport(budget, doc["billing_project"], credential)
    archive = Archive(archive_path, expires, transport)
    completed = 0
    qualified = 0

    def save(block, data):
        nonlocal completed, qualified
        path = output_dir / f"band-{block:02d}.json"
        content = encoded(data)
        if path.exists():
            require(path.stat().st_size == len(content) and path.read_bytes() == content,
                    "existing output differs")
        else:
            atomic_write(path, content)
        populated = sum(v is not None for field in data["values"].values()
                        for member in field for lead in member for v in lead)
        complete_leads = sum(all(v is not None for field in data["values"].values()
                                 for member in field for v in member[i])
                             for i in range(len(data["leads"])))
        completed += len(data["leads"])
        qualified += complete_leads
        print(json.dumps(dict(band=block, leads=len(data["leads"]), populated=populated,
                             qualified_leads=complete_leads,
                             expected=len(FIELDS) * 64 * len(data["leads"]) * 2)), flush=True)

    try:
        acquire(archive, initialization, horizon, save)
    except BaseException:
        if budget:
            budget.stop()
        raise
    finally:
        print(json.dumps(dict(processed_leads=completed, qualified_leads=qualified, **(budget.report() if budget else
                         dict(attempts=0, response_bytes=0, unresolved=0)))), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Acquisition stopped ({type(exc).__name__}).", file=sys.stderr)
        sys.exit(1)
