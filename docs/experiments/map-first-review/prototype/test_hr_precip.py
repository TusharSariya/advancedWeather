import unittest
from hr_precip import difference,grid
class Rain(unittest.TestCase):
 def test_amount(self):
  self.assertEqual(difference(3.5,5),1.5)
  self.assertEqual(difference(5,5),0)
 def test_bad_inputs(self):
  for a,b in [(None,1),(1,None),(2,1),(-1,2),(float('nan'),2),(0,float('inf'))]:self.assertIsNone(difference(a,b))
 def test_time(self):
  for h in [-1,4,True,'1']:self.assertIn('why',grid('precipitation',h))
if __name__=='__main__':unittest.main()
