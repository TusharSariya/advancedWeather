"""Offline, private receipt-preserving bundles. No network transport."""
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from ..packages import PackageError, PackageStore, canonical, digest


def private_path(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise PackageError('Symlink path refused')
    if any((p / '.git').exists() for p in (path, *path.parents)):
        raise PackageError('Bundle must stay outside Git')
    return path


def validate(receipt, files):
    try:
        if digest(canonical({k: v for k, v in receipt.items() if k != 'id'}).encode()) != receipt['id']:
            raise PackageError('Receipt integrity failure')
        PackageStore._identity(receipt['identity'])
        PackageStore._policy(receipt['manifest'])
        if not receipt['objects'] or set(files) != set(receipt['objects']):
            raise PackageError('Missing object')
        for name, info in receipt['objects'].items():
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name):
                raise PackageError('Unsafe object name')
            if not re.fullmatch(r'[0-9a-f]{64}', info['sha256']):
                raise PackageError('Unsafe digest')
            if digest(files[name]) != info['sha256'] or len(files[name]) != info['size']:
                raise PackageError('Object integrity failure')
    except (KeyError, TypeError, ValueError) as exc:
        raise PackageError('Invalid bundle') from exc


def export_bundle(store, package_id, destination):
    package = store.get(package_id)
    files = package.pop('files')
    validate(package, files)
    destination = private_path(destination)
    if destination.exists():
        raise PackageError('Destination exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.bundle-', dir=destination.parent))
    try:
        (stage / 'objects').mkdir(mode=0o700)
        for name, data in files.items():
            (stage / 'objects' / package['objects'][name]['sha256']).write_bytes(data)
        (stage / 'bundle.json').write_text(canonical({'schemaVersion': 1, 'receipt': package}))
        os.rename(stage, destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return package_id


def restore_bundle(source, store):
    source = private_path(source)
    try:
        index = json.loads(private_path(source / 'bundle.json').read_text())
        if index['schemaVersion'] != 1:
            raise PackageError('Unsupported bundle schema')
        receipt = index['receipt']
        files = {}
        for name, info in receipt['objects'].items():
            key = info['sha256']
            if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{64}', key):
                raise PackageError('Unsafe digest')
            files[name] = private_path(source / 'objects' / key).read_bytes()
        validate(receipt, files)
        # Publish exact receipt in one catalogue transaction, retaining original ID/time.
        with store._db() as db:
            db.execute('BEGIN IMMEDIATE')
            identity = canonical(receipt['identity'])
            existing = db.execute('SELECT receipt FROM packages WHERE identity=? OR id=?',
                                  (identity, receipt['id'])).fetchone()
            if existing:
                if json.loads(existing[0]) != receipt:
                    raise PackageError('Immutable identity conflict')
            else:
                for name, data in files.items():
                    target = private_path(store.blobs / receipt['objects'][name]['sha256'])
                    if target.exists():
                        if target.read_bytes() != data:
                            raise PackageError('Corrupt destination object')
                    else:
                        fd, temp = tempfile.mkstemp(dir=store.blobs)
                        try:
                            with os.fdopen(fd, 'wb') as stream:
                                stream.write(data)
                                stream.flush()
                                os.fsync(stream.fileno())
                            os.chmod(temp, 0o444)
                            os.replace(temp, target)
                        finally:
                            if os.path.exists(temp):
                                os.unlink(temp)
                db.execute('INSERT INTO packages VALUES (?, ?, ?)',
                           (receipt['id'], identity, canonical(receipt)))
        return store.get(receipt['id'])
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise PackageError('Incomplete or invalid bundle') from exc
