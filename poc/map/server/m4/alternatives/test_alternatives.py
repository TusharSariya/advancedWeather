import unittest
from m4.alternatives import validate, ANCHORS

class Validation(unittest.TestCase):
    def setUp(self):
        self.r = dict(product='ecmwf-ifs', synthetic=False, field='tcc', units='%', member='control', initialization='2026-12-22T00:00:00Z', release='2026-12-22T06:00:00Z', receipt='2026-12-22T07:00:00Z', valid='2026-12-23T00:00:00Z', expires='2026-12-24T00:00:00Z', points=[dict(site=s, anchor=a, value=20) for s,a in ANCHORS.items()])
    def check(self, status):
        self.assertEqual(validate(self.r, '2026-12-22T08:00:00Z', '2026-12-23T00:00:00Z')['status'], status)
    def test_fixture_projection(self): self.check('available')
    def test_late(self):
        self.r['receipt']='2026-12-23T07:00:00Z'; self.check('unavailable-at-cutoff')
    def test_history(self):
        self.r['product']='era5'; self.check('historical-only')
    def test_missing(self):
        self.r['points'].pop(); self.check('malformed')
    def test_stale(self):
        self.r['expires']='2026-12-22T07:00:00Z'; self.check('stale')
    def test_nan(self):
        self.r['points'][0]['value']=float('nan'); self.check('malformed')
    def test_redaction(self):
        self.r['secret']='not exported'; self.assertNotIn('secret', validate(self.r, '2026-12-22T08:00:00Z', self.r['valid']))
