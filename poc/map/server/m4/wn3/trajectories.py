"""Private, in-memory SQLite index for offline WeatherNext member paths."""
import hashlib
import json
import math
import sqlite3
import time
from datetime import datetime, timedelta

from m4.cache import utc

from . import FIELDS
from .native import INNER, SOURCE, MissingParent, NativeReader, rights_digest

MEMBERS = tuple(range(64))
MAX_HOURS = 360
MAX_BLOCKS = 64
MAX_SAMPLES = 1_000_000
GRID_WIDTH = 3600
GRID_HEIGHT = 1801
HOUR = timedelta(hours=1)


def _hour(value):
    instant = datetime.fromisoformat(utc(value))
    if instant.replace(minute=0, second=0, microsecond=0) != instant:
        raise ValueError('whole UTC hours required')
    return instant


def _selection(cell_ids, fields, start, end):
    cells, fields = tuple(cell_ids), tuple(fields)
    start, end = _hour(start), _hour(end)
    hours = (end - start) // HOUR + 1
    if not 1 <= hours <= MAX_HOURS:
        raise ValueError('UTC interval outside query bound')
    if (not cells or any(type(c) is not int or not 0 <= c < GRID_HEIGHT * GRID_WIDTH for c in cells)
            or len(set(cells)) != len(cells)):
        raise ValueError('unique canonical cell IDs required')
    if not fields or any(f not in FIELDS for f in fields) or len(set(fields)) != len(fields):
        raise ValueError('unique qualified native fields required')
    if len(cells) * len(fields) * hours * len(MEMBERS) > MAX_SAMPLES:
        raise ValueError('selection exceeds sample bound')
    return cells, fields, [start + HOUR * i for i in range(hours)]


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _parent_status(parents, cutoff, now, current):
    available = [p['receipt'] for p in parents]
    available.extend(p['key']['release'] for p in parents if p['key']['release'] is not None)
    if max(available) > cutoff:
        return 'late_parent'
    if min(p['expires'] for p in parents) <= max(now, datetime.fromisoformat(cutoff).timestamp()):
        return 'expired_parent'
    for p in parents:
        row = current.get(_json(p['key']))
        if (row is None or any(row[k] != p[k] for k in ('digest', 'receipt', 'expires'))
                or rights_digest(row['rights']) != p['rights_digest']):
            return 'parent_unavailable'
    return None


class TrajectoryIndex:
    """Stage bounded native blocks, then query exact run/revision snapshots.

    Use as a short-lived context manager. The decoded index stays in memory.
    Query reads the index and current parent catalogue without writing either.
    """

    def __init__(self, cache=None):
        self.db = sqlite3.connect(':memory:')
        self.cache = cache
        self.db.executescript("""
            CREATE TABLE snapshots (
                run TEXT, revision TEXT, details TEXT,
                PRIMARY KEY (run, revision)
            );
            CREATE TABLE parents (
                id TEXT PRIMARY KEY, refs TEXT
            );
            CREATE TABLE blocks (
                run TEXT, revision TEXT, lead INTEGER, field TEXT, cell INTEGER,
                parent_id TEXT, gap TEXT, payload BLOB,
                PRIMARY KEY (run, revision, lead, field, cell)
            );
            CREATE INDEX by_cell ON blocks (run, revision, field, cell, lead);
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def stage(self, *, run, cell_ids, fields, start, end):
        """Return a content-derived revision for this bounded selection."""
        from numpy import ascontiguousarray

        cells, fields, instants = _selection(cell_ids, fields, start, end)
        init = _hour(run)
        native = NativeReader(init.isoformat(), self.cache)
        self.cache = native.cache
        positions = {int(lead): i for i, lead in enumerate(native.axes['lead_time'])}
        details = dict(cells={c: native.centre(c) for c in cells},
                       units=native.units, controls=native.controls)
        blocks = {}
        refs = {}
        rows = []
        for instant in instants:
            lead = (instant - init) // HOUR
            for field in sorted(fields):
                for cell in sorted(cells):
                    position = positions.get(lead)
                    if position is None or lead > native.maximum:
                        rows.append((lead, field, cell, None, 'lead_not_ready', None))
                        continue
                    y, x = divmod(cell, GRID_WIDTH)
                    block = (field, position // INNER[2], y // INNER[3], x // INNER[4])
                    if block not in blocks:
                        if len(blocks) >= MAX_BLOCKS:
                            raise ValueError('selection exceeds native block bound')
                        try:
                            data, parents, _ = native.block(field, position, y, x)
                        except MissingParent as error:
                            gap = {'missing retained object': 'chunk_not_retained',
                                   'native chunk fill': 'chunk_fill',
                                   'expired retained object': 'expired_parent'}[str(error)]
                            blocks[block] = (None, None, gap)
                        else:
                            parent_id = _digest(parents)
                            refs[parent_id] = _json(parents)
                            blocks[block] = (data, parent_id, None)
                    data, parent_id, gap = blocks[block]
                    payload = None
                    if data is not None:
                        array = data[:, position % INNER[2], y % INNER[3], x % INNER[4]]
                        payload = ascontiguousarray(array, dtype='<f4').tobytes()
                    rows.append((lead, field, cell, parent_id, gap, payload))
        revision = _digest([native.run, details, [row[:5] for row in rows]])
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO snapshots VALUES (?, ?, ?)',
                            (native.run, revision, _json(details)))
            self.db.executemany('INSERT OR IGNORE INTO parents VALUES (?, ?)', refs.items())
            self.db.executemany('INSERT OR IGNORE INTO blocks VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                ((native.run, revision, *row) for row in rows))
        return revision

    def query(self, *, cutoff, run, revision, cell_ids, fields, start, end):
        """Read an inclusive UTC interval in member × lead × field × cell order.

        True masks indicate unavailable samples. Eligibility includes every
        control, index and payload parent. Values use original source units.
        """
        import numpy as np

        cells, fields, instants = _selection(cell_ids, fields, start, end)
        init, cutoff = _hour(run), utc(cutoff)
        if not isinstance(revision, str) or not revision:
            raise ValueError('pinned revision required')
        run = init.isoformat()
        leads = [(instant - init) // HOUR for instant in instants]
        now = time.time()
        snapshot = self.db.execute('SELECT details FROM snapshots WHERE run=? AND revision=?',
                                   (run, revision)).fetchone()
        details = json.loads(snapshot[0]) if snapshot else dict(cells={}, units={}, controls=[])
        control_gap = 'revision_not_indexed'
        current = {}
        if snapshot:
            rows = self.cache.catalogue(source=SOURCE, limit=1000)
            if len(rows) >= 1000:
                raise ValueError('native catalogue exceeds inspection bound')
            current = {_json(r['key']): r for r in rows}
            if len(current) != len(rows):
                raise ValueError('duplicate retained catalogue key')
            control_gap = 'run_after_cutoff' if run > cutoff else _parent_status(
                details['controls'], cutoff, now, current)
        parent_ids = {}
        eligible = {}
        if control_gap is None:
            eligible['controls'] = details['controls']
            records = self.db.execute(
                'SELECT lead, field, cell, parent_id, gap, payload FROM blocks '
                'WHERE run=? AND revision=? AND lead BETWEEN ? AND ? '
                f'AND field IN ({",".join("?" for _ in fields)}) '
                f'AND cell IN ({",".join("?" for _ in cells)})',
                (run, revision, leads[0], leads[-1], *fields, *cells),
            ).fetchall()
            for parent_id in {row[3] for row in records if row[3] is not None}:
                record, = self.db.execute('SELECT refs FROM parents WHERE id=?', (parent_id,)).fetchone()
                refs = json.loads(record)
                gap = _parent_status(refs, cutoff, now, current)
                parent_ids[parent_id] = gap
                if gap is None:
                    eligible[parent_id] = refs
            records = {(lead, field, cell): (pid, gap, data)
                       for lead, field, cell, pid, gap, data in records}
        else:
            records = {}
        dims = (len(MEMBERS), len(leads), len(fields), len(cells))
        values = np.full(dims, None, dtype=object)
        reasons = np.full(dims, control_gap or 'block_not_indexed', dtype=object)
        block_ids = np.full(dims[1:], None, dtype=object)
        for t, lead in enumerate(leads):
            for f, field in enumerate(fields):
                for s, cell in enumerate(cells):
                    record = records.get((lead, field, cell))
                    if record is None:
                        continue
                    parent_id, gap, data = record
                    gap = gap or parent_ids.get(parent_id)
                    if gap is not None:
                        reasons[:, t, f, s] = gap
                        continue
                    block_ids[t, f, s] = parent_id
                    array = np.frombuffer(data, dtype='<f4')
                    mask = np.isnan(array)
                    values[~mask, t, f, s] = array[~mask].astype(float)
                    reasons[:, t, f, s] = np.where(mask, 'native_mask', None)
        mask = np.not_equal(reasons, None)
        complete = np.flatnonzero(~np.any(mask, axis=(1, 2, 3))).tolist()
        parents = [p for group in eligible.values() for p in group]
        release = None
        if parents and all(p['key']['release'] is not None for p in parents):
            release = max(p['key']['release'] for p in parents)
        return dict(
            run=run, revision=revision, cutoff=cutoff, members=list(MEMBERS), leads=leads,
            valid=[t.isoformat() for t in instants], fields=list(fields),
            cells=[details['cells'].get(str(c), dict(id=c, lat=None, lon=None)) for c in cells],
            units={f: details['units'].get(f) for f in fields}, values=values.tolist(),
            masks=mask.tolist(), gap_reasons=reasons.tolist(), block_ids=block_ids.tolist(),
            release=release, receipt=max((p['receipt'] for p in parents), default=None),
            expires=min((p['expires'] for p in parents), default=None), parents=eligible,
            counts=dict(expected=int(math.prod(dims)), present=int((~mask).sum()),
                        complete_members=len(complete), complete_member_ids=complete),
        )
