import unittest
from unittest.mock import patch
import point_profile as p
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
