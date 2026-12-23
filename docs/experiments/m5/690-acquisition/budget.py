"""Durable M5 purchase reservations. Inputs and database stay private."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time

CAMPAIGN = Path.home() / ".local/state/advancedWeather/m5-budget.sqlite"
TOTAL_CENTS = 2_000


@contextmanager
def transaction(path, *, create=False):
    db = sqlite3.connect(f"{path.as_uri()}?mode={'rwc' if create else 'rw'}",
                         uri=True, timeout=5, isolation_level=None)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")
    finally:
        db.close()


def initialize(path):
    """Explicit one-time bootstrap, separate from reserving and acquisition."""
    if path.exists():
        raise FileExistsError(path)
    with path.with_suffix(".initialized").open("x") as marker:
        path.touch(mode=0o600, exist_ok=False)
        with transaction(path, create=True) as db:
            db.execute("CREATE TABLE reservations (id TEXT PRIMARY KEY, cents INTEGER, "
                       "attempt_limit INTEGER, byte_limit INTEGER, deadline INTEGER, "
                       "stopped INTEGER NOT NULL DEFAULT 0)")
            db.execute("CREATE TABLE attempts (reservation TEXT, ordinal INTEGER, "
                       "byte_limit INTEGER, received INTEGER, PRIMARY KEY(reservation, ordinal))")
        marker.write(str(path.stat().st_ino))


class Budget:
    """Charge the complete reservation, including unresolved attempts, until billing review."""

    def __init__(self, path, reservation):
        self.path = path
        self.reservation = reservation
        self.identity = path.stat().st_ino
        if path.with_suffix(".initialized").read_text() != str(self.identity):
            raise ValueError("ledger replaced or bootstrap incomplete")

    @contextmanager
    def open(self):
        if self.path.stat().st_ino != self.identity:
            raise ValueError("ledger replaced")
        with transaction(self.path) as db:
            yield db

    def reserve(self, *, cents, attempts, byte_limit, deadline):
        if any(type(value) is not int or value <= 0 for value in
               (cents, attempts, byte_limit, deadline)) or deadline <= time.time():
            raise ValueError("invalid reservation")
        with self.open() as db:
            used, = db.execute("SELECT coalesce(sum(cents),0) FROM reservations").fetchone()
            if used + cents > TOTAL_CENTS:
                raise ValueError("aggregate ceiling reached")
            db.execute("INSERT INTO reservations(id,cents,attempt_limit,byte_limit,deadline) "
                       "VALUES(?,?,?,?,?)", (self.reservation, cents, attempts, byte_limit, deadline))

    def admit(self, byte_limit):
        if type(byte_limit) is not int or byte_limit <= 0:
            raise ValueError("invalid response cap")
        with self.open() as db:
            row = db.execute("SELECT attempt_limit,byte_limit,deadline,stopped FROM reservations "
                             "WHERE id=?", (self.reservation,)).fetchone()
            if not row or row[2] <= time.time() or row[3]:
                raise ValueError("no active reservation")
            count, reserved, incomplete = db.execute(
                "SELECT count(*),coalesce(sum(coalesce(received, byte_limit)),0),"
                "coalesce(sum(received IS NULL),0) FROM attempts WHERE reservation=?",
                (self.reservation,)).fetchone()
            if incomplete or count >= row[0] or reserved + byte_limit > row[1]:
                raise ValueError("unfinished attempt or ceiling reached")
            ordinal = count + 1
            db.execute("INSERT INTO attempts VALUES(?,?,?,NULL)",
                       (self.reservation, ordinal, byte_limit))
            return ordinal, row[2]

    def record(self, ordinal, received):
        with self.open() as db:
            row = db.execute("SELECT byte_limit,received FROM attempts WHERE reservation=? "
                             "AND ordinal=?", (self.reservation, ordinal)).fetchone()
            if not row or row[1] is not None:
                raise ValueError("no pending attempt")
            if type(received) is not int or not 0 <= received <= row[0]:
                raise ValueError("observed bytes exceed reservation")
            db.execute("UPDATE attempts SET received=? WHERE reservation=? AND ordinal=?",
                       (received, self.reservation, ordinal))

    def stop(self):
        with self.open() as db:
            db.execute("UPDATE reservations SET stopped=1 WHERE id=?", (self.reservation,))

    def report(self):
        with self.open() as db:
            attempts, received, unresolved = db.execute(
                "SELECT count(*),coalesce(sum(received),0),coalesce(sum(received IS NULL),0) "
                "FROM attempts WHERE reservation=?", (self.reservation,)).fetchone()
            return dict(attempts=attempts, response_bytes=received, unresolved=unresolved)
