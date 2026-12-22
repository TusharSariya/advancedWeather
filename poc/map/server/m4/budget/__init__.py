"""Offline shared admission ledger. Transport must enforce reservations before I/O."""
import hashlib
import sqlite3
import time
from contextlib import contextmanager, closing

TOTAL_BYTES = 2 * 1024**3
TOTAL_MINOR = 2000


class BudgetError(RuntimeError):
    pass


def integer(value):
    if type(value) is not int or value < 0:
        raise BudgetError('nonnegative integer required')
    return value


def opaque(value):
    if not isinstance(value, str) or not value:
        raise BudgetError('identifier required')
    return hashlib.sha256(value.encode()).hexdigest()


class Ledger:
    """Use one durable absolute path for the entire M4 campaign; never delete it.

    Unreconciled reservations are charged in full indefinitely. This is admission
    accounting, not a transport or proof of provider pricing/authorization.
    """
    def __init__(self, path):
        self.path = str(path)
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, attempts INTEGER, bytes_limit INTEGER, deadline REAL, started REAL)')
            db.execute('CREATE TABLE IF NOT EXISTS entries (id TEXT PRIMARY KEY, product TEXT, bytes INTEGER, cost INTEGER, state TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS events (kind TEXT, entry TEXT, bytes INTEGER, cost INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS control (id INTEGER PRIMARY KEY, stopped INTEGER)')
            db.execute('INSERT OR IGNORE INTO control VALUES (1,0)')

    @contextmanager
    def transaction(self):
        if hasattr(self, "identity") and (not Path(self.path).is_file() or Path(self.path).stat().st_ino != self.identity):
            raise BudgetError("campaign file replaced or removed")
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.execute('COMMIT')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
        finally:
            db.close()

    def open_product(self, product, *, attempts=32, bytes_limit=256*1024**2, seconds=180):
        if not (0 < integer(attempts) <= 32 and 0 < integer(bytes_limit) <= 256*1024**2 and 0 < integer(seconds) <= 180):
            raise BudgetError('product cap exceeded')
        with self.transaction() as db:
            # Reopens cannot reset or enlarge the single session.
            db.execute('INSERT OR IGNORE INTO products VALUES (?,?,?,?,?)',
                       (opaque(product), attempts, bytes_limit, time.time()+seconds, time.time()))

    def reserve(self, product, key, bytes_limit, cost_minor=0, *, currency='USD',
                price_verified=False, permission_verified=False,
                taxes_verified=False, conversion_verified=False):
        integer(bytes_limit)
        integer(cost_minor)
        if currency != 'USD' or not all(v is True for v in (price_verified, permission_verified, taxes_verified, conversion_verified)):
            raise BudgetError('unverified billing or permission')
        p, k = opaque(product), opaque(key)
        with self.transaction() as db:
            old = db.execute('SELECT product,bytes,cost FROM entries WHERE id=?', (k,)).fetchone()
            if old:
                if old[0] != p:
                    raise BudgetError('idempotency conflict')
                return False
            row = db.execute('SELECT attempts,bytes_limit,deadline,started FROM products WHERE id=?', (p,)).fetchone()
            if not row or not row[3] <= time.time() < row[2] or db.execute('SELECT stopped FROM control').fetchone()[0]:
                raise BudgetError('session unavailable')
            count, used = db.execute('SELECT count(*),coalesce(sum(bytes),0) FROM entries WHERE product=?', (p,)).fetchone()
            total, cost = db.execute('SELECT coalesce(sum(bytes),0),coalesce(sum(cost),0) FROM entries').fetchone()
            if count >= row[0] or used+bytes_limit > row[1] or total+bytes_limit > TOTAL_BYTES or cost+cost_minor > TOTAL_MINOR:
                raise BudgetError('ceiling reached')
            db.execute('INSERT INTO entries VALUES (?,?,?,?,?)', (k,p,bytes_limit,cost_minor,'reserved'))
            db.execute('INSERT INTO events VALUES (?,?,?,?)', ('reserve',k,bytes_limit,cost_minor))
            return True

    def reconcile(self, key, actual_bytes, actual_cost_minor):
        integer(actual_bytes)
        integer(actual_cost_minor)
        k = opaque(key)
        excess = False
        with self.transaction() as db:
            row = db.execute('SELECT bytes,cost,state FROM entries WHERE id=?',(k,)).fetchone()
            if not row:
                raise BudgetError('unknown reservation')
            if row[2] == 'complete':
                if row[:2] != (actual_bytes, actual_cost_minor):
                    raise BudgetError('conflicting reconciliation')
                return
            excess = actual_bytes > row[0] or actual_cost_minor > row[1]
            db.execute('UPDATE entries SET bytes=?,cost=?,state=? WHERE id=?', (actual_bytes,actual_cost_minor,'complete',k))
            db.execute('INSERT INTO events VALUES (?,?,?,?)', ('loss' if excess else 'complete',k,actual_bytes,actual_cost_minor))
            if excess:
                db.execute('UPDATE control SET stopped=1')
        if excess:
            raise BudgetError('reservation exceeded; ledger stopped')

    def reject_response(self, key):
        """Use for redirect, oversized/full range response or uncertain failure.

        No refund; keep full reservation and stop further admission.
        """
        with self.transaction() as db:
            k = opaque(key)
            if not db.execute('SELECT 1 FROM entries WHERE id=?',(k,)).fetchone():
                raise BudgetError('unknown reservation')
            db.execute('UPDATE control SET stopped=1')
            db.execute('INSERT INTO events VALUES (?,?,0,0)', ('rejected-response',k))

    def remaining_seconds(self, product):
        with self.transaction() as db:
            row = db.execute('SELECT started,deadline FROM products WHERE id=?', (opaque(product),)).fetchone()
            now = time.time()
            if not row or now < row[0]:
                raise BudgetError('unknown session or clock rollback')
            return max(0, row[1]-now)

    def guard_response(self, key, *, status, content_length, content_range=None, expected_range=None):
        """Validate headers before body consumption; transport must also cap bytes."""
        import re
        with self.transaction() as db:
            row = db.execute('SELECT bytes,state FROM entries WHERE id=?', (opaque(key),)).fetchone()
        valid = row is not None and row[1] == 'reserved'
        valid = valid and type(content_length) is int and 0 <= content_length <= row[0]
        if expected_range is None:
            valid = valid and status == 200 and content_range is None
        else:
            match = re.fullmatch(r'bytes ([0-9]+)-([0-9]+)/([0-9]+)', content_range or '')
            valid = valid and status == 206 and match is not None
            if match:
                start, end, total = map(int, match.groups())
                valid = valid and (start,end) == expected_range and start <= end < total and content_length == end-start+1
        if not valid:
            self.reject_response(key)
            raise BudgetError('response metadata rejected')

    def headroom(self):
        with self.transaction() as db:
            b,c = db.execute('SELECT coalesce(sum(bytes),0),coalesce(sum(cost),0) FROM entries').fetchone()
            return dict(bytes_remaining=max(0,TOTAL_BYTES-b), minor_remaining=max(0,TOTAL_MINOR-c), currency='USD', stopped=bool(db.execute('SELECT stopped FROM control').fetchone()[0]))

    def audit(self):
        with self.transaction() as db:
            return [dict(zip(('kind','entry','bytes','cost_minor'), row)) for row in db.execute('SELECT * FROM events ORDER BY rowid')]

# Fixed campaign location; never derived from a checkout or an environment override.
from pathlib import Path
CAMPAIGN_PATH = Path.home() / '.local' / 'state' / 'advancedWeather' / 'm4-budget.sqlite'
_SCHEMA = 45701


def campaign_ledger(*, bootstrap=False):
    """Explicit one-time bootstrap. Normal opens never create or repair a ledger.

    A separate permanent marker prevents accidental recreation after deletion.
    Neither file may be removed during the campaign.
    """
    path = CAMPAIGN_PATH
    marker = path.with_suffix('.initialized')
    if bootstrap:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with marker.open('x') as out:
            out.write('M4 ledger initialized; do not reset\n')
        # Exclusive creation also rejects an existing unmarked database.
        with path.open('xb'):
            pass
        path.chmod(0o600)
        ledger = Ledger(path)
        with ledger.transaction() as db:
            db.execute(f'PRAGMA user_version={_SCHEMA}')
        marker.write_text(str(path.stat().st_ino))
    if not marker.is_file() or not path.is_file():
        raise BudgetError('campaign ledger missing; reset prohibited')
    if marker.read_text() != str(path.stat().st_ino):
        raise BudgetError('campaign file replaced')
    try:
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True)) as db:
            if db.execute('PRAGMA user_version').fetchone()[0] != _SCHEMA or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise BudgetError('campaign ledger invalid')
            expected = {'products': ['id','attempts','bytes_limit','deadline','started'],
                        'entries': ['id','product','bytes','cost','state'],
                        'events': ['kind','entry','bytes','cost'], 'control': ['id','stopped']}
            for table, columns in expected.items():
                if [r[1] for r in db.execute(f'PRAGMA table_info({table})')] != columns:
                    raise BudgetError('campaign schema invalid')
            if db.execute('SELECT count(*) FROM control WHERE id=1').fetchone()[0] != 1:
                raise BudgetError('campaign control missing')
    except sqlite3.Error as exc:
        raise BudgetError('campaign ledger unreadable') from exc
    ledger = object.__new__(Ledger)
    ledger.path = str(path)
    ledger.identity = path.stat().st_ino
    return ledger
