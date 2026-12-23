"""Private, offline importer and pinned reader for the #737 WN3 archive."""
import argparse
import base64
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import struct
import tempfile
import time

from . import FIELDS, SITES, decode_index, select_ranges
from .native import BLOSC, BYTE_CODEC, EPOCH, INDEX_CODECS, INNER, OUTER, P, R
from .trajectories import HOUR, MEMBERS, _hour, _selection

DEFAULT_DB = Path.home() / '.local/state/advancedWeather/m5-wn3.sqlite'
BUCKET = 'weathernext_3_0_0_ensembles'
SOURCE = f'gs://{BUCKET}/{R}'
ATTRIBUTION = 'Google WeatherNext 3'
RIGHTS = 'owner-personal-experiment-private-no-redistribution'
ALIASES = ('st-johns', 'whitbourne')
WIDTH = 3600
AXES = dict(init_time=78912, sample=64, lead_time=360, lat=1801, lon=WIDTH,
            is_processed=78912, max_lead_hours=78912)
DIMS = ('init_time', 'sample', 'lead_time', 'lat', 'lon')
INDEX_SIZE = 8 * 9 * 8 * 16 + 4
DECODED_SIZE = math.prod(INNER) * 4
GENERATION = re.compile(r'[1-9][0-9]{0,24}')
DIGEST = re.compile(r'[a-f0-9]{64}')
SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    run TEXT, revision TEXT PRIMARY KEY, metadata TEXT
);
CREATE TABLE IF NOT EXISTS snapshot_bands (
    revision TEXT, band TEXT, PRIMARY KEY (revision, band)
);
CREATE TABLE IF NOT EXISTS bands (
    id TEXT PRIMARY KEY, receipt TEXT, parents TEXT
);
CREATE TABLE IF NOT EXISTS samples (
    band TEXT, lead INTEGER, field TEXT, payload BLOB,
    PRIMARY KEY (band, lead, field)
) WITHOUT ROWID;
PRAGMA user_version=1;
"""


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _sha(data):
    return sha256(data).hexdigest()


def _utc(value):
    dt = datetime.fromisoformat(value)
    _require(dt.utcoffset() == timezone.utc.utcoffset(None), 'UTC timestamp required')
    return dt


def _private(path, *, directory=False):
    requested = Path(path).expanduser()
    path = requested.resolve()
    ancestors = (path, *path.parents) if directory else path.parents
    _require(path == requested.absolute() and not any((parent / '.git').exists() for parent in ancestors),
             'use an absolute, non-symlink private path outside the checkout')
    info = path.stat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    _require(kind(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
             'private path ownership or permissions')
    return path


def _read(path, limit):
    with _private(path).open('rb') as stream:
        data = stream.read(limit + 1)
    _require(0 < len(data) <= limit, 'archive read size outside bound')
    return data


class _Archive:
    """Resolve only the content-addressed requests named by completed bands."""

    def __init__(self, path, expires, now):
        self.path = path
        self.expires = expires
        self.now = now
        self.reads = {}

    def fetch(self, name, size=16_384, generation=None, span=None, total=None):
        start, end = span or (None, None)
        request = dict(name=name, size=size, generation=generation, start=start, end=end, total=total)
        key = _sha(_encode(request))
        record = json.loads(_read(self.path / (key + '.json'), size * 2 + 4098))
        checksum = record.pop('record_digest')
        payload = base64.b64decode(record['payload'], validate=True)
        received = record['receipt']
        _require(checksum == _sha(_encode(record)) and record['request'] == request
                 and record['expires'] == self.expires
                 and 0 < received <= self.now < self.expires
                 and 0 < len(payload) <= size
                 and (generation is None or len(payload) == size)
                 and _sha(payload) == record['digest'], 'corrupt or expired archive parent')
        self.reads[key] = (record['digest'], received)
        return payload

    def descriptor(self, name):
        doc = json.loads(self.fetch(name))
        _require(doc['bucket'] == BUCKET and doc['name'] == name and doc['storageClass'] == 'STANDARD'
                 and GENERATION.fullmatch(doc['generation'])
                 and re.fullmatch(r'0|[1-9][0-9]{0,10}', doc['size']), 'archive object identity')
        return doc

    def media(self, name):
        import google_crc32c

        doc = self.descriptor(name)
        length = int(doc['size'])
        _require(0 < length <= 1_048_576, 'control media outside byte bound')
        data = self.fetch(name, length, doc['generation'])
        _require(google_crc32c.Checksum(data).digest() ==
                 base64.b64decode(doc['crc32c'], validate=True), 'control media checksum')
        return data

    def interval(self, name, generation, total, span):
        return self.fetch(name, span[1] - span[0] + 1, generation, span, total)


def _axis(name, meta, archive, index):
    import numpy as np
    from numcodecs import Zstd

    count = AXES[name]
    dtype = np.dtype(meta['data_type'])
    codecs = meta['codecs']
    size, = meta['chunk_grid']['configuration']['chunk_shape']
    indexed = name in ('init_time', 'is_processed', 'max_lead_hours')
    _require(meta['shape'] == [count] and size in ((count, count // 2) if indexed else (count,))
             and meta['dimension_names'] == ['init_time' if indexed else name]
             and [codec['name'] for codec in codecs] == ['bytes', 'zstd']
             and (codecs[0] == BYTE_CODEC or dtype.itemsize == 1)
             and dtype.kind in 'buif' and 1 <= dtype.itemsize <= 8, 'unsupported axis layout')
    chunk = index // size if indexed else 0
    data = archive.media(f'{R}{name}/c/{chunk}')
    left = bytearray(size * dtype.itemsize)
    right = bytearray(b'\xff') * len(left)
    Zstd().decode(data, out=left)
    Zstd().decode(data, out=right)
    _require(left == right, 'short coordinate frame')
    axis = np.frombuffer(left, dtype=dtype.newbyteorder('<'))
    return axis[index % size] if indexed else axis


def _controls(archive, run):
    import numpy as np

    index = (run - EPOCH) // HOUR
    _require(run == EPOCH + index * HOUR and run.hour % 6 == 0
             and 0 <= index < AXES['init_time'], 'unsupported initialization')
    sentinel = archive.descriptor(f'zarr/sentinels/{run:%Y-%m-%dT%H}/res_0p1/success')
    readiness = _utc(sentinel['timeCreated'])
    _require(sentinel['size'] == '0' and run <= readiness
             and readiness.timestamp() <= min(receipt for _, receipt in archive.reads.values()),
             'invalid readiness sentinel')
    root = json.loads(archive.media(P + 'zarr.json'))
    _require(root['zarr_format'] == 3 and root['node_type'] == 'group', 'invalid root metadata')
    meta = root['consolidated_metadata']['metadata']
    axes = {name: _axis(name, meta['res_0p1/' + name], archive, index) for name in AXES}
    for axis, units in (('init_time', 'hours since 2024-01-01 00:00:00'),
                        ('lead_time', 'hours'), ('max_lead_hours', 'hours')):
        _require(meta['res_0p1/' + axis]['attributes']['units'] == units, 'wrong axis units')
    _require(axes['init_time'] == index and axes['is_processed'] == 1
             and axes['max_lead_hours'] == 360 and np.array_equal(axes['sample'], MEMBERS)
             and np.array_equal(axes['lead_time'], np.arange(1, 361))
             and np.allclose(axes['lat'], np.arange(1801) / 10 - 90, rtol=0, atol=1e-5)
             and np.allclose(axes['lon'], np.arange(WIDTH) / 10, rtol=0, atol=2e-5),
             'wrong member, lead or coordinate axes')

    def nearest(axis, target):
        distance = np.abs(axis.astype('float64') - target)
        return int(np.flatnonzero(distance <= distance.min() + 2e-5)[0])

    centers = [(nearest(axes['lat'], lat), nearest(axes['lon'], lon)) for lat, lon in SITES]
    _require(len({(y // 45, x // 45) for y, x in centers}) == 1, 'towns do not share inner chunk')
    cells = [dict(id=y * WIDTH + x, alias=alias, lat=float(axes['lat'][y]), lon=float(axes['lon'][x]))
             for (y, x), alias in zip(centers, ALIASES)]
    units = {}
    profile = dict(name='sharding_indexed', configuration=dict(
        chunk_shape=list(INNER), index_location='end',
        codecs=[BYTE_CODEC, BLOSC], index_codecs=INDEX_CODECS))
    for field in FIELDS:
        item = meta['res_0p1/' + field]
        unit = item['attributes']['units']
        allowed = {'1'} if field.endswith('cloud_cover') else (
            {'K'} if 'temperature' in field else {'m/s', 'm s-1', 'm s**-1'})
        _require(unit in allowed and item['dimension_names'] == list(DIMS)
                 and item['shape'] == [AXES[name] for name in DIMS]
                 and item['data_type'] == 'float32' and item['fill_value'] == 'NaN'
                 and item['chunk_grid']['configuration']['chunk_shape'] == list(OUTER)
                 and item['codecs'] == [profile], 'wrong native units or layout')
        units[field] = unit
    return index, centers, cells, units, readiness


def _field(archive, field, block, leads, index, centers, parent):
    import numpy as np
    from numcodecs import Blosc

    y, x = centers[0]
    name = f'{R}{field}/c/{index}/0/{block}/{y // OUTER[3]}/{x // OUTER[4]}'
    descriptor = archive.descriptor(name)
    generation, total = descriptor['generation'], int(descriptor['size'])
    cap = DECODED_SIZE + 16
    _require(parent['object'] == name and parent['generation'] == generation and parent['size'] == total
             and INDEX_SIZE < total <= cap * 576 + INDEX_SIZE, 'wrong band parent or generation')
    start = total - INDEX_SIZE
    suffix = archive.interval(name, generation, total, (start, total - 1))
    _require(_sha(suffix) == parent['index_digest'], 'wrong index parent hash')
    grid = decode_index(suffix, (8, 9, 8))
    coords = [(step, (y % OUTER[3]) // INNER[3], (x % OUTER[4]) // INNER[4])
              for step in range(math.ceil(len(leads) / INNER[2]))]
    spans = list(select_ranges(grid, coords, object_size=total, index_start=start,
                              index_end=total - 1, cap=cap).values())
    ordered = sorted(spans)
    hashes = parent['payload_digests']
    _require([list(span) for span in spans] == parent['ranges'] and len(hashes) == len(spans)
             and all(a[1] < b[0] for a, b in zip(ordered, ordered[1:])), 'wrong or incomplete parent ranges')
    chunks = []
    for span, digest in zip(spans, hashes):
        data = archive.interval(name, generation, total, span)
        _require(_sha(data) == digest and len(data) >= 16, 'wrong payload parent hash')
        raw_size, block_size, encoded_size = struct.unpack_from('<III', data, 4)
        _require(raw_size == DECODED_SIZE and 0 < block_size <= DECODED_SIZE
                 and encoded_size == len(data), 'wrong native frame size')
        raw = Blosc().decode(data)
        _require(len(raw) == DECODED_SIZE, 'short native frame')
        chunk = np.frombuffer(raw, dtype='<f4').reshape(INNER[1:])
        chunks.append(np.stack([chunk[:, :, row % 45, col % 45] for row, col in centers], axis=-1))
    decoded = np.concatenate(chunks, axis=1)[:, :len(leads), :]
    finite = decoded[np.isfinite(decoded)]
    _require(not np.isinf(decoded).any() and (not field.endswith('cloud_cover') or
             not ((finite < 0) | (finite > 1)).any()), 'invalid native field values')
    return decoded


def _band(archive, path, block, context, controls):
    import numpy as np

    run, index, centers, cells, units, readiness = context
    doc = json.loads(_read(path, 2_097_152))
    leads = doc['leads']
    _require(1 <= len(leads) <= OUTER[2]
             and leads == list(range(block * OUTER[2] + 1, block * OUTER[2] + len(leads) + 1)),
             'incomplete or unordered band leads')
    _require(doc['initialization'] == run.isoformat() and doc['release'] is None
             and _utc(doc['readiness']) == readiness and _utc(doc['expires']).timestamp() == archive.expires
             and doc['members'] == list(MEMBERS) and doc['town_aliases'] == list(ALIASES)
             and doc['valid'] == [(run + lead * HOUR).isoformat() for lead in leads]
             and doc['centers'] == [[c['lat'], c['lon']] for c in cells]
             and doc['source'] == SOURCE and doc['attribution'] == ATTRIBUTION
             and doc['units'] == units and doc['control_digests'] == {k: v[0] for k, v in controls.items()}
             and set(doc['parents']) == set(doc['values']) == set(FIELDS), 'invalid band metadata')
    archive.reads = controls.copy()
    rows = []
    for field in FIELDS:
        native = _field(archive, field, block, leads, index, centers, doc['parents'][field])
        reported = np.asarray(doc['values'][field], dtype=object)
        _require(reported.shape == native.shape, 'incomplete band values')
        matches = np.where(np.isnan(native), None, native).tolist()
        _require(matches == doc['values'][field] and all(
            value is None or type(value) in (int, float) for value in reported.flat),
            'band values or masks differ from native parents')
        rows.extend((lead, field, native[:, i, :].astype('<f4', copy=False).tobytes())
                    for i, lead in enumerate(leads))
    receipt = _utc(doc['receipt'])
    _require(receipt == datetime.fromtimestamp(max(v[1] for v in archive.reads.values()), timezone.utc)
             and readiness <= receipt and 0 < archive.expires - receipt.timestamp() <= 604800,
             'wrong band receipt or private retention')
    return _sha(_encode(doc)), leads, receipt.isoformat(), doc['parents'], rows


def _load(db, archive_path, output_path):
    output = _private(output_path, directory=True)
    archive_path = _private(archive_path, directory=True)
    _require(archive_path != output, 'archive and band directories must differ')
    files = sorted(p for p in output.iterdir() if re.fullmatch(r'band-\d\d\.json', p.name))
    _require(1 <= len(files) <= 15 and [p.name for p in files] ==
             [f'band-{i:02d}.json' for i in range(len(files))], 'incomplete completed-band sequence')
    first = json.loads(_read(files[0], 2_097_152))
    run = _utc(first['initialization'])
    expires = _utc(first['expires'])
    now = time.time()
    _require(now < expires.timestamp() <= now + 604800, 'expired or unsupported private retention')
    archive = _Archive(archive_path, expires.timestamp(), now)
    context = _controls(archive, run)
    controls = archive.reads.copy()
    expected, present, complete_leads = 0, 0, []
    available_leads, bands, receipts = [], [], []
    import numpy as np

    for block, path in enumerate(files):
        identity, leads, receipt, parents, rows = _band(archive, path, block, (run, *context), controls)
        _require(block == len(files) - 1 or len(leads) == OUTER[2],
                 'short intermediate band')
        bands.append(identity)
        receipts.append(receipt)
        available_leads.extend(leads)
        complete = dict.fromkeys(leads, True)
        for lead, _, values in rows:
            missing = int(np.isnan(np.frombuffer(values, dtype='<f4')).sum())
            expected += len(MEMBERS) * len(ALIASES)
            present += len(MEMBERS) * len(ALIASES) - missing
            complete[lead] &= missing == 0
        complete_leads.extend(lead for lead, valid in complete.items() if valid)
        if db.execute('INSERT OR IGNORE INTO bands VALUES (?, ?, ?)',
                      (identity, receipt, _encode(parents))).rowcount:
            db.executemany('INSERT INTO samples VALUES (?, ?, ?, ?)',
                           ((identity, *row) for row in rows))
    _require(time.time() < expires.timestamp(), 'archive expired during import')
    _, _, cells, units, readiness = context
    meta = dict(run=run.isoformat(), cells=cells, units=units, available_leads=available_leads,
                readiness=readiness.isoformat(), release=None, receipt=max(receipts),
                expires=expires.isoformat(), source=SOURCE, attribution=ATTRIBUTION, rights=RIGHTS)
    revision = _sha(_encode([meta, bands]))
    added = db.execute('INSERT OR IGNORE INTO snapshots VALUES (?, ?, ?)',
                       (meta['run'], revision, _encode(meta))).rowcount
    if added:
        db.executemany('INSERT INTO snapshot_bands VALUES (?, ?)', ((revision, band) for band in bands))
    return dict(run=meta['run'], revision=revision, bands=len(bands), expected=expected, present=present,
                reused=not added, available_leads=available_leads, complete_leads=complete_leads)


def import_archive(*, archive, output, path=DEFAULT_DB, rights_verified=False):
    """Import one contiguous completed prefix, keeping prior pinned revisions."""
    _require(rights_verified is True, 'verified private purpose and retention required')
    path = Path(path).expanduser()
    _require(path.is_absolute() and not path.is_relative_to(Path(__file__).resolve().parents[5]),
             'database must be outside the checkout')
    if path == DEFAULT_DB:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    _private(path.parent, directory=True)
    if os.path.lexists(path):
        with closing(sqlite3.connect(_private(path).as_uri() + '?mode=rw', uri=True)) as db, db:
            _require(db.execute('PRAGMA user_version').fetchone() == (1,), 'wrong private cache schema')
            return _load(db, archive, output)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.m5-wn3-') as temp:
        with closing(sqlite3.connect(temp.name)) as db:
            db.executescript(SCHEMA)
            with db:
                result = _load(db, archive, output)
        try:
            os.link(temp.name, path)
        except FileExistsError:
            # Another import published its complete database while this one was building.
            return import_archive(archive=archive, output=output, path=path, rights_verified=True)
        return result


class ExpandedIndex:
    """Read-only exact-revision query requiring no acquisition files or network."""

    def __init__(self, path=DEFAULT_DB):
        _private(Path(path).expanduser().parent, directory=True)
        self.db = sqlite3.connect(_private(path).as_uri() + '?mode=ro', uri=True)
        try:
            _require(self.db.execute('PRAGMA user_version').fetchone() == (1,), 'wrong private cache schema')
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def snapshots(self):
        """Return unexpired snapshots with native centers and available leads."""
        now = time.time()
        rows = self.db.execute('SELECT revision, metadata FROM snapshots ORDER BY run, revision')
        return [dict(meta, revision=revision) for revision, data in rows
                if (meta := json.loads(data))['rights'] == RIGHTS and _utc(meta['expires']).timestamp() > now]

    def query(self, *, cutoff, run, revision, cell_ids, fields, start, end):
        """Return an inclusive selection in member × lead × field × cell order."""
        import numpy as np

        cells, fields, instants = _selection(cell_ids, fields, start, end)
        _require(len(cells) <= len(ALIASES) and isinstance(revision, str)
                 and DIGEST.fullmatch(revision), 'at most two cells and a pinned revision required')
        init, decision = _hour(run), _utc(cutoff)
        run = init.isoformat()
        leads = [(instant - init) // HOUR for instant in instants]
        record = self.db.execute('SELECT metadata FROM snapshots WHERE run=? AND revision=?',
                                 (run, revision)).fetchone()
        meta = json.loads(record[0]) if record else {}
        default = 'revision_not_indexed'
        if meta:
            default = 'band_not_retained'
            if meta['rights'] != RIGHTS or _utc(meta['expires']).timestamp() <= max(time.time(), decision.timestamp()):
                default = 'expired_parent'
            elif decision < init:
                default = 'run_after_cutoff'
            elif _utc(meta['readiness']) > decision:
                default = 'late_parent'
        native_cells = {cell['id']: (i, cell) for i, cell in enumerate(meta.get('cells', []))}
        dims = (len(MEMBERS), len(leads), len(fields), len(cells))
        values = np.full(dims, None, dtype=object)
        reasons = np.full(dims, default, dtype=object)
        block_ids = np.full(dims[1:], None, dtype=object)
        parents = {}
        receipts = []
        if default == 'band_not_retained':
            for t, lead in enumerate(leads):
                if not 1 <= lead <= 360:
                    reasons[:, t] = 'lead_not_ready'
            for s, cell in enumerate(cells):
                if cell not in native_cells:
                    reasons[:, :, :, s] = 'cell_not_indexed'
            rows = self.db.execute(
                'SELECT samples.lead, samples.field, samples.payload, bands.id, bands.receipt '
                'FROM snapshot_bands JOIN bands ON bands.id=snapshot_bands.band '
                'JOIN samples ON samples.band=bands.id '
                'WHERE snapshot_bands.revision=? AND samples.lead BETWEEN ? AND ?',
                (revision, leads[0], leads[-1]),
            )
            for lead, field, payload, band, receipt in rows:
                if field not in fields:
                    continue
                t, f = lead - leads[0], fields.index(field)
                array = np.frombuffer(payload, dtype='<f4').reshape(len(MEMBERS), len(ALIASES))
                for s, cell in enumerate(cells):
                    if cell not in native_cells:
                        continue
                    if _utc(receipt) > decision:
                        reasons[:, t, f, s] = 'late_parent'
                        continue
                    if band not in parents:
                        parent_json, = self.db.execute('SELECT parents FROM bands WHERE id=?', (band,)).fetchone()
                        parents[band] = json.loads(parent_json)
                        receipts.append(receipt)
                    block_ids[t, f, s] = band
                    sample = array[:, native_cells[cell][0]]
                    mask = np.isnan(sample)
                    values[~mask, t, f, s] = sample[~mask].astype(float)
                    reasons[:, t, f, s] = np.where(mask, 'native_mask', None)
        mask = np.not_equal(reasons, None)
        complete = np.flatnonzero(~np.any(mask, axis=(1, 2, 3))).tolist()
        return dict(
            run=run, revision=revision, cutoff=decision.isoformat(), members=list(MEMBERS), leads=leads,
            valid=[t.isoformat() for t in instants], fields=list(fields),
            cells=[native_cells[c][1] if c in native_cells else dict(id=c, lat=None, lon=None) for c in cells],
            units={f: meta.get('units', {}).get(f) for f in fields}, values=values.tolist(),
            masks=mask.tolist(), gap_reasons=reasons.tolist(), block_ids=block_ids.tolist(),
            release=None, readiness=meta.get('readiness'), source=SOURCE, attribution=ATTRIBUTION,
            receipt=max(receipts, default=None), expires=meta.get('expires'), parents=parents,
            counts=dict(expected=math.prod(dims), present=int((~mask).sum()),
                        complete_members=len(complete), complete_member_ids=complete),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='completed #737 bands directory')
    parser.add_argument('--database', type=Path, default=DEFAULT_DB)
    parser.add_argument('--rights-verified', action='store_true',
                        help='attest existing private local reuse rights and original expiry')
    args = parser.parse_args()
    result = import_archive(archive=args.archive, output=args.output, path=args.database,
                            rights_verified=args.rights_verified)
    for key in ('run', 'revision'):
        result.pop(key)
    for key in ('available_leads', 'complete_leads'):
        leads = result.pop(key)
        result[key + '_count'] = len(leads)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
