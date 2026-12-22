import multiprocessing
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from m4.cache import Cache, CacheError, Key

KEY = Key('fixture','2026-12-22T00:00:00Z','2026-12-23T01:00:00Z','1','0','cloud','surface','grid','public')
RIGHTS = {'store': True, 'free': True, 'licence': 'synthetic'}


def worker(path, count):
    def fetch():
        with open(count, 'a') as out:
            out.write('fetch\n')
        time.sleep(.05)
        return b'fixture'
    Cache(path).acquire(KEY, rights=RIGHTS, expires=time.time()+100, fetch=fetch)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'cache.sqlite'
        self.cache = Cache(self.path)

    def put(self, key=KEY):
        return self.cache.acquire(key, rights=RIGHTS, expires=time.time()+100, fetch=lambda: b'fixture')

    def test_process_coalescing_restart(self):
        count = str(self.path)+'.count'
        processes = [multiprocessing.Process(target=worker,args=(self.path,count)) for _ in range(2)]
        for p in processes: p.start()
        for p in processes:
            p.join(5)
            self.assertEqual(p.exitcode,0)
        worker(self.path,count)
        self.assertEqual(Path(count).read_text(),'fetch\n')

    def test_failure_integrity_expiry_cutoff(self):
        def fail(): raise ValueError('partial')
        with self.assertRaises(ValueError):
            self.cache.acquire(KEY,rights=RIGHTS,expires=time.time()+100,fetch=fail)
        self.assertIsNone(self.cache.get(KEY))
        self.put()
        self.assertIsNone(self.cache.get(KEY,now=time.time()+200))
        self.assertIsNone(self.cache.get(KEY,cutoff='2020-01-01T00:00:00Z'))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE objects SET payload=X'00'")
        with self.assertRaises(CacheError): self.cache.get(KEY)

    def test_scope_revocation_versions(self):
        from dataclasses import replace
        other = replace(KEY,region='other')
        corrected = replace(KEY,revision='2')
        self.put(); self.put(other); self.put(corrected)
        self.assertEqual(len(self.cache.versions(source='fixture',region='public',valid=KEY.valid,cutoff='2099-01-01T00:00:00Z')),2)
        self.cache.delete(source='fixture',region='public')
        self.assertIsNone(self.cache.get(KEY))
        self.assertIsNotNone(self.cache.get(other))
        self.cache.revoke('fixture')
        with self.assertRaises(CacheError): self.put()

if __name__ == '__main__': unittest.main()

class TransportTests(Tests):
    def transport(self, headers=None, status=200, body=b'fixture', delay=0, url='https://fixture.invalid/data'):
        from m4.cache import manual_acquire
        from m4.budget import Ledger
        import uuid
        book = Ledger(Path(self.tmp.name)/(str(uuid.uuid4())+'.sqlite'))
        class Response:
            def getheaders(self): return headers if headers is not None else [('Content-Length','7')]
            def getheader(self, name): return next((v for k,v in self.getheaders() if k.lower()==name.lower()), None)
            def read1(self, n):
                nonlocal body
                result, body = body[:n],body[n:]
                return result
        Response.status = status
        class Connection:
            def __init__(self,*args,**kwargs): self.sock = self
            def settimeout(self, seconds): pass
            def request(self,*args,**kwargs):
                self_test.assertIn('User-Agent',kwargs['headers'])
                time.sleep(delay)
            def getresponse(self): return Response()
            def close(self): pass
        self_test = self
        return manual_acquire(self.cache, KEY, url=url, allowlist={'https://fixture.invalid/data'},rights=RIGHTS,expires=time.time()+100,byte_limit=10,product='fixture',ledger=book,connection_factory=Connection)

    def test_success_cached(self):
        self.assertEqual(self.transport()['payload'],b'fixture')
        self.assertEqual(self.transport(status=500)['payload'],b'fixture')

    def test_headers_fail_closed(self):
        cases = [([],200),([('Content-Length','11')],200),([('Content-Length','7'),('Content-Length','7')],200),([('Content-Length','7'),('Content-Encoding','gzip')],200),([('Content-Length','7')],302),([('Content-Length','7')],500)]
        for headers,status in cases:
            with self.subTest(headers=headers,status=status):
                with self.assertRaises(Exception): self.transport(headers,status)
                self.assertIsNone(self.cache.get(KEY))

    def test_short_and_unapproved(self):
        with self.assertRaises(CacheError): self.transport(body=b'x')
        for url in ['https://evil.invalid/data','https://fixture.invalid/data?q=x','https://u:p@fixture.invalid/data','https://fixture.invalid/%64ata']:
            with self.assertRaises(CacheError): self.transport(url=url)

    def test_deadline_dns_boundary(self):
        from unittest.mock import patch
        with patch('m4.budget.Ledger.remaining_seconds',return_value=.01):
            with self.assertRaises(TimeoutError): self.transport(delay=.05)

    def test_metadata_and_finite(self):
        for value in [float('nan'),float('inf')]:
            with self.assertRaises(CacheError): self.cache.get(KEY,now=value)
            with self.assertRaises(CacheError): self.cache.acquire(KEY,rights=RIGHTS,expires=value,fetch=lambda:b'x')
        self.put()
        self.assertEqual(len(self.cache.catalogue(source='fixture')),1)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE objects SET rights='{}'")
        with self.assertRaises(CacheError): self.cache.get(KEY)


class InputTests(Tests):
    def test_integer_expiry(self):
        result = self.cache.acquire(KEY, rights=RIGHTS, expires=int(time.time())+100, fetch=lambda: b'fixture')
        self.assertEqual(result['payload'], b'fixture')
        self.assertIsNotNone(self.cache.get(KEY))

    def test_invalid_before_fetch(self):
        from dataclasses import replace
        from unittest.mock import Mock
        fetch = Mock(return_value=b'fixture')
        for key, rights in [(replace(KEY, valid='bad'), RIGHTS), (KEY, dict(RIGHTS, extra=float('nan')))]:
            with self.assertRaises((ValueError, CacheError)):
                self.cache.acquire(key, rights=rights, expires=time.time()+100, fetch=fetch)
        fetch.assert_not_called()
        with self.assertRaises(ValueError): self.cache.get(KEY, cutoff='')
