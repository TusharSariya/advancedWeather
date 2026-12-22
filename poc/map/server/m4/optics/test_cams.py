import unittest,io
from m4.optics.cams import view,unpack
class CamsTests(unittest.TestCase):
 def test_retained(self):
  data=view()
  self.assertEqual({f['valid'] for f in data['frames']},{'2026-12-23T00:00:00Z','2026-12-23T03:00:00Z'})
  for f in data['frames']:
   self.assertEqual(len(f['layers']),10)
   for b in f['layers']:self.assertEqual(len(b['cells']),48)
 def test_corrupt(self):
  for payload in [b'',b'\x93NUMPY\x02\x00']:
   with self.assertRaises(ValueError):unpack(payload)
