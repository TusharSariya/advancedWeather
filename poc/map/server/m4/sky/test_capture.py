import unittest
from dataclasses import dataclass
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from m4.cache import CacheError
from m4.sky.capture import capture,plan,HOST,LIMIT,validate

@dataclass
class Key:
    field: str='base'

class CaptureTest(unittest.TestCase):
    def test_plan(self):
        rows=plan()
        self.assertEqual(len(rows),4)
        for row in rows:
            q=parse_qs(urlsplit(row['path']).query)
            self.assertEqual(q['APPARENT'],["'AIRLESS'"])
            self.assertEqual(q['STEP_SIZE'],["'1 h'"])
            self.assertEqual(q['COMMAND'],["'10'" if row['target']=='sun' else "'301'"])

    @patch("m4.sky.capture.validate")
    def test_cache_first(self, validation):
        cache=Mock(); cache.acquire.return_value={"payload":b"{}"}; ledger=Mock(); factory=Mock()
        capture(cache,Key(),ledger,{"free":True,"store":True},1,preflight_confirmed=True,connection_factory=factory)
        self.assertEqual(cache.acquire.call_count,4)
        factory.assert_not_called(); ledger.reserve.assert_not_called()
        with self.assertRaises(ValueError):capture(cache,Key(),ledger,{"free":True,"store":True},1)

    @patch("m4.sky.capture.validate")
    def test_transport(self, validation):
        for bad in [False,True]:
            cache=Mock(); cache.acquire.side_effect=lambda key,**kw:dict(payload=kw['fetch']())
            ledger=Mock(); ledger.remaining_seconds.return_value=60
            response=Mock(status=200)
            response.getheaders.return_value=[('Content-Length',str(LIMIT+1 if bad else 2))]
            response.getheader.return_value=None
            response.read.return_value=b'{}'
            conn=Mock(); conn.getresponse.return_value=response
            factory=Mock(return_value=conn)
            if bad:
                with self.assertRaises(ValueError):capture(cache,Key(),ledger,{"free":True,"store":True},1,preflight_confirmed=True,connection_factory=factory)
                response.read.assert_not_called(); ledger.reject_response.assert_called_once()
            else:
                self.assertEqual(len(capture(cache,Key(),ledger,{"free":True,"store":True},1,preflight_confirmed=True,connection_factory=factory)),4)
                self.assertEqual(ledger.reconcile.call_count,4)
                factory.assert_called_with(HOST,timeout=60)
            conn.close.assert_called()

    def test_bad_envelope_and_rights_stop(self):
        cache=Mock();ledger=Mock();factory=Mock()
        cache.acquire.return_value={'payload':b'{"error":"unknown target"}'}
        with self.assertRaises(ValueError):
            capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=factory)
        self.assertEqual(cache.acquire.call_count,1)
        ledger.reset_mock()
        with self.assertRaises(CacheError):
            capture(cache,Key(),ledger,{'free':False,'store':True},1,preflight_confirmed=True,connection_factory=factory)
        ledger.open_product.assert_not_called();factory.assert_not_called()
