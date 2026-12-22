import unittest,math
from unittest.mock import patch
from poc.map.server.avalon.hr_surface import vector,grid,grid_at
class Surface(unittest.TestCase):
 def test_vectors(self):
  u,v=vector(10,270);self.assertAlmostEqual(u,10);self.assertAlmostEqual(v,0)
  self.assertEqual(vector(0,None),(0,0));self.assertEqual(vector(4,None),(None,None))
  self.assertEqual(vector(4,361),(None,None));self.assertEqual(vector(-1,10),(None,None))
 def test_missing(self):
  class Empty:
   def get(self,k):return None
  self.assertIn('why',grid_at('wind','2026-12-23T01:00:00Z',Empty()))
  with patch('poc.map.server.avalon.hr_surface.Reader',return_value=Empty()):
   self.assertIn('why',grid('wind',3))
  self.assertIn('why',grid('wind',4));self.assertIn('why',grid('wind',True))
  self.assertIn('why',grid_at('temperature','2026-12-23T01:00:00'))
if __name__=='__main__':unittest.main()
