"""Local verified immutable packages. No network operations."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from datetime import datetime, timezone


class PackageError(ValueError):
    """Package cannot safely be published or read."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class PackageStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if any((p / '.git').exists() for p in (self.root, *self.root.parents)):
            raise PackageError('Store must be outside a git checkout')
        self.root.mkdir(parents=True, exist_ok=True)
        self.blobs = self.root / 'blobs'
        self.blobs.mkdir(exist_ok=True)
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS packages (id TEXT PRIMARY KEY, identity TEXT UNIQUE NOT NULL, receipt TEXT NOT NULL)')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.root / 'catalogue.sqlite3', timeout=240)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _identity(identity):
        required = {'provider', 'run', 'leads', 'field', 'level', 'member', 'grid', 'revision'}
        if not isinstance(identity, dict) or not required <= identity.keys() or not isinstance(identity['leads'], list):
            raise PackageError('Incomplete identity; leads must be a list')
        if not identity['leads'] or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in identity['leads']):
            raise PackageError('Leads must be nonempty nonnegative numbers')
        if any(not isinstance(identity[k], str) or not identity[k].strip() for k in required - {'leads'}):
            raise PackageError('Identity fields must be nonempty strings')
        return canonical(identity)

    @staticmethod
    def _policy(manifest):
        if manifest.get('rights', {}).get('retention_permitted') is not True:
            raise PackageError('Explicit retention permission required')
        expiry = manifest.get('expires_at')
        if expiry is not None:
            try:
                moment = datetime.fromisoformat(expiry.replace('Z', '+00:00'))
                if moment.utcoffset() is None or moment <= datetime.now(timezone.utc):
                    raise ValueError()
            except (ValueError, TypeError, AttributeError):
                raise PackageError('Invalid or expired retention') from None

    def _read(self, row, expected_id=None, expected_identity=None):
        if row is None:
            raise PackageError('Unknown package')
        try:
            receipt = json.loads(row[0])
            if expected_id is not None and receipt['id'] != expected_id:
                raise PackageError('Catalogue ID mismatch')
            if expected_identity is not None and canonical(receipt['identity']) != expected_identity:
                raise PackageError('Catalogue identity mismatch')
            unsigned = {k: v for k, v in receipt.items() if k != 'id'}
            if digest(canonical(unsigned).encode()) != receipt['id']:
                raise PackageError('Manifest integrity failure')
            self._policy(receipt['manifest'])
            files = {}
            for name, info in receipt['objects'].items():
                key = info['sha256']
                if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
                    raise PackageError('Invalid object digest')
                data = (self.blobs / key).read_bytes()
                if len(data) != info['size'] or digest(data) != key:
                    raise PackageError('Object integrity failure')
                files[name] = data
            return {**receipt, 'files': files}
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise PackageError('Incomplete or corrupt package') from exc

    def get(self, package_id):
        with self._db() as db:
            db.execute('BEGIN')
            row = db.execute('SELECT receipt, identity FROM packages WHERE id=?', (package_id,)).fetchone()
            return self._read(row, package_id, row[1] if row else None)

    def catalogue(self):
        # Inspection exposes metadata only; opening always verifies policy and bytes.
        with self._db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT receipt FROM packages ORDER BY id')]

    def _publish(self, db, identity, manifest, files):
        manifest = json.loads(canonical(manifest))
        self._policy(manifest)
        if not files or any(not isinstance(n, str) or not isinstance(b, bytes) for n, b in files.items()):
            raise PackageError('Nonempty named bytes required')
        objects = {}
        for name, data in files.items():
            key = digest(data)
            target = self.blobs / key
            if target.exists():
                if target.read_bytes() != data:
                    raise PackageError('Existing object is corrupt')
            else:
                fd, temp = tempfile.mkstemp(dir=self.blobs, prefix='.stage-')
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.chmod(temp, 0o444)
                    os.replace(temp, target)
                    directory = os.open(self.blobs, os.O_RDONLY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
            objects[name] = {'sha256': key, 'size': len(data)}
        receipt = {'identity': json.loads(identity), 'manifest': manifest, 'objects': objects,
                   'created_at': datetime.now(timezone.utc).isoformat()}
        receipt['id'] = digest(canonical(receipt).encode())
        db.execute('INSERT INTO packages VALUES (?, ?, ?)', (receipt['id'], identity, canonical(receipt)))
        return self._read((canonical(receipt),))

    def put(self, identity, manifest, files):
        key = self._identity(identity)
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT receipt, id FROM packages WHERE identity=?', (key,)).fetchone()
            if row:
                existing = self._read(row, row[1], key)
                if existing['manifest'] != manifest or existing['files'] != files:
                    raise PackageError('Identity already has different immutable content')
                return existing
            return self._publish(db, key, manifest, files)

    def get_or_create(self, identity, factory):
        key = self._identity(identity)
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT receipt, id FROM packages WHERE identity=?', (key,)).fetchone()
            if row:
                return self._read(row, row[1], key)
            manifest, files = factory()
            return self._publish(db, key, manifest, files)

    def _remove(self, db, package_ids):
        """Remove catalogue references before collecting only their orphan blobs.

        Keep the SQLite writer lock through unlink. A crash may leave orphans,
        but cannot expose a published package with a collected object.
        """
        candidates = set()
        removed = 0
        for package_id in package_ids:
            row = db.execute('SELECT receipt FROM packages WHERE id=?', (package_id,)).fetchone()
            if row:
                receipt = json.loads(row[0])
                candidates.update(info['sha256'] for info in receipt['objects'].values())
                removed += db.execute('DELETE FROM packages WHERE id=?', (package_id,)).rowcount
        # Commit removals before touching files. Immediately reacquire the lock:
        # a new producer in this gap is protected by the fresh reference scan.
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        referenced = set()
        for row in db.execute('SELECT receipt FROM packages'):
            referenced.update(info['sha256'] for info in json.loads(row[0])['objects'].values())
        for key in candidates - referenced:
            if isinstance(key, str) and len(key) == 64 and all(c in '0123456789abcdef' for c in key):
                (self.blobs / key).unlink(missing_ok=True)
        return removed

    def delete(self, package_id):
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            return bool(self._remove(db, [package_id]))

    def purge_expired(self):
        """Remove expired packages and their unshared objects; return count."""
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            expired = []
            now = datetime.now(timezone.utc)
            for package_id, raw in db.execute('SELECT id, receipt FROM packages'):
                expiry = json.loads(raw)['manifest'].get('expires_at')
                if expiry is not None:
                    try:
                        instant = datetime.fromisoformat(expiry.replace('Z', '+00:00'))
                        if instant.utcoffset() is not None and instant <= now:
                            expired.append(package_id)
                    except (ValueError, AttributeError, TypeError):
                        continue
            return self._remove(db, expired)
