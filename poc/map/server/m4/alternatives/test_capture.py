"""Synthetic transport matrix; never opens sockets."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from m4.cache import Cache, Key
from m4.budget import Ledger
from m4.alternatives.capture import capture

class Response:
    def __init__(self, status, body, headers): self.status,self.body,self.headers=status,body,headers
    def getheaders(self): return list(self.headers.items())
    def getheader(self,k): return self.headers.get(k)
    def read1(self,n): return self.read(n)
    def read(self,n):
        b,self.body=self.body[:n],self.body[n:]; return b

class Transport(unittest.TestCase):
    def test_matrix(self):
        for status, midnight in [(s, t) for s in (200,206,302,403,404,500) for t in ('0','00','0000')]:
            with self.subTest(status=status, midnight=midnight), tempfile.TemporaryDirectory() as d:
                row=dict(param='tcc',levtype='sfc',date='20261222',time=midnight,step='24',stream='oper',type='fc',**{'class':'od'},_offset=10,_length=4)
                body=json.dumps(row).encode()
                responses=[Response(200,body,{'Content-Length':str(len(body))}), Response(status,b'abcd',{'Content-Length':'4','Content-Range':'bytes 10-13/100'})]
                calls=[]
                class Connection:
                    sock=type('Socket',(),{'settimeout':lambda *a: None})()
                    def __init__(self,*a,**k): pass
                    def request(self,*a,**k): calls.append(a)
                    def getresponse(self): return responses.pop(0)
                    def close(self): pass
                key=Key('ecmwf-ifs','2026-12-22T00:00:00Z','2026-12-23T00:00:00Z','50r1','control','tcc','sfc','regular_ll_0p25','two-public-anchors')
                args=(Cache(Path(d)/'cache'),key,Ledger(Path(d)/'ledger'),{'free':True,'store':True},time.time()+3600)
                if status==206:
                    self.assertEqual(capture(*args,preflight_confirmed=True,connection_factory=Connection)['payload'],b'abcd')
                    self.assertEqual(capture(*args,preflight_confirmed=True,connection_factory=Connection)['payload'],b'abcd')
                else:
                    with self.assertRaises(Exception): capture(*args,preflight_confirmed=True,connection_factory=Connection)
                self.assertEqual(len(calls),2)
