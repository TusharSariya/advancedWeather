"""Opt-in fictional validation sandbox. No filesystem, logging or network I/O."""
from datetime import datetime, timedelta, timezone
import json
import math
from threading import RLock


class InvalidRecord(ValueError):
    def __init__(self):
        super().__init__('validation record rejected')


def utc(value):
    if not isinstance(value, str) or len(value) > 32:
        raise InvalidRecord()
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            raise ValueError()
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        raise InvalidRecord() from None


FIELDS = {'synthetic', 'consent', 'id', 'subject', 'event', 'site', 'kind',
          'valid', 'receipt', 'expires', 'clock_error', 'health', 'outcome', 'configuration'}


def checked(record):
    try:
        if set(record) != FIELDS or record['synthetic'] is not True or record['consent'] is not True:
            raise InvalidRecord()
        for field in ('id', 'subject', 'event'):
            if type(record[field]) is not int or not 0 <= record[field] < 1000000:
                raise InvalidRecord()
        for field, choices in {'site': ('COAST-A', 'INLAND-B'),
                               'kind': ('instrument', 'camera', 'visual', 'telescope'),
                               'health': ('ok', 'dew', 'unknown', 'stale'),
                               'outcome': ('success', 'failure', 'unknown'),
                               'configuration': ('synthetic-fixed-1',)}.items():
            if record[field] not in choices:
                raise InvalidRecord()
        clock = record['clock_error']
        if clock is not None and (type(clock) not in (int, float) or not math.isfinite(clock) or clock < 0):
            raise InvalidRecord()
        valid, receipt, expires = (utc(record[k]) for k in ('valid', 'receipt', 'expires'))
        if not valid <= receipt < expires <= valid + timedelta(days=90):
            raise InvalidRecord()
        return dict(record)
    except (TypeError, KeyError):
        raise InvalidRecord() from None


class Store:
    """Process-private ephemeral records; withdrawal tombstones survive until close.

    This sandbox deliberately offers no disk persistence or raw import endpoint.
    Instances belong to one local operator and must not be shared across users.
    """
    def __init__(self):
        self._records = {}
        self._withdrawn = set()
        self._lock = RLock()

    def put(self, record):
        item = checked(record)
        with self._lock:
            if item['subject'] in self._withdrawn:
                raise InvalidRecord()
            old = self._records.get(item['id'])
            if old is not None and old != item:
                raise InvalidRecord()
            # Duplicate slots cannot silently inflate sample counts.
            slot = lambda r: (r['event'], r['site'], r['kind'], utc(r['valid']))
            if any(r['id'] != item['id'] and slot(r) == slot(item) for r in self._records.values()):
                raise InvalidRecord()
            self._records[item['id']] = item
            return old is None

    def withdraw(self, subject):
        if type(subject) is not int:
            raise InvalidRecord()
        with self._lock:
            self._withdrawn.add(subject)
            self._records = {k: r for k, r in self._records.items() if r['subject'] != subject}

    def delete(self, record_id):
        with self._lock:
            self._records.pop(record_id, None)

    def view(self, cutoff, now):
        cutoff, now = utc(cutoff), utc(now)
        if cutoff > now:
            raise InvalidRecord()
        with self._lock:
            self._records = {k: r for k, r in self._records.items() if utc(r['expires']) > now}
            rows = [r for r in self._records.values() if utc(r['receipt']) <= cutoff]
        groups = {}
        for r in rows:
            groups.setdefault((r['event'], r['kind']), {}).setdefault(r['site'], []).append(r)
        pairs = 0
        for sites in groups.values():
            for a in sites.get('COAST-A', []):
                candidates = [b for b in sites.get('INLAND-B', []) if self._usable(a) and self._usable(b)
                              and abs((utc(a['valid']) - utc(b['valid'])).total_seconds())
                              + a['clock_error'] + b['clock_error'] <= 2]
                # Ambiguous matches are not paired.
                if len(candidates) == 1:
                    b = candidates[0]
                    reverse = [x for x in sites['COAST-A'] if self._usable(x) and abs((utc(x['valid']) - utc(b['valid'])).total_seconds()) + x['clock_error'] + b['clock_error'] <= 2]
                    pairs += len(reverse) == 1
        return {'synthetic': True, 'records': len(rows), 'events': len({r['event'] for r in rows}),
                'paired_slots': pairs, 'unknown_records': sum(not self._usable(r) for r in rows),
                'outcomes': {kind: {site: self._outcome([r for r in rows if r['kind'] == kind and r['site'] == site])
                                   for site in ('COAST-A', 'INLAND-B')}
                             for kind in ('instrument', 'camera', 'visual', 'telescope')},
                'forecast_skill': 'unmeasured', 'requests': 0}

    @staticmethod
    def _usable(r):
        return r['health'] == 'ok' and r['clock_error'] is not None and r['outcome'] != 'unknown'

    @classmethod
    def _outcome(cls, rows):
        labels = {r['outcome'] if cls._usable(r) else 'unknown' for r in rows}
        return next(iter(labels)) if len(labels) == 1 else 'unknown'

    def export(self, cutoff, now):
        return json.dumps(self.view(cutoff, now), sort_keys=True)


class PersistentStore(Store):
    """Single-process local SQLite sandbox, explicit path outside the checkout."""
    def __init__(self, path):
        import os
        import sqlite3
        from pathlib import Path
        super().__init__()
        candidate = Path(path).absolute()
        if candidate.is_symlink():
            raise InvalidRecord()
        self.path = candidate.resolve()
        repository = Path(__file__).resolve().parents[5]
        if self.path.is_relative_to(repository) or self.path.is_symlink():
            raise InvalidRecord()
        if not self.path.parent.is_dir() or self.path.parent.stat().st_mode & 0o077:
            raise InvalidRecord()
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise InvalidRecord()
        except Exception:
            os.close(fd)
            raise
        os.close(fd)
        import fcntl
        self._fd = None
        self.db = None
        try:
            self._fd = os.open(str(self.path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            fcntl.flock(self._fd, fcntl.LOCK_EX)
            self.db = sqlite3.connect(self.path)
            self.db.execute('PRAGMA secure_delete=ON')
            self.db.execute('CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS withdrawn (subject INTEGER PRIMARY KEY)')
            self.db.commit()
            load_rows(self, self.db)
        except Exception:
            self.close()
            raise InvalidRecord() from None

    def _save(self):
        with self.db:
            self.db.execute('DELETE FROM records')
            self.db.executemany('INSERT INTO records VALUES (?,?)', [(k, json.dumps(r)) for k, r in self._records.items()])
            self.db.executemany('INSERT OR IGNORE INTO withdrawn VALUES (?)', [(s,) for s in self._withdrawn])

    def put(self, record):
        result = super().put(record)
        self._save()
        return result

    def withdraw(self, subject):
        super().withdraw(subject)
        self._save()

    def delete(self, record_id):
        super().delete(record_id)
        self._save()

    def view(self, cutoff, now):
        result = super().view(cutoff, now)
        self._save()
        return result

    def close(self):
        import os
        if self.db is not None:
            self.db.close()
            self.db = None
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def load_rows(store, db):
    store._withdrawn = {r[0] for r in db.execute('SELECT subject FROM withdrawn')}
    if any(type(s) is not int or not 0 <= s < 1000000 for s in store._withdrawn):
        raise InvalidRecord()
    for ident, payload in db.execute('SELECT id,payload FROM records'):
        item = checked(json.loads(payload))
        if ident != item['id']:
            raise InvalidRecord()
        # Withdrawal wins even if a stale/corrupt row was reinserted.
        if item['subject'] not in store._withdrawn:
            Store.put(store, item)


def read_view(path, cutoff, now):
    """Read-only consistent SQLite snapshot; no lockfile, schema or expiry writes."""
    import sqlite3
    from pathlib import Path
    candidate = Path(path).absolute()
    if candidate.is_symlink():
        raise InvalidRecord()
    candidate = candidate.resolve()
    if (candidate.is_relative_to(Path(__file__).resolve().parents[5])
            or not candidate.is_file() or candidate.stat().st_mode & 0o077
            or candidate.parent.stat().st_mode & 0o077):
        raise InvalidRecord()
    db = None
    try:
        db = sqlite3.connect(candidate.as_uri() + '?mode=ro', uri=True)
        db.execute('BEGIN')
        store = Store()
        load_rows(store, db)
        return store.view(cutoff, now)
    except Exception:
        raise InvalidRecord() from None
    finally:
        if db is not None:
            db.close()
