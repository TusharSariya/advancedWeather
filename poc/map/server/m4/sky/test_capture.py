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

    @patch('m4.sky.capture.validate')
    def test_chunked_and_conflicts(self, validation):
        for headers,bad in [([('Transfer-Encoding','chunked')],False),
                            ([('Transfer-Encoding','chunked'),('Content-Length','2')],True),
                            ([('Transfer-Encoding','chunked'),('Transfer-Encoding','chunked')],True),
                            ([('Transfer-Encoding','gzip')],True),
                            ([('Content-Encoding','gzip'),('Content-Length','2')],True)]:
            cache=Mock();cache.acquire.side_effect=lambda key,**kw:dict(payload=kw['fetch']())
            ledger=Mock();ledger.remaining_seconds.return_value=60
            response=Mock(status=200);response.getheaders.return_value=headers
            response.read.return_value=b'{}'
            conn=Mock();conn.getresponse.return_value=response
            if bad:
                with self.assertRaises(ValueError):capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=Mock(return_value=conn))
                response.read.assert_not_called()
            else:
                capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=Mock(return_value=conn))
                response.read.assert_called_with(LIMIT)

    @patch('m4.sky.capture.validate')
    def test_http_chunk_decoder(self, validation):
        import io
        import http.client
        class Socket:
            def __init__(self,raw):self.raw=raw
            def makefile(self,*args):return io.BytesIO(self.raw)
        bodies=[(b'2\r\n{}\r\n0\r\n\r\n',False),
                (b'2\r\n{',True),
                (hex(LIMIT+1)[2:].encode()+b'\r\n'+b'x'*(LIMIT+1)+b'\r\n0\r\n\r\n',True)]
        for raw,bad in bodies:
            def response():
                r=http.client.HTTPResponse(Socket(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'+raw))
                r.begin();return r
            cache=Mock();cache.acquire.side_effect=lambda key,**kw:dict(payload=kw['fetch']())
            ledger=Mock();ledger.remaining_seconds.return_value=60
            conn=Mock();conn.getresponse.side_effect=response
            if bad:
                with self.assertRaises((ValueError,http.client.IncompleteRead)):
                    capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=Mock(return_value=conn))
                ledger.reject_response.assert_called_once()
            else:
                self.assertEqual(len(capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=Mock(return_value=conn))),4)

    def test_native_header_variants(self):
        import json
        for az,alt in [('Azi','Elev'),('Azimuth','Elevation')]:
            text=f'Target body name: Sun (10)\nCenter geodetic: 307.29, 47.56, .050\nAtmos refraction: NO (AIRLESS)\nDate__(UT)__HR:MN, , ,{az}_(a-app),{alt}_(a-app),\n$$SOE\n'
            text+=''.join(f'2026-Dec-23 {hour:02}:00, , ,120.5,-20.1,\n' for hour in range(4))+'$$EOE'
            doc=dict(signature=dict(source='NASA/JPL Horizons API',version='1.2'),result=text)
            validate(json.dumps(doc),plan()[0])
            for a,b in [('Sun (10)','Moon (301)'),('47.56','-47.56'),('03:00','04:00'),('-20.1','nan'),('NO (AIRLESS)','YES')]:
                with self.assertRaises(ValueError):validate(json.dumps(dict(doc,result=text.replace(a,b))),plan()[0])

    def test_quarantine_document_before_qualification(self):
        retained=[]
        cache=Mock()
        def acquire(key,**kw):
            body=kw['fetch']();retained.append(body);return dict(payload=body)
        cache.acquire.side_effect=acquire
        ledger=Mock();ledger.remaining_seconds.return_value=60
        response=Mock(status=200);response.getheaders.return_value=[('Content-Length','2')]
        response.read.return_value=b'{}'
        conn=Mock();conn.getresponse.return_value=response
        with self.assertRaises(ValueError):capture(cache,Key(),ledger,{'free':True,'store':True},1,preflight_confirmed=True,connection_factory=Mock(return_value=conn))
        self.assertEqual(retained,[b'{}'])
        self.assertEqual(conn.request.call_count,1)
        ledger.reconcile.assert_called_once()
