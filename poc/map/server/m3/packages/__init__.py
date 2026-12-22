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
        db = sqlite3.connect(self.root / 'catalogue.sqlite3', timeout=120)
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

    def _read(self, row):
        if row is None:
            raise PackageError('Unknown package')
        try:
            receipt = json.loads(row[0])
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
            return self._read(db.execute('SELECT receipt FROM packages WHERE id=?', (package_id,)).fetchone())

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
            row = db.execute('SELECT receipt FROM packages WHERE identity=?', (key,)).fetchone()
            if row:
                existing = self._read(row)
                if existing['manifest'] != manifest or existing['files'] != files:
                    raise PackageError('Identity already has different immutable content')
                return existing
            return self._publish(db, key, manifest, files)

    def get_or_create(self, identity, factory):
        key = self._identity(identity)
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT receipt FROM packages WHERE identity=?', (key,)).fetchone()
            if row:
                return self._read(row)
            manifest, files = factory()
            return self._publish(db, key, manifest, files)

    def delete(self, package_id):
        # Physical blobs remain: shared immutable objects cannot be removed accidentally.
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            return db.execute('DELETE FROM packages WHERE id=?', (package_id,)).rowcount == 1
