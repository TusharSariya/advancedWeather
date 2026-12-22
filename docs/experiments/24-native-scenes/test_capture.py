import json
import tempfile
import unittest
from pathlib import Path
from capture import Capture, PREFIXES, listing_path, select
from m4.cache import Cache
from m4.budget import Ledger

class Response:
    status = 200
    def __init__(self, payload, status=200): self.payload, self.status = payload, status
    def getheaders(self): return [('Content-Length', str(len(self.payload))), ('Content-Type','application/json')]
    def getheader(self, name, default=None): return dict(self.getheaders()).get(name, default)
    def read1(self, n): result,self.payload = self.payload[:n],self.payload[n:]; return result
class Connection:
    def __init__(self, response): self.response=response; self.sock=self
    def request(self, method, path, headers):
        assert method == 'GET' and 'Authorization' not in headers and 'Cookie' not in headers
    def getresponse(self): return self.response
    def settimeout(self, t): assert t>0
    def close(self): pass
class Tests(unittest.TestCase):
    def test_transport(self):
        with tempfile.TemporaryDirectory() as d:
            c=Capture(Cache(Path(d)/'cache'), Ledger(Path(d)/'ledger'), lambda *a,**k: Connection(Response(b'{"items":[]}')))
            self.assertEqual(c.get(listing_path(PREFIXES[0]), 100, listing=True, revision='test')['payload'], b'{"items":[]}')
            with self.assertRaises(ValueError): c.get('/evil?userProject=x', 1, listing=True, revision='x')
            with self.assertRaises(ValueError): c.get('/gcp-public-data-goes-19/evil', 1, listing=False, revision='x')
    def test_redirect(self):
        with tempfile.TemporaryDirectory() as d:
            book=Ledger(Path(d)/'ledger')
            c=Capture(Cache(Path(d)/'cache'), book, lambda *a,**k: Connection(Response(b'',302)))
            with self.assertRaises(Exception): c.get(listing_path(PREFIXES[0]), 100, listing=True, revision='test')
            self.assertTrue(book.headroom()['stopped'])
    def test_selection(self):
        prefix=PREFIXES[0]
        name=prefix+'OR_ABI-L2-CMIPF-M6C13_G19_s20263551600200_e20263551609500_c20263551610000.nc'
        self.assertEqual(select(json.dumps({'items':[{'name':name,'size':'12','generation':'1'}]}),prefix),[(name,12,'1')])
        with self.assertRaises(ValueError): select('{"nextPageToken":"x"}', prefix)
        with self.assertRaises(ValueError): listing_path('x&userProject=bill')
