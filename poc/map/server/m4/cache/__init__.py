"""Local atomic cache. No reads trigger acquisition; manual acquisition is explicit."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from m4.budget import campaign_ledger, BudgetError

CAMPAIGN_CACHE = Path.home() / '.local/state/advancedWeather/m4-cache.sqlite'


def utc(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    return dt.astimezone(timezone.utc).isoformat()


@dataclass(frozen=True)
class Key:
    source: str
    initialization: str
    valid: str
    revision: str
    member: str
    field: str
    level: str
    geometry: str
    region: str
    release: str | None = None

    def normalized(self):
        result = asdict(self)
        for name in ('initialization', 'valid', 'release'):
            if result[name] is not None:
                result[name] = utc(result[name])
        if any(not isinstance(v, str) or not v for k, v in result.items() if k != 'release'):
            raise ValueError('nonempty keys required')
        return result

    def identity(self):
        return json.dumps(self.normalized(), sort_keys=True)


class CacheError(RuntimeError):
    pass


class Cache:
    """Explicit paths are for isolated fixtures; campaign_cache fixes production path."""
    def __init__(self, path):
        self.path = Path(path).absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS objects (key TEXT PRIMARY KEY, source TEXT, region TEXT, valid TEXT, receipt TEXT, expires REAL, rights TEXT, digest TEXT, payload BLOB)')
            db.execute('CREATE INDEX IF NOT EXISTS lookup ON objects(source,region,valid,receipt)')
            db.execute('CREATE TABLE IF NOT EXISTS revoked (source TEXT PRIMARY KEY)')
        self.path.chmod(0o600)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=190, isolation_level=None)
        try:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _get(self, db, key, now, cutoff=None):
        if db.execute('SELECT 1 FROM revoked WHERE source=?', (key.source,)).fetchone():
            raise CacheError('rights revoked')
        row = db.execute('SELECT receipt,expires,rights,digest,payload FROM objects WHERE key=?', (key.identity(),)).fetchone()
        if row is None:
            return None
        receipt, expires, rights, digest, payload = row
        if expires <= now:
            return None
        if cutoff and receipt > utc(cutoff):
            return None
        if hashlib.sha256(payload).hexdigest() != digest:
            raise CacheError('content integrity failed')
        return dict(payload=payload, receipt=receipt, expires=expires, rights=json.loads(rights), digest=digest, key=key.normalized())

    def get(self, key, *, now=None, cutoff=None):
        with self.transaction() as db:
            return self._get(db, key, time.time() if now is None else now, cutoff)

    def versions(self, *, source, region, valid, cutoff, now=None):
        with self.transaction() as db:
            keys = db.execute('SELECT key FROM objects WHERE source=? AND region=? AND valid=? AND receipt<=? ORDER BY receipt DESC', (source, region, utc(valid), utc(cutoff))).fetchall()
            return [result for (raw,) in keys if (result := self._get(db, Key(**json.loads(raw)), time.time() if now is None else now, cutoff))]

    def acquire(self, key, *, rights, expires, fetch):
        """Coalesce across processes; fetch returns complete bytes or raises.

        A single transaction intentionally serializes acquisitions. Failure rolls
        back metadata and bytes together. Missing/stale reads never call fetch.
        """
        if rights.get('store') is not True or rights.get('free') is not True or expires <= time.time():
            raise CacheError('storage permission or retention unavailable')
        with self.transaction() as db:
            existing = self._get(db, key, time.time())
            if existing is not None:
                return existing
            payload = fetch()
            if not isinstance(payload, bytes):
                raise CacheError('complete bytes required')
            receipt = datetime.now(timezone.utc).isoformat()
            if expires <= time.time():
                raise CacheError('expired during acquisition')
            db.execute('INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?,?,?,?,?)', (key.identity(), key.source, key.region, utc(key.valid), receipt, expires, json.dumps(rights, sort_keys=True), hashlib.sha256(payload).hexdigest(), payload))
            return self._get(db, key, time.time())

    def delete(self, *, source, region):
        with self.transaction() as db:
            db.execute('DELETE FROM objects WHERE source=? AND region=?', (source, region))

    def revoke(self, source):
        with self.transaction() as db:
            db.execute('INSERT OR IGNORE INTO revoked VALUES (?)', (source,))
            db.execute('DELETE FROM objects WHERE source=?', (source,))


def campaign_cache():
    return Cache(CAMPAIGN_CACHE)


def manual_acquire(cache, key, *, url, allowlist, rights, expires, byte_limit, product,
                   ledger=None, connection_factory=None):
    """Explicit free-only HTTPS fetch. Allowlist contains reviewed exact URLs.

    No default products are enabled. No redirects, credentials, proxy, retries or
    fallback. Inject connection_factory and an isolated Ledger for offline tests.
    """
    import http.client
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    if url not in allowlist or parsed.scheme != 'https' or parsed.username or parsed.password or parsed.fragment or parsed.port not in (None, 443) or not parsed.hostname or parsed.query:
        raise CacheError('endpoint not approved')
    if rights.get('free') is not True or rights.get('store') is not True:
        raise CacheError('free storage rights required')
    def fetch():
        book = ledger if ledger is not None else campaign_ledger()
        book.open_product(product)
        token = str(uuid.uuid4())
        book.reserve(product, token, byte_limit, price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True)
        conn = None
        try:
            def remaining():
                seconds = book.remaining_seconds(product)
                if seconds <= 0:
                    raise BudgetError('session expired')
                return seconds
            conn = (connection_factory or http.client.HTTPSConnection)(parsed.hostname, timeout=remaining())
            conn.request('GET', parsed.path or '/', headers={'Accept-Encoding': 'identity'})
            response = conn.getresponse()
            remaining()
            length = int(response.getheader('Content-Length'))
            book.guard_response(token, status=response.status, content_length=length, content_range=response.getheader('Content-Range'))
            chunks, count = [], 0
            while count < length:
                socket = conn.sock or response.fp.raw._sock
                socket.settimeout(remaining())
                chunk = response.read1(min(65536, length-count))
                remaining()
                if not chunk:
                    raise CacheError('partial response')
                count += len(chunk)
                if count > byte_limit:
                    raise CacheError('byte limit exceeded')
                chunks.append(chunk)
            book.reconcile(token, count, 0)
            return b''.join(chunks)
        except BaseException:
            book.reject_response(token)
            raise
        finally:
            if conn:
                conn.close()
    return cache.acquire(key, rights=rights, expires=expires, fetch=fetch)
