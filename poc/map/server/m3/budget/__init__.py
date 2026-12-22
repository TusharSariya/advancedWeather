"""Zero-spend admission and accounting; transport must honor deadline and no redirects."""
from dataclasses import dataclass
import time
from urllib.parse import urlsplit


class BudgetError(RuntimeError):
    pass


@dataclass(frozen=True)
class Route:
    host: str
    path_prefix: str
    authorized: bool = False
    price: str = 'unknown'
    evidence: str = ''


class Budget:
    """One sequential manual run. Call only after persistent local cache lookup.

    transport(url, deadline) returns (status, iterable-of-bytes, close).
    It must disable automatic redirects/retries and enforce the monotonic deadline
    on connection and every read. Every explicit attempt needs a fresh fetch().
    """
    def __init__(self, routes, *, requests=12, bytes_limit=33554432,
                 seconds=180, clock=time.monotonic):
        if requests < 0 or bytes_limit < 0 or seconds <= 0:
            raise ValueError('invalid limits')
        self.routes = tuple(routes)
        self.request_limit, self.byte_limit = requests, bytes_limit
        self.clock = clock
        self.started = clock()
        self.deadline = self.started + seconds
        self.reserved = self.consumed = self.bytes = 0
        self.events = []
        self.stopped = False

    def _admit(self, url):
        p = urlsplit(url)
        if (p.scheme != 'https' or p.username or p.password or p.port not in (None, 443)
                or p.query or p.fragment or '%' in p.path
                or '\\' in p.path or '..' in p.path.split('/')):
            raise BudgetError('unsafe URL')
        if not any(p.hostname == r.host and p.path.startswith(r.path_prefix)
                   and r.authorized and r.price == 'free' and r.evidence
                   for r in self.routes):
            raise BudgetError('route lacks authorization or known free cost evidence')
        if self.stopped or self.clock() >= self.deadline or self.reserved >= self.request_limit:
            raise BudgetError('run exhausted')

    def fetch(self, url, transport, *, purpose='data'):
        self._admit(url)
        self.reserved += 1  # discovery, documentation and retries use this same gate
        event = dict(url=url, purpose=purpose, status=None, bytes=0, outcome='failed')
        self.events.append(event)
        start = self.clock()
        close = None
        data = bytearray()
        try:
            self.consumed += 1
            status, chunks, close = transport(url, self.deadline)
            event['status'] = status
            if 300 <= status < 400:
                raise BudgetError('redirect forbidden')
            for chunk in chunks:
                if not isinstance(chunk, bytes):
                    raise TypeError('transport chunks must be bytes')
                self.bytes += len(chunk)
                event['bytes'] += len(chunk)
                if self.bytes > self.byte_limit or self.clock() > self.deadline:
                    self.stopped = True
                    raise BudgetError('transfer budget exceeded')
                data.extend(chunk)
            if self.clock() > self.deadline:
                self.stopped = True
                raise BudgetError('deadline exceeded')
            if status != 200:
                raise BudgetError('non-success status')
            event['outcome'] = 'complete'
            return bytes(data)
        finally:
            data.clear()  # never expose partial data on failure
            event['elapsed_seconds'] = self.clock() - start
            if close is not None:
                close()


class FakeTransport:
    """Deterministic local-only response sequence; no network implementation."""
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = 0
        self.closed = 0

    def __call__(self, url, deadline):
        self.calls += 1
        status, chunks = next(self.responses)
        return status, iter(chunks), self.close

    def close(self):
        self.closed += 1
