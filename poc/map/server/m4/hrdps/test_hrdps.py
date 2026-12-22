import unittest
from unittest.mock import patch
from . import plan, decode, key

class Contract(unittest.TestCase):
    def test_plan_offline(self):
        with patch('socket.socket', side_effect=AssertionError('network')):
            items=plan()
            self.assertEqual(len(items),15)
            self.assertEqual(len({key(x).identity() for x in items}),15)
            self.assertTrue(all('TCDC' not in x['url'] for x in items))
    def test_malformed(self):
        for payload in (b'',b'GRIB',b'not weather'):
            with self.assertRaises(ValueError):
                decode(payload,plan()[0])
