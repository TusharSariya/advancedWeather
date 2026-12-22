import unittest,struct
from m4.alternatives.history import decode,BANDS
class History(unittest.TestCase):
 def test_schema_mask(self):
  h=repr(dict(descr=[(b,'<f4') for b in BANDS+[b+'_1' for b in BANDS]],fortran_order=False,shape=(9,11))).encode()
  p=b'\x93NUMPY\x01\x00'+struct.pack('<H',len(h))+h+struct.pack('<16f',*([.5]*8+[0]+[1]*7))*99
  c=decode(p);self.assertEqual(len(c),99);self.assertIsNone(c[0]['values'][0]);self.assertEqual(c[0]['lon'],-54.5)
  for bad in [p[:-1],b'bad'+p,p.replace(b'(9, 11)',b'(8, 11)')]:
   with self.assertRaises((ValueError,SyntaxError)):decode(bad)
