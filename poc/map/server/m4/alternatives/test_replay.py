import tempfile
import unittest
import time
import json
from pathlib import Path
from dataclasses import replace
from m4.cache import Cache
from m4.alternatives.project import KEY
from m4.alternatives.replay import read_replay

class Replay(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(read_replay(Path('/not-existing-cache'))['status'],'missing')
    def test_integrity_revocation_and_binding(self):
        for case in ('good','revoked','corrupt','binding','wrong-key','grid','value','legacy','corrupt-regional'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                path=Path(d)/'cache.sqlite'; cache=Cache(path)
                rights={'free':True,'store':True}; expires=time.time()+3600
                raw=cache.acquire(KEY,rights=rights,expires=expires,fetch=lambda:b'fixture')
                result=dict(status='retained-capture',rawDigest=raw['digest'],rawKey=KEY.normalized(),receipt=raw['receipt'],valid=KEY.valid,initialization=KEY.initialization,release=None,member=KEY.member,points=[{'site':'st-johns'},{'site':'whitbourne'}])
                result.update(spacingDegrees=.25,regional=[dict(lat=a/4,lon=b/4,value=50) for a in range(184,197) for b in range(-220,-203)])
                if case=='grid':result['regional'].pop()
                if case=='value':result['regional'][0]['value']=101
                if case=='binding': result['rawDigest']='bad'
                key=replace(KEY,field='tcc-points' if case=='legacy' else 'tcc-regional',member='other' if case=='wrong-key' else 'control')
                cache.acquire(key,rights=rights,expires=expires,fetch=lambda:json.dumps(result).encode())
                if case=='corrupt-regional':
                    cache.acquire(replace(KEY,field='tcc-points'),rights=rights,expires=expires,fetch=lambda:json.dumps(result).encode())
                    with cache.transaction() as db:db.execute('UPDATE objects SET payload=? WHERE key=?',(b'corrupt',key.identity()))
                if case=='revoked': cache.revoke(KEY.source)
                if case=='corrupt':
                    with cache.transaction() as db: db.execute('UPDATE objects SET payload=? WHERE key=?',(b'corrupt',KEY.identity()))
                status=read_replay(path)['status']
                self.assertEqual(status=='retained-capture',case in ('good','legacy'))
