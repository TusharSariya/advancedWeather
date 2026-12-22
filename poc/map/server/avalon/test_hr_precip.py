import unittest
from unittest.mock import patch
import sqlite3
from m4.cache import CacheError
from poc.map.server.avalon.hr_precip import grid_at
from poc.map.server.avalon.hr_precip import difference,grid
class Rain(unittest.TestCase):
 def test_amount(self):
  self.assertEqual(difference(3.5,5),1.5)
  self.assertEqual(difference(5,5),0)
 def test_bad_inputs(self):
  for a,b in [(None,1),(1,None),(2,1),(-1,2),(float('nan'),2),(0,float('inf'))]:self.assertIsNone(difference(a,b))
 def test_unavailable(self):
  for error in [CacheError('expired'),sqlite3.DatabaseError('bad database')]:
   with patch('poc.map.server.avalon.hr_precip.Reader',side_effect=error):
    self.assertIn('why',grid('precipitation',1))
  with patch('poc.map.server.avalon.hr_precip.Reader') as reader:
   reader.return_value.get.return_value={'payload':b'invalid'}
   self.assertIn('why',grid('precipitation',1))
 def test_time(self):
  for h in [-1,4,True,'1']:self.assertIn('why',grid('precipitation',h))
if __name__=='__main__':unittest.main()
