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

class ReplayContract(unittest.TestCase):
    def test_missing_no_fetch(self):
        from .replay import replay
        class Missing:
            def get(self,k): return None
        with patch('socket.socket',side_effect=AssertionError('hidden fetch')):
            result=replay(Missing())
        self.assertFalse(result['complete'])
        self.assertEqual(len(result['gaps']),15)
        self.assertEqual(result['frames'],[])

    def test_malformed_quarantine(self):
        from .replay import replay
        class Bad:
            def get(self,k): return {'payload':b'broken'}
        result=replay(Bad())
        self.assertEqual(len(result['gaps']),15)
        self.assertTrue(all(g['status']=='quarantined-unqualified-metadata' for g in result['gaps']))

    def test_captured_registration(self):
        import json
        from pathlib import Path
        result=json.loads((Path(__file__).resolve().parents[5]/'docs/experiments/m4/hrdps/capture-replay.json').read_text())
        self.assertEqual(len(result['frames']),12)
        self.assertEqual(result['bytes'],34229625)
        self.assertFalse(result['complete'])
        for f in result['frames']:
            self.assertEqual(f['points']['stjohns']['index'],2552475)
            self.assertEqual(f['points']['whitbourne']['index'],2494042)
