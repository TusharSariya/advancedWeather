import unittest
from unittest.mock import patch
from poc.map.server.avalon import point_profile as p
class Profile(unittest.TestCase):
 def test_compact_gap_and_identity(self):
  p._cache.clear()
  frame=dict(cells=[dict(index=4,value=0)],sites=dict(stjohns=4),receipt='2026-12-22T02:00:00Z')
  with patch.object(p,'fingerprint',return_value=()),patch.object(p,'catalogue',return_value={'steps':['2026-12-22T01:00:00Z'],'records':[]}),patch.object(p,'grid_at',return_value=frame) as read:
   d=p.profile('wn','precipitation',lambda *a:{})
   self.assertEqual(d['frames'][0]['values'],[0,None])
   self.assertNotIn('cells',d['frames'][0])
   self.assertEqual(p.profile('wn','precipitation',lambda *a:{}),d)
   self.assertEqual(read.call_count,1)
 def test_reject_model(self):
  with self.assertRaises(ValueError):p.profile('invalid','cloud',None)
 def test_expired_cache_is_rebuilt(self):
  p._cache.clear()
  with patch.object(p,'fingerprint',return_value=()),patch.object(p,'catalogue',return_value={'steps':['2026-12-22T01:00:00Z'],'records':[]}),patch.object(p,'grid_at',return_value={'why':'missing'}) as read:
   p.profile('wn','cloud',lambda *a:{})
   p._cache[('wn','cloud',())]=(0,{'wrong':True})
   d=p.profile('wn','cloud',lambda *a:{})
   self.assertEqual(d['frames'][0]['values'],[None,None])
   self.assertEqual(read.call_count,2)
 def test_catalogue_identity_and_native_priority(self):
  p._cache.clear()
  row=dict(model='wn',field='temperature',cachedTimes=['2026-12-23T01:00:00Z'],initialization='2026-12-22T00:00:00Z',receipt='2026-12-22T22:00:00Z',pointValues=[999,999],expires='2026-12-29T00:00:00Z',statistic='mean')
  native=dict(cells=[dict(index=0,value=270),dict(index=1,value=271)],sites=dict(stjohns=0,whitbourne=1))
  with patch.object(p,'fingerprint',return_value=()),patch.object(p,'catalogue',return_value={'steps':['2026-12-23T01:00:00Z'],'records':[row]}),patch.object(p,'grid_at',return_value=native):
   self.assertEqual(p.profile('wn','temperature',lambda *a:{})['frames'][0]['values'],[270,271])
