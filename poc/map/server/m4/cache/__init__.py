"""Local atomic cache. No reads trigger acquisition; manual acquisition is explicit."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
import math
import signal
import threading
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


def finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise CacheError('finite timestamp required')
    return value


def permission(rights):
    if not isinstance(rights, dict) or rights.get('store') is not True or rights.get('free') is not True or rights.get('revoked', False) is not False:
        raise CacheError('storage rights invalid')


def metadata_digest(key, receipt, expires, rights, digest):
    return hashlib.sha256(json.dumps([key, receipt, expires, rights, digest], sort_keys=True, allow_nan=False).encode()).hexdigest()


@contextmanager
def deadline(seconds):
    if threading.current_thread() is not threading.main_thread() or signal.getitimer(signal.ITIMER_REAL)[0]:
        raise CacheError('manual transport requires main thread without active alarm')
    def expired(*args):
        raise TimeoutError('whole acquisition deadline exceeded')
    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


class Cache:
    """Explicit paths are for isolated fixtures; campaign_cache fixes production path."""
    def __init__(self, path):
        self.path = Path(path).absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS objects (key TEXT PRIMARY KEY, source TEXT, region TEXT, valid TEXT, receipt TEXT, expires REAL, rights TEXT, digest TEXT, payload BLOB)')
            if 'metadata' not in [row[1] for row in db.execute('PRAGMA table_info(objects)')]:
                db.execute('ALTER TABLE objects ADD COLUMN metadata TEXT')
            db.execute('CREATE INDEX IF NOT EXISTS catalogue ON objects(source,receipt,key)')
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
        finite(now)
        key.identity()
        if cutoff is not None:
            cutoff = utc(cutoff)
        if db.execute('SELECT 1 FROM revoked WHERE source=?', (key.source,)).fetchone():
            raise CacheError('rights revoked')
        row = db.execute('SELECT receipt,expires,rights,digest,payload,metadata FROM objects WHERE key=?', (key.identity(),)).fetchone()
        if row is None:
            return None
        receipt, expires, rights, digest, payload, metadata = row
        finite(expires)
        rights = json.loads(rights)
        permission(rights)
        if metadata != metadata_digest(key.identity(), receipt, expires, rights, digest):
            raise CacheError('metadata integrity failed')
        utc(receipt)
        if expires <= now:
            return None
        if cutoff and any(utc(value) > utc(cutoff) for value in (receipt, key.initialization, key.release) if value):
            return None
        if hashlib.sha256(payload).hexdigest() != digest:
            raise CacheError('content integrity failed')
        return dict(payload=payload, receipt=receipt, expires=expires, rights=rights, digest=digest, key=key.normalized())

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
        permission(rights)
        expires = float(finite(expires))
        key.identity()
        json.dumps(rights, sort_keys=True, allow_nan=False)
        if expires <= time.time():
            raise CacheError('storage permission or retention unavailable')
        with self.transaction() as db:
            existing = self._get(db, key, time.time())
            if existing is not None:
                return existing
            if expires <= time.time():
                raise CacheError('expired before acquisition')
            payload = fetch()
            if not isinstance(payload, bytes):
                raise CacheError('complete bytes required')
            receipt = datetime.now(timezone.utc).isoformat()
            if expires <= time.time():
                raise CacheError('expired during acquisition')
            digest = hashlib.sha256(payload).hexdigest()
            db.execute('INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?,?,?,?,?,?)', (key.identity(), key.source, key.region, utc(key.valid), receipt, expires, json.dumps(rights, sort_keys=True), digest, payload, metadata_digest(key.identity(), receipt, expires, rights, digest)))
            return self._get(db, key, time.time())

    def catalogue(self, *, source, limit=100, after=None):
        """Bounded metadata page, keyset cursor is (receipt, key); never reads blobs."""
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise CacheError('catalogue limit must be 1..1000')
        with self.transaction() as db:
            rows = db.execute('SELECT key,receipt,expires,rights,digest,metadata FROM objects WHERE source=? AND (receipt,key)>(?,?) ORDER BY receipt,key LIMIT ?', (source, *(after or ('','')), limit)).fetchall()
            result = []
            for key, receipt, expires, rights, digest, metadata in rows:
                rights = json.loads(rights)
                permission(rights)
                finite(expires)
                if metadata != metadata_digest(key,receipt,expires,rights,digest):
                    raise CacheError('metadata integrity failed')
                result.append(dict(key=json.loads(key),receipt=receipt,expires=expires,rights=rights,digest=digest,cursor=(receipt,key)))
            return result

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
    if any(ord(c) < 33 or ord(c) > 126 for c in url) or '%' in url:
        raise CacheError('encoded or control character URL rejected')
    parsed = urlsplit(url)
    if url not in allowlist or parsed.scheme != 'https' or parsed.username or parsed.password or parsed.fragment or parsed.port not in (None, 443) or not parsed.hostname or parsed.query:
        raise CacheError('endpoint not approved')
    if rights.get('free') is not True or rights.get('store') is not True:
        raise CacheError('free storage rights required')
    def fetch():
        book = ledger if ledger is not None else campaign_ledger()
        book.open_product(product)
        token = str(uuid.uuid4())
        if not book.reserve(product, token, byte_limit, price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True):
            raise BudgetError('reservation not admitted')
        conn = None
        try:
            def remaining():
                seconds = book.remaining_seconds(product)
                if seconds <= 0:
                    raise BudgetError('session expired')
                return seconds
            with deadline(remaining()):
                conn = (connection_factory or http.client.HTTPSConnection)(parsed.hostname, timeout=remaining())
                conn.request('GET', parsed.path or '/', headers={'Accept-Encoding': 'identity', 'User-Agent': 'AdvancedWeather-M4/1.0 (manual research acquisition)'})
                response = conn.getresponse()
                remaining()
                headers = response.getheaders()
                lengths = [v for k,v in headers if k.lower() == 'content-length']
                if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or any(k.lower() in ('content-encoding','transfer-encoding') for k,v in headers):
                    raise CacheError('ambiguous or encoded response')
                length = int(lengths[0])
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
